//! Settings from `config/models.toml`. Anything doubtful stops the service at startup.
//! Error messages name the field and never repeat its value, in case someone pasted a key.

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Serialize, PartialEq, Eq, PartialOrd, Ord)]
#[serde(rename_all = "snake_case")]
pub enum Job {
    Answer,
    Judge,
    Embed,
    Rerank,
    Draft,
}

#[derive(Clone, Copy, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum AdapterKind {
    Openai,
    TeiRerank,
    Stub,
}

impl AdapterKind {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Openai => "openai",
            Self::TeiRerank => "tei_rerank",
            Self::Stub => "stub",
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Feature {
    Stream,
    Schema,
    Temperature,
    TemperatureWithoutReasoning,
    Reasoning,
    Batch,
}

/// Nano-dollars per token.
#[derive(Clone, Copy, Debug, Default, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Price {
    #[serde(default)]
    pub input: u64,
    pub cached_input: Option<u64>,
    pub cache_write: Option<u64>,
    #[serde(default)]
    pub output: u64,
}

impl Price {
    pub fn cached(&self) -> u64 {
        self.cached_input.unwrap_or(self.input)
    }
    pub fn write(&self) -> u64 {
        self.cache_write.unwrap_or(self.input)
    }
    pub fn dearest_input(&self) -> u64 {
        self.input.max(self.cached()).max(self.write())
    }
    pub fn is_free(&self) -> bool {
        self.dearest_input() == 0 && self.output == 0
    }
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Connection {
    /// The name people see. The adapter only says which API is spoken.
    pub provider: String,
    pub adapter: AdapterKind,
    #[serde(default)]
    pub base_url: String,
    pub model: String,
    pub family: String,
    pub pinned: bool,
    pub hosted: bool,
    // Never serialised: `/v1/connections` must not show it.
    #[serde(skip_serializing)]
    pub key_env: Option<String>,
    pub max_input_tokens: Option<u64>,
    pub max_output_tokens: Option<u64>,
    /// How many calls run at the same time. Others wait their turn, first come first served.
    pub at_once: Option<u32>,
    #[serde(default)]
    pub features: Vec<Feature>,
    pub dimensions: Option<u32>,
    #[serde(default)]
    pub price: Price,
    pub batch_price: Option<Price>,
}

impl Connection {
    pub fn has(&self, feature: Feature) -> bool {
        self.features.contains(&feature)
    }
    pub fn paid(&self) -> bool {
        !self.price.is_free() || self.batch_price.is_some_and(|p| !p.is_free())
    }
    /// Whether this connection can do the job at all.
    pub fn serves(&self, job: Job) -> bool {
        match (self.adapter, job) {
            (AdapterKind::Stub, Job::Embed) => self.dimensions.is_some(),
            (AdapterKind::Stub, _) => true,
            (AdapterKind::TeiRerank, job) => job == Job::Rerank,
            (AdapterKind::Openai, Job::Embed) => self.dimensions.is_some(),
            (AdapterKind::Openai, Job::Rerank) => false,
            (AdapterKind::Openai, _) => self.dimensions.is_none(),
        }
    }
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct Spend {
    lifetime_limit: u64,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct File {
    jobs: BTreeMap<Job, String>,
    spend: Spend,
    budgets: BTreeMap<String, u64>,
    connections: BTreeMap<String, Connection>,
}

#[derive(Debug)]
pub struct Settings {
    pub jobs: BTreeMap<Job, String>,
    pub lifetime_limit: u64,
    pub budgets: BTreeMap<String, u64>,
    pub connections: BTreeMap<String, Connection>,
}

impl Settings {
    pub fn parse(text: &str) -> Result<Self, String> {
        let de = toml::Deserializer::parse(text).map_err(|e| {
            let line = e.span().map_or(0, |s| text[..s.start].lines().count());
            format!("settings are not valid TOML near line {line}")
        })?;
        let file: File = serde_path_to_error::deserialize(de).map_err(|e| {
            let path = e.path().to_string();
            let reason = e.inner().message();
            // Only messages that name fields are safe to repeat.
            let safe = ["unknown field", "missing field"]
                .iter()
                .any(|p| reason.starts_with(p));
            let reason = if safe {
                reason
            } else {
                "has the wrong type or value"
            };
            format!("settings field `{path}`: {reason}")
        })?;
        let settings = Self {
            jobs: file.jobs,
            lifetime_limit: file.spend.lifetime_limit,
            budgets: file.budgets,
            connections: file.connections,
        };
        settings.validate()?;
        Ok(settings)
    }

    fn validate(&self) -> Result<(), String> {
        for (name, c) in &self.connections {
            let fail = |field: &str, why: &str| {
                Err(format!(
                    "settings field `connections.{name}.{field}`: {why}"
                ))
            };
            if c.provider.is_empty() {
                return fail("provider", "must not be empty");
            }
            if c.model.is_empty() {
                return fail("model", "must not be empty");
            }
            if c.family.is_empty() {
                return fail("family", "must not be empty");
            }
            if c.adapter != AdapterKind::Stub {
                let rest = c
                    .base_url
                    .strip_prefix("https://")
                    .or_else(|| c.base_url.strip_prefix("http://"));
                if rest.is_none_or(|r| r.is_empty() || r.contains(['@', '?', '#', ' '])) {
                    return fail("base_url", "must be a plain http or https address");
                }
            }
            if let Some(env) = &c.key_env {
                let ok = !env.is_empty()
                    && env
                        .bytes()
                        .all(|b| b.is_ascii_uppercase() || b.is_ascii_digit() || b == b'_');
                if !ok {
                    return fail(
                        "key_env",
                        "must name an environment variable, not hold a key",
                    );
                }
            }
            if c.hosted && c.price.input == 0 {
                return fail("price.input", "a hosted connection needs a price");
            }
            let generates = c.adapter == AdapterKind::Openai && c.dimensions.is_none();
            if generates && c.paid() && (c.price.output == 0 || c.max_output_tokens.is_none()) {
                return fail(
                    "price.output",
                    "a paid model needs an output price and max_output_tokens",
                );
            }
            if c.paid() && c.max_input_tokens.is_none() && c.adapter == AdapterKind::Openai {
                return fail("max_input_tokens", "a paid model needs an input limit");
            }
            if c.paid() && c.has(Feature::Batch) && c.batch_price.is_none_or(|p| p.input == 0) {
                return fail(
                    "batch_price",
                    "a paid connection with batch needs batch prices",
                );
            }
            if c.at_once == Some(0) {
                return fail("at_once", "must be above zero");
            }
            if c.dimensions == Some(0) {
                return fail("dimensions", "must be above zero");
            }
        }
        for (job, name) in &self.jobs {
            let job_name = format!("{job:?}").to_lowercase();
            match self.connections.get(name) {
                None => {
                    return Err(format!(
                        "settings field `jobs.{job_name}`: no such connection"
                    ));
                }
                Some(c) if !c.serves(*job) => {
                    return Err(format!(
                        "settings field `jobs.{job_name}`: that connection cannot do this job"
                    ));
                }
                Some(_) => {}
            }
        }
        Ok(())
    }
}

#[cfg(test)]
#[allow(clippy::unwrap_used)]
mod tests {
    use super::*;

    const REPO: &str = include_str!("../../config/models.toml");

    #[test]
    fn repository_settings_load() {
        let s = Settings::parse(REPO).unwrap();
        assert_eq!(s.lifetime_limit, 900_000_000);
        assert!(!s.jobs.contains_key(&Job::Judge));
        assert_eq!(s.connections["local-llama"].provider, "local");
    }

    #[test]
    fn a_reranker_may_have_an_input_limit() {
        let s = Settings::parse(REPO).unwrap();
        assert_eq!(s.connections["local-rerank"].max_input_tokens, Some(512));
    }

    #[test]
    fn bad_settings_name_the_field_without_repeating_values() {
        let cases = [
            (
                "key_env = \"OPENAI_API_KEY\"",
                "key_env = \"sk-pasted-secret\"",
                "key_env",
            ),
            (
                "answer = \"openai-luna\"",
                "answer = \"nowhere\"",
                "jobs.answer",
            ),
            (
                "adapter = \"tei_rerank\"",
                "adapter = \"sk-pasted-secret\"",
                "adapter",
            ),
            (
                "lifetime_limit = 900_000_000",
                "lifetime_limit = \"sk-pasted-secret\"",
                "lifetime_limit",
            ),
            (
                "price = { input = 20 }",
                "price = { input = 0 }",
                "price.input",
            ),
            (
                "family = \"minilm\"",
                "family = \"minilm\"\nsurprise = 1",
                "surprise",
            ),
            ("at_once = 1", "at_once = 0", "at_once"),
            ("provider = \"stub\"\n", "", "provider"),
            ("provider = \"stub\"", "provider = \"\"", "provider"),
        ];
        for (from, to, field) in cases {
            let error = Settings::parse(&REPO.replacen(from, to, 1)).unwrap_err();
            assert!(error.contains(field), "{error}");
            assert!(!error.contains("sk-pasted"), "{error}");
        }
    }
}
