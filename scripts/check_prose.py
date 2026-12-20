#!/usr/bin/env python3
"""Cross-platform prose, spelling, and grammar checker powered by Harper.

Discovers Markdown (`.md`), Quarto (`.qmd`), and Jupyter notebook (`.ipynb`)
files while skipping build and cache directories, then validates them with
`harper-cli lint` using the shared `.harper-dictionary.txt` workspace
dictionary.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

PROSE_SUFFIXES = frozenset({".md", ".qmd", ".ipynb"})
SKIP_DIRS = frozenset(
    {
        ".git",
        ".pixi",
        ".pytest_cache",
        ".quarto",
        ".ruff_cache",
        "__pycache__",
        "_freeze",
        "_site",
        "site_libs",
    }
)
DEFAULT_IGNORED_RULES = (
    "OrthographicConsistency",
    "SentenceCapitalization",
    "UseTitleCase",
)


def discover_prose_files(paths: Sequence[Path], *, repo_root: Path) -> list[Path]:
    """Collect tracked prose files from explicit file paths or directories."""
    found: list[Path] = []
    seen: set[Path] = set()

    for raw_path in paths:
        target = raw_path if raw_path.is_absolute() else (repo_root / raw_path)
        resolved = target.resolve()
        if resolved.is_file():
            if resolved.suffix.lower() in PROSE_SUFFIXES and resolved not in seen:
                seen.add(resolved)
                found.append(resolved)
            continue

        if resolved.is_dir():
            for candidate in sorted(resolved.rglob("*")):
                if not candidate.is_file():
                    continue
                if candidate.suffix.lower() not in PROSE_SUFFIXES:
                    continue
                rel_parts = candidate.relative_to(resolved).parts
                if any(part in SKIP_DIRS for part in rel_parts):
                    continue
                candidate_resolved = candidate.resolve()
                if candidate_resolved not in seen:
                    seen.add(candidate_resolved)
                    found.append(candidate_resolved)

    return sorted(found)


def extract_notebook_markdown(notebook_path: Path) -> str:
    """Extract concatenated Markdown cell text from a Jupyter notebook."""
    data = json.loads(notebook_path.read_text(encoding="utf-8"))
    chunks: list[str] = []
    for cell in data.get("cells", ()):
        if cell.get("cell_type") != "markdown":
            continue
        source = "".join(cell.get("source", ())).strip()
        if source:
            chunks.append(source)
    return "\n\n".join(chunks) + ("\n" if chunks else "")


def _format_display_path(path: Path, *, repo_root: Path) -> str:
    if path.is_relative_to(repo_root):
        return path.relative_to(repo_root).as_posix()
    return path.as_posix()


def _find_harper_cli(harper_bin: str | None = None) -> str | None:
    if harper_bin:
        return harper_bin
    sibling = Path(sys.executable).resolve().parent / (
        "harper-cli.exe" if sys.platform == "win32" else "harper-cli"
    )
    if sibling.is_file():
        return str(sibling)
    return shutil.which("harper-cli")


def run_harper(
    files: Sequence[Path],
    *,
    repo_root: Path,
    dictionary_path: Path | None = None,
    dialect: str = "us",
    ignored_rules: Sequence[str] = DEFAULT_IGNORED_RULES,
    harper_bin: str | None = None,
) -> tuple[int, list[str]]:
    """Run `harper-cli lint` over Markdown, Quarto, and notebook files."""
    executable = _find_harper_cli(harper_bin)
    if not executable:
        return 2, ["error: harper-cli was not found on PATH"]

    if not files:
        return 0, []

    base_cmd: list[str] = [
        executable,
        "lint",
        "--format",
        "json",
        "--dialect",
        dialect,
    ]
    if dictionary_path is not None and dictionary_path.is_file():
        base_cmd.extend(["--user-dict-path", str(dictionary_path)])
    for rule in ignored_rules:
        base_cmd.extend(["--ignore", rule])

    diagnostics: list[str] = []
    direct_files: list[Path] = []
    notebook_files: list[Path] = []
    for path in files:
        if path.suffix.lower() == ".ipynb":
            notebook_files.append(path)
        else:
            direct_files.append(path)

    with tempfile.TemporaryDirectory(prefix="harper-notebooks-") as tmp_dir:
        tmp_root = Path(tmp_dir)
        target_pairs: list[tuple[Path, Path]] = [(path, path) for path in direct_files]

        for idx, notebook in enumerate(notebook_files):
            markdown = extract_notebook_markdown(notebook)
            if not markdown:
                continue
            temp_md = tmp_root / f"notebook_{idx}_{notebook.stem}.md"
            temp_md.write_text(markdown, encoding="utf-8")
            target_pairs.append((temp_md, notebook))

        if not target_pairs:
            return 0, []

        proc = subprocess.run(
            [*base_cmd, *(str(lint_path) for lint_path, _ in target_pairs)],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )

        json_start = proc.stdout.find("[")
        if json_start == -1:
            stderr_lines = [line for line in proc.stderr.splitlines() if line]
            diagnostics.extend(stderr_lines or ["error: harper-cli failed"])
            return (proc.returncode or 2), diagnostics

        entries = json.loads(proc.stdout[json_start:])
        if len(entries) != len(target_pairs):
            return 2, ["error: unexpected harper-cli JSON output length"]

        for entry, (_, original_path) in zip(entries, target_pairs, strict=True):
            display = _format_display_path(original_path, repo_root=repo_root)
            for lint in entry.get("lints", ()):
                line = lint.get("line", 1)
                col = lint.get("column", 1)
                kind = lint.get("kind", "Lint")
                rule = lint.get("rule", "Unknown")
                message = lint.get("message", "")
                diagnostics.append(
                    f"{display}:{line}:{col}: [{kind}::{rule}] {message}"
                )

        if proc.returncode != 0 and not diagnostics:
            stderr_lines = [line for line in proc.stderr.splitlines() if line]
            diagnostics.extend(stderr_lines or ["error: harper-cli failed"])
            return proc.returncode, diagnostics

    return (1 if diagnostics else 0), diagnostics


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for Harper prose checks."""
    parser = argparse.ArgumentParser(
        description=(
            "Check spelling and grammar in Markdown, Quarto, and notebook files "
            "using harper-cli."
        )
    )
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        default=[Path(".")],
        help="Files or directories to check (default: current repository)",
    )
    parser.add_argument(
        "--dictionary",
        type=Path,
        default=Path(".harper-dictionary.txt"),
        help="Workspace dictionary path (default: .harper-dictionary.txt)",
    )
    parser.add_argument(
        "--dialect",
        default="us",
        help="English dialect for Harper (default: us)",
    )
    args = parser.parse_args(argv)

    repo_root = Path.cwd().resolve()
    missing = [
        p
        for p in args.paths
        if not (p if p.is_absolute() else (repo_root / p)).exists()
    ]
    if missing:
        for path in missing:
            print(f"error: path does not exist: {path}", file=sys.stderr)
        return 2

    files = discover_prose_files(args.paths, repo_root=repo_root)
    dict_path = (
        args.dictionary
        if args.dictionary.is_absolute()
        else (repo_root / args.dictionary)
    )
    code, diagnostics = run_harper(
        files,
        repo_root=repo_root,
        dictionary_path=dict_path,
        dialect=args.dialect,
    )

    if code == 2:
        for line in diagnostics:
            print(line, file=sys.stderr)
        return 2

    for line in diagnostics:
        print(line, file=sys.stderr)

    print(
        f"Checked {len(files)} prose file(s) with Harper — {len(diagnostics)} issue(s)."
    )
    return code


if __name__ == "__main__":
    raise SystemExit(main())
