# Quarto website template

Publish [Quarto](https://quarto.org/) pages and [Jupyter](https://jupyter.org/) notebooks as a website on [GitHub Pages](https://pages.github.com/).
This template gives documentation and research projects a reproducible [Pixi](https://pixi.sh/) workspace, a working starter site, and automated checks.

## What is included

Pixi manages a lean default runtime with [Python](https://www.python.org/), Quarto, [JupyterLab](https://jupyterlab.readthedocs.io/), [ipykernel](https://ipykernel.readthedocs.io/), and an editable local package under `src/site_kit/`.
A separate dev environment shares the same solve group so lint, prose, and test tools stay out of deployment builds without version drift.
Inside it, [Ruff](https://docs.astral.sh/ruff/) lints and formats Python files and Jupyter notebooks, while [ty](https://docs.astral.sh/ty/) checks static types.
Unit tests run under [pytest](https://docs.pytest.org/), which pairs with [nbformat](https://nbformat.readthedocs.io/) and [nbclient](https://nbclient.readthedocs.io/) to execute every notebook end to end.

[Harper](https://writewithharper.com/) checks spelling and grammar across Markdown, Quarto, and notebook prose with `harper-cli` and the shared `.harper-dictionary.txt` workspace dictionary.
Any editor with Language Server Protocol support can run [`harper-ls`](https://writewithharper.com/docs/integrations/language-server) from the dev environment against the same dictionary for live feedback while writing.
Once Quarto builds the site, `scripts/check_site.py` validates the rendered HTML in parallel using only the Python standard library.
It catches broken internal links and section anchors, missing local assets, content images without alt text, missing page titles, unresolved Quarto cross-references, leaked shortcodes, and notebook error tracebacks.

In [GitHub Actions](https://docs.github.com/en/actions), `.github/workflows/ci.yml` verifies pull requests and pushes to main, while `.github/workflows/deploy.yml` renders, validates, and publishes the site to GitHub Pages.
Both workflows cache Pixi packages and Quarto's build state, and [freeze mode](https://quarto.org/docs/projects/code-execution.html#freeze) (`execute: freeze: auto`) reuses saved outputs so updates stay fast without custom render scripts.
[Dependabot](https://docs.github.com/en/code-security/dependabot) checks weekly for GitHub Actions updates via `.github/dependabot.yml`, and the dev environment includes [pre-commit](https://pre-commit.com/) for optional local Git hooks in `.pre-commit-config.yaml`.
The site itself pairs Quarto's built-in [cosmo](https://bootswatch.com/cosmo/) light and [darkly](https://bootswatch.com/darkly/) dark themes from [Bootswatch](https://bootswatch.com/) with starter override stylesheets under `website/styles/`.

## Repository layout

Everything rendered into the site lives in `website/`.
There, `_quarto.yml` configures the project, `styles/` holds theme overrides, and top-level `.qmd` files serve the homepage, about page, and 404 fallback.
Starter documentation sits in `guide/`, and `notebooks/` automatically lists any Jupyter notebook or Quarto report you add.
Outside `website/`, `src/site_kit/` provides shared Python helpers, while `data/` supplies small datasets for notebooks and tests, starting with `data/sample_metrics.csv`.

For validation, `scripts/check_site.py` inspects built HTML, and `scripts/check_prose.py` runs Harper.
The `tests/` directory covers both validators, the helper package, and the sample dataset, plus notebook structure, front matter, and execution.
At the repository root, `.github/` houses automation workflows, `pixi.toml` defines environments and tasks, and `pyproject.toml` stores package metadata and settings for Ruff, ty, and pytest.

## Getting started

Install [Pixi](https://pixi.sh/latest/installation/), create a repository from this template, and clone it.
Run commands from the repository root, where `pixi run` installs each environment automatically on first use.
Use `pixi run lab` to edit and run notebooks in JupyterLab or `pixi run serve` to preview the site locally with live reload.
Render the static site into `website/_site/` with `pixi run build`.

As you work, `pixi run format` formats Python files and notebooks with Ruff, and `pixi run spell` checks spelling and grammar with Harper.
Run the unit, validator, and notebook execution tests with `pixi run test`, and inspect the built HTML with `pixi run check-site`.
Verify everything at once with `pixi run check`, which runs linting, formatting checks, type checking, prose checks, tests, rendering, and site validation.
To automate code and prose checks before each commit, install the optional Git hooks:

```bash
pixi run -e dev pre-commit install
```

Once the preview renders and `pixi run check` passes, update the site configuration, styling, and starter content for your project.

## Customizing the template

Edit `website/_quarto.yml` to set the site title, description, navigation bar, and footer.
Override [Bootstrap](https://getbootstrap.com/) variables or add CSS rules in `website/styles/theme-light.scss` and `website/styles/theme-dark.scss` to adjust colors and typography without replacing the base themes.

To change the default workspace and Python package names, rename `src/site_kit/` and update `pixi.toml`, `pyproject.toml`, imports, and tests.
Install new dependencies with `pixi add <package>` or `pixi add --pypi <package>`, then commit `pixi.toml` and `pixi.lock`.
Replace `data/sample_metrics.csv`, the starter Quarto pages under `website/`, and `website/notebooks/example-analysis.ipynb` with your own datasets, writing, and notebooks.

To publish on GitHub Pages, open your repository Settings, select Pages, and set the Build and deployment source to GitHub Actions.
Every push to main then builds, validates, and deploys the site automatically.

## Notebooks and freeze mode

In `website/_quarto.yml`, `execute-dir: file` tells Quarto to run code from each file's directory rather than the `website/` project root.
For notebooks in `website/notebooks/`, a relative path like `Path("../../data/sample_metrics.csv")` then resolves identically in JupyterLab, pytest, and Quarto.

Start each notebook with a raw cell whose YAML front matter defines `title` and `description`.
Jupyter skips raw cells during execution, while Quarto parses that first cell to build the listing in `website/notebooks/index.qmd`.
Running `pixi run test` verifies that every notebook includes that raw header and both fields.

Quarto renders Jupyter notebooks directly from their saved cell outputs without executing them, so run and save each notebook locally before committing.
Executable `.qmd` pages do not store outputs, so `execute: freeze: auto` caches their computed results under `website/_freeze/` and reruns a page only when its source changes.
Commit `website/_freeze/` alongside those pages so GitHub Actions reuses the frozen results instead of recomputing them on every build.
