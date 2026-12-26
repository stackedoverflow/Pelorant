//! Token checks and the scope every data access needs (`contracts/scope.md`).
//!
//! `VerifiedScope` has private fields and is built only here, from a checked token and rows
//! read under row security. Holding one is proof the server worked out what the caller may see.

use std::time::Duration;

use jsonwebtoken::{Algorithm, DecodingKey, Validation, decode, decode_header};
use serde::Deserialize;
use uuid::Uuid;

use crate::store::db::{Db, DbError};

/// Clock skew allowed between the platform that signs and this service.
const LEEWAY_S: u64 = 30;
/// `scope.md`: a token lives at most 15 minutes.
const LONGEST_S: u64 = 15 * 60;

#[derive(Debug, PartialEq, Eq)]
pub enum AuthError {
    /// The token or its user is not acceptable.
    Unauthorised,
    /// The object does not exist or isn't the caller's. The two are never told apart.
    NotFound,
    Unavailable,
}

impl From<DbError> for AuthError {
    fn from(_: DbError) -> Self {
        Self::Unavailable
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Claims {
    sub: Uuid,
    org: Uuid,
    sid: Uuid,
    iat: u64,
    exp: u64,
    #[allow(dead_code)]
    iss: String,
    #[allow(dead_code)]
    aud: String,
}

/// Who the token says is asking. Only `Verifier::identify` makes one.
#[derive(Debug)]
pub struct Identity {
    org_id: Uuid,
    user_id: Uuid,
    session_id: Uuid,
}

impl Identity {
    pub fn org_id(&self) -> Uuid {
        self.org_id
    }
    pub fn user_id(&self) -> Uuid {
        self.user_id
    }
}

/// A version of a document, or the whole document, blocked in every release.
#[derive(Debug, Clone)]
pub struct Tombstone {
    pub document_id: Uuid,
    pub version: Option<String>,
}

/// What one caller may see in one domain, as of the start of one request.
#[derive(Debug)]
pub struct VerifiedScope {
    org_id: Uuid,
    user_id: Uuid,
    domain_id: Uuid,
    groups: Vec<Uuid>,
    tombstones: Vec<Tombstone>,
    tombstone_version: i64,
    may_name_release: bool,
    local_models_only: bool,
}

impl VerifiedScope {
    pub fn org_id(&self) -> Uuid {
        self.org_id
    }
    pub fn user_id(&self) -> Uuid {
        self.user_id
    }
    pub fn domain_id(&self) -> Uuid {
        self.domain_id
    }
    pub fn groups(&self) -> &[Uuid] {
        &self.groups
    }
    pub fn tombstones(&self) -> &[Tombstone] {
        &self.tombstones
    }
    pub fn tombstone_version(&self) -> i64 {
        self.tombstone_version
    }
    pub fn may_name_release(&self) -> bool {
        self.may_name_release
    }
    /// Keeps only the groups that are also in `groups`. There is no way to add one.
    pub fn narrowed_to(mut self, groups: &[Uuid]) -> Self {
        self.groups.retain(|g| groups.contains(g));
        self
    }
    pub fn local_models_only(&self) -> bool {
        self.local_models_only
    }
}

pub struct Verifier {
    key: DecodingKey,
}

impl Verifier {
    /// `public` is the raw 32 bytes of the platform's Ed25519 public key. The signing key never
    /// comes here: a service that only checks tokens must not be able to make them.
    pub fn new(public: &[u8]) -> Result<Self, String> {
        if public.len() != 32 {
            return Err("the token public key must be 32 bytes".into());
        }
        Ok(Self {
            key: DecodingKey::from_ed_der(public),
        })
    }

    /// Checks signature, algorithm, audience, issuer and times. No database work.
    pub fn identify(&self, token: &str) -> Result<Identity, AuthError> {
        let header = decode_header(token).map_err(|_| AuthError::Unauthorised)?;
        if header.alg != Algorithm::EdDSA {
            return Err(AuthError::Unauthorised);
        }
        let mut rules = Validation::new(Algorithm::EdDSA);
        rules.leeway = LEEWAY_S;
        rules.set_issuer(&["pelorant"]);
        rules.set_audience(&["gateway"]);
        rules.set_required_spec_claims(&["exp", "iss", "aud", "sub"]);
        let claims = decode::<Claims>(token, &self.key, &rules)
            .map_err(|_| AuthError::Unauthorised)?
            .claims;
        let now = jsonwebtoken::get_current_timestamp();
        if claims.iat > now + LEEWAY_S || claims.exp.saturating_sub(claims.iat) > LONGEST_S {
            return Err(AuthError::Unauthorised);
        }
        Ok(Identity {
            org_id: claims.org,
            user_id: claims.sub,
            session_id: claims.sid,
        })
    }

    /// Loads roles, groups and tombstones for one domain, under row security, every request.
    pub async fn scope(
        &self,
        db: &Db,
        who: &Identity,
        domain_id: Uuid,
        limit: Duration,
    ) -> Result<VerifiedScope, AuthError> {
        match tokio::time::timeout(limit, load(db, who, domain_id)).await {
            Ok(result) => result,
            Err(_) => Err(AuthError::Unavailable),
        }
    }
}

async fn load(db: &Db, who: &Identity, domain_id: Uuid) -> Result<VerifiedScope, AuthError> {
    let mut tx = db.begin(who.org_id, who.user_id).await?;
    // Platform admins have no organisation and `question.ask` is never theirs, so they fail here.
    let active: Option<bool> =
        sqlx::query_scalar("SELECT active FROM users WHERE user_id = $1 AND org_id = $2")
            .bind(who.user_id)
            .bind(who.org_id)
            .fetch_optional(&mut *tx)
            .await
            .map_err(DbError::from)?;
    if active != Some(true) {
        return Err(AuthError::Unauthorised);
    }
    // Signing out removes the rows, so it works at once rather than when the token expires.
    let signed_in: bool = sqlx::query_scalar(
        "SELECT EXISTS (SELECT 1 FROM auth_sessions WHERE user_id = $1 AND auth_session_id = $2)",
    )
    .bind(who.user_id)
    .bind(who.session_id)
    .fetch_one(&mut *tx)
    .await
    .map_err(DbError::from)?;
    if !signed_in {
        return Err(AuthError::Unauthorised);
    }
    let access: Option<(Vec<Uuid>, bool)> =
        sqlx::query_as("SELECT group_ids, every_group FROM pelorant_access() WHERE domain_id = $1")
            .bind(domain_id)
            .fetch_optional(&mut *tx)
            .await
            .map_err(DbError::from)?;
    let Some((mut groups, every_group)) = access else {
        return Err(AuthError::NotFound);
    };
    if every_group {
        groups = sqlx::query_scalar("SELECT group_id FROM groups ORDER BY group_id")
            .fetch_all(&mut *tx)
            .await
            .map_err(DbError::from)?;
    }
    let may_name_release: bool = sqlx::query_scalar("SELECT pelorant_manages($1)")
        .bind(domain_id)
        .fetch_one(&mut *tx)
        .await
        .map_err(DbError::from)?;
    let (tombstone_version, local_models_only): (i64, bool) =
        sqlx::query_as("SELECT tombstone_version, local_models_only FROM orgs WHERE org_id = $1")
            .bind(who.org_id)
            .fetch_one(&mut *tx)
            .await
            .map_err(DbError::from)?;
    let tombstones: Vec<(Uuid, Option<String>)> =
        sqlx::query_as("SELECT document_id, version FROM tombstones WHERE domain_id = $1")
            .bind(domain_id)
            .fetch_all(&mut *tx)
            .await
            .map_err(DbError::from)?;
    tx.commit().await.map_err(DbError::from)?;
    Ok(VerifiedScope {
        org_id: who.org_id,
        user_id: who.user_id,
        domain_id,
        groups,
        tombstones: tombstones
            .into_iter()
            .map(|(document_id, version)| Tombstone {
                document_id,
                version,
            })
            .collect(),
        tombstone_version,
        may_name_release,
        local_models_only,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn narrowing_keeps_only_groups_already_held() {
        let id = Uuid::from_u128;
        let scope = |groups: Vec<Uuid>| VerifiedScope {
            org_id: id(1),
            user_id: id(2),
            domain_id: id(3),
            groups,
            tombstones: Vec::new(),
            tombstone_version: 0,
            may_name_release: true,
            local_models_only: false,
        };
        let held = vec![id(10), id(11)];
        let narrowed = |asked: &[Uuid]| scope(held.clone()).narrowed_to(asked).groups;
        assert_eq!(narrowed(&[id(11), id(99)]), [id(11)]);
        assert!(narrowed(&[id(99)]).is_empty());
        assert!(narrowed(&[]).is_empty());
        assert_eq!(narrowed(&[id(11), id(10), id(10)]), held);
    }
}
