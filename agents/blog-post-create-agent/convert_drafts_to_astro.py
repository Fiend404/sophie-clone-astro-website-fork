# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "pyyaml>=6.0",
#   "markdown-it-py>=3.0",
#   "beautifulsoup4>=4.12",
#   "lxml>=4.9",
#   "pillow>=10.0",
#   "curl_cffi>=0.7",
# ]
# ///
"""
convert_drafts_to_astro.py
==========================

Convert every draft/*.md file (frontmatter + body) into the two artifacts the
Astro site expects:

  1. src/data/articles/{slug}.json       -- article metadata card
  2. src/data/bodies/general/{slug}.html -- PRE-RENDERED body HTML
                                              (chart directives already
                                               expanded to styled divs,
                                               image directives already
                                               replaced with <img> tags)

Optionally, can also:
  * Generate hero images for every :::image block using Google Nano Banana 2
    (gemini-3.1-flash-image-preview on OpenRouter), injecting design-style.md
    and reference images as style anchors.
  * Composite the Sophiie watermark (PNG rasterised from brand.svg) onto
    generated images.
  * Deploy images from exports/{slug}/ to public/images/articles/{slug}/.

Usage:
  # Dry run — preview every conversion
  uv run convert_drafts_to_astro.py --src draft --dry-run

  # Real write to Astro data dirs
  uv run convert_drafts_to_astro.py --src draft --overwrite

  # Full pipeline: generate images, watermark, deploy, then convert
  uv run convert_drafts_to_astro.py --src draft --overwrite \\
      --generate-images --deploy-images \\
      --only ai-virtual-receptionist-the-complete-guide
"""

from __future__ import annotations

import argparse
import base64
import concurrent.futures
import html as htmllib
import io
import json
import os
import re
import shutil
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml  # pyyaml
from bs4 import BeautifulSoup, NavigableString, Tag
from markdown_it import MarkdownIt
from PIL import Image
from curl_cffi import requests


# ==========================================================================
# Tailwind class spec (matches src/data/bodies/general/free-invoice-templates-contractors.html)
# ==========================================================================

CLS_P_DEFAULT = "text-base text-[#4b5563] leading-7 mb-4"
CLS_P_LEAD    = "text-base text-[#4b5563] leading-7 mb-8"
CLS_P_LAST    = "text-base text-[#4b5563] leading-7 mb-0"
CLS_H2        = "text-[30px] font-bold text-[#101828] leading-[36px] mb-4"
CLS_H3        = "text-[22px] font-semibold text-[#101828] leading-[28px] mb-3 mt-6"
CLS_UL        = "list-disc pl-6 space-y-2 text-base text-[#4b5563] leading-7 mb-4"
CLS_OL        = "list-decimal pl-6 space-y-2 text-base text-[#4b5563] leading-7 mb-4"
CLS_IMG       = "w-full rounded-xl mb-6"
CLS_SECTION   = "mb-10"

STYLED_TABLE_CSS = """<style>
.styled-table { width: 100%; border-collapse: separate; border-spacing: 0; border: 1px solid #e5e7eb; border-radius: 12px; overflow: hidden; margin-bottom: 24px; font-size: 0.9em; }
.styled-table th { background: #f8fafc; color: #101828; font-weight: 600; padding: 14px 20px; text-align: left; border-bottom: 2px solid #e5e7eb; }
.styled-table td { padding: 14px 20px; color: #4b5563; border-bottom: 1px solid #f1f5f9; transition: background 0.15s ease; }
.styled-table tr:last-child td { border-bottom: none; }
.styled-table tbody tr:hover td { background: #f0f7ff; }
.styled-table tbody tr:hover td:first-child { color: #36a5e1; font-weight: 600; }
</style>"""


# ==========================================================================
# Frontmatter + TOC
# ==========================================================================

FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.DOTALL)
H2_RE = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)


def split_frontmatter(md: str) -> tuple[dict, str]:
    m = FRONTMATTER_RE.match(md)
    if not m:
        raise ValueError("no frontmatter fence '---' at top of file")
    fm = yaml.safe_load(m.group(1)) or {}
    return fm, md[m.end():]


def slugify_heading(text: str) -> str:
    s = text.strip().lower()
    s = re.sub(r"[^\w\s-]", "", s)
    s = re.sub(r"[\s_]+", "-", s).strip("-")
    s = re.sub(r"-{2,}", "-", s)
    return s


def extract_toc(body: str) -> list[dict]:
    entries = []
    seen: set[str] = set()
    for m in H2_RE.finditer(body):
        text = m.group(1).strip()
        anchor = base = slugify_heading(text)
        n = 2
        while anchor in seen:
            anchor = f"{base}-{n}"
            n += 1
        seen.add(anchor)
        entries.append({"text": text, "id": anchor})
    return entries


# ==========================================================================
# Chart directive -> inline styled HTML
# ==========================================================================

CHART_STYLE_BLOCK = (
    "<style>\n"
    ".chart-row { padding: 10px 12px; border-radius: 10px; transition: background 0.2s ease; }\n"
    ".chart-row:hover { background: #f0f7ff; }\n"
    ".chart-row:hover .chart-label { color: #101828; }\n"
    ".chart-row:hover .chart-pct { transform: scale(1.1); }\n"
    ".chart-bar-fill { transition: filter 0.2s ease; }\n"
    ".chart-row:hover .chart-bar-fill { filter: brightness(1.1); }\n"
    ".chart-pct { transition: transform 0.2s ease; display: inline-block; }\n"
    "</style>"
)

ICON_BARS = (
    '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#36a5e1"'
    ' stroke-width="2"><path d="M12 20V10M18 20V4M6 20v-4"/></svg>'
)
ICON_CLOCK = (
    '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#36a5e1"'
    ' stroke-width="2"><circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/></svg>'
)

GRAD_BLUE   = "linear-gradient(90deg, #36a5e1, #2b84b4)"
GRAD_ORANGE = "linear-gradient(90deg, #f59e0b, #d97706)"
GRAD_LIGHT  = "linear-gradient(90deg, #9adcff, #7ccef5)"


def _infer_unit(title: str, pct_mode: bool) -> str | None:
    if pct_mode:
        return None
    t = title.lower()
    if "min" in t and ("week" in t or "wk" in t or "time" in t): return "min/wk"
    if "hour" in t: return "hrs"
    if any(k in t for k in ("cost", "revenue", "savings", "$", "aud", "usd")): return "$"
    if "month" in t and "year" not in t: return "/mo"
    if "/hr" in t or "per hour" in t: return "/hr"
    if "day" in t: return "days"
    if "%" in t or "rate" in t or "percent" in t: return "%"
    return None


def _format_value(val: float, unit: str | None, pct_mode: bool) -> str:
    if pct_mode or unit == "%":
        return f"{int(round(val))}%"
    if unit == "$":
        return f"${int(round(val)):,}"
    if unit == "/mo":
        return f"${int(round(val)):,}/mo"
    if unit == "min/wk":
        v = int(round(val))
        return f"{v} min/wk" if v else "0 min"
    if unit == "hrs":
        return f"{val:g} hrs"
    if unit == "days":
        return f"{int(round(val))} days"
    if unit == "/hr":
        return f"{int(round(val))}/hr"
    return f"{int(round(val))}" if float(val).is_integer() else f"{val:g}"


def render_chart_block(directive: str) -> str:
    """Render a :::chart name ... ::: directive as an inline-styled <div> block."""
    m = re.match(r":::chart\s+(\S+)\s*\n(.*?)\n:::", directive, re.DOTALL)
    if not m:
        return directive
    _name = m.group(1)
    lines = [ln for ln in m.group(2).splitlines() if ln.strip()]
    if len(lines) < 2:
        return directive
    title = lines[0]
    rows: list[tuple[str, list[float]]] = []
    for line in lines[1:]:
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 2:
            continue
        vals: list[float] = []
        for v in parts[1:]:
            try:
                vals.append(float(v))
            except ValueError:
                vals.append(0.0)
        rows.append((parts[0], vals))

    n_series = max((len(v) for _, v in rows), default=0)
    all_vals = [v for _, vs in rows for v in vs]
    mx = max(all_vals) if all_vals else 1
    pct_mode = n_series == 1 and all(0 <= v <= 100 for v in all_vals)
    unit = _infer_unit(title, pct_mode)

    out: list[str] = [CHART_STYLE_BLOCK]
    out.append(
        '<div style="max-width: 680px; margin: 2em 0; background: #f8fafc;'
        ' border: 1px solid #e5e7eb; border-radius: 16px; padding: 28px 32px;">'
    )
    icon = ICON_CLOCK if ("time" in title.lower() or "weekly" in title.lower()) else ICON_BARS
    header_mb = "8px" if n_series == 2 else "20px"
    out.append(
        f'<div style="display: flex; align-items: center; gap: 10px; margin-bottom: {header_mb};">'
        f'    {icon}'
        f'    <span style="font-size: 1em; font-weight: 700; color: #101828;">{htmllib.escape(title)}</span>'
        '</div>'
    )

    if n_series == 2:
        out.append(
            '<div style="display: flex; gap: 16px; font-size: 0.8em; color: #4b5563; margin-bottom: 20px;">'
            '    <span style="display: flex; align-items: center; gap: 6px;"><span style="width: 12px; height: 12px; background: #9adcff; border-radius: 4px; display: inline-block;"></span> Series A</span>'
            '    <span style="display: flex; align-items: center; gap: 6px;"><span style="width: 12px; height: 12px; background: #36a5e1; border-radius: 4px; display: inline-block;"></span> Series B</span>'
            '</div>'
        )

    out.append('<div style="display: flex; flex-direction: column; gap: 4px;">')

    single_vals = [vs[0] for _, vs in rows] if n_series == 1 else []
    low_idx = (
        single_vals.index(min(single_vals))
        if single_vals and len(set(single_vals)) > 1
        else -1
    )

    for i, (label, vs) in enumerate(rows):
        out.append('    <div class="chart-row">')
        if n_series == 1:
            v = vs[0]
            w = v if pct_mode else (v / mx * 100 if mx else 0)
            w = max(0, min(100, w))
            grad = GRAD_ORANGE if i == low_idx else GRAD_BLUE
            pct_col = "#f59e0b" if i == low_idx else "#36a5e1"
            val_txt = _format_value(v, unit, pct_mode)
            out.append(
                '        <div style="display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 6px;">'
                f'            <span class="chart-label" style="font-size: 0.85em; font-weight: 500; color: #182230;">{htmllib.escape(label)}</span>'
                f'            <span class="chart-pct" style="font-size: 0.85em; font-weight: 700; color: {pct_col};">{htmllib.escape(val_txt)}</span>'
                '        </div>'
                '        <div style="background: #e5e7eb; border-radius: 8px; height: 12px; overflow: hidden;">'
                f'            <div class="chart-bar-fill" style="width: {w:.0f}%; background: {grad}; border-radius: 8px; height: 100%;"></div>'
                '        </div>'
            )
        else:
            v1 = vs[0] if len(vs) > 0 else 0
            v2 = vs[1] if len(vs) > 1 else 0
            w1 = max(0, min(100, v1 / mx * 100 if mx else 0))
            w2 = max(0, min(100, v2 / mx * 100 if mx else 0))
            vt1 = _format_value(v1, unit, pct_mode)
            vt2 = _format_value(v2, unit, pct_mode)
            out.append(
                '        <div style="display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 6px;">'
                f'            <span class="chart-label" style="font-size: 0.85em; font-weight: 500; color: #182230;">{htmllib.escape(label)}</span>'
                '        </div>'
                '        <div style="display: flex; gap: 8px; align-items: center; margin-bottom: 4px;">'
                '            <div style="flex: 1; background: #e5e7eb; border-radius: 8px; height: 12px; overflow: hidden;">'
                f'                <div class="chart-bar-fill" style="width: {w1:.0f}%; background: {GRAD_LIGHT}; border-radius: 8px; height: 100%;"></div>'
                '            </div>'
                f'            <span class="chart-pct" style="min-width: 72px; font-size: 0.8em; font-weight: 600; color: #f59e0b; text-align: right;">{htmllib.escape(vt1)}</span>'
                '        </div>'
                '        <div style="display: flex; gap: 8px; align-items: center;">'
                '            <div style="flex: 1; background: #e5e7eb; border-radius: 8px; height: 12px; overflow: hidden;">'
                f'                <div class="chart-bar-fill" style="width: {w2:.0f}%; background: {GRAD_BLUE}; border-radius: 8px; height: 100%;"></div>'
                '            </div>'
                f'            <span class="chart-pct" style="min-width: 72px; font-size: 0.8em; font-weight: 600; color: #36a5e1; text-align: right;">{htmllib.escape(vt2)}</span>'
                '        </div>'
            )
        out.append('    </div>')

    out.append('</div>')

    if pct_mode:
        out.append(
            '<div style="margin-top: 16px; padding-top: 12px; border-top: 1px solid #e5e7eb;'
            ' display: flex; justify-content: space-between; font-size: 0.75em; color: #9ca3af;">'
            '    <span>0%</span><span>25%</span><span>50%</span><span>75%</span><span>100%</span>'
            '</div>'
        )
    elif n_series == 2:
        s1 = sum(vs[0] for _, vs in rows if vs)
        s2 = sum(vs[1] for _, vs in rows if len(vs) >= 2)
        footer_label = "Total saved" if unit in ("$", "min/wk", "hrs") else "Total improvement"
        out.append(
            '<div style="margin-top: 16px; padding-top: 12px; border-top: 1px solid #e5e7eb;'
            ' display: flex; justify-content: space-between; align-items: center;">'
            f'    <span style="font-size: 0.8em; font-weight: 600; color: #182230;">{footer_label}:</span>'
            f'    <span style="font-size: 0.9em; font-weight: 700; color: #36a5e1;">{htmllib.escape(_format_value(abs(s1 - s2), unit, False))}</span>'
            '</div>'
        )

    out.append('</div>')
    return "\n".join(out)


# ==========================================================================
# Image directive -> <p><img></p>
# ==========================================================================

IMAGE_BLOCK_RE = re.compile(r":::image\s+(\S+)\s*\n(.*?)\n:::", re.DOTALL)
CHART_BLOCK_RE = re.compile(r":::chart\s+\S+\s*\n.*?\n:::", re.DOTALL)


@dataclass
class ImageBlock:
    section: str                # e.g. "section-1"
    prompt: str
    alt: str
    size: str                   # e.g. "1200x630"
    match_span: tuple[int, int] # start, end in the original markdown


def parse_image_blocks(md: str) -> list[ImageBlock]:
    blocks: list[ImageBlock] = []
    for m in IMAGE_BLOCK_RE.finditer(md):
        lines = m.group(2).strip().splitlines()
        alt = ""
        size = "1200x630"
        prompt_lines: list[str] = []
        for line in lines:
            if line.strip().startswith("alt:"):
                alt = line.split(":", 1)[1].strip()
            elif line.strip().startswith("size:"):
                size = line.split(":", 1)[1].strip()
            else:
                prompt_lines.append(line.strip())
        prompt = " ".join(p for p in prompt_lines if p)
        blocks.append(ImageBlock(
            section=m.group(1), prompt=prompt, alt=alt,
            size=size, match_span=m.span(),
        ))
    return blocks


def image_to_html(block: ImageBlock, slug: str, image_ext: str = "jpg") -> str:
    src = f"/images/articles/{slug}/{block.section}.{image_ext}"
    alt = htmllib.escape(block.alt or f"{slug} illustration")
    return (
        f'<p class="{CLS_P_DEFAULT}"><img class="{CLS_IMG}" src="{src}"'
        f' alt="{alt}" loading="lazy"></p>'
    )


# ==========================================================================
# Markdown -> HTML (with Tailwind post-processing)
# ==========================================================================

_CHART_PH = "zzSOPHIIEDIRECTIVEzzCHARTzz{}zz"
_IMAGE_PH = "zzSOPHIIEDIRECTIVEzzIMAGEzz{}zz"


def render_body_html(body: str, slug: str, image_ext: str = "jpg") -> str:
    """Convert article markdown body to the pre-rendered HTML shape Astro consumes."""
    # 1. Extract directives into placeholders (markdown-it can't parse :::foo)
    directive_html: dict[str, str] = {}

    def _stash_chart(m: re.Match) -> str:
        key = f"chart{len(directive_html)}"
        directive_html[_CHART_PH.format(key)] = render_chart_block(m.group(0))
        return _CHART_PH.format(key)

    body = CHART_BLOCK_RE.sub(_stash_chart, body)

    img_blocks_ordered: list[ImageBlock] = []
    def _stash_image(m: re.Match) -> str:
        ib_lines = m.group(2).strip().splitlines()
        alt = ""
        size = "1200x630"
        prompt_lines: list[str] = []
        for line in ib_lines:
            if line.strip().startswith("alt:"):   alt = line.split(":", 1)[1].strip()
            elif line.strip().startswith("size:"): size = line.split(":", 1)[1].strip()
            else:                                  prompt_lines.append(line.strip())
        ib = ImageBlock(
            section=m.group(1),
            prompt=" ".join(p for p in prompt_lines if p),
            alt=alt, size=size, match_span=(0, 0),
        )
        img_blocks_ordered.append(ib)
        key = f"img{len(img_blocks_ordered)-1}"
        directive_html[_IMAGE_PH.format(key)] = image_to_html(ib, slug, image_ext)
        return _IMAGE_PH.format(key)

    body = IMAGE_BLOCK_RE.sub(_stash_image, body)

    # 2. Markdown -> HTML via markdown-it (commonmark + tables)
    md_renderer = MarkdownIt("commonmark", {"html": False}).enable("table")
    raw_html = md_renderer.render(body)

    # 3. Restore directive HTML (do this before bs4 so placeholders survive bs4)
    for ph, html in directive_html.items():
        raw_html = raw_html.replace(f"<p>{ph}</p>", html).replace(ph, html)

    # 4. Post-process with bs4: add Tailwind classes, wrap h2-sections
    soup = BeautifulSoup(raw_html, "lxml")
    body_node = soup.body if soup.body else soup

    # add classes to standard elements
    for p in body_node.find_all("p", recursive=True):
        # Skip paragraphs that are directive wrappers already (image placeholder became a <p> replaced earlier)
        if p.get("class"):
            continue
        p["class"] = CLS_P_DEFAULT.split()

    for h2 in body_node.find_all("h2"):
        h2["class"] = CLS_H2.split()

    for h3 in body_node.find_all("h3"):
        h3["class"] = CLS_H3.split()

    for ul in body_node.find_all("ul"):
        ul["class"] = CLS_UL.split()

    for ol in body_node.find_all("ol"):
        ol["class"] = CLS_OL.split()

    # tables: add styled-table class and inject CSS once
    tables = body_node.find_all("table")
    if tables:
        # inject CSS block as the first child before first table
        css_frag = BeautifulSoup(STYLED_TABLE_CSS, "lxml")
        # take the <style> element out of the parsed fragment
        style_tag = css_frag.find("style")
        tables[0].insert_before(style_tag)
        for t in tables:
            t["class"] = ["styled-table"]

    # 5. Wrap each <h2> + following siblings into <div id="..." class="mb-10">...</div>
    #    Leading content before the first <h2> becomes an mb-8 lead paragraph block.
    #
    # Strategy: walk top-level children of body_node; whenever we hit <h2>, start a new section.

    top_children = [c for c in body_node.children if not (isinstance(c, NavigableString) and not c.strip())]
    new_body = soup.new_tag("body")  # temporary wrapper

    lead_done = False
    current_section: Tag | None = None

    def close_section():
        nonlocal current_section
        if current_section is None:
            return
        # set last <p> in section to mb-0
        paragraphs_in_section = current_section.find_all("p", recursive=False)
        if paragraphs_in_section:
            last = paragraphs_in_section[-1]
            if "class" in last.attrs and CLS_P_DEFAULT.split()[-1] in last["class"]:
                # change last "mb-4" to "mb-0"
                last["class"] = CLS_P_LAST.split()
        new_body.append(current_section)
        current_section = None

    for child in list(top_children):
        if isinstance(child, Tag) and child.name == "h2":
            close_section()
            section_id = slugify_heading(child.get_text(strip=True))
            current_section = soup.new_tag("div", id=section_id)
            current_section["class"] = [CLS_SECTION]
            current_section.append(child.extract())
        else:
            if current_section is None:
                # lead content before first h2 — set first p to mb-8
                if not lead_done and isinstance(child, Tag) and child.name == "p":
                    child["class"] = CLS_P_LEAD.split()
                    lead_done = True
                new_body.append(child.extract() if isinstance(child, Tag) else NavigableString(str(child)))
            else:
                current_section.append(child.extract() if isinstance(child, Tag) else NavigableString(str(child)))

    close_section()

    # Render output: new_body children, no wrapping <body> tag
    out_html = "".join(str(c) for c in new_body.children)
    return out_html


# ==========================================================================
# Image generation via OpenRouter (Gemini 3.1 Flash Image Preview / Nano Banana 2)
# ==========================================================================

NANO_BANANA_MODEL = "google/gemini-3.1-flash-image-preview"
OPENROUTER_URL    = "https://openrouter.ai/api/v1/chat/completions"


def _load_b64(path: Path) -> str:
    mime = "image/jpeg" if path.suffix.lower() in (".jpg", ".jpeg") else "image/png"
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()


def generate_image(
    prompt_text: str,
    *,
    style_guide: str,
    ref_image_paths: list[Path],
    api_key: str,
    timeout: int = 180,
) -> tuple[bytes, str] | tuple[None, str]:
    """Generate one image via Nano Banana 2. Returns (bytes, ext) on success, (None, error) on failure."""
    content: list[dict[str, Any]] = [{
        "type": "text",
        "text": (
            "You generate article hero images for the Sophiie website. "
            "You MUST match the visual language defined in the style guide below AND in the attached reference images. "
            "The output MUST be a clean illustration in that semi-3D pale-blue vector style — "
            "NO photography, NO text, NO watermark, NO logo, NO brand marks, NO readable copy.\n\n"
            "Style guide:\n\n" + style_guide
        ),
    }]
    for i, rp in enumerate(ref_image_paths, 1):
        content.append({"type": "text", "text": f"Reference image {i} (style target):"})
        content.append({"type": "image_url", "image_url": {"url": _load_b64(rp)}})
    content.append({
        "type": "text",
        "text": (
            "Now generate the next hero illustration. Re-interpret the subject below AS A SEMI-3D "
            "VECTOR ILLUSTRATION matching the references (ignore any mention of photography, "
            "photorealism, candid, etc. in the subject). Aspect ratio 16:9. Absolutely no text or branding.\n\n"
            f"Subject: {prompt_text}"
        ),
    })

    payload = {
        "model": NANO_BANANA_MODEL,
        "messages": [{"role": "user", "content": content}],
        "modalities": ["image", "text"],
    }

    r = requests.post(
        OPENROUTER_URL,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        data=json.dumps(payload),
        impersonate="chrome",
        timeout=timeout,
    )
    if r.status_code != 200:
        return None, f"HTTP {r.status_code}: {r.text[:300]}"
    resp = r.json()
    if "error" in resp:
        return None, f"API error: {str(resp['error'])[:300]}"
    images = (resp.get("choices", [{}])[0].get("message") or {}).get("images") or []
    if not images:
        return None, "no images in response"
    url = images[0]["image_url"]["url"]
    header, b64 = url.split(",", 1)
    ext = "png" if "png" in header else "jpg"
    return base64.b64decode(b64), ext


def apply_watermark(img_path: Path, logo_path: Path, out_path: Path) -> None:
    """Composite a single small Sophiie watermark at bottom-left."""
    logo = Image.open(logo_path).convert("RGBA")
    lw, lh = logo.size
    im = Image.open(img_path).convert("RGBA")
    W, H = im.size
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))

    def _tint_to_grey(img: Image.Image) -> Image.Image:
        r, g, b, a = img.split()
        return Image.merge("RGBA", (
            r.point(lambda v: 74 if v < 200 else v),
            g.point(lambda v: 85 if v < 200 else v),
            b.point(lambda v: 104 if v < 200 else v),
            a,
        ))

    # small bottom-left only: ~8.5% of W, 55% opacity
    tw = int(W * 0.085)
    th = int(tw * lh / lw)
    sm = logo.resize((tw, th), Image.LANCZOS)
    a = sm.split()[-1].point(lambda v: int(v * 0.55))
    sm.putalpha(a)
    sm = _tint_to_grey(sm)
    pad = int(W * 0.02)
    layer.alpha_composite(sm, (pad, H - th - pad))

    out = Image.alpha_composite(im, layer).convert("RGB")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out.save(out_path, "JPEG", quality=90)


@dataclass
class ImageJob:
    """One image generation job — scoped to a single (slug, section) pair."""
    slug: str
    block: "ImageBlock"
    exports_root: Path
    watermark_logo: Path | None


def _process_image_job(
    job: ImageJob,
    *,
    style_guide: str,
    ref_image_paths: list[Path],
    api_key: str,
) -> dict:
    """Worker function: generate one image + composite watermark. Thread-safe (no shared mutable state)."""
    raw_dir = job.exports_root / job.slug / "raw"
    out_dir = job.exports_root / job.slug
    raw_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{job.block.section}.jpg"

    t0 = time.time()
    data, meta = generate_image(
        job.block.prompt,
        style_guide=style_guide,
        ref_image_paths=ref_image_paths,
        api_key=api_key,
    )
    if data is None:
        return {"slug": job.slug, "section": job.block.section,
                "status": "fail", "error": meta}

    raw_path = raw_dir / f"{job.block.section}.{meta}"
    raw_path.write_bytes(data)

    if job.watermark_logo and job.watermark_logo.exists():
        apply_watermark(raw_path, job.watermark_logo, target)
    else:
        shutil.copy2(raw_path, target)

    return {
        "slug": job.slug, "section": job.block.section, "status": "ok",
        "path": str(target), "bytes": target.stat().st_size,
        "elapsed_s": round(time.time() - t0, 1),
    }


def run_image_generation_pool(
    jobs: list[ImageJob],
    *,
    style_guide: str,
    ref_image_paths: list[Path],
    api_key: str,
    max_workers: int,
) -> list[dict]:
    """Run every queued image job through a shared ThreadPoolExecutor. Prints live progress."""
    results: list[dict] = []
    if not jobs:
        return results

    lock = threading.Lock()
    counter = {"done": 0, "total": len(jobs)}
    t_start = time.time()

    print("=" * 70)
    print(f"IMAGE GENERATION  (model={NANO_BANANA_MODEL}, workers={max_workers}, jobs={len(jobs)})")
    print("=" * 70)

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as ex:
        futures = {
            ex.submit(_process_image_job, j,
                      style_guide=style_guide,
                      ref_image_paths=ref_image_paths,
                      api_key=api_key): j
            for j in jobs
        }
        for fut in concurrent.futures.as_completed(futures):
            j = futures[fut]
            try:
                r = fut.result()
            except Exception as e:
                r = {"slug": j.slug, "section": j.block.section,
                     "status": "fail", "error": f"worker exception: {e!r}"}
            with lock:
                counter["done"] += 1
                i = counter["done"]
                elapsed = time.time() - t_start
                avg = elapsed / i if i else 0
                eta = avg * (counter["total"] - i)
                tag = "[OK]" if r["status"] == "ok" else "[FAIL]"
                size = f"{r.get('bytes', 0):>7}b" if r["status"] == "ok" else "        "
                print(f"  [{i:>3}/{counter['total']}] {tag} {r['slug']:<50} {r['section']:<10} "
                      f"{size}  {r.get('elapsed_s','-'):>5}s  "
                      f"(pool elapsed {elapsed:.1f}s, eta {eta:.1f}s)")
            results.append(r)

    print(f"\nimage-gen wall time: {time.time() - t_start:.1f}s")
    return results


# ==========================================================================
# Output composition
# ==========================================================================

@dataclass
class ConversionResult:
    slug: str
    src: Path
    article_path: Path | None = None
    body_path: Path | None = None
    status: str = "ok"
    reason: str = ""
    toc_count: int = 0
    charts_rendered: int = 0
    images_rendered: int = 0
    images_generated: list[dict] = field(default_factory=list)


TOOL_KEYWORDS = (
    "calculator", "estimator",
    "generator",
    "configurator",
    "builder",
    "comparison-tool", "cost-comparison", "software-comparison",
    "optimizer",
    "scorecard",
    "needs-assessment", "readiness-assessment",
    "quiz",
)

# Explicit tool slugs where keyword detection misses but the article has a
# "Tool" label in the title (manual curation).
TOOL_SLUG_WHITELIST = {
    "meeting-scheduler-comparison",
}


def infer_tool_id(slug: str) -> str | None:
    """Return the tool component id (same as slug) if this article requires an
    interactive artifact, else None. Matches src/tools/{slug}.astro 1-to-1."""
    s = slug.lower()
    if any(k in s for k in TOOL_KEYWORDS):
        return slug
    if slug in TOOL_SLUG_WHITELIST:
        return slug
    return None


def build_article_json(fm: dict, body: str, *, order: int, hero_img: str) -> dict:
    slug = fm["slug"]
    return {
        "slug": slug,
        "title": fm.get("title", ""),
        "category": fm.get("category", ""),
        "subtitle": fm.get("subtitle", ""),
        "description": fm.get("description", ""),
        "author": fm.get("author", ""),
        "date": fm.get("date", ""),
        "heroImg": hero_img,
        "tool": infer_tool_id(slug),
        "toc": extract_toc(body),
        "tags": fm.get("tags", []) or [],
        "relatedSlugs": fm.get("relatedSlugs", []) or [],
        "order": order,
    }


def deploy_images(slug: str, exports_root: Path, public_images_root: Path, dry_run: bool) -> int:
    src_dir = exports_root / slug
    if not src_dir.is_dir():
        return 0
    dst_dir = public_images_root / slug
    copied = 0
    for src in src_dir.iterdir():
        if src.is_file() and src.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".avif"):
            if dry_run:
                copied += 1
                continue
            dst_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst_dir / src.name)
            copied += 1
    return copied


# ==========================================================================
# Conversion pipeline
# ==========================================================================

@dataclass
class ParsedDraft:
    """Cached parse of a draft — shared between the image-gen phase and the render+write phase."""
    md_path: Path
    fm: dict
    body: str
    slug: str
    image_blocks: list["ImageBlock"]
    chart_count: int


def parse_draft(md_path: Path) -> ParsedDraft | ConversionResult:
    """Return ParsedDraft on success, or a fail ConversionResult."""
    try:
        md = md_path.read_text(encoding="utf-8")
        fm, body = split_frontmatter(md)
    except Exception as e:
        return ConversionResult(slug=md_path.stem, src=md_path, status="fail",
                                reason=f"parse error: {e}")
    slug = fm.get("slug") or md_path.stem
    fm["slug"] = slug
    return ParsedDraft(
        md_path=md_path, fm=fm, body=body, slug=slug,
        image_blocks=parse_image_blocks(body),
        chart_count=len(CHART_BLOCK_RE.findall(body)),
    )


def render_and_write(
    pd: ParsedDraft,
    *,
    articles_out: Path,
    bodies_out: Path,
    order: int,
    overwrite: bool,
    dry_run: bool,
    exports_root: Path,
    public_images_root: Path,
    do_deploy: bool,
    images_generated: list[dict],
) -> ConversionResult:
    article_path = articles_out / f"{pd.slug}.json"
    body_path    = bodies_out    / f"{pd.slug}.html"

    if not overwrite and (article_path.exists() or body_path.exists()):
        return ConversionResult(slug=pd.slug, src=pd.md_path, status="skip",
                                reason="output exists (use --overwrite)",
                                article_path=article_path, body_path=body_path)

    body_html = render_body_html(pd.body, slug=pd.slug, image_ext="jpg")
    article = build_article_json(
        pd.fm, pd.body,
        order=order,
        hero_img=f"/images/articles/{pd.slug}/section-1.jpg",
    )

    if do_deploy:
        deploy_images(pd.slug, exports_root, public_images_root, dry_run)

    if not dry_run:
        articles_out.mkdir(parents=True, exist_ok=True)
        bodies_out.mkdir(parents=True, exist_ok=True)
        article_path.write_text(json.dumps(article, indent=4, ensure_ascii=False) + "\n",
                                encoding="utf-8")
        body_path.write_text(body_html, encoding="utf-8")

    return ConversionResult(
        slug=pd.slug, src=pd.md_path, status="ok",
        article_path=article_path, body_path=body_path,
        toc_count=len(article["toc"]),
        charts_rendered=pd.chart_count,
        images_rendered=len(pd.image_blocks),
        images_generated=images_generated,
    )


# ==========================================================================
# CLI
# ==========================================================================

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="convert_drafts_to_astro.py",
        description="Convert draft/*.md article files into Astro src/data/ artifacts (pre-rendered HTML).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
Pipeline:
  1. Parse draft frontmatter + body
  2. (optional) Generate missing hero images via Nano Banana 2 + Sophiie watermark
  3. Render :::chart blocks to styled HTML
  4. Render :::image blocks to <img> tags
  5. Convert remaining markdown to HTML with Tailwind classes matching production
  6. Wrap each ## section in <div id="..." class="mb-10">
  7. Write src/data/articles/{slug}.json + src/data/bodies/general/{slug}.html
  8. (optional) Copy images from exports/{slug}/ to public/images/articles/{slug}/

Examples:
  # Dry run preview
  uv run convert_drafts_to_astro.py --src draft --dry-run

  # Convert every draft to the Astro data dirs
  uv run convert_drafts_to_astro.py --src draft --overwrite

  # Full pipeline for a single slug (images + watermark + deploy)
  uv run convert_drafts_to_astro.py --src draft --overwrite \\
      --only ai-virtual-receptionist-the-complete-guide \\
      --generate-images --deploy-images
""",
    )
    p.add_argument("--src", type=Path, required=True,
                   help="Directory containing draft *.md files (REQUIRED)")
    p.add_argument("--articles-out", type=Path, default=Path("../../src/data/articles"))
    p.add_argument("--bodies-out",   type=Path, default=Path("../../src/data/bodies/general"))
    p.add_argument("--order-start", type=int, default=0)
    p.add_argument("--overwrite", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--only", nargs="*", default=None,
                   help="Only convert drafts whose filename stem is in this list")

    # Image generation
    p.add_argument("--generate-images", action="store_true",
                   help="Generate :::image blocks via Nano Banana 2 (OpenRouter)")
    p.add_argument("--design-style", type=Path, default=Path("design-style.md"),
                   help="Style guide injected as system prompt (default: design-style.md)")
    p.add_argument("--ref-image", action="append", default=None,
                   help="Reference image path (repeatable). "
                        "Defaults to ref-images/watermarked-{1,2,3}.jpg")
    p.add_argument("--openrouter-key", default=os.environ.get("OPENROUTER_API_KEY"),
                   help="OpenRouter API key (default: $OPENROUTER_API_KEY)")
    p.add_argument("--watermark-logo", type=Path, default=Path("brand/sophiie-logo.png"),
                   help="PNG to composite as watermark (default: brand/sophiie-logo.png)")
    p.add_argument("--no-watermark", action="store_true",
                   help="Skip watermark compositing")
    p.add_argument("--force-regenerate", action="store_true",
                   help="Regenerate images even if they already exist in exports/")

    # Image deploy
    p.add_argument("--deploy-images", action="store_true",
                   help="Copy exports/{slug}/*.jpg into --public-images/{slug}/")
    p.add_argument("--exports", type=Path, default=Path("exports"))
    p.add_argument("--public-images", type=Path, default=Path("../../public/images/articles"))

    # Concurrency
    p.add_argument("--concurrency", type=int, default=20,
                   help="ThreadPoolExecutor max_workers for image generation (default: 20)")

    return p


def main(argv: list[str]) -> int:
    if not argv:
        build_parser().print_help()
        return 0

    args = build_parser().parse_args(argv)

    src: Path = args.src
    if not src.is_dir():
        print(f"error: --src {src} is not a directory", file=sys.stderr)
        return 2

    drafts = sorted(p for p in src.glob("*.md") if p.is_file())
    if args.only:
        wanted = set(args.only)
        drafts = [p for p in drafts if p.stem in wanted]

    if not drafts:
        print(f"no draft .md files found in {src}", file=sys.stderr)
        return 1

    # --- style guide + refs for image generation ---
    style_guide = ""
    ref_paths: list[Path] = []
    if args.generate_images:
        if not args.design_style.exists():
            print(f"error: --design-style {args.design_style} not found", file=sys.stderr)
            return 2
        style_guide = args.design_style.read_text()
        ref_paths = [Path(p) for p in (args.ref_image or [
            "ref-images/watermarked-1.jpg",
            "ref-images/watermarked-2.jpg",
            "ref-images/watermarked-3.jpg",
        ])]
        for rp in ref_paths:
            if not rp.exists():
                print(f"error: reference image {rp} not found", file=sys.stderr)
                return 2
        if not args.openrouter_key:
            print("error: --generate-images requires --openrouter-key or $OPENROUTER_API_KEY",
                  file=sys.stderr)
            return 2

    watermark_logo = None if args.no_watermark else args.watermark_logo

    # ==========================================================================
    # PHASE 1: Parse all drafts
    # ==========================================================================
    print("=" * 70)
    print(f"PHASE 1: parsing {len(drafts)} draft files")
    print("=" * 70)
    parsed: list[ParsedDraft] = []
    fail_results: list[ConversionResult] = []
    for md in drafts:
        r = parse_draft(md)
        if isinstance(r, ParsedDraft):
            parsed.append(r)
        else:
            fail_results.append(r)
            print(f"  [FAIL] {r.slug}: {r.reason}")

    print(f"  parsed ok: {len(parsed)},  parse-failed: {len(fail_results)}")

    # ==========================================================================
    # PHASE 2: Image generation (concurrent, only when --generate-images)
    # ==========================================================================
    img_results_by_slug: dict[str, list[dict]] = {}
    if args.generate_images and not args.dry_run:
        jobs: list[ImageJob] = []
        existing_cnt = 0
        for pd in parsed:
            for block in pd.image_blocks:
                target = args.exports / pd.slug / f"{block.section}.jpg"
                if target.exists() and not args.force_regenerate:
                    img_results_by_slug.setdefault(pd.slug, []).append({
                        "slug": pd.slug, "section": block.section,
                        "status": "exists", "path": str(target),
                    })
                    existing_cnt += 1
                    continue
                jobs.append(ImageJob(
                    slug=pd.slug, block=block,
                    exports_root=args.exports,
                    watermark_logo=watermark_logo,
                ))
        print(f"\nPHASE 2: image generation  (jobs={len(jobs)}, existing={existing_cnt})")
        if jobs:
            results = run_image_generation_pool(
                jobs,
                style_guide=style_guide,
                ref_image_paths=ref_paths,
                api_key=args.openrouter_key,
                max_workers=args.concurrency,
            )
            for r in results:
                img_results_by_slug.setdefault(r["slug"], []).append(r)
    elif args.generate_images and args.dry_run:
        print("\nPHASE 2: SKIPPED (--dry-run with --generate-images)")
    else:
        print("\nPHASE 2: SKIPPED (no --generate-images)")

    # ==========================================================================
    # PHASE 3: Render body HTML + write articles/bodies + deploy images
    # ==========================================================================
    print("\n" + "=" * 70)
    print(f"PHASE 3: rendering + writing {len(parsed)} articles")
    print("=" * 70)
    results: list[ConversionResult] = list(fail_results)
    for i, pd in enumerate(parsed):
        r = render_and_write(
            pd,
            articles_out=args.articles_out,
            bodies_out=args.bodies_out,
            order=args.order_start + i,
            overwrite=args.overwrite,
            dry_run=args.dry_run,
            exports_root=args.exports,
            public_images_root=args.public_images,
            do_deploy=args.deploy_images,
            images_generated=img_results_by_slug.get(pd.slug, []),
        )
        results.append(r)

    # ==========================================================================
    # Final report
    # ==========================================================================
    ok   = sum(1 for r in results if r.status == "ok")
    skip = sum(1 for r in results if r.status == "skip")
    fail = sum(1 for r in results if r.status == "fail")

    mode = "DRY-RUN" if args.dry_run else "WRITE"
    print("\n" + "=" * 70)
    print(f"SUMMARY  ({mode})")
    print("=" * 70)
    print(f"Drafts scanned       : {len(drafts)}")
    print(f"Converted            : {ok}")
    print(f"Skipped              : {skip}")
    print(f"Failed               : {fail}")
    print(f"Articles out         : {args.articles_out}")
    print(f"Bodies out           : {args.bodies_out}")
    if args.generate_images:
        total_imgs = sum(len(v) for v in img_results_by_slug.values())
        gen_ok  = sum(1 for rs in img_results_by_slug.values() for r in rs if r["status"] == "ok")
        gen_exi = sum(1 for rs in img_results_by_slug.values() for r in rs if r["status"] == "exists")
        gen_bad = sum(1 for rs in img_results_by_slug.values() for r in rs if r["status"] == "fail")
        print(f"Image generation     : ON (model={NANO_BANANA_MODEL}, workers={args.concurrency})")
        print(f"Images total         : {total_imgs}  (generated={gen_ok}, existing={gen_exi}, failed={gen_bad})")
    if args.deploy_images:
        print(f"Public images root   : {args.public_images}")
    print("=" * 70)
    print("DETAILS")
    print("=" * 70)
    for r in results:
        tag = {"ok": "[OK]  ", "skip": "[SKIP]", "fail": "[FAIL]"}[r.status]
        if r.status == "ok":
            img_summary = ""
            if r.images_generated:
                got = sum(1 for x in r.images_generated if x["status"] == "ok")
                exi = sum(1 for x in r.images_generated if x["status"] == "exists")
                err = sum(1 for x in r.images_generated if x["status"] == "fail")
                img_summary = f" | imgs: gen={got} exist={exi} fail={err}"
            print(f"{tag} {r.slug:<55} toc={r.toc_count} charts={r.charts_rendered} images={r.images_rendered}{img_summary}")
        else:
            print(f"{tag} {r.slug:<55} {r.reason}")

    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
