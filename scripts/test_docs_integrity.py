"""Comprehensive integrity test for Pyttern documentation, navigation, links, and gitignore."""
import os
from pathlib import Path
import re
import subprocess
import sys
import yaml

class SafeDocYamlLoader(yaml.SafeLoader):
    """Safe YAML loader that tolerates Python tags like !!python/name without executing them."""
    pass


SafeDocYamlLoader.add_multi_constructor("tag:yaml.org,2002:python/", lambda loader, suffix, node: suffix)


def test_yaml_files(root: Path) -> list[str]:
    errors = []
    yaml_files = [
        root / "mkdocs.yml",
        root / ".github" / "workflows" / "docker-publish.yml",
        root / ".github" / "workflows" / "python-app.yml",
    ]
    for yf in yaml_files:
        if not yf.exists():
            errors.append(f"Missing YAML file: {yf}")
            continue
        try:
            with open(yf, "r", encoding="utf-8") as f:
                yaml.load(f, Loader=SafeDocYamlLoader)
        except Exception as e:
            errors.append(f"YAML Syntax error in {yf}: {e}")
    return errors


def test_nav_files(root: Path) -> list[str]:
    errors = []
    mkdocs_file = root / "mkdocs.yml"
    with open(mkdocs_file, "r", encoding="utf-8") as f:
        config = yaml.load(f, Loader=SafeDocYamlLoader)

    nav = config.get("nav", [])
    
    def extract_paths(item):
        paths = []
        if isinstance(item, str):
            paths.append(item)
        elif isinstance(item, dict):
            for v in item.values():
                paths.extend(extract_paths(v))
        elif isinstance(item, list):
            for v in item:
                paths.extend(extract_paths(v))
        return paths

    nav_paths = extract_paths(nav)
    docs_dir = root / "docs"

    for p in nav_paths:
        target = docs_dir / p
        # if in examples, check if it exists in root / examples as well
        if not target.exists():
            # Check if source exists in examples/
            if p.startswith("examples/"):
                source = root / p
                if not source.exists():
                    errors.append(f"Nav entry not found in docs/ or examples/: {p}")
            else:
                errors.append(f"Nav entry missing in docs/: {p}")
    return errors


def test_relative_links(root: Path) -> list[str]:
    errors = []
    link_pattern = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
    
    # Check all markdown files in docs/ and examples/ and README.md
    md_files = list((root / "docs").rglob("*.md")) + list((root / "examples").glob("*.md")) + [root / "README.md"]

    for md_file in md_files:
        # Skip ignored directories
        rel = md_file.relative_to(root)
        if str(rel).startswith("docs/adr") or str(rel).startswith("docs/agents"):
            continue

        with open(md_file, "r", encoding="utf-8") as f:
            content = f.read()

        # Find markdown links
        for match in link_pattern.finditer(content):
            target = match.group(2).strip()
            
            # Skip external URLs, anchors only, and mailto
            if target.startswith(("http://", "https://", "mailto:", "#", "file://")):
                continue

            # Strip query params or anchors
            clean_target = target.split("#")[0].split("?")[0]
            if not clean_target:
                continue

            target_path = (md_file.parent / clean_target).resolve()
            if not target_path.exists():
                errors.append(f"Broken link in {rel}: '{target}' -> '{target_path}' not found")
    return errors


def test_gitignore_leakage(root: Path) -> list[str]:
    errors = []
    ignored_patterns_to_check = [
        "docs/adr/0001-subpattern-catalog.md",
        "docs/agents/domain.md",
        "docs/examples/wildcards.md",
        "site/index.html",
        "GLOSSARY.md",
        ".scratch/pattern-compiler/spec.md",
        "AGENTS.md",
        "GEMINI.md",
    ]

    for p in ignored_patterns_to_check:
        res = subprocess.run(
            ["git", "check-ignore", "-q", p],
            cwd=root,
            capture_output=True,
        )
        if res.returncode != 0:
            errors.append(f"CRITICAL: {p} is NOT ignored by gitignore!")
    return errors


def test_prepare_docs_hook(root: Path) -> list[str]:
    errors = []
    # Run scripts/prepare_docs.py
    res = subprocess.run(
        [sys.executable, str(root / "scripts" / "prepare_docs.py")],
        cwd=root,
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        errors.append(f"prepare_docs.py failed: {res.stderr}")
        return errors

    # Check that staged files exist in docs/examples/
    staged = list((root / "docs" / "examples").glob("*.md"))
    if len(staged) == 0:
        errors.append("No files were staged to docs/examples/")
    return errors


def main():
    root = Path(__file__).resolve().parent.parent
    all_errors = []

    print("1. Testing YAML syntax...")
    errs = test_yaml_files(root)
    all_errors.extend(errs)
    print(f"   YAML syntax: {'PASSED' if not errs else 'FAILED'}")

    print("2. Testing documentation staging hook...")
    errs = test_prepare_docs_hook(root)
    all_errors.extend(errs)
    print(f"   Staging hook: {'PASSED' if not errs else 'FAILED'}")

    print("3. Testing MkDocs navigation structure...")
    errs = test_nav_files(root)
    all_errors.extend(errs)
    print(f"   Navigation entries: {'PASSED' if not errs else 'FAILED'}")

    print("4. Testing Markdown link integrity...")
    errs = test_relative_links(root)
    all_errors.extend(errs)
    print(f"   Markdown links: {'PASSED' if not errs else 'FAILED'}")

    print("5. Testing .gitignore privacy boundaries...")
    errs = test_gitignore_leakage(root)
    all_errors.extend(errs)
    print(f"   Privacy boundary: {'PASSED' if not errs else 'FAILED'}")

    if all_errors:
        print("\nERRORS FOUND:")
        for e in all_errors:
            print(f"  - {e}")
        sys.exit(1)
    else:
        print("\nALL VERIFICATION TESTS PASSED SUCCESSFULLY!")
        sys.exit(0)


if __name__ == "__main__":
    main()
