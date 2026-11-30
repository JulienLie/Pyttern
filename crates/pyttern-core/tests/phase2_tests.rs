use pyttern_core::language_processors::{Languages, Processor};
use pyttern_core::simulator::matcher::Matcher;
use pyttern_core::simulator::pda::Pda;
use pyttern_core::{
    try_detect_language, validate_syntax, PatternCompiler, PytternMatcher, SubPatternCatalog,
};
use serde_json::json;

#[test]
fn test_parse_tree_and_pda_swagger_json() {
    let proc = Processor::for_language(Languages::Python, true);
    let tree = proc.generate_tree_from_code("x = 42").unwrap();
    let tree_json = tree.to_json_value();
    assert_eq!(tree_json["name"], "module");
    assert!(tree_json["children"].is_array());
    assert!(tree_json["id"].is_u64());

    let mut compiler = PatternCompiler::default();
    let compiled = compiler.compile_code("?v = ?", None).unwrap();
    let pda_json = Pda::map_to_swagger_json_value(&compiled.pdas);
    let main_pda = &pda_json["__main__"];
    assert!(main_pda["states"].is_array());
    assert_eq!(main_pda["named_wildcards"], json!(["v"]));
    assert!(main_pda["transitions"]["0"].is_array());
    assert_eq!(main_pda["initial_state"], 0);
    assert!(main_pda["final_states"].is_u64());
}

#[test]
fn test_matcher_with_trace_recording() {
    let proc = Processor::for_language(Languages::Python, true);
    let mut cat = SubPatternCatalog::new();
    let pat_tree = proc.generate_tree_from_code("?v = ?").unwrap();
    let pdas = proc.create_pda(&pat_tree, &mut cat).unwrap();
    let main_pda = pdas.get("__main__").unwrap();
    let code_tree = proc.generate_tree_from_code("x = 42").unwrap();

    let (match_set, init_state, steps, n_step) =
        Matcher::match_pda_with_trace(main_pda, &code_tree, code_tree.root, &cat);
    assert!(match_set.count() >= 1);
    assert_eq!(init_state.0, "0");
    assert!(n_step > 0);
    assert!(!steps.is_empty());
    assert!(steps.iter().any(|s| s.matched));
}

#[test]
fn test_composite_json_and_pyttern_matcher() {
    let tree_json = json!({
        "name": "EarlyReturn",
        "children": [{
            "name": "and",
            "children": [
                {
                    "name": "not",
                    "children": [{
                        "filename": "okreturn.pyt",
                        "code": "def ?(?*):\n    return ?"
                    }]
                },
                {
                    "filename": "earlyreturn.pyt",
                    "code": "def ?(?*):\n    ?:\n        return ?"
                }
            ]
        }]
    });
    let mut compiler = PatternCompiler::default();
    let pattern = compiler.compile_json(&tree_json).unwrap();

    let has_top_return = "def get(x):\n    if x is None:\n        return 0\n    return x\n";
    let res_ko = pattern.matches_code(has_top_return, Some(false)).unwrap();
    let leaves = res_ko.leaf_results();
    assert_eq!(leaves.len(), 2);
    assert!(leaves[0].matched);
    assert!(leaves[1].matched);
    assert!(!res_ko.matched);

    let early_only = "def get(x):\n    if x is None:\n        return 0\n";
    let res_ok = pattern.matches_code(early_only, Some(false)).unwrap();
    assert!(res_ok.matched);

    let mut matcher = PytternMatcher::default();
    let java_res = matcher
        .match_target(
            "class #c { void m() { #; } }",
            "class A { void m() { return; } }",
            Languages::Java,
        )
        .unwrap();
    assert!(java_res.matched);
}

#[test]
fn test_editor_support_validate_and_detect() {
    assert!(validate_syntax("def f(x):\n    return x\n", Languages::Python).is_ok());
    let err = validate_syntax("def f(", Languages::Python).unwrap_err();
    assert_eq!(err.line, 1);
    assert!(!err.msg.is_empty());

    assert_eq!(
        try_detect_language("def foo():\n    pass\n").unwrap(),
        Languages::Python
    );
    assert_eq!(
        try_detect_language("class Main { void f() {} }").unwrap(),
        Languages::Java
    );
}

#[test]
fn test_environment_merge_and_disjoint() {
    use pyttern_core::simulator::configuration::Environment;
    use pyttern_core::tree::TreeArena;

    let tree = TreeArena::parse("x = 1\ny = 1\nz = 2\n").unwrap();
    let assign0 = tree.node(tree.node(tree.root).children[0]).children[0];
    let assign1 = tree.node(tree.node(tree.root).children[1]).children[0];
    let assign2 = tree.node(tree.node(tree.root).children[2]).children[0];
    let val_1a = *tree.node(assign0).children.last().unwrap();
    let val_1b = *tree.node(assign1).children.last().unwrap();
    let val_2 = *tree.node(assign2).children.last().unwrap();

    let e1 = Environment::empty().bind("a", val_1a);
    let e2 = Environment::empty().bind("a", val_1b).bind("b", val_2);
    let merged = e1.merge(&e2, &tree).unwrap();
    assert_eq!(merged.get("a"), Some(val_1a));
    assert_eq!(merged.get("b"), Some(val_2));

    let conflict = Environment::empty().bind("a", val_2);
    assert!(e1.merge(&conflict, &tree).is_none());
}

#[test]
fn test_matcher_match_file_matrix() {
    use pyttern_core::PytternMatcher;

    let tmp_dir = std::env::temp_dir().join("pyttern_matrix_test");
    let _ = std::fs::remove_dir_all(&tmp_dir);
    std::fs::create_dir_all(&tmp_dir).unwrap();

    let p1 = tmp_dir.join("p1.pyt");
    let p2 = tmp_dir.join("p2.pyt");
    let c1 = tmp_dir.join("c1.py");
    let c2 = tmp_dir.join("c2.py");
    std::fs::write(&p1, "x = ?a\n").unwrap();
    std::fs::write(&p2, "y = ?b\n").unwrap();
    std::fs::write(&c1, "x = 10\n").unwrap();
    std::fs::write(&c2, "y = 20\n").unwrap();

    let mut matcher = PytternMatcher::new(true, None, pyttern_core::SubPatternCatalog::new(), true);
    let matrix = matcher
        .match_file_matrix(
            &[p1.to_string_lossy().into(), p2.to_string_lossy().into()],
            &[c1.to_string_lossy().into(), c2.to_string_lossy().into()],
        )
        .unwrap();

    let row1 = &matrix[c1.to_string_lossy().as_ref()];
    assert!(row1[p1.to_string_lossy().as_ref()].matched);
    assert!(!row1[p2.to_string_lossy().as_ref()].matched);

    let row2 = &matrix[c2.to_string_lossy().as_ref()];
    assert!(!row2[p1.to_string_lossy().as_ref()].matched);
    assert!(row2[p2.to_string_lossy().as_ref()].matched);

    let _ = std::fs::remove_dir_all(&tmp_dir);
}
