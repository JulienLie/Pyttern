//! Supported target/pattern languages in `pyttern-core`.
//!
//! Mirrors `pyttern.language_processors.languages.Languages`.

use serde::{Deserialize, Serialize};
use std::str::FromStr;

/// Supported languages for Pyttern pattern compilation and matching.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize, Default)]
#[serde(rename_all = "lowercase")]
pub enum Languages {
    #[default]
    Python,
    Java,
}

impl Languages {
    /// Lowercase canonical identifier matching Python's `Languages.value`.
    pub fn as_str(&self) -> &'static str {
        match self {
            Languages::Python => "python",
            Languages::Java => "java",
        }
    }

    /// Parse from a case-insensitive string (`"python"`, `"py"`, `"java"`, `"jav"`, `"jat"`).
    pub fn parse_loose(raw: &str) -> Result<Self, String> {
        match raw.trim().to_ascii_lowercase().as_str() {
            "python" | "py" | "pyt" => Ok(Languages::Python),
            "java" | "jav" | "jat" => Ok(Languages::Java),
            other => Err(format!("Language '{other}' not supported")),
        }
    }

    /// File extensions associated with this language.
    pub fn extensions(&self) -> &'static [&'static str] {
        match self {
            Languages::Python => &["py", "pyt"],
            Languages::Java => &["java", "jav", "jat"],
        }
    }
}

impl std::fmt::Display for Languages {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(self.as_str())
    }
}

impl FromStr for Languages {
    type Err = String;

    fn from_str(s: &str) -> Result<Self, Self::Err> {
        Self::parse_loose(s)
    }
}
