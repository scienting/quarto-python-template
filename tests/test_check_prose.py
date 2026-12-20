"""Unit tests for scripts/check_prose.py Harper prose validation."""

from __future__ import annotations

import json
from pathlib import Path

from check_prose import (
    discover_prose_files,
    extract_notebook_markdown,
    main,
    run_harper,
)


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _write_notebook(path: Path, markdown_text: str) -> None:
    notebook = {
        "cells": [
            {"cell_type": "raw", "metadata": {}, "source": ["---\ntitle: Demo\n---"]},
            {"cell_type": "markdown", "metadata": {}, "source": [markdown_text]},
            {"cell_type": "code", "metadata": {}, "source": ["x = 1\n"], "outputs": []},
        ],
        "metadata": {},
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    _write(path, json.dumps(notebook))


def test_discover_prose_files_skips_build_and_cache_dirs(tmp_path: Path) -> None:
    _write(tmp_path / "README.md", "Hello world.\n")
    _write(tmp_path / "website" / "index.qmd", "Hello site.\n")
    _write_notebook(tmp_path / "website" / "notebooks" / "demo.ipynb", "Hello.\n")
    _write(tmp_path / "website" / "_quarto.yml", "project:\n  type: website\n")
    _write(tmp_path / "website" / "_site" / "ignored.md", "Built output.\n")
    _write(tmp_path / ".pixi" / "ignored.md", "Env file.\n")

    discovered = discover_prose_files([Path(".")], repo_root=tmp_path)
    rels = [path.relative_to(tmp_path).as_posix() for path in discovered]
    assert rels == ["README.md", "website/index.qmd", "website/notebooks/demo.ipynb"]


def test_extract_notebook_markdown_skips_raw_and_code_cells(tmp_path: Path) -> None:
    notebook_path = tmp_path / "sample.ipynb"
    _write_notebook(notebook_path, "This is clean Markdown text.")
    assert extract_notebook_markdown(notebook_path) == "This is clean Markdown text.\n"


def test_run_harper_passes_clean_files_and_flags_typos(tmp_path: Path) -> None:
    clean_md = tmp_path / "clean.md"
    _write(clean_md, "# Overview\n\nThis sentence uses Pixi cleanly.\n")
    dictionary = tmp_path / ".harper-dictionary.txt"
    _write(dictionary, "Pixi\n")

    code, diagnostics = run_harper(
        [clean_md], repo_root=tmp_path, dictionary_path=dictionary
    )
    assert code == 0
    assert diagnostics == []

    bad_nb = tmp_path / "website" / "notebooks" / "broken.ipynb"
    _write_notebook(bad_nb, "This sentence contains a clear mispelling.\n")

    bad_code, bad_diagnostics = run_harper(
        [bad_nb], repo_root=tmp_path, dictionary_path=dictionary
    )
    assert bad_code == 1
    assert any(
        line.startswith("website/notebooks/broken.ipynb:") for line in bad_diagnostics
    )


def test_cli_returns_exit_code_2_for_missing_path(tmp_path: Path) -> None:
    assert main([str(tmp_path / "does-not-exist.md")]) == 2
