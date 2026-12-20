#!/usr/bin/env python3
"""Fast, stdlib-only built-site integrity validator for Quarto websites.

Checks every rendered HTML page in a built site directory (default: ``website/_site``):
  - broken internal links and path escapes (``broken-link``)
  - missing local assets such as images, scripts, and stylesheets (``missing-asset``)
  - broken same-page and cross-page ``#anchor`` targets (``broken-anchor``)
  - content ``<img>`` elements missing an ``alt`` attribute (``missing-alt``)
  - missing or blank ``<title>`` tags (``missing-title``)
  - unresolved Quarto cross-references (``unresolved-ref``)
  - notebook error tracebacks published in HTML output (``notebook-error``)
  - unrendered Quarto shortcodes leaked into visible prose (``leaked-shortcode``)
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

EXTERNAL_SCHEMES = frozenset(
    {"http", "https", "mailto", "tel", "javascript", "data", "blob", "ftp"}
)
SKIP_TEXT_TAGS = frozenset({"code", "pre", "script", "style", "noscript", "template"})
SHORTCODE_RE = re.compile(r"\{\{<[^>\n]+>\}\}")
ASSET_TAG_ATTRS: dict[str, str] = {
    "img": "src",
    "script": "src",
    "link": "href",
    "source": "src",
    "iframe": "src",
}
SKIP_LINK_RELS = frozenset({"canonical", "preconnect", "dns-prefetch", "alternate"})


@dataclass(frozen=True, slots=True)
class ResourceRef:
    """A link or asset reference extracted from an HTML document."""

    line: int
    tag: str
    attr: str
    value: str


@dataclass(frozen=True, slots=True)
class ParsedPage:
    """Extracted DOM metadata used to validate a single HTML page."""

    path: Path
    title: str
    ids: frozenset[str]
    refs: tuple[ResourceRef, ...]
    missing_alt_lines: tuple[int, ...]
    unresolved_ref_lines: tuple[int, ...]
    notebook_error_lines: tuple[int, ...]
    leaked_shortcode_lines: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class SiteIssue:
    """One integrity issue found in the rendered site."""

    path: Path
    line: int
    rule: str
    message: str

    def format(self, site_dir: Path) -> str:
        rel = (
            self.path.relative_to(site_dir)
            if self.path.is_relative_to(site_dir)
            else self.path
        )
        return f"{rel}:{self.line}: [{self.rule}] {self.message}"


@dataclass(frozen=True, slots=True)
class SiteCheckResult:
    """Summary and issue list returned by :func:`validate_site`."""

    pages_checked: int
    links_checked: int
    assets_checked: int
    elapsed_seconds: float
    issues: tuple[SiteIssue, ...] = field(default_factory=tuple)


class _PageParser(HTMLParser):
    """Lightweight HTML parser that extracts links, IDs, and Quarto error markers."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.in_title = False
        self.title_parts: list[str] = []
        self.ids: set[str] = set()
        self.refs: list[ResourceRef] = []
        self.missing_alt_lines: list[int] = []
        self.unresolved_ref_lines: list[int] = []
        self.notebook_error_lines: list[int] = []
        self.leaked_shortcode_lines: list[int] = []
        self._has_main = False
        self._main_depth = 0
        self._skip_text_depth = 0
        self._all_missing_alt_lines: list[int] = []
        self._text_buf: list[str] = []
        self._text_buf_line: int = 1

    def _flush_text(self) -> None:
        if not self._text_buf:
            return
        chunk = "".join(self._text_buf)
        self._text_buf.clear()
        if SHORTCODE_RE.search(chunk):
            self.leaked_shortcode_lines.append(self._text_buf_line)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._flush_text()
        self._inspect_tag(tag, attrs, is_self_closing=False)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._flush_text()
        self._inspect_tag(tag, attrs, is_self_closing=True)

    def _inspect_tag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
        *,
        is_self_closing: bool,
    ) -> None:
        line, _ = self.getpos()
        attr_map = {k.lower(): v for k, v in attrs}

        if tag == "title" and not is_self_closing:
            self.in_title = True
        if tag == "main" and not is_self_closing:
            self._has_main = True
            self._main_depth += 1
        if tag in SKIP_TEXT_TAGS and not is_self_closing:
            self._skip_text_depth += 1

        element_id = attr_map.get("id")
        if element_id:
            self.ids.add(element_id)
        if tag == "a":
            anchor_name = attr_map.get("name")
            if anchor_name:
                self.ids.add(anchor_name)
            href = attr_map.get("href")
            if href is not None:
                self.refs.append(
                    ResourceRef(line=line, tag="a", attr="href", value=href)
                )

        if tag in ASSET_TAG_ATTRS:
            attr_name = ASSET_TAG_ATTRS[tag]
            value = attr_map.get(attr_name)
            if value is not None:
                if tag == "link":
                    rels = set((attr_map.get("rel") or "").lower().split())
                    if rels & SKIP_LINK_RELS:
                        value = None
                if value is not None:
                    self.refs.append(
                        ResourceRef(line=line, tag=tag, attr=attr_name, value=value)
                    )

        if tag == "img":
            role = (attr_map.get("role") or "").lower()
            aria_hidden = (attr_map.get("aria-hidden") or "").lower()
            is_decorative = aria_hidden == "true" or role in {"presentation", "none"}
            if not is_decorative and "alt" not in attr_map:
                self._all_missing_alt_lines.append(line)
                if self._main_depth > 0:
                    self.missing_alt_lines.append(line)

        classes = set((attr_map.get("class") or "").split())
        if "quarto-unresolved-ref" in classes:
            self.unresolved_ref_lines.append(line)
        if "cell-output-error" in classes:
            self.notebook_error_lines.append(line)

    def handle_endtag(self, tag: str) -> None:
        self._flush_text()
        if tag == "title":
            self.in_title = False
        if tag == "main" and self._main_depth > 0:
            self._main_depth -= 1
        if tag in SKIP_TEXT_TAGS and self._skip_text_depth > 0:
            self._skip_text_depth -= 1

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)
        if self._skip_text_depth == 0 and (self._main_depth > 0 or not self._has_main):
            if not self._text_buf:
                self._text_buf_line, _ = self.getpos()
            self._text_buf.append(data)

    def close(self) -> None:
        super().close()
        self._flush_text()

    def missing_alts(self) -> tuple[int, ...]:
        if self._has_main:
            return tuple(self.missing_alt_lines)
        return tuple(self._all_missing_alt_lines)


def parse_html_file(path: Path) -> ParsedPage:
    """Parse one HTML file into a :class:`ParsedPage`."""
    parser = _PageParser()
    parser.feed(path.read_text(encoding="utf-8", errors="replace"))
    parser.close()
    return ParsedPage(
        path=path,
        title="".join(parser.title_parts).strip(),
        ids=frozenset(parser.ids),
        refs=tuple(parser.refs),
        missing_alt_lines=parser.missing_alts(),
        unresolved_ref_lines=tuple(parser.unresolved_ref_lines),
        notebook_error_lines=tuple(parser.notebook_error_lines),
        leaked_shortcode_lines=tuple(parser.leaked_shortcode_lines),
    )


def _is_external_or_empty(raw_value: str) -> bool:
    value = raw_value.strip()
    if not value or value == "#" or value.startswith("//"):
        return True
    parsed = urlsplit(value)
    return parsed.scheme.lower() in EXTERNAL_SCHEMES


def _discover_html_files(site_dir: Path) -> list[Path]:
    html_files: list[Path] = []
    for path in sorted(site_dir.rglob("*.html")):
        rel_parts = path.relative_to(site_dir).parts
        if "site_libs" in rel_parts:
            continue
        html_files.append(path)
    return html_files


def validate_site(
    site_dir: Path,
    *,
    check_alt_text: bool = True,
    max_workers: int | None = None,
) -> SiteCheckResult:
    """Validate all rendered HTML pages inside ``site_dir``."""
    start = time.perf_counter()
    site_root = site_dir.resolve()
    html_files = _discover_html_files(site_root)

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        parsed_pages = list(pool.map(parse_html_file, html_files))

    pages_by_path: dict[Path, ParsedPage] = {
        page.path.resolve(): page for page in parsed_pages
    }

    issues: list[SiteIssue] = []
    links_checked = 0
    assets_checked = 0

    if not (site_root / "index.html").is_file():
        issues.append(
            SiteIssue(
                path=site_root / "index.html",
                line=1,
                rule="missing-index",
                message="Rendered site is missing root index.html",
            )
        )

    for page in parsed_pages:
        if not page.title:
            issues.append(
                SiteIssue(
                    path=page.path,
                    line=1,
                    rule="missing-title",
                    message="HTML page is missing a non-empty <title> element",
                )
            )

        if check_alt_text:
            for line in page.missing_alt_lines:
                issues.append(
                    SiteIssue(
                        path=page.path,
                        line=line,
                        rule="missing-alt",
                        message="<img> element is missing an alt attribute",
                    )
                )

        for line in page.unresolved_ref_lines:
            issues.append(
                SiteIssue(
                    path=page.path,
                    line=line,
                    rule="unresolved-ref",
                    message="Unresolved Quarto cross-reference (quarto-unresolved-ref)",
                )
            )

        for line in page.notebook_error_lines:
            issues.append(
                SiteIssue(
                    path=page.path,
                    line=line,
                    rule="notebook-error",
                    message=(
                        "Notebook error output (cell-output-error) rendered in page"
                    ),
                )
            )

        for line in page.leaked_shortcode_lines:
            issues.append(
                SiteIssue(
                    path=page.path,
                    line=line,
                    rule="leaked-shortcode",
                    message="Unrendered Quarto shortcode ({{< ... >}}) found in text",
                )
            )

        for ref in page.refs:
            if _is_external_or_empty(ref.value):
                continue

            is_link = ref.tag == "a"
            if is_link:
                links_checked += 1
            else:
                assets_checked += 1

            parts = urlsplit(ref.value.strip())
            decoded_path = unquote(parts.path)
            decoded_fragment = unquote(parts.fragment)

            if not decoded_path:
                if decoded_fragment and decoded_fragment not in page.ids:
                    issues.append(
                        SiteIssue(
                            path=page.path,
                            line=ref.line,
                            rule="broken-anchor",
                            message=f"Anchor '#{decoded_fragment}' not found on page",
                        )
                    )
                continue

            if decoded_path.startswith("/"):
                candidate = (site_root / decoded_path.lstrip("/")).resolve()
            else:
                candidate = (page.path.parent / decoded_path).resolve()

            if not candidate.is_relative_to(site_root):
                issues.append(
                    SiteIssue(
                        path=page.path,
                        line=ref.line,
                        rule="broken-link" if is_link else "missing-asset",
                        message=f"Reference '{ref.value}' escapes the site root",
                    )
                )
                continue

            if candidate.is_dir():
                candidate = candidate / "index.html"

            if not candidate.is_file():
                issues.append(
                    SiteIssue(
                        path=page.path,
                        line=ref.line,
                        rule="broken-link" if is_link else "missing-asset",
                        message=f"Target '{ref.value}' does not exist in built site",
                    )
                )
                continue

            if decoded_fragment:
                target_page = pages_by_path.get(candidate)
                if target_page is not None and decoded_fragment not in target_page.ids:
                    issues.append(
                        SiteIssue(
                            path=page.path,
                            line=ref.line,
                            rule="broken-anchor",
                            message=(
                                f"Anchor '#{decoded_fragment}' not found in "
                                f"'{candidate.relative_to(site_root)}'"
                            ),
                        )
                    )

    issues.sort(key=lambda item: (str(item.path), item.line, item.rule, item.message))
    elapsed = time.perf_counter() - start
    return SiteCheckResult(
        pages_checked=len(parsed_pages),
        links_checked=links_checked,
        assets_checked=assets_checked,
        elapsed_seconds=elapsed,
        issues=tuple(issues),
    )


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for built-site integrity checks."""
    parser = argparse.ArgumentParser(
        description=(
            "Validate internal links, anchors, assets, and HTML in a Quarto site."
        )
    )
    parser.add_argument(
        "site_dir",
        nargs="?",
        default="website/_site",
        help="Path to the rendered Quarto output directory (default: website/_site)",
    )
    parser.add_argument(
        "--allow-missing-alt",
        action="store_true",
        help="Skip checks for missing alt attributes on <img> elements",
    )
    parser.add_argument(
        "--max-workers",
        type=int,
        default=None,
        help="Maximum worker threads used for HTML parsing",
    )
    args = parser.parse_args(argv)

    site_dir = Path(args.site_dir).resolve()
    if not site_dir.is_dir():
        print(f"error: site directory does not exist: {site_dir}", file=sys.stderr)
        return 2

    result = validate_site(
        site_dir,
        check_alt_text=not args.allow_missing_alt,
        max_workers=args.max_workers,
    )

    if result.pages_checked == 0:
        print(f"error: no HTML files found under {site_dir}", file=sys.stderr)
        return 2

    for issue in result.issues:
        print(issue.format(site_dir), file=sys.stderr)

    print(
        f"Checked {result.pages_checked} pages, {result.links_checked} internal links, "
        f"{result.assets_checked} local assets in {result.elapsed_seconds:.2f}s — "
        f"{len(result.issues)} error(s)."
    )
    return 1 if result.issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
