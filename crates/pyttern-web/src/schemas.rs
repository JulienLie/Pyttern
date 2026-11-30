//! JSON request/response schemas and state types for `pyttern-web`.

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};
use serde_json::Value;

#[derive(Debug, Deserialize)]
pub struct ValidateRequest {
    pub code: String,
    #[serde(default)]
    pub lang: String,
}

#[derive(Debug, Deserialize)]
pub struct PatternOrCodeRequest {
    pub code: String,
    pub lang: Option<String>,
}

#[derive(Debug, Deserialize)]
pub struct MatchRequest {
    pub code: String,
    pub pattern: String,
    pub lang: Option<String>,
}

#[derive(Debug, Deserialize)]
pub struct StepRequest {
    pub step: usize,
}

#[derive(Debug, Deserialize)]
pub struct CodeItem {
    pub filename: String,
    pub code: String,
}

#[derive(Debug, Deserialize)]
#[serde(untagged)]
pub enum BatchCodesInput {
    List(Vec<CodeItem>),
    Map(BTreeMap<String, String>),
}

impl BatchCodesInput {
    pub fn into_items(self) -> Vec<CodeItem> {
        match self {
            Self::List(items) => items,
            Self::Map(map) => map
                .into_iter()
                .map(|(filename, code)| CodeItem { filename, code })
                .collect(),
        }
    }
}

#[derive(Debug, Deserialize)]
pub struct BatchMatchRequest {
    pub codes: BatchCodesInput,
    #[serde(rename = "compoundPattern")]
    pub compound_pattern: Value,
    pub lang: Option<String>,
}

#[derive(Debug, Deserialize)]
pub struct BatchValidateRequest {
    pub codes: Vec<CodeItem>,
    #[serde(default)]
    pub lang: String,
}

#[derive(Debug, Deserialize)]
pub struct SubpatternCreateRequest {
    pub code: String,
}

#[derive(Debug, Deserialize)]
pub struct SubpatternDeleteRequest {
    pub name: String,
}

#[derive(Debug, Serialize)]
pub struct SubpatternSummary {
    pub name: String,
    pub code: String,
}
