# Data

This directory holds small, version-controlled datasets (such as CSV, TSV, JSON, or Parquet) for the site's notebooks and scripts.

## Referencing data from notebooks

Because `website/_quarto.yml` sets `execute-dir: file`, notebooks in `website/notebooks/` run from their own directory.
A relative path therefore resolves identically across [JupyterLab](https://jupyterlab.readthedocs.io/), [pytest](https://docs.pytest.org/), and [Quarto](https://quarto.org/) builds:

```python
from pathlib import Path
from site_kit import load_metrics

rows = load_metrics(Path("../../data/sample_metrics.csv"))
```

That path works on any machine because the dataset travels with the repository, making file size the main constraint.

## File size

Keep tracked datasets small because Git retains every revision in history.
A [pre-commit](https://pre-commit.com/) hook in `.pre-commit-config.yaml` blocks new files exceeding 2 megabytes, and GitHub rejects anything over 100 megabytes.
Store large raw datasets outside the repository or exclude them in `.gitignore`.
Commit only the compact derived tables needed to render the site.
