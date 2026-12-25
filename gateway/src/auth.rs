//! Token checks and the scope every data access needs (`contracts/scope.md`).
//!
//! `VerifiedScope` has private fields and is built only here, from a checked token and rows
//! read under row security. Holding one is proof the server worked out what the caller may see.

use std::time::Duration;

use aws_lc_rs::signature::{Ed25519KeyPair, KeyPair};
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
    pub fn local_models_only(&self) -> bool {
        self.local_models_only
    }
}

/// Where the platform's public key comes from.
pub enum TokenKey {
    /// The raw 32 bytes of the Ed25519 public key.
    Public(Vec<u8>),
    /// The 32-byte signing seed the local stack generates; only the public half is kept.
    Seed(Vec<u8>),
}

pub struct Verifier {
    key: DecodingKey,
}

impl Verifier {
    pub fn new(key: TokenKey) -> Result<Self, String> {
        let public = match key {
            TokenKey::Public(bytes) if bytes.len() == 32 => bytes,
            TokenKey::Public(_) => return Err("the token public key must be 32 bytes".into()),
            TokenKey::Seed(seed) => Ed25519KeyPair::from_seed_unchecked(&seed)
                .map_err(|_| "the token signing seed must be 32 bytes".to_owned())?
                .public_key()
                .as_ref()
                .to_vec(),
        };
        Ok(Self {
            key: DecodingKey::from_ed_der(&public),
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
        rules.set_issuer(&["assay"]);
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
    // Either ID of a sign-in is accepted until the platform settles which one `sid` carries.
    let signed_in: bool = sqlx::query_scalar(
        "SELECT EXISTS (SELECT 1 FROM auth_sessions WHERE user_id = $1 \
         AND (auth_session_id = $2 OR family_id = $2))",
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
        sqlx::query_as("SELECT group_ids, every_group FROM assay_access() WHERE domain_id = $1")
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
    let may_name_release: bool = sqlx::query_scalar("SELECT assay_manages($1)")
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
