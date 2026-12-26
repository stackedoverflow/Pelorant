//! Postgres, as `pelorant_app`: every query runs in a transaction that names the organisation and
//! user, so row security applies. `set_config(.., true)` ends with the transaction, so a pooled
//! connection can never carry one caller's settings to the next.

use std::collections::{HashMap, HashSet};
use std::str::FromStr;
use std::time::Duration;

use sqlx::postgres::{PgConnectOptions, PgPoolOptions};
use sqlx::types::Json;
use sqlx::{PgPool, Postgres, Row, Transaction};
use uuid::Uuid;

use crate::auth::VerifiedScope;
use crate::retrieval;

#[derive(Debug)]
pub enum DbError {
    Query(sqlx::Error),
    Settings,
}

impl From<sqlx::Error> for DbError {
    fn from(e: sqlx::Error) -> Self {
        // The code says what went wrong without repeating any row's content.
        let code = e
            .as_database_error()
            .and_then(|d| d.code().map(|c| c.into_owned()));
        tracing::warn!(
            code = code.as_deref().unwrap_or("none"),
            "database query failed"
        );
        Self::Query(e)
    }
}

#[derive(Debug, Clone)]
pub struct Db {
    pool: PgPool,
    /// Only for storing records.
    records: PgPool,
}

/// A session as stored at its first question.
pub struct Session {
    pub session_id: Uuid,
    pub release_id: String,
    pub role: String,
    pub experiment_id: Option<Uuid>,
    pub bucket: Option<i32>,
}

pub struct Traffic {
    pub live: Option<String>,
    pub candidate: Option<String>,
    pub experiment_id: Option<Uuid>,
    pub share_bp: i32,
}

pub struct Release {
    pub release_id: String,
    pub config_id: String,
    pub index_id: String,
    pub number: i32,
    pub manifest: serde_json::Value,
    pub collection: String,
    pub prompt_body: String,
}

#[derive(Debug)]
pub enum ResolveError {
    /// The session, or a named release, is not the caller's or does not exist.
    NotFound,
    NoRelease,
    Db,
}

impl From<sqlx::Error> for ResolveError {
    fn from(e: sqlx::Error) -> Self {
        let _ = DbError::from(e);
        Self::Db
    }
}

pub struct Resolved {
    pub session: Session,
    pub release: Release,
    /// `live`, `candidate`, or `none` for a named release that is neither.
    pub role: &'static str,
    /// Why this release was chosen, in words for the trace.
    pub reason: &'static str,
    pub rolled_back: bool,
    pub new_session: bool,
}

/// A passage read under row security.
pub struct Chunk {
    pub chunk_id: String,
    pub document_id: Uuid,
    pub version: String,
    pub title: String,
    pub text: String,
    pub context: String,
    pub spans: Vec<(u64, u64)>,
    pub page: Option<i32>,
    pub boxes: Vec<Vec<i64>>,
    pub tokens: u64,
    pub superseded: bool,
}

/// `chunks.spans` is `[{"start": 0, "end": 10}, ...]` (`contracts/schema.sql`).
fn spans(value: &serde_json::Value) -> Vec<(u64, u64)> {
    let pair = |s: &serde_json::Value| {
        let start = s.get("start")?.as_u64()?;
        let end = s.get("end")?.as_u64()?;
        Some((start, end))
    };
    value
        .as_array()
        .map(|a| a.iter().filter_map(pair).collect())
        .unwrap_or_default()
}

impl Db {
    /// `records` is how many records may be stored at once, each holding a connection of its own
    /// while its texts are sent, so that slow storage never takes one from somebody asking.
    pub async fn connect(
        url: &str,
        password: &str,
        size: u32,
        records: u32,
    ) -> Result<Self, DbError> {
        let options = PgConnectOptions::from_str(url)
            .map_err(|_| DbError::Settings)?
            .password(password);
        let pool = PgPoolOptions::new()
            .max_connections(size)
            // Each request stage has its own, shorter limit. This one only stops the trace
            // writer from waiting for ever on a full pool.
            .acquire_timeout(Duration::from_secs(30))
            .connect_with(options.clone())
            .await?;
        let records = PgPoolOptions::new()
            .max_connections(records)
            .acquire_timeout(Duration::from_secs(30))
            .connect_lazy_with(options);
        // Row security is the second access check; a role that skips it would remove it silently.
        let bypasses: bool = sqlx::query_scalar(
            "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user",
        )
        .fetch_one(&pool)
        .await?;
        if bypasses {
            return Err(DbError::Settings);
        }
        Ok(Self { pool, records })
    }

    pub async fn close(&self) {
        self.pool.close().await;
        self.records.close().await;
    }

    /// The tenant settings left on every idle connection, which must all be empty: they are
    /// set for one transaction only. Kept public so a test can prove that.
    pub async fn leftover_scope(&self) -> Result<Vec<(String, String)>, DbError> {
        let mut held = Vec::new();
        for pool in [&self.pool, &self.records] {
            while let Some(connection) = pool.try_acquire() {
                held.push(connection);
            }
        }
        let mut found = Vec::new();
        for connection in &mut held {
            let row = sqlx::query(
                "SELECT coalesce(current_setting('pelorant.org', true), ''), \
                 coalesce(current_setting('pelorant.user', true), '')",
            )
            .fetch_one(&mut **connection)
            .await?;
            found.push((row.try_get(0)?, row.try_get(1)?));
        }
        Ok(found)
    }

    pub async fn healthy(&self) -> bool {
        sqlx::query("SELECT 1").execute(&self.pool).await.is_ok()
    }

    pub(crate) async fn begin(
        &self,
        org: Uuid,
        user: Uuid,
    ) -> Result<Transaction<'static, Postgres>, DbError> {
        scoped(&self.pool, org, user).await
    }

    /// The transaction one record is stored in, from the check of what may still be kept to the
    /// last write. A purge takes the same lock alone before it looks for records, so each record
    /// is either there for it to clean, or was checked after the deletion and never held the text
    /// (`lock_traces` in the platform's `ingest/db.py`).
    pub async fn begin_record(
        &self,
        org: Uuid,
        user: Uuid,
    ) -> Result<Transaction<'static, Postgres>, DbError> {
        let mut tx = scoped(&self.records, org, user).await?;
        sqlx::query("SELECT pg_advisory_xact_lock_shared(hashtextextended($1, 0))")
            .bind(format!("traces:{org}"))
            .execute(&mut *tx)
            .await?;
        Ok(tx)
    }

    /// Reads the domain's traffic once and settles the session and release from that one view,
    /// so a release change in the middle of a request cannot mix two releases.
    pub async fn resolve(
        &self,
        scope: &VerifiedScope,
        session_id: Option<Uuid>,
        named: Option<&str>,
    ) -> Result<Resolved, ResolveError> {
        let mut tx = self
            .begin(scope.org_id(), scope.user_id())
            .await
            .map_err(|_| ResolveError::Db)?;
        let traffic = sqlx::query(
            "SELECT live_release, candidate_release, experiment_id, share_bp FROM domain_traffic \
             WHERE domain_id = $1",
        )
        .bind(scope.domain_id())
        .fetch_optional(&mut *tx)
        .await?;
        let traffic = match traffic {
            Some(r) => Traffic {
                live: r.try_get(0)?,
                candidate: r.try_get(1)?,
                experiment_id: r.try_get(2)?,
                share_bp: r.try_get(3)?,
            },
            None => return Err(ResolveError::NoRelease),
        };
        let mut rolled_back = false;
        let mut new_session = false;
        let (session, reason) = match session_id {
            Some(id) => {
                let row = sqlx::query(
                    "SELECT release_id, role, experiment_id, bucket FROM sessions \
                     WHERE session_id = $1 AND domain_id = $2 AND user_id = $3",
                )
                .bind(id)
                .bind(scope.domain_id())
                .bind(scope.user_id())
                .fetch_optional(&mut *tx)
                .await?
                .ok_or(ResolveError::NotFound)?;
                let mut session = Session {
                    session_id: id,
                    release_id: row.try_get(0)?,
                    role: row.try_get(1)?,
                    experiment_id: row.try_get(2)?,
                    bucket: row.try_get(3)?,
                };
                let mut reason = "the release fixed at this session's first question";
                let running = traffic.share_bp > 0
                    && session.experiment_id == traffic.experiment_id
                    && traffic.candidate.as_deref() == Some(&session.release_id);
                if session.role == "candidate" && !running {
                    // The experiment stopped: move to live and leave the comparison.
                    session.release_id = traffic.live.clone().ok_or(ResolveError::NoRelease)?;
                    session.role = "live".to_owned();
                    rolled_back = true;
                    reason = "the experiment ended, so the session moved to the live release";
                    sqlx::query(
                        "UPDATE sessions SET release_id = $2, role = 'live', \
                         left_experiment_at = now() WHERE session_id = $1",
                    )
                    .bind(id)
                    .bind(&session.release_id)
                    .execute(&mut *tx)
                    .await?;
                }
                (session, reason)
            }
            None => {
                new_session = true;
                let id = Uuid::now_v7();
                let live = traffic.live.clone().ok_or(ResolveError::NoRelease)?;
                let experiment = traffic
                    .experiment_id
                    .filter(|_| traffic.share_bp > 0 && traffic.candidate.is_some());
                let bucket = experiment
                    .map(|e| retrieval::bucket(&e.to_string(), &id.to_string()))
                    .and_then(|b| i32::try_from(b).ok());
                let candidate = bucket.is_some_and(|b| b < traffic.share_bp);
                let (release_id, role, reason) = match (candidate, &traffic.candidate) {
                    (true, Some(c)) => (c.clone(), "candidate", "canary bucket under the share"),
                    _ => (live, "live", "the live release"),
                };
                sqlx::query(
                    "INSERT INTO sessions (org_id, session_id, domain_id, user_id, \
                     experiment_id, bucket, release_id, role) VALUES ($1,$2,$3,$4,$5,$6,$7,$8)",
                )
                .bind(scope.org_id())
                .bind(id)
                .bind(scope.domain_id())
                .bind(scope.user_id())
                .bind(experiment)
                .bind(bucket)
                .bind(&release_id)
                .bind(role)
                .execute(&mut *tx)
                .await?;
                let session = Session {
                    session_id: id,
                    release_id,
                    role: role.to_owned(),
                    experiment_id: experiment,
                    bucket,
                };
                (session, reason)
            }
        };
        let mut role = if session.role == "candidate" {
            "candidate"
        } else {
            "live"
        };
        let mut reason = reason;
        let wanted = match named {
            Some(id) => {
                reason = "named by the request";
                role = if traffic.candidate.as_deref() == Some(id) {
                    "candidate"
                } else if traffic.live.as_deref() == Some(id) {
                    "live"
                } else {
                    "none"
                };
                id.to_owned()
            }
            None => session.release_id.clone(),
        };
        let release = load_release(&mut tx, scope.domain_id(), &wanted)
            .await?
            .ok_or(if named.is_some() {
                ResolveError::NotFound
            } else {
                ResolveError::NoRelease
            })?;
        tx.commit().await?;
        Ok(Resolved {
            session,
            release,
            role,
            reason,
            rolled_back,
            new_session,
        })
    }

    /// An eval request: the run must be running in this domain, and the question starts its own
    /// session on the named release. No traffic is read, so a release can be measured before
    /// anything is live, and eval sessions never join an experiment.
    pub async fn resolve_eval(
        &self,
        scope: &VerifiedScope,
        run_id: Uuid,
        role: &'static str,
        release_id: &str,
    ) -> Result<Resolved, ResolveError> {
        let mut tx = self
            .begin(scope.org_id(), scope.user_id())
            .await
            .map_err(|_| ResolveError::Db)?;
        let running: bool = sqlx::query_scalar(
            "SELECT EXISTS (SELECT 1 FROM eval_runs WHERE run_id = $1 AND domain_id = $2 \
             AND state = 'running')",
        )
        .bind(run_id)
        .bind(scope.domain_id())
        .fetch_one(&mut *tx)
        .await?;
        if !running {
            return Err(ResolveError::NotFound);
        }
        let release = load_release(&mut tx, scope.domain_id(), release_id)
            .await?
            .ok_or(ResolveError::NotFound)?;
        let session = Session {
            session_id: Uuid::now_v7(),
            release_id: release.release_id.clone(),
            role: role.to_owned(),
            experiment_id: None,
            bucket: None,
        };
        sqlx::query(
            "INSERT INTO sessions (org_id, session_id, domain_id, user_id, release_id, role) \
             VALUES ($1,$2,$3,$4,$5,$6)",
        )
        .bind(scope.org_id())
        .bind(session.session_id)
        .bind(scope.domain_id())
        .bind(scope.user_id())
        .bind(&session.release_id)
        .bind(role)
        .execute(&mut *tx)
        .await?;
        tx.commit().await?;
        Ok(Resolved {
            session,
            release,
            role,
            reason: "named by an eval run",
            rolled_back: false,
            new_session: true,
        })
    }

    /// A fingerprint of which documents the caller can read in the domain, and through which
    /// groups. Changing a document's groups raises no version number, so the answer cache
    /// compares this instead.
    pub async fn readable_mark(&self, scope: &VerifiedScope) -> Result<String, DbError> {
        let mut tx = self.begin(scope.org_id(), scope.user_id()).await?;
        let mark: String = sqlx::query_scalar(
            "SELECT encode(sha256(convert_to(coalesce(string_agg(document_id::text || \
             access_groups::text, ',' ORDER BY document_id), ''), 'UTF8')), 'hex') \
             FROM documents WHERE domain_id = $1 AND deleted_at IS NULL",
        )
        .bind(scope.domain_id())
        .fetch_one(&mut *tx)
        .await?;
        tx.commit().await?;
        Ok(mark)
    }

    /// The second access check: row security decides which of the found passages may be read.
    pub async fn chunks(
        &self,
        scope: &VerifiedScope,
        ids: &[String],
    ) -> Result<HashMap<String, Chunk>, DbError> {
        let mut tx = self.begin(scope.org_id(), scope.user_id()).await?;
        let rows = sqlx::query(
            "SELECT c.chunk_id, c.document_id, c.version, d.title, c.text, c.context, c.spans, \
                    c.page, c.boxes, c.tokens, \
                    EXISTS (SELECT 1 FROM document_versions n, document_versions o \
                        WHERE o.org_id = c.org_id AND o.document_id = c.document_id \
                          AND o.version = c.version AND n.org_id = c.org_id \
                          AND n.document_id = c.document_id AND n.effective_from > o.effective_from) \
             FROM chunks c \
             JOIN documents d ON d.org_id = c.org_id AND d.document_id = c.document_id \
             WHERE c.domain_id = $1 AND c.chunk_id = ANY($2) AND d.deleted_at IS NULL \
             AND d.access_groups && $3",
        )
        .bind(scope.domain_id())
        .bind(ids)
        .bind(scope.groups())
        .fetch_all(&mut *tx)
        .await?;
        tx.commit().await?;
        let mut out = HashMap::new();
        for row in rows {
            let boxes: Json<serde_json::Value> = row.try_get(8)?;
            let chunk = Chunk {
                chunk_id: row.try_get(0)?,
                document_id: row.try_get(1)?,
                version: row.try_get(2)?,
                title: row.try_get(3)?,
                text: row.try_get(4)?,
                context: row.try_get(5)?,
                spans: spans(&row.try_get::<Json<serde_json::Value>, _>(6)?.0),
                page: row.try_get(7)?,
                boxes: serde_json::from_value(boxes.0).unwrap_or_default(),
                tokens: u64::try_from(row.try_get::<i32, _>(9)?).unwrap_or(0),
                superseded: row.try_get(10)?,
            };
            out.insert(chunk.chunk_id.clone(), chunk);
        }
        Ok(out)
    }

    /// Which of `documents` the caller can still read and none of whose used versions is
    /// tombstoned, asked again from the database so removals made mid-answer count.
    pub async fn still_readable(
        &self,
        org: Uuid,
        user: Uuid,
        domain: Uuid,
        used: &[(Uuid, String)],
    ) -> Result<HashSet<String>, DbError> {
        let mut tx = self.begin(org, user).await?;
        let readable = self.readable_in(&mut tx, domain, used).await?;
        tx.commit().await?;
        Ok(readable)
    }

    /// The same, inside a transaction the caller holds.
    pub async fn readable_in(
        &self,
        tx: &mut Transaction<'static, Postgres>,
        domain: Uuid,
        used: &[(Uuid, String)],
    ) -> Result<HashSet<String>, DbError> {
        let ids: Vec<Uuid> = used.iter().map(|u| u.0).collect();
        let versions: Vec<String> = used.iter().map(|u| u.1.clone()).collect();
        let rows: Vec<Uuid> = sqlx::query_scalar(
            "SELECT u.id FROM unnest($1::uuid[], $2::text[]) AS u(id, version) \
             JOIN documents d ON d.document_id = u.id AND d.domain_id = $3 AND d.deleted_at IS NULL \
             WHERE NOT EXISTS (SELECT 1 FROM tombstones t WHERE t.document_id = u.id \
                               AND (t.version IS NULL OR t.version = u.version))",
        )
        .bind(&ids)
        .bind(&versions)
        .bind(domain)
        .fetch_all(&mut **tx)
        .await?;
        let mut readable: HashSet<String> = rows.iter().map(Uuid::to_string).collect();
        // One lost version is enough to lose the document.
        for id in &ids {
            let held = used.iter().filter(|u| u.0 == *id).count();
            if rows.iter().filter(|r| *r == id).count() < held {
                readable.remove(&id.to_string());
            }
        }
        Ok(readable)
    }

    pub async fn data_key(&self, org: Uuid, user: Uuid) -> Result<Vec<u8>, DbError> {
        let mut tx = self.begin(org, user).await?;
        let key: Vec<u8> =
            sqlx::query_scalar("SELECT data_key_wrapped FROM orgs WHERE org_id = $1")
                .bind(org)
                .fetch_one(&mut *tx)
                .await?;
        tx.commit().await?;
        Ok(key)
    }

    /// Stores the record and ends the transaction from `begin_record`.
    pub async fn insert_trace(
        &self,
        mut tx: Transaction<'static, Postgres>,
        org: Uuid,
        user: Uuid,
        t: &crate::trace::Trace,
        documents: &[String],
    ) -> Result<(), DbError> {
        let id = |s: &str| s.parse::<Uuid>().map_err(|_| DbError::Settings);
        let documents: Vec<Uuid> = documents.iter().filter_map(|d| d.parse().ok()).collect();
        let big = |n: u64| i64::try_from(n).unwrap_or(i64::MAX);
        sqlx::query(
            "INSERT INTO traces (org_id, trace_id, domain_id, session_id, user_id, kind, traffic, \
             role, release_id, started_at, outcome, complete, degraded, total_us, first_token_us, \
             cost_nano, slowest_stage, documents, record, run_id, question_id, best_score) VALUES \
             ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::timestamptz,$11,$12,$13,$14,$15,$16,$17,$18,$19,\
              $20,$21,$22)",
        )
        .bind(org)
        .bind(id(&t.trace_id)?)
        .bind(id(&t.domain_id)?)
        .bind(id(&t.session_id)?)
        .bind(user)
        .bind(t.kind)
        .bind(t.traffic)
        .bind(t.role)
        .bind(&t.used.release_id)
        .bind(&t.started_at)
        .bind(t.outcome.as_str())
        .bind(t.complete)
        .bind(!t.degraded.is_empty())
        .bind(big(t.total_us))
        .bind(t.first_token_us.map(big))
        .bind(big(t.cost_nano))
        .bind(t.slowest_stage())
        .bind(&documents)
        .bind(Json(t))
        .bind(t.run_id.as_deref().map(id).transpose()?)
        .bind(&t.question_id)
        .bind(t.best_score.and_then(|s| i32::try_from(s).ok()))
        .execute(&mut *tx)
        .await?;
        tx.commit().await?;
        Ok(())
    }
}

async fn scoped(
    pool: &PgPool,
    org: Uuid,
    user: Uuid,
) -> Result<Transaction<'static, Postgres>, DbError> {
    let mut tx = pool.begin().await?;
    sqlx::query(
        "SELECT set_config('pelorant.org', $1, true), set_config('pelorant.user', $2, true)",
    )
    .bind(org.to_string())
    .bind(user.to_string())
    .execute(&mut *tx)
    .await?;
    Ok(tx)
}

async fn load_release(
    tx: &mut Transaction<'static, Postgres>,
    domain_id: Uuid,
    release_id: &str,
) -> Result<Option<Release>, sqlx::Error> {
    let row = sqlx::query(
        "SELECT r.release_id, r.config_id, r.index_id, r.number, r.manifest, i.collection, \
                p.body \
         FROM releases r \
         JOIN indexes i ON i.org_id = r.org_id AND i.domain_id = r.domain_id \
              AND i.index_id = r.index_id AND i.state = 'ready' \
         JOIN prompts p ON p.org_id = r.org_id AND p.prompt_id = r.manifest->'prompt'->>'prompt_id' \
         WHERE r.domain_id = $1 AND r.release_id = $2",
    )
    .bind(domain_id)
    .bind(release_id)
    .fetch_optional(&mut **tx)
    .await?;
    row.map(|row| {
        Ok(Release {
            release_id: row.try_get(0)?,
            config_id: row.try_get(1)?,
            index_id: row.try_get(2)?,
            number: row.try_get(3)?,
            manifest: row.try_get::<Json<serde_json::Value>, _>(4)?.0,
            collection: row.try_get(5)?,
            prompt_body: row.try_get(6)?,
        })
    })
    .transpose()
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    #[test]
    fn spans_are_read_as_objects_and_nothing_else() {
        let objects = json!([{ "start": 0, "end": 10 }, { "start": 12, "end": 20 }]);
        assert_eq!(super::spans(&objects), [(0, 10), (12, 20)]);
        assert!(super::spans(&json!([[0, 10]])).is_empty());
    }
}
