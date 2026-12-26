//! Fixture organisations, written as `pelorant_owner` and indexed in Qdrant. All text is made up.

use qdrant_client::qdrant::{
    CreateCollectionBuilder, CreateFieldIndexCollectionBuilder, Distance, Document, FieldType,
    KeywordIndexParamsBuilder, Modifier, NamedVectors, PointStruct, SparseVectorParamsBuilder,
    SparseVectorsConfigBuilder, UpsertPointsBuilder, Value as QValue, Vector, VectorParamsBuilder,
    VectorsConfigBuilder,
};
use qdrant_client::{Payload, Qdrant};
use serde_json::{Value, json};
use sqlx::PgPool;
use uuid::Uuid;

use pelorant_gateway::canonical::{sha256_hex, to_canonical};
use pelorant_gateway::files::Files;

use crate::stub::{DIMENSIONS, vector};

pub const PROMPT: &str = include_str!("../../../prompts/answer.v1.md");
pub const INDEX: &str = "index-shared-by-every-test-organisation";

#[derive(Clone)]
pub struct Doc {
    pub title: &'static str,
    pub text: String,
    /// Which of the organisation's groups may read it: 0 is all staff, 1 is managers.
    pub groups: Vec<usize>,
    pub effective_from: &'static str,
    pub effective_to: Option<&'static str>,
}

pub fn doc(title: &'static str, text: &str) -> Doc {
    Doc {
        title,
        text: text.to_owned(),
        groups: vec![0],
        effective_from: "2020-01-01",
        effective_to: None,
    }
}

pub struct Stored {
    pub document_id: Uuid,
    pub chunk_id: String,
    pub title: &'static str,
}

pub struct Org {
    pub org_id: Uuid,
    pub domain_id: Uuid,
    pub groups: Vec<Uuid>,
    pub admin: Uuid,
    /// In `groups[0]` only.
    pub member: Uuid,
    pub release_id: String,
    pub docs: Vec<Stored>,
}

impl Org {
    pub fn chunk(&self, title: &str) -> &str {
        &self
            .docs
            .iter()
            .find(|d| d.title == title)
            .unwrap()
            .chunk_id
    }
    pub fn document(&self, title: &str) -> Uuid {
        self.docs
            .iter()
            .find(|d| d.title == title)
            .unwrap()
            .document_id
    }
}

pub async fn collection(qdrant: &Qdrant, name: &str) {
    let mut dense = VectorsConfigBuilder::default();
    dense.add_named_vector_params(
        "dense",
        VectorParamsBuilder::new(DIMENSIONS as u64, Distance::Cosine),
    );
    let mut sparse = SparseVectorsConfigBuilder::default();
    sparse.add_named_vector_params(
        "keyword",
        SparseVectorParamsBuilder::default().modifier(Modifier::Idf),
    );
    qdrant
        .create_collection(
            CreateCollectionBuilder::new(name)
                .vectors_config(dense)
                .sparse_vectors_config(sparse),
        )
        .await
        .unwrap();
    let tenant = CreateFieldIndexCollectionBuilder::new(name, "tenant", FieldType::Keyword)
        .field_index_params(KeywordIndexParamsBuilder::default().is_tenant(true))
        .wait(true);
    qdrant.create_field_index(tenant).await.unwrap();
    for field in ["index_id", "access", "document_id", "version"] {
        let index =
            CreateFieldIndexCollectionBuilder::new(name, field, FieldType::Keyword).wait(true);
        qdrant.create_field_index(index).await.unwrap();
    }
    for field in ["effective_from", "effective_to"] {
        let index =
            CreateFieldIndexCollectionBuilder::new(name, field, FieldType::Integer).wait(true);
        qdrant.create_field_index(index).await.unwrap();
    }
}

fn day(date: &str) -> i64 {
    let format = time::macros::format_description!("[year]-[month]-[day]");
    let date = time::Date::parse(date, format).unwrap();
    i64::from(date.to_julian_day() - time::macros::date!(1970 - 01 - 01).to_julian_day())
}

pub struct Services<'a> {
    pub owner: &'a PgPool,
    pub qdrant: &'a Qdrant,
    pub files: &'a Files,
    pub collection: &'a str,
}

/// A release manifest whose models are the ones the scripted stub reports.
pub fn manifest(threshold: i64, budget: u64, keep: u64, policy: &str) -> Value {
    json!({
        "schema_version": 1, "documents": [],
        "parser": { "name": "fixture", "version": "1", "settings": {} },
        "chunker": { "name": "fixture", "version": "1", "max_tokens": 400, "overlap_tokens": 0 },
        "embedding": { "provider": "stub", "model": "stub-embed", "revision": "1", "dimensions": DIMENSIONS },
        "sparse": { "name": "bm25", "k1_milli": 1200, "b_milli": 750, "language": "english" },
        "index_settings": { "dense_limit": 10, "keyword_limit": 10, "hnsw_ef": 64 },
        "fusion": { "dense_weight_bp": 5000, "keyword_weight_bp": 5000, "k": 60 },
        "reranker": { "provider": "stub", "model": "stub-rerank", "revision": "1", "keep": keep, "degraded_policy": policy },
        "prompt": { "prompt_id": "answer.v1", "sha256": sha256_hex(PROMPT.as_bytes()) },
        "generation": { "provider": "stub", "model": "stub-answer", "revision": "1", "reasoning": "none", "max_output_tokens": 200 },
        "refusal_threshold": threshold, "token_budget": budget,
    })
}

pub fn default_manifest() -> Value {
    manifest(500_000, 1_000, 8, "answer")
}

async fn run(pool: &PgPool, sql: &'static str, binds: &[&str]) {
    let mut query = sqlx::query(sql);
    for b in binds {
        query = query.bind(*b);
    }
    query.execute(pool).await.unwrap();
}

/// The family of each test user's sign-in, which is not what `sid` holds.
pub fn family(user: Uuid) -> Uuid {
    Uuid::new_v5(&user, b"family")
}

/// Each test user is signed in once, under a session ID equal to their own.
async fn sign_in(owner: &PgPool, org: Uuid, user: Uuid) {
    sqlx::query(
        "INSERT INTO auth_sessions (org_id, auth_session_id, user_id, token_sha256, family_id, \
         family_started_at, expires_at) VALUES ($1,$2,$2,$3,$4,now(),now() + interval '1 day')",
    )
    .bind(org)
    .bind(user)
    .bind(sha256_hex(user.as_bytes()))
    .bind(family(user))
    .execute(owner)
    .await
    .unwrap();
}

pub async fn add_release(s: &Services<'_>, org: &Org, number: i32, manifest: &Value) -> String {
    let release_id = sha256_hex(to_canonical(manifest).unwrap().as_bytes());
    sqlx::query(
        "INSERT INTO releases (org_id, domain_id, release_id, config_id, index_id, number, manifest) \
         VALUES ($1,$2,$3,$3,$4,$5,$6)",
    )
    .bind(org.org_id)
    .bind(org.domain_id)
    .bind(&release_id)
    .bind(INDEX)
    .bind(number)
    .bind(sqlx::types::Json(manifest))
    .execute(s.owner)
    .await
    .unwrap();
    release_id
}

pub async fn organisation(s: &Services<'_>, docs: &[Doc], manifest: &Value) -> Org {
    let (org_id, domain_id) = (Uuid::now_v7(), Uuid::now_v7());
    let groups = vec![Uuid::now_v7(), Uuid::now_v7()];
    let (admin, member) = (Uuid::now_v7(), Uuid::now_v7());
    let org = org_id.to_string();
    let wrapped = s.files.wrap_data_key(&org, &[7u8; 32]).unwrap();
    sqlx::query("INSERT INTO orgs (org_id, slug, name, data_key_wrapped) VALUES ($1,$2,$2,$3)")
        .bind(org_id)
        .bind(&org)
        .bind(wrapped)
        .execute(s.owner)
        .await
        .unwrap();
    let d = domain_id.to_string();
    run(
        s.owner,
        "INSERT INTO domains (org_id, domain_id, slug, name) VALUES ($1::uuid,$2::uuid,'hr','HR')",
        &[&org, &d],
    )
    .await;
    for (user, role) in [(admin, "org_admin"), (member, "member")] {
        let user = user.to_string();
        run(s.owner, "INSERT INTO users (user_id, org_id, email, name, password_hash) VALUES ($1::uuid,$2::uuid,$1||'@example.invalid','Test user','x')", &[&user, &org]).await;
        let domain = if role == "org_admin" {
            None
        } else {
            Some(domain_id)
        };
        sqlx::query("INSERT INTO role_assignments (org_id, user_id, role, domain_id) VALUES ($1,$2::uuid,$3,$4)")
            .bind(org_id)
            .bind(&user)
            .bind(role)
            .bind(domain)
            .execute(s.owner)
            .await
            .unwrap();
        sign_in(s.owner, org_id, user.parse().unwrap()).await;
    }
    for (n, group) in groups.iter().enumerate() {
        let g = group.to_string();
        run(
            s.owner,
            "INSERT INTO groups (org_id, group_id, name) VALUES ($1::uuid,$2::uuid,$2)",
            &[&org, &g],
        )
        .await;
        if n == 0 {
            let m = member.to_string();
            run(s.owner, "INSERT INTO group_members (org_id, group_id, user_id) VALUES ($1::uuid,$2::uuid,$3::uuid)", &[&org, &g, &m]).await;
        }
    }
    let mut built = Org {
        org_id,
        domain_id,
        groups,
        admin,
        member,
        release_id: String::new(),
        docs: Vec::new(),
    };
    publish(s, &mut built, docs, manifest).await;
    built
}

/// Everything answering needs beyond people and access: prompt, index, documents and a release.
pub async fn publish(s: &Services<'_>, built: &mut Org, docs: &[Doc], manifest: &Value) {
    let (org_id, domain_id) = (built.org_id, built.domain_id);
    sqlx::query(
        "INSERT INTO prompts (org_id, prompt_id, sha256, body) VALUES ($1,'answer.v1',$2,$3)",
    )
    .bind(org_id)
    .bind(sha256_hex(PROMPT.as_bytes()))
    .bind(PROMPT)
    .execute(s.owner)
    .await
    .unwrap();
    sqlx::query("INSERT INTO indexes (org_id, domain_id, index_id, collection, state) VALUES ($1,$2,$3,$4,'ready')")
        .bind(org_id)
        .bind(domain_id)
        .bind(INDEX)
        .bind(s.collection)
        .execute(s.owner)
        .await
        .unwrap();
    for d in docs {
        add_document(s, built, d).await;
    }
    built.release_id = add_release(s, built, 1, manifest).await;
    sqlx::query("INSERT INTO domain_traffic (org_id, domain_id, live_release) VALUES ($1,$2,$3)")
        .bind(org_id)
        .bind(domain_id)
        .bind(&built.release_id)
        .execute(s.owner)
        .await
        .unwrap();
}

pub async fn add_document(s: &Services<'_>, org: &mut Org, d: &Doc) {
    let document_id = Uuid::now_v7();
    let access: Vec<Uuid> = d.groups.iter().map(|g| org.groups[*g]).collect();
    sqlx::query("INSERT INTO documents (org_id, document_id, domain_id, external_id, title, family, access_groups) VALUES ($1,$2,$3,$4,$5,$5,$6)")
        .bind(org.org_id)
        .bind(document_id)
        .bind(org.domain_id)
        .bind(document_id.to_string())
        .bind(d.title)
        .bind(&access)
        .execute(s.owner)
        .await
        .unwrap();
    sqlx::query("INSERT INTO document_versions (org_id, document_id, version, content_sha256, media_type, bytes, effective_from, effective_to) VALUES ($1,$2,'1',$3,'text/plain',1,$4::date,$5::date)")
        .bind(org.org_id)
        .bind(document_id)
        .bind(sha256_hex(d.text.as_bytes()))
        .bind(d.effective_from)
        .bind(d.effective_to)
        .execute(s.owner)
        .await
        .unwrap();
    let chunk_id =
        sha256_hex(format!("{document_id}:1:fixture:fixture:0").as_bytes())[..32].to_owned();
    let length = d.text.chars().count();
    sqlx::query("INSERT INTO chunks (org_id, chunk_id, domain_id, document_id, version, parser, chunker, ordinal, text, spans, page, tokens, content_sha256) VALUES ($1,$2,$3,$4,'1','fixture','fixture',0,$5,$6,1,$7,$8)")
        .bind(org.org_id)
        .bind(&chunk_id)
        .bind(org.domain_id)
        .bind(document_id)
        .bind(&d.text)
        .bind(sqlx::types::Json(json!([{ "start": 0, "end": length }])))
        .bind(i32::try_from(d.text.split_whitespace().count()).unwrap())
        .bind(sha256_hex(d.text.as_bytes()))
        .execute(s.owner)
        .await
        .unwrap();
    index_point(s, org, document_id, &chunk_id, &access, d).await;
    org.docs.push(Stored {
        document_id,
        chunk_id,
        title: d.title,
    });
}

/// Also used to plant points whose access list disagrees with Postgres.
pub async fn index_point(
    s: &Services<'_>,
    org: &Org,
    document_id: Uuid,
    chunk_id: &str,
    access: &[Uuid],
    d: &Doc,
) {
    let namespace = Uuid::parse_str("6f1d6f3e-6a55-5c38-9a35-1f0f3a1c7d21").unwrap();
    let point = Uuid::new_v5(&namespace, format!("{INDEX}:{chunk_id}").as_bytes());
    let mut payload = json!({
        "tenant": format!("{}:{}", org.org_id, org.domain_id),
        "org_id": org.org_id, "domain_id": org.domain_id, "index_id": INDEX,
        "document_id": document_id, "version": "1", "chunk_id": chunk_id,
        "access": access, "effective_from": day(d.effective_from),
    });
    if let Some(to) = d.effective_to {
        payload["effective_to"] = day(to).into();
    }
    let keyword = Document {
        text: d.text.clone(),
        model: "qdrant/bm25".to_owned(),
        options: [
            ("k".to_owned(), QValue::from(1.2)),
            ("b".to_owned(), QValue::from(0.75)),
            ("language".to_owned(), QValue::from("english")),
        ]
        .into(),
    };
    let vectors = NamedVectors::default()
        .add_vector("dense", vector(&d.text))
        .add_vector("keyword", Vector::from(keyword));
    let point = PointStruct::new(
        point.to_string(),
        vectors,
        Payload::try_from(payload).unwrap(),
    );
    s.qdrant
        .upsert_points(UpsertPointsBuilder::new(s.collection, vec![point]).wait(true))
        .await
        .unwrap();
}

/// Moves an organisation's one document to a collection that has no keyword vectors.
pub async fn meaning_only(s: &Services<'_>, org: &Org, name: &str, d: &Doc) {
    let mut dense = VectorsConfigBuilder::default();
    dense.add_named_vector_params(
        "dense",
        VectorParamsBuilder::new(DIMENSIONS as u64, Distance::Cosine),
    );
    s.qdrant
        .create_collection(CreateCollectionBuilder::new(name).vectors_config(dense))
        .await
        .unwrap();
    let stored = &org.docs[0];
    let payload = json!({
        "tenant": format!("{}:{}", org.org_id, org.domain_id), "index_id": INDEX,
        "chunk_id": stored.chunk_id, "document_id": stored.document_id, "version": "1",
        "access": [org.groups[0]], "effective_from": day(d.effective_from),
    });
    let point = PointStruct::new(
        1,
        NamedVectors::default().add_vector("dense", vector(&d.text)),
        Payload::try_from(payload).unwrap(),
    );
    s.qdrant
        .upsert_points(UpsertPointsBuilder::new(name, vec![point]).wait(true))
        .await
        .unwrap();
    sqlx::query("UPDATE indexes SET collection = $2 WHERE org_id = $1")
        .bind(org.org_id)
        .bind(name)
        .execute(s.owner)
        .await
        .unwrap();
}
