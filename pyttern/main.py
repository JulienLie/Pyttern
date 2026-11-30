"""Thin Pyttern CLI & matcher coordinator delegating all matching to Rust."""
from __future__ import annotations

import argparse
import glob
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from loguru import logger

from pyttern.language_processors.languages import Languages, determine_language
from pyttern.pattern import CompiledPattern, MatchResult, MatchSet, PatternCompiler
from pyttern.subpattern.catalog import SubPatternCatalog


class PytternMatcher:
    """Coordinates compiling and matching patterns against source code via the Rust engine."""

    def __init__(
        self,
        match_details: bool = False,
        stop_at_first: bool | None = None,
        catalog: SubPatternCatalog | None = None,
        prune_type_annotations: bool = True,
    ) -> None:
        self.match_details = match_details
        if not match_details:
            self.stop_at_first = True
        else:
            self.stop_at_first = bool(stop_at_first) if stop_at_first is not None else False

        self.catalog = catalog if catalog is not None else SubPatternCatalog()
        self.prune_type_annotations = prune_type_annotations

    def match(
        self,
        pattern_path: str | Path,
        code_path: str | Path,
        lang: str | Languages,
    ) -> bool | tuple[bool, MatchResult]:
        """Compile a pattern and match it against target code using Rust."""
        compiler = PatternCompiler(
            language=lang,
            catalog=self.catalog,
            prune_type_annotations=self.prune_type_annotations,
        )
        compiled_pattern = compiler.compile(pattern_path)
        match_result = compiled_pattern.matches(code_path, stop_at_first=self.stop_at_first)
        if self.match_details:
            return match_result.matched, match_result
        return match_result.matched

    def match_wildcards(
        self,
        pattern_path: str | Path,
        code_path: str | Path,
    ) -> dict[str, dict[str, bool | tuple[bool, MatchResult]]]:
        """Match files using glob patterns, compiling each pattern once."""
        ret: dict[str, dict[str, bool | tuple[bool, MatchResult]]] = {}
        patterns_filespath = sorted(glob.glob(str(pattern_path)))
        code_filespath = sorted(glob.glob(str(code_path)))
        logger.info(f"Found {len(patterns_filespath)} pattern(s) and {len(code_filespath)} code file(s).")

        compiled_patterns: dict[str, CompiledPattern] = {}
        for p_path in patterns_filespath:
            lang = determine_language(p_path)
            if lang is None:
                for c_path in code_filespath:
                    lang = determine_language(c_path)
                    if lang is not None:
                        break
            if lang is None:
                lang = Languages.PYTHON

            compiler = PatternCompiler(
                language=lang,
                catalog=self.catalog,
                prune_type_annotations=self.prune_type_annotations,
            )
            compiled_patterns[p_path] = compiler.compile(p_path)

        for code_filepath in code_filespath:
            if determine_language(code_filepath) is None:
                logger.warning(f"No language found for code file: {code_filepath}, skipping.")
                continue
            code_content = Path(code_filepath).read_text(encoding="utf-8")
            ret[code_filepath] = {}
            for pattern_filepath, compiled_pattern in compiled_patterns.items():
                match_result = compiled_pattern.matches(code_content, stop_at_first=self.stop_at_first)
                if self.match_details:
                    ret[code_filepath][pattern_filepath] = (match_result.matched, match_result)
                else:
                    ret[code_filepath][pattern_filepath] = match_result.matched

        return ret


def match_files(
    pattern_path: str | Path,
    code_path: str | Path,
    lang: str | Languages | None = None,
    match_details: bool = False,
    stop_at_first: bool = True,
    catalog: SubPatternCatalog | None = None,
    prune_type_annotations: bool = True,
) -> bool | tuple[bool, MatchSet]:
    """Execute pattern matching against files on disk."""
    if lang is None:
        code_lang = determine_language(code_path)
        pattern_lang = code_lang if os.path.isdir(str(pattern_path)) else determine_language(pattern_path)
        if code_lang != pattern_lang:
            raise ValueError(
                f"Pattern language ({pattern_lang}) and Code language ({code_lang}) should be the same."
            )
        if pattern_lang is None:
            raise ValueError(
                f"Could not determine language for pattern '{pattern_path}' or code '{code_path}'."
            )
        lang = pattern_lang

    matcher = PytternMatcher(
        match_details,
        stop_at_first,
        catalog=catalog,
        prune_type_annotations=prune_type_annotations,
    )
    if match_details:
        match_out = matcher.match(pattern_path, code_path, lang)
        if isinstance(match_out, tuple):
            res, det = match_out
            return res, det.matches if det.matches is not None else MatchSet()
        return match_out, MatchSet()
    res_bool = matcher.match(pattern_path, code_path, lang)
    assert isinstance(res_bool, bool)
    return res_bool


def run_application(host: str = "0.0.0.0", port: int = 5000) -> None:
    """Launch the Rust `pyttern-web` HTTP API & interactive visualizer server."""
    repo_bin = Path(__file__).resolve().parent.parent / "target" / "release" / "pyttern-web"
    debug_bin = Path(__file__).resolve().parent.parent / "target" / "debug" / "pyttern-web"
    which_bin = shutil.which("pyttern-web")
    cmd: list[str]
    if repo_bin.is_file():
        cmd = [str(repo_bin)]
    elif debug_bin.is_file():
        cmd = [str(debug_bin)]
    elif which_bin:
        cmd = [which_bin]
    else:
        cmd = ["cargo", "run", "--release", "-p", "pyttern-web", "--"]
    cmd.extend(["--host", host, "--port", str(port)])
    subprocess.run(cmd, check=True)


def configure_logger(verbosity: int) -> None:
    """Configure Loguru logging levels and formatting based on verbosity count."""
    logger.remove()
    if verbosity == 0:
        log_level = "INFO"
        log_format = (
            "<green>{time:HH:mm:ss}</green> | "
            "<level>{level: <8}</level> | "
            "<level>{message}</level>"
        )
    elif verbosity == 1:
        log_level = "DEBUG"
        log_format = (
            "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
            "<level>{message}</level>"
        )
    else:
        log_level = "TRACE"
        log_format = (
            "<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
            "<level>{message}</level>"
        )
    logger.add(sys.stdout, format=log_format, level=log_level)


def main() -> None:
    """Parse command line arguments and execute pattern matching via Rust."""
    parser = argparse.ArgumentParser(description="Pyttern: A tool for pattern matching in code.")
    parser.add_argument("--web", action="store_true", help="Launch the web application.")
    parser.add_argument("--lang", choices=["python", "java"], help="Specify language for single file matching.")
    parser.add_argument("--details", action="store_true", help="Return detailed match information.")
    parser.add_argument("--stop-first", action="store_true", help="Stop at the first match found.")
    parser.add_argument(
        "-s",
        "--sub",
        action="append",
        default=[],
        dest="sub",
        help="Sub pattern files. Use multiple times for multiple sub patterns.",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="Increase output verbosity (e.g., -v for DEBUG, -vv for TRACE)",
    )
    parser.add_argument(
        "--no-prune-types",
        action="store_true",
        help="Disable type annotation pruning to preserve type annotations in parse trees.",
    )
    parser.add_argument("pattern", nargs="?", help="Pattern file path or glob pattern.")
    parser.add_argument("code", nargs="?", help="Code file path or glob pattern.")

    args = parser.parse_args()
    configure_logger(args.verbose)

    if args.web:
        run_application()
        return

    if not args.pattern or not args.code:
        parser.error("You must specify a pattern and a code file/path when not running the web application.")
        return

    catalog = SubPatternCatalog()
    sub_patterns = getattr(args, "sub", [])
    if sub_patterns:
        sub_lang = Languages[args.lang.upper()] if args.lang else Languages.PYTHON
        for sub_pyttern in sub_patterns:
            ret = catalog.load_file(sub_pyttern, language=sub_lang)
            if ret:
                logger.info(f"Loaded {len(ret)} subpattern(s) {ret} from file '{sub_pyttern}'")
            else:
                logger.warning(f"No subpatterns found in '{sub_pyttern}'")

    matcher = PytternMatcher(
        match_details=args.details,
        stop_at_first=args.stop_first,
        catalog=catalog,
        prune_type_annotations=not args.no_prune_types,
    )

    if "*" in args.pattern or "*" in args.code:
        results: Any = matcher.match_wildcards(args.pattern, args.code)
        logger.info(results)
    else:
        if not args.lang:
            parser.error("--lang is required for single file matching.")
            return
        if not os.path.exists(args.pattern):
            logger.error(f"Pattern file not found: {args.pattern}")
            return
        if not os.path.exists(args.code):
            logger.error(f"Code file not found: {args.code}")
            return

        result = matcher.match(args.pattern, args.code, args.lang)
        if args.details:
            assert isinstance(result, tuple)
            res, det = result
            if res:
                logger.success("Match found!")
                logger.info(det)
            else:
                logger.warning("No match found.")
        else:
            if result:
                logger.success("Match found!")
            else:
                logger.warning("No match found.")


if __name__ == "__main__":
    logger.enable("pyttern")
    main()
