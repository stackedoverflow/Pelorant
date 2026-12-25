//! The scoped vector search (`contracts/scope.md`, Qdrant). The client is private: a search needs
//! a `VerifiedScope`, the whole filter is built here, nothing fetches by ID and no caller filter
//! is accepted.

use std::collections::HashMap;
use std::time::Duration;

use qdrant_client::Qdrant;
use qdrant_client::qdrant::{
    Condition, Document, Filter, IdfParamsBuilder, Query, QueryPointsBuilder, Range,
    SearchParamsBuilder, Value,
};

use crate::auth::VerifiedScope;

#[derive(Debug)]
pub struct SearchError;

/// Which index to search, as recorded for the release.
#[derive(Debug, Clone)]
pub struct IndexRef {
    pub collection: String,
    pub index_id: String,
}

/// BM25 settings from the release manifest.
#[derive(Debug, Clone)]
pub struct Sparse {
    pub k1_milli: u32,
    pub b_milli: u32,
    pub language: String,
}

#[derive(Debug, Clone)]
pub struct Hit {
    pub chunk_id: String,
    pub document_id: String,
    pub version: String,
    /// The engine's score in millionths.
    pub score: i64,
}

pub struct Vectors {
    client: Qdrant,
}

impl Vectors {
    pub fn connect(url: &str, key: &str, timeout: Duration) -> Result<Self, String> {
        let client = Qdrant::from_url(url)
            .api_key(key.to_owned())
            .timeout(timeout)
            .skip_compatibility_check()
            .build()
            .map_err(|_| "cannot set up the vector store client".to_owned())?;
        Ok(Self { client })
    }

    pub async fn healthy(&self) -> bool {
        self.client.health_check().await.is_ok()
    }

    /// `None` when the caller is in no group: there is nothing to search.
    pub fn scoped<'a>(
        &'a self,
        scope: &'a VerifiedScope,
        index: &'a IndexRef,
        as_of: i64,
    ) -> Option<Scoped<'a>> {
        (!scope.groups().is_empty()).then_some(Scoped {
            client: &self.client,
            scope,
            index,
            as_of,
        })
    }
}

/// A search that can only see what its scope allows.
pub struct Scoped<'a> {
    client: &'a Qdrant,
    scope: &'a VerifiedScope,
    index: &'a IndexRef,
    /// Whole days since 1970-01-01.
    as_of: i64,
}

impl Scoped<'_> {
    fn tenant(&self) -> [Condition; 2] {
        let tenant = format!("{}:{}", self.scope.org_id(), self.scope.domain_id());
        [
            Condition::matches("tenant", tenant),
            Condition::matches("index_id", self.index.index_id.clone()),
        ]
    }

    fn filter(&self) -> Filter {
        let groups: Vec<String> = self
            .scope
            .groups()
            .iter()
            .map(ToString::to_string)
            .collect();
        let [tenant, index] = self.tenant();
        let day = self.as_of as f64;
        let must = vec![
            tenant,
            index,
            Condition::matches("access", groups),
            Condition::range(
                "effective_from",
                Range {
                    lte: Some(day),
                    ..Range::default()
                },
            ),
            // A version with no end has no `effective_to` to compare.
            Filter::should([
                Condition::is_empty("effective_to"),
                Condition::is_null("effective_to"),
                Condition::range(
                    "effective_to",
                    Range {
                        gte: Some(day),
                        ..Range::default()
                    },
                ),
            ])
            .into(),
        ];
        let must_not = self
            .scope
            .tombstones()
            .iter()
            .map(|t| {
                let document = Condition::matches("document_id", t.document_id.to_string());
                match &t.version {
                    None => document,
                    Some(v) => {
                        Filter::must([document, Condition::matches("version", v.clone())]).into()
                    }
                }
            })
            .collect();
        Filter {
            must,
            must_not,
            ..Filter::default()
        }
    }

    pub async fn dense(
        &self,
        vector: Vec<f32>,
        limit: u64,
        hnsw_ef: u64,
    ) -> Result<Vec<Hit>, SearchError> {
        self.run(
            Query::new_nearest(vector),
            "dense",
            limit,
            SearchParamsBuilder::default().hnsw_ef(hnsw_ef),
        )
        .await
    }

    pub async fn keyword(
        &self,
        question: &str,
        sparse: &Sparse,
        limit: u64,
    ) -> Result<Vec<Hit>, SearchError> {
        let milli = |v: u32| Value::from(f64::from(v) / 1000.0);
        let document = Document {
            text: question.to_owned(),
            model: "qdrant/bm25".to_owned(),
            options: HashMap::from([
                ("k".to_owned(), milli(sparse.k1_milli)),
                ("b".to_owned(), milli(sparse.b_milli)),
                ("language".to_owned(), Value::from(sparse.language.clone())),
            ]),
        };
        // Word statistics come from this tenant and index only, never the caller's groups.
        let corpus = IdfParamsBuilder::default().corpus(Filter::must(self.tenant()));
        self.run(
            Query::new_nearest(document),
            "keyword",
            limit,
            SearchParamsBuilder::default().idf(corpus),
        )
        .await
    }

    async fn run(
        &self,
        query: Query,
        using: &str,
        limit: u64,
        params: SearchParamsBuilder,
    ) -> Result<Vec<Hit>, SearchError> {
        let request = QueryPointsBuilder::new(&self.index.collection)
            .query(query)
            .using(using)
            .filter(self.filter())
            .params(params)
            .limit(limit)
            .with_payload(true);
        let response = self.client.query(request).await.map_err(|error| {
            tracing::warn!(vector = using, %error, "vector search failed");
            SearchError
        })?;
        let mut hits: Vec<Hit> = response
            .result
            .into_iter()
            .filter_map(|point| {
                let field = |name: &str| point.payload.get(name)?.as_str().cloned();
                Some(Hit {
                    chunk_id: field("chunk_id")?,
                    document_id: field("document_id")?,
                    version: field("version")?,
                    score: (f64::from(point.score) * 1e6).round() as i64,
                })
            })
            .collect();
        hits.sort_by(|a, b| {
            b.score
                .cmp(&a.score)
                .then_with(|| a.chunk_id.cmp(&b.chunk_id))
        });
        Ok(hits)
    }
}
