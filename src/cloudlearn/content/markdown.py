"""Markdown rendering for lessons, lab instructions and review items.

Lessons can contain special fenced blocks:

- ```question / ```card / ```reflect  -> interactive blocks (YAML inside)
- ```mermaid                          -> diagrams rendered in the browser
- :::tip / :::note / :::warning / :::danger / :::exam / :::info / :::example  -> callouts

Interactive blocks are rendered as placeholders (``<div data-cl-block=...>``) that the web
layer replaces with the right template, so this module does not depend on the UI.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import yaml
from markdown_it import MarkdownIt
from mdit_py_plugins.anchors import anchors_plugin
from mdit_py_plugins.container import container_plugin
from mdit_py_plugins.deflist import deflist_plugin
from mdit_py_plugins.footnote import footnote_plugin
from mdit_py_plugins.tasklists import tasklists_plugin
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

BLOCK_KINDS = ("question", "card", "reflect")
FRONTMATTER_RE = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)

CALLOUTS: dict[str, tuple[str, str]] = {
    "note": ("Note", "ℹ️"),
    "info": ("Info", "ℹ️"),
    "tip": ("Tip", "💡"),
    "warning": ("Warning", "⚠️"),
    "danger": ("Danger", "⛔"),
    "exam": ("Exam tip", "🎯"),
    "example": ("Example", "🧪"),
}

LANG_LABELS = {
    "hcl": "HCL", "terraform": "Terraform", "tf": "Terraform", "sh": "Shell", "shell": "Shell", "bash": "Bash",
    "console": "Console", "json": "JSON", "yaml": "YAML", "yml": "YAML", "toml": "TOML", "ini": "INI", "xml": "XML",
    "html": "HTML", "css": "CSS", "sql": "SQL", "python": "Python", "py": "Python", "javascript": "JavaScript",
    "js": "JavaScript", "typescript": "TypeScript", "ts": "TypeScript", "go": "Go", "dockerfile": "Dockerfile",
    "powershell": "PowerShell", "text": "Text",
}


@dataclass
class RawBlock:
    kind: str
    data: dict[str, Any] | None
    error: str | None
    line: int


@dataclass
class Rendered:
    html: str
    toc: list[tuple[str, str]]  # (anchor id, heading text) for h2 headings


def split_front_matter(text: str) -> tuple[dict[str, Any], str]:
    match = FRONTMATTER_RE.match(text)
    if not match:
        return {}, text
    data = yaml.safe_load(match.group(1)) or {}
    if not isinstance(data, dict):
        raise ValueError("front matter must be a YAML mapping")
    return data, text[match.end() :]


def _highlight(code: str, lang: str) -> str:
    try:
        lexer = get_lexer_by_name(lang or "text", stripall=False)
    except ClassNotFound:
        return html.escape(code)
    return highlight(code, lexer, HtmlFormatter(nowrap=True))


def _render_fence(self, tokens, idx, options, env) -> str:  # noqa: ANN001 - markdown-it signature
    token = tokens[idx]
    info = token.info.strip()
    lang = info.split()[0] if info else ""
    if lang in BLOCK_KINDS:
        block_ids: Iterator[str | None] | None = env.get("block_ids")
        block_id = next(block_ids, None) if block_ids is not None else None
        if block_id is None:
            return (
                f'<div class="callout callout-danger"><div class="callout-title">⛔ Invalid {lang} block</div>'
                f'<div class="callout-body"><pre>{html.escape(token.content)}</pre></div></div>'
            )
        return f'<div data-cl-block="{lang}" data-cl-id="{html.escape(block_id)}"></div>\n'
    if lang == "mermaid":
        return f'<pre class="mermaid">{html.escape(token.content)}</pre>\n'
    label = LANG_LABELS.get(lang, lang.capitalize() if lang else "Text")
    code = _highlight(token.content, lang)
    return (
        '<div class="code-block">'
        f'<div class="code-head"><span>{html.escape(label)}</span>'
        '<button type="button" class="copy-btn" data-copy>Copy</button></div>'
        f'<pre class="highlight"><code>{code}</code></pre></div>\n'
    )


def _callout_renderer(name: str):
    default_title, icon = CALLOUTS[name]

    def render(self, tokens, idx, options, env) -> str:  # noqa: ANN001
        token = tokens[idx]
        if token.nesting == 1:
            title = token.info.strip()[len(name) :].strip() or default_title
            return (
                f'<aside class="callout callout-{name}">'
                f'<div class="callout-title">{icon} {html.escape(title)}</div><div class="callout-body">\n'
            )
        return "</div></aside>\n"

    return render


def _render_link_open(self, tokens, idx, options, env) -> str:  # noqa: ANN001
    token = tokens[idx]
    href = token.attrGet("href") or ""
    if href.startswith(("http://", "https://")):
        token.attrSet("target", "_blank")
        token.attrSet("rel", "noopener noreferrer")
    return self.renderToken(tokens, idx, options, env)


def _render_image(self, tokens, idx, options, env) -> str:  # noqa: ANN001
    token = tokens[idx]
    src = token.attrGet("src") or ""
    base = env.get("asset_base")
    if base and src and not re.match(r"^([a-z]+:|/|#)", src):
        token.attrSet("src", f"{base.rstrip('/')}/{src}")
    token.attrSet("loading", "lazy")
    alt = self.renderInlineAsText(token.children or [], options, env)
    attrs = "".join(f' {k}="{html.escape(str(v))}"' for k, v in token.attrs.items() if k != "alt")
    return f'<img alt="{html.escape(alt)}"{attrs}>'


@lru_cache(maxsize=1)
def _markdown() -> MarkdownIt:
    md = (
        MarkdownIt("commonmark", {"html": True, "typographer": True})
        .enable(["table", "strikethrough"])
        .use(anchors_plugin, min_level=2, max_level=3)
        .use(tasklists_plugin)
        .use(deflist_plugin)
        .use(footnote_plugin)
    )
    for name in CALLOUTS:
        md.use(container_plugin, name=name, render=_callout_renderer(name))
    md.add_render_rule("fence", _render_fence)
    md.add_render_rule("link_open", _render_link_open)
    md.add_render_rule("image", _render_image)
    return md


def extract_blocks(body: str) -> list[RawBlock]:
    """Find interactive fenced blocks in document order, parsing their YAML."""
    blocks: list[RawBlock] = []
    for token in _markdown().parse(body):
        if token.type != "fence":
            continue
        info = token.info.strip()
        kind = info.split()[0] if info else ""
        if kind not in BLOCK_KINDS:
            continue
        line = (token.map[0] + 1) if token.map else 0
        try:
            data = yaml.safe_load(token.content) or {}
            if not isinstance(data, dict):
                raise ValueError("block content must be a YAML mapping")
            blocks.append(RawBlock(kind, data, None, line))
        except (yaml.YAMLError, ValueError) as exc:
            blocks.append(RawBlock(kind, None, str(exc).splitlines()[0], line))
    return blocks


def render_document(body: str, block_ids: list[str | None] | None = None, asset_base: str = "") -> Rendered:
    """Render a lesson or lab README. ``block_ids`` lines up with :func:`extract_blocks`."""
    md = _markdown()
    env: dict[str, Any] = {"block_ids": iter(block_ids or []), "asset_base": asset_base}
    tokens = md.parse(body, env)
    toc: list[tuple[str, str]] = []
    for i, token in enumerate(tokens):
        if token.type == "heading_open" and token.tag == "h2":
            inline = tokens[i + 1]
            toc.append((token.attrGet("id") or "", inline.content))
    return Rendered(md.renderer.render(tokens, md.options, env), toc)


def render_markdown(text: str, inline: bool = False) -> str:
    """Render a short snippet (question prompts, choices, card faces, explanations)."""
    if not text:
        return ""
    md = _markdown()
    env: dict[str, Any] = {"block_ids": iter([])}
    if inline:
        return md.renderInline(text, env)
    return md.render(text, env)


@lru_cache(maxsize=1)
def pygments_css() -> str:
    """Syntax highlighting colours for both themes, including "System" (no data-theme attribute).

    Only token colours: code blocks take their background from the app's theme.
    """

    def tokens(style: str, scope: str) -> str:
        return "\n".join(HtmlFormatter(style=style).get_token_style_defs(f"{scope} .highlight"))

    light, dark = "friendly", "github-dark"
    return "\n".join(
        [
            tokens(light, ':root[data-theme="light"]'),
            tokens(dark, ':root[data-theme="dark"]'),
            "@media (prefers-color-scheme: light) {",
            tokens(light, ":root:not([data-theme])"),
            "}",
            "@media (prefers-color-scheme: dark) {",
            tokens(dark, ":root:not([data-theme])"),
            "}",
            "",
        ]
    )
