"""Pattern compiler translating files, directories, code strings, and JSON definitions via Rust."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from loguru import logger

from pyttern._rust import RustCompiledPattern
from pyttern.language_processors.languages import Languages
from pyttern.pattern.compiled import CompiledPattern, LeafPattern
from pyttern.pattern.composite import AndPattern, CompositePattern, NotPattern, OrPattern
from pyttern.subpattern.catalog import SubPatternCatalog


def _normalize_language(language: Languages | str) -> Languages:
    if isinstance(language, Languages):
        return language
    if isinstance(language, str):
        try:
            return Languages(language.lower())
        except ValueError:
            try:
                return Languages[language.upper()]
            except KeyError as exc:
                raise ValueError(f"Unsupported language: {language}") from exc
    raise ValueError(f"Unsupported language: {language}")


class PatternCompiler:
    """Compiles pattern definitions into immutable Rust-backed CompiledPattern hierarchies."""

    def __init__(
        self,
        language: Languages | str = Languages.PYTHON,
        catalog: SubPatternCatalog | None = None,
        prune_type_annotations: bool = True,
    ) -> None:
        self.language: Languages = _normalize_language(language)
        self.catalog: SubPatternCatalog = catalog if catalog is not None else SubPatternCatalog()
        self.prune_type_annotations: bool = prune_type_annotations

    def compile_code(self, code: str, name: str | None = None) -> LeafPattern:
        """Compile a raw pattern string into an executable LeafPattern."""
        if not isinstance(code, str):
            raise TypeError(f"Pattern code must be a string, got {type(code).__name__}")

        pattern_name = name if name is not None else "unnamed"
        logger.debug(f"Compiling pattern code for '{pattern_name}' ({self.language.value})")
        rust_pat = RustCompiledPattern(
            code,
            name=pattern_name,
            catalog=self.catalog._rust_catalog,
            prune_type_annotations=self.prune_type_annotations,
            language=self.language.value,
        )
        return LeafPattern(
            name=pattern_name,
            rust_pattern=rust_pat,
            language=self.language,
            catalog=self.catalog,
        )

    def compile_file(self, file_path: str | Path, name: str | None = None) -> LeafPattern:
        """Load and compile a pattern file into an executable LeafPattern."""
        path = Path(file_path)
        if not path.is_file():
            raise FileNotFoundError(f"Pattern file not found: {file_path}")
        pattern_name = name if name is not None else path.name
        code = path.read_text(encoding="utf-8")
        return self.compile_code(code, name=pattern_name)

    def compile_dir(
        self,
        path: str | Path,
        op: str = "and",
        name: str | None = None,
    ) -> CompositePattern:
        """Recursively compile a directory tree into an immutable CompositePattern."""
        dir_path = Path(path)
        if not dir_path.exists():
            raise FileNotFoundError(f"Pattern directory not found: {dir_path}")
        if not dir_path.is_dir():
            raise NotADirectoryError(f"Path is not a directory: {dir_path}")

        op_norm = op.lower()
        if op_norm not in ("and", "or", "not"):
            raise ValueError(f"Unsupported logical operator: {op}")

        pattern_name = name if name is not None else op_norm
        supported_exts = {e.lower().lstrip(".") for e in self.language.extensions}
        children: list[CompiledPattern] = []

        for item in sorted(os.listdir(dir_path)):
            if item.startswith(".") or item == "__pycache__":
                continue
            item_path = dir_path / item
            if item_path.is_dir():
                item_lower = item.lower()
                sub_op = item_lower if item_lower in ("and", "or", "not") else "and"
                children.append(self.compile_dir(item_path, op=sub_op))
            elif item_path.is_file():
                ext = item_path.suffix.lstrip(".").lower()
                if ext in supported_exts:
                    children.append(self.compile_file(item_path))

        if op_norm == "and":
            return AndPattern(children=children, name=pattern_name, language=self.language)
        if op_norm == "or":
            return OrPattern(children=children, name=pattern_name, language=self.language)
        return NotPattern(children=children, name=pattern_name, language=self.language)

    def compile_json(
        self,
        pattern_json: dict[str, Any] | str,
        lang: str | Languages | None = None,
    ) -> CompiledPattern:
        """Recursively compile a nested JSON pattern definition."""
        if isinstance(pattern_json, str):
            try:
                loaded = json.loads(pattern_json)
            except Exception as e:
                raise ValueError(f"Invalid JSON string: {e}") from e
            pattern_obj: Any = loaded
        else:
            pattern_obj = pattern_json

        if not isinstance(pattern_obj, dict):
            raise TypeError(
                f"Pattern JSON must be a dict or valid JSON string, got {type(pattern_obj).__name__}"
            )

        if lang is not None:
            return PatternCompiler(
                language=lang,
                catalog=self.catalog,
                prune_type_annotations=self.prune_type_annotations,
            ).compile_json(pattern_obj)

        if "children" in pattern_obj:
            raw_name = pattern_obj.get("name")
            if raw_name is None:
                raw_name = "and"
            op = str(raw_name).lower()
            children = [self.compile_json(child) for child in pattern_obj["children"]]
            if op == "or":
                return OrPattern(children=children, name=pattern_obj.get("name") or "or", language=self.language)
            if op == "not":
                return NotPattern(children=children, name=pattern_obj.get("name") or "not", language=self.language)
            return AndPattern(children=children, name=pattern_obj.get("name") or "and", language=self.language)

        name = pattern_obj.get("filename") or pattern_obj.get("name") or "unnamed"
        if "code" in pattern_obj:
            return self.compile_code(pattern_obj["code"], name=name)
        if "pattern" in pattern_obj:
            return self.compile_code(pattern_obj["pattern"], name=name)
        if "file" in pattern_obj:
            return self.compile_file(pattern_obj["file"], name=name)
        if "path" in pattern_obj:
            return self.compile_file(pattern_obj["path"], name=name)
        raise ValueError(
            f"Leaf pattern object must contain 'code', 'pattern', 'file', or 'path': {pattern_obj}"
        )

    def compile(
        self,
        source: str | Path | dict[str, Any],
        name: str | None = None,
    ) -> CompiledPattern:
        """Polymorphic compile from file paths, directories, code strings, or JSON dicts."""
        if isinstance(source, Path):
            if source.is_dir():
                return self.compile_dir(source, name=name)
            return self.compile_file(source, name=name)

        if isinstance(source, dict):
            return self.compile_json(source)

        if isinstance(source, str):
            trimmed = source.strip()
            if (trimmed.startswith("{") and trimmed.endswith("}")) or (
                trimmed.startswith("[") and trimmed.endswith("]")
            ):
                try:
                    parsed = json.loads(source)
                    if isinstance(parsed, dict):
                        return self.compile_json(parsed)
                except Exception:
                    pass
            if "\n" not in source and os.path.isdir(source):
                return self.compile_dir(source, name=name)
            if "\n" not in source and os.path.isfile(source):
                return self.compile_file(source, name=name)
            return self.compile_code(source, name=name)

        raise TypeError(f"Unsupported source type for compile: {type(source).__name__}")
