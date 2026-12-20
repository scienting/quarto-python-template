"""Validation and execution tests for Jupyter notebooks and workspace configs."""

from __future__ import annotations

import json
import os
import tomllib
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
NOTEBOOK_DIR = REPO_ROOT / "website" / "notebooks"
NOTEBOOKS = sorted(NOTEBOOK_DIR.glob("*.ipynb"))


def test_pixi_workspace_manifest_is_valid() -> None:
    manifest = tomllib.loads((REPO_ROOT / "pixi.toml").read_text(encoding="utf-8"))
    assert "workspace" in manifest
    for dep in ("python", "quarto", "jupyterlab", "ipykernel"):
        assert dep in manifest["dependencies"]
    for task in ("lab", "serve", "build", "check-site"):
        assert task in manifest["tasks"]
    dev_tasks = manifest["feature"]["dev"]["tasks"]
    for task in ("lint", "format-check", "typecheck", "spell", "test", "check"):
        assert task in dev_tasks


def test_at_least_one_starter_notebook_exists() -> None:
    assert NOTEBOOKS, "Expected at least one .ipynb notebook in website/notebooks/"


@pytest.mark.parametrize("notebook_path", NOTEBOOKS, ids=lambda path: path.name)
def test_notebook_structure_and_frontmatter(notebook_path: Path) -> None:
    data: dict[str, Any] = json.loads(notebook_path.read_text(encoding="utf-8"))
    assert data["nbformat"] >= 4
    cells = data["cells"]
    assert cells, f"{notebook_path.name} has no cells"

    first_cell = cells[0]
    assert first_cell["cell_type"] == "raw", (
        f"{notebook_path.name} should start with a raw YAML front-matter cell"
    )
    frontmatter = "".join(first_cell["source"])
    assert "title:" in frontmatter
    assert "description:" in frontmatter

    for idx, cell in enumerate(cells):
        for output in cell.get("outputs", ()):
            assert output.get("output_type") != "error", (
                f"{notebook_path.name} cell {idx} contains a saved error output"
            )


@pytest.mark.parametrize("notebook_path", NOTEBOOKS, ids=lambda path: path.name)
def test_notebook_executes_cleanly(notebook_path: Path) -> None:
    try:
        import nbformat
        from nbclient import NotebookClient
    except ImportError:
        _execute_notebook_in_process(notebook_path)
        return

    with notebook_path.open(encoding="utf-8") as handle:
        nb = nbformat.read(handle, as_version=4)
    client = NotebookClient(
        nb,
        timeout=120,
        kernel_name="python3",
        resources={"metadata": {"path": str(notebook_path.parent)}},
    )
    executed = client.execute()
    for idx, cell in enumerate(executed["cells"]):
        for output in cell.get("outputs", ()):
            assert output.get("output_type") != "error", (
                f"{notebook_path.name} cell {idx} failed during execution: "
                f"{output.get('ename')}: {output.get('evalue')}"
            )


def _execute_notebook_in_process(notebook_path: Path) -> None:
    """Fallback executor when running pytest outside Pixi without nbclient."""
    data: dict[str, Any] = json.loads(notebook_path.read_text(encoding="utf-8"))
    previous_cwd = Path.cwd()
    namespace: dict[str, Any] = {}
    try:
        os.chdir(notebook_path.parent)
        for idx, cell in enumerate(data["cells"]):
            if cell["cell_type"] == "code":
                source = "".join(cell["source"])
                code = compile(source, f"{notebook_path.name}#cell-{idx}", "exec")
                exec(code, namespace)
    finally:
        os.chdir(previous_cwd)
