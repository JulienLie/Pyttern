use pyttern_core::language_processors::TypeAnnotationPruner;
use pyttern_core::pytternfsm::TreePruner;
use pyttern_core::simulator::pda::{NavigationAlphabet, StackAlphabet};
use pyttern_core::tree::TreeArena;
use pyttern_core::{PatternCompiler, SubPatternCatalog};

#[test]
fn test_pda_alphabets_display() {
    assert_eq!(NavigationAlphabet::Parent.to_string(), "P");
    assert_eq!(NavigationAlphabet::RightSibling.to_string(), "RS");
    assert_eq!(NavigationAlphabet::LeftChild.to_string(), "LC");
    assert_eq!(StackAlphabet::Epsilon.as_str(), "");
    assert_eq!(StackAlphabet::Body.as_str(), "B");
    assert_eq!(StackAlphabet::Indent.as_str(), "I");
}

#[test]
fn test_type_annotation_pruner() {
    let mut typed =
        TreeArena::parse("def f(a: int, b: str = 'x', *args: int, **kw: str) -> bool:\n    x: int = 1\n    y: float\n    return True\n")
            .unwrap();
    TypeAnnotationPruner::prune(&mut typed);
    TreePruner::prune(&mut typed);

    let mut plain =
        TreeArena::parse("def f(a, b = 'x', *args, **kw):\n    x = 1\n    y\n    return True\n")
            .unwrap();
    TreePruner::prune(&mut plain);

    assert!(typed.structurally_equal(typed.root, plain.root));
}

#[test]
fn test_simple_and_var_wildcards() {
    let mut compiler = PatternCompiler::default();
    let pat = compiler.compile_code("?x = ?x + 1", None).unwrap();

    let ok = pat.match_code("a = a + 1\n", false).unwrap();
    assert!(ok.matched);
    assert_eq!(
        ok.matches[0]
            .bindings
            .get("x")
            .unwrap()
            .as_ref()
            .unwrap()
            .text,
        "a"
    );

    let ko = pat.match_code("a = b + 1\n", false).unwrap();
    assert!(!ko.matched);
}

#[test]
fn test_list_wildcard_in_function_def() {
    let mut compiler = PatternCompiler::default();
    let pat = compiler.compile_code("def ?f(?*):\n    ?*", None).unwrap();

    assert!(
        pat.match_code("def empty():\n    pass\n", false)
            .unwrap()
            .matched
    );
    let r = pat
        .match_code(
            "def greet(name, excited=False):\n    msg = name\n    return msg\n",
            false,
        )
        .unwrap();
    assert!(r.matched);
    assert_eq!(r.matches[0].bindings["f"].as_ref().unwrap().text, "greet");
}

#[test]
fn test_number_wildcard_including_zero() {
    let mut compiler = PatternCompiler::default();
    let pat = compiler
        .compile_code("def ?f():\n    ?{0,2}\n    return ?", None)
        .unwrap();

    assert!(
        pat.match_code("def zero():\n    return 1\n", false)
            .unwrap()
            .matched
    );
    assert!(
        pat.match_code("def one():\n    a = 1\n    return a\n", false)
            .unwrap()
            .matched
    );
    assert!(
        pat.match_code("def two():\n    a = 1\n    b = 2\n    return a\n", false)
            .unwrap()
            .matched
    );
    // Non-strict statement skipping allows `three` to match `def ?f(): ?{0,2}; return ?`,
    // whereas `foo(a, ?{0,1})` strictly bounds argument count via `define_boundaries`.
    assert!(
        pat.match_code(
            "def three():\n    a = 1\n    b = 2\n    c = 3\n    return a\n",
            false
        )
        .unwrap()
        .matched
    );

    let arg_pat = compiler.compile_code("foo(a, ?{0,1})", None).unwrap();
    assert!(arg_pat.match_code("foo(a)\n", false).unwrap().matched);
    assert!(arg_pat.match_code("foo(a, b)\n", false).unwrap().matched);
    assert!(!arg_pat.match_code("foo(a, b, c)\n", false).unwrap().matched);
}

#[test]
fn test_compound_wildcards_simple_bounded_and_multiple() {
    let mut compiler = PatternCompiler::default();

    let pat1 = compiler.compile_code("?:\n    ?x = ?x + 1", None).unwrap();
    assert!(
        pat1.match_code("for i in range(5):\n    n = n + 1\n", false)
            .unwrap()
            .matched
    );
    assert!(!pat1.match_code("n = n + 1\n", false).unwrap().matched);

    let pat2 = compiler
        .compile_code("?:{2}\n    ?x = ?x + 1", None)
        .unwrap();
    assert!(
        pat2.match_code(
            "def f():\n    for i in range(5):\n        n = n + 1\n",
            false
        )
        .unwrap()
        .matched
    );
    assert!(
        !pat2
            .match_code("for i in range(5):\n    n = n + 1\n", false)
            .unwrap()
            .matched
    );

    let pat_star = compiler.compile_code("?:*\n    ?x = ?x + 1", None).unwrap();
    assert!(pat_star.match_code("n = n + 1\n", false).unwrap().matched);
    assert!(
        pat_star
            .match_code(
                "def f():\n    for i in range(5):\n        n = n + 1\n",
                false
            )
            .unwrap()
            .matched
    );
}

#[test]
fn test_contains_wildcard() {
    let mut compiler = PatternCompiler::default();
    let pat = compiler.compile_code("?<foo(?)>", None).unwrap();
    assert!(
        pat.match_code("def bar(n):\n    return 1 + foo(n)\n", false)
            .unwrap()
            .matched
    );
    assert!(
        !pat.match_code("def bar(n):\n    return 1 + baz(n)\n", false)
            .unwrap()
            .matched
    );
}

#[test]
fn test_subpatterns_and_or_not_and_body() {
    let mut catalog = SubPatternCatalog::new();
    catalog
        .load_string(
            r#"
$&AssignBoth(?a, ?b)
$# t1
?a = 1
$# t2
?b = 2

$|Loop(?i, ?v): ?body
$# For
for ?i in ?v:
    ?body
$# While
while ?i < len(?v):
    ?body
    ?i += 1

$!NoZeroAssign()
$# ZeroAssign
? = 0
"#,
            true,
        )
        .unwrap();

    let mut compiler = PatternCompiler::new(true, catalog);

    let and_pat = compiler
        .compile_code("def test():\n    ?$AssignBoth(?x, ?y)", None)
        .unwrap();
    assert!(
        and_pat
            .match_code("def test():\n    x = 1\n    y = 2\n", false)
            .unwrap()
            .matched
    );
    assert!(
        and_pat
            .match_code("def test():\n    y = 2\n    x = 1\n", false)
            .unwrap()
            .matched
    );
    assert!(
        !and_pat
            .match_code("def test():\n    x = 1\n    z = 3\n", false)
            .unwrap()
            .matched
    );

    let body_pat = compiler
        .compile_code("?$Loop(?idx, ?items):\n    ?res += ?idx", None)
        .unwrap();
    assert!(
        body_pat
            .match_code("for k in arr:\n    total += k\n", false)
            .unwrap()
            .matched
    );
    assert!(
        body_pat
            .match_code("while k < len(arr):\n    total += k\n    k += 1\n", false)
            .unwrap()
            .matched
    );

    let not_pat = compiler
        .compile_code("def f():\n    ?$NoZeroAssign()\n    return 1", None)
        .unwrap();
    assert!(
        not_pat
            .match_code("def f():\n    x = 1\n    return 1\n", false)
            .unwrap()
            .matched
    );
    assert!(
        !not_pat
            .match_code("def f():\n    x = 0\n    return 1\n", false)
            .unwrap()
            .matched
    );
}
