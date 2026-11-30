use std::fs;
use std::path::{Path, PathBuf};

use pyttern_core::{Languages, PatternCompiler, SubPatternCatalog};

fn java_compiler() -> PatternCompiler {
    PatternCompiler::with_language(Languages::Java, true, SubPatternCatalog::new())
}

#[test]
fn test_java_simple_var_and_list_wildcards() {
    let mut compiler = java_compiler();
    let pat = compiler
        .compile_code(
            "class #cls {\n    # #name(#*) {\n        #x = #x + 1;\n    }\n}",
            None,
        )
        .unwrap();

    let ok = pat
        .match_code(
            "class Counter {\n    void inc(int a, int b) {\n        total = total + 1;\n    }\n}",
            false,
        )
        .unwrap();
    assert!(ok.matched);
    assert_eq!(
        ok.matches[0].bindings["cls"].as_ref().unwrap().text,
        "Counter"
    );
    assert_eq!(ok.matches[0].bindings["name"].as_ref().unwrap().text, "inc");
    assert_eq!(ok.matches[0].bindings["x"].as_ref().unwrap().text, "total");

    let ko = pat
        .match_code(
            "class Counter {\n    void inc() {\n        total = other + 1;\n    }\n}",
            false,
        )
        .unwrap();
    assert!(!ko.matched);
}

#[test]
fn test_java_compound_and_bounded_compound_wildcards() {
    let mut compiler = java_compiler();

    let exact_one = compiler
        .compile_code(
            "class C {\n    void m() {\n        #{\n            return #;\n        }\n    }\n}",
            None,
        )
        .unwrap();
    assert!(
        exact_one
            .match_code(
                "class C {\n    void m() {\n        if (true) {\n            return 1;\n        }\n    }\n}",
                false
            )
            .unwrap()
            .matched
    );
    assert!(
        !exact_one
            .match_code(
                "class C {\n    void m() {\n        return 1;\n    }\n}",
                false
            )
            .unwrap()
            .matched
    );
    assert!(
        !exact_one
            .match_code(
                "class C {\n    void m() {\n        if (true) {\n            while (true) {\n                return 1;\n            }\n        }\n    }\n}",
                false
            )
            .unwrap()
            .matched
    );

    let bounded = compiler
        .compile_code("class C {\n    void m() {\n        #(1, 2){\n            return #;\n        }\n    }\n}", None)
        .unwrap();
    assert!(
        bounded
            .match_code(
                "class C {\n    void m() {\n        if (true) {\n            while (true) {\n                return 1;\n            }\n        }\n    }\n}",
                false
            )
            .unwrap()
            .matched
    );
}

#[test]
fn test_all_jattern_fixture_folders() {
    let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    let fixtures_root = manifest_dir
        .join("..")
        .join("..")
        .join("tests")
        .join("tests_files_jattern");
    assert!(
        fixtures_root.exists(),
        "Expected fixtures at {}",
        fixtures_root.display()
    );

    let mut folders = Vec::new();
    collect_pattern_dirs(&fixtures_root, &mut folders);
    assert!(!folders.is_empty());

    let mut failures = Vec::new();
    for pat_path in folders {
        let dir = pat_path.parent().unwrap();
        let mut compiler = java_compiler();
        let compiled = match compiler.compile_file(&pat_path, None) {
            Ok(c) => c,
            Err(e) => {
                failures.push(format!("COMPILE {}: {e}", pat_path.display()));
                continue;
            }
        };

        let mut entries: Vec<PathBuf> = fs::read_dir(dir)
            .unwrap()
            .filter_map(|e| e.ok().map(|x| x.path()))
            .filter(|p| p.extension().and_then(|s| s.to_str()) == Some("java"))
            .collect();
        entries.sort();

        for code_path in entries {
            let fname = code_path.file_name().unwrap().to_str().unwrap();
            let expected = if fname.starts_with("ok") {
                true
            } else if fname.starts_with("ko") {
                false
            } else {
                continue;
            };
            let code = fs::read_to_string(&code_path).unwrap();
            match compiled.match_code(&code, true) {
                Ok(res) => {
                    if res.matched != expected {
                        failures.push(format!(
                            "MISMATCH {} vs {}: expected {expected}, got {}",
                            pat_path.display(),
                            code_path.display(),
                            res.matched
                        ));
                    }
                }
                Err(e) => {
                    failures.push(format!("MATCH ERR {}: {e}", code_path.display()));
                }
            }
        }
    }

    assert!(
        failures.is_empty(),
        "Jattern fixture failures ({}):\n{}",
        failures.len(),
        failures.join("\n")
    );
}

fn collect_pattern_dirs(dir: &Path, out: &mut Vec<PathBuf>) {
    let mut entries: Vec<PathBuf> = fs::read_dir(dir)
        .unwrap()
        .filter_map(|e| e.ok().map(|x| x.path()))
        .collect();
    entries.sort();
    for path in entries {
        if path.is_dir() {
            collect_pattern_dirs(&path, out);
        } else if path.file_name().and_then(|s| s.to_str()) == Some("pattern.jat") {
            out.push(path);
        }
    }
}
