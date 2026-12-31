//! The MCP hints of every tool this runtime lists, from one explicit table (`native/tool_hints.json`).
//! `read`: changes nothing. `write`: changes something but removes nothing (the clock, a view, a new
//! file or queue entry). `destructive`: can overwrite, remove, spend or issue an order in the game.
//! A tool missing from the table is listed as not read-only, and the tests fail until it is added.

use serde_json::{json, Value};
use std::collections::HashMap;
use std::sync::OnceLock;

const TABLE: &str = include_str!("../tool_hints.json");

fn table() -> &'static HashMap<String, &'static str> {
    static HINTS: OnceLock<HashMap<String, &'static str>> = OnceLock::new();
    HINTS.get_or_init(|| {
        let file: HashMap<String, Vec<String>> =
            serde_json::from_str(TABLE).expect("native/tool_hints.json");
        let mut hints = HashMap::new();
        for effect in ["read", "write", "destructive"] {
            for name in &file[effect] {
                hints.insert(name.clone(), effect);
            }
        }
        hints
    })
}

/// Set `annotations` on every listed tool from the table.
pub(crate) fn apply(tools: &mut [Value]) {
    for tool in tools {
        let effect = tool["name"]
            .as_str()
            .and_then(|name| table().get(name).copied());
        tool["annotations"] = match effect {
            Some("read") => json!({"readOnlyHint": true}),
            Some("write") => json!({"readOnlyHint": false, "destructiveHint": false}),
            Some(_) => json!({"readOnlyHint": false, "destructiveHint": true}),
            None => json!({"readOnlyHint": false}),
        };
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_tool_in_the_catalogue_has_an_entry() {
        let catalogue = crate::protocol::full_catalogue();
        let listed = catalogue["tools"].as_array().unwrap();
        let missing: Vec<&str> = listed
            .iter()
            .filter_map(|t| t["name"].as_str())
            .filter(|name| !table().contains_key(*name))
            .collect();
        assert!(!listed.is_empty() && missing.is_empty(), "{missing:?}");
        for tool in listed {
            let name = tool["name"].as_str().unwrap();
            assert_eq!(
                tool["annotations"]["readOnlyHint"],
                json!(table()[name] == "read"),
                "{name}"
            );
        }
    }

    #[test]
    fn the_hints_follow_the_table() {
        let mut tools = vec![
            json!({"name": "hoi4_overview"}),
            json!({"name": "hoi4_time", "annotations": {"readOnlyHint": true}}),
            json!({"name": "hoi4_save"}),
            json!({"name": "hoi4_not_in_the_table"}),
        ];
        apply(&mut tools);
        let hints: Vec<&Value> = tools.iter().map(|t| &t["annotations"]).collect();
        assert_eq!(hints[0], &json!({"readOnlyHint": true}));
        assert_eq!(
            hints[1],
            &json!({"readOnlyHint": false, "destructiveHint": false})
        );
        assert_eq!(
            hints[2],
            &json!({"readOnlyHint": false, "destructiveHint": true})
        );
        assert_eq!(hints[3], &json!({"readOnlyHint": false}));
    }
}
