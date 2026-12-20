"""Unit tests for scripts/check_site.py built-site integrity validation."""

from __future__ import annotations

from pathlib import Path

from check_site import main, validate_site


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_valid_site_passes_with_zero_issues(tmp_path: Path) -> None:
    _write(tmp_path / "assets" / "logo.svg", "<svg></svg>")
    _write(tmp_path / "site_libs" / "theme.css", "body {}")
    _write(
        tmp_path / "index.html",
        """<!doctype html>
<html>
  <head>
    <title>Home</title>
    <link rel="stylesheet" href="site_libs/theme.css">
    <link rel="canonical" href="https://example.com/">
  </head>
  <body>
    <main>
      <h1 id="welcome">Welcome</h1>
      <a href="#welcome">Top</a>
      <a href="notebooks/">Notebooks</a>
      <a href="/notebooks/index.html#summary">Summary</a>
      <a href="https://quarto.org">External</a>
      <a href="mailto:hello@example.com">Email</a>
      <a href="#">Toggle</a>
      <img src="assets/logo.svg" alt="Project logo">
      <img src="assets/logo.svg" alt="">
      <img src="assets/logo.svg" aria-hidden="true">
      <code>{{< meta title >}}</code>
    </main>
  </body>
</html>
""",
    )
    _write(
        tmp_path / "notebooks" / "index.html",
        """<!doctype html>
<html>
  <head><title>Notebooks</title></head>
  <body>
    <main>
      <h2 id="summary">Summary</h2>
      <a href="../index.html">Back</a>
    </main>
  </body>
</html>
""",
    )

    result = validate_site(tmp_path)
    assert result.issues == ()
    assert result.pages_checked == 2
    assert result.links_checked == 4
    assert result.assets_checked == 4
    assert main([str(tmp_path)]) == 0


def test_detects_broken_links_assets_and_anchors(tmp_path: Path) -> None:
    _write(
        tmp_path / "index.html",
        """<!doctype html>
<html>
  <head>
    <title>Broken</title>
    <link rel="stylesheet" href="missing.css">
  </head>
  <body>
    <main>
      <a href="does-not-exist.html">Missing page</a>
      <a href="../../escape.html">Escape</a>
      <a href="#missing-section">Bad same-page anchor</a>
      <a href="other.html#nope">Bad cross-page anchor</a>
      <img src="missing.png" alt="Missing chart">
    </main>
  </body>
</html>
""",
    )
    _write(
        tmp_path / "other.html",
        (
            "<html><head><title>Other</title></head>"
            "<body><main><h1 id='ok'>Ok</h1></main></body></html>"
        ),
    )

    result = validate_site(tmp_path)
    rules = [issue.rule for issue in result.issues]
    assert rules.count("broken-link") == 2
    assert rules.count("missing-asset") == 2
    assert rules.count("broken-anchor") == 2
    assert main([str(tmp_path)]) == 1


def test_detects_accessibility_title_and_quarto_leak_issues(tmp_path: Path) -> None:
    _write(tmp_path / "chart.png", "binary")
    _write(
        tmp_path / "index.html",
        """<!doctype html>
<html>
  <head><title>   </title></head>
  <body>
    <main>
      <img src="chart.png">
      <p>See <span class="quarto-unresolved-ref">?@fig-missing</span>.</p>
      <div class="cell-output cell-output-error"><pre>Traceback</pre></div>
      <p>Raw shortcode: {{&lt; video https://example.com &gt;}}</p>
      <p>Unescaped shortcode: {{< meta missing >}}</p>
    </main>
  </body>
</html>
""",
    )

    result = validate_site(tmp_path)
    rules = {issue.rule for issue in result.issues}
    assert rules == {
        "missing-title",
        "missing-alt",
        "unresolved-ref",
        "notebook-error",
        "leaked-shortcode",
    }
    assert [i.rule for i in result.issues].count("leaked-shortcode") == 2

    relaxed = validate_site(tmp_path, check_alt_text=False)
    assert "missing-alt" not in {issue.rule for issue in relaxed.issues}


def test_cli_returns_exit_code_2_for_missing_or_empty_dir(tmp_path: Path) -> None:
    assert main([str(tmp_path / "nonexistent")]) == 2
    assert main([str(tmp_path)]) == 2
