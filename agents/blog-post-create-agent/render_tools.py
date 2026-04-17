# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "jinja2>=3.1",
#   "pydantic>=2.7",
# ]
# ///
"""
render_tools.py
===============

Render tool spec JSONs (from generate_tool_specs.py) into .astro components
under src/tools/. Uses Jinja2 template calculator.astro.j2.

Usage:
  uv run render_tools.py \\
      --pattern calculator \\
      --specs-dir specs/tools \\
      --out-dir   ../../src/tools \\
      --articles-dir ../../src/data/articles
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape


# Re-use validation logic from the generator by importing at runtime.
# We redeclare the essentials to keep this script self-contained.

FORMULA_ALLOWED = re.compile(r"^[\w\s+\-*/()%.,:?<>!=&|]+$")
FORMULA_BANNED = (
    "eval", "Function", "constructor", "window", "document", "globalThis",
    "import", "require", ";", "=>", "return",
)
FORMULA_BUILTINS = {"Math", "Infinity", "NaN", "true", "false", "null", "Number", "Object"}


def validate_formula(formula: str, allowed_ids: set[str]) -> list[str]:
    errors: list[str] = []
    if not FORMULA_ALLOWED.match(formula):
        errors.append("disallowed characters")
    for bad in FORMULA_BANNED:
        if bad in formula:
            errors.append(f"banned token: {bad!r}")
    idents = set(re.findall(r"(?<![\w.])[a-zA-Z_]\w*", formula))
    unknown = idents - allowed_ids - FORMULA_BUILTINS
    if unknown:
        errors.append(f"unknown identifiers: {sorted(unknown)}")
    if re.search(r"(?<![<>!=])=(?!=)", formula):
        errors.append("assignment not allowed")
    return errors


def render_calculator(spec: dict, slug: str, article: dict, template) -> str:
    input_ids = [i["id"] for i in spec["inputs"]]
    errs = validate_formula(spec["formula"], set(input_ids))
    if errs:
        raise ValueError(f"formula validation failed: {errs}")

    description = (
        article.get("subtitle")
        or article.get("description")
        or spec.get("title", "")
    )
    ctx = {
        "spec": {**spec, "slug": slug, "description": description},
        "input_ids_json": json.dumps(input_ids),
    }
    return template.render(**ctx)


def render_generator(spec: dict, slug: str, article: dict, template) -> str:
    input_ids = [i["id"] for i in spec["inputs"]]
    # Validate every {{placeholder}} exists as an input
    import re as _re
    for t in spec["templates"]:
        placeholders = set(_re.findall(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}", t["text"]))
        missing = placeholders - set(input_ids)
        if missing:
            raise ValueError(f"template {t['id']!r} references unknown inputs: {sorted(missing)}")
    description = (
        article.get("subtitle")
        or article.get("description")
        or spec.get("title", "")
    )
    ctx = {
        "spec": {**spec, "slug": slug, "description": description},
        "input_ids_json": json.dumps(input_ids),
        "templates_json": json.dumps(spec["templates"]),
    }
    return template.render(**ctx)


def render_quiz(spec: dict, slug: str, article: dict, template) -> str:
    question_ids = [q["id"] for q in spec["questions"]]
    description = (
        article.get("subtitle")
        or article.get("description")
        or spec.get("title", "")
    )
    ctx = {
        "spec": {**spec, "slug": slug, "description": description},
        "question_ids_json": json.dumps(question_ids),
        "thresholds_json": json.dumps(spec["thresholds"]),
    }
    return template.render(**ctx)


def render_comparison(spec: dict, slug: str, article: dict, template) -> str:
    criterion_ids = {c["id"] for c in spec["criteria"]}
    # validate vendor features cover every criterion
    for v in spec["vendors"]:
        missing = criterion_ids - set((v.get("features") or {}).keys())
        if missing:
            raise ValueError(f"vendor {v['name']!r} missing features: {sorted(missing)}")
    description = (
        article.get("subtitle")
        or article.get("description")
        or spec.get("title", "")
    )
    ctx = {
        "spec": {**spec, "slug": slug, "description": description},
        "criteria_json": json.dumps(spec["criteria"]),
        "vendors_json": json.dumps(spec["vendors"]),
    }
    return template.render(**ctx)


def render_configurator(spec: dict, slug: str, article: dict, template) -> str:
    description = (
        article.get("subtitle")
        or article.get("description")
        or spec.get("title", "")
    )
    ctx = {
        "spec": {**spec, "slug": slug, "description": description},
        "steps_json": json.dumps(spec["steps"]),
    }
    return template.render(**ctx)


RENDERERS = {
    "calculator":   render_calculator,
    "generator":    render_generator,
    "quiz":         render_quiz,
    "comparison":   render_comparison,
    "configurator": render_configurator,
}


def render_one(spec: dict, slug: str, article: dict, template, pattern: str) -> str:
    fn = RENDERERS.get(pattern)
    if not fn:
        raise ValueError(f"no renderer for pattern {pattern!r}")
    return fn(spec, slug, article, template)


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--pattern", required=True, choices=list(RENDERERS.keys()))
    p.add_argument("--specs-dir", type=Path, default=Path("specs/tools"))
    p.add_argument("--out-dir",   type=Path, default=Path("../../src/tools"))
    p.add_argument("--articles-dir", type=Path, default=Path("../../src/data/articles"))
    p.add_argument("--templates-dir", type=Path, default=Path("templates"))
    p.add_argument("--only", nargs="*", default=None)
    p.add_argument("--dry-run", action="store_true")

    if not argv:
        p.print_help(); return 0
    args = p.parse_args(argv)

    # Per-pattern spec subdir
    specs_subdir = args.specs_dir / args.pattern
    if not specs_subdir.is_dir():
        print(f"error: specs dir not found: {specs_subdir}", file=sys.stderr)
        return 2

    env = Environment(
        loader=FileSystemLoader(args.templates_dir),
        autoescape=False,  # we emit JSX-like syntax, not HTML, so autoescape breaks attrs
        keep_trailing_newline=True,
    )
    template = env.get_template(f"{args.pattern}.astro.j2")

    specs = sorted(specs_subdir.glob("*.json"))
    if args.only:
        wanted = set(args.only)
        specs = [s for s in specs if s.stem in wanted]

    ok = fail = 0
    print(f"Rendering {len(specs)} specs with template {args.pattern}.astro.j2")
    for sp in specs:
        slug = sp.stem
        try:
            spec = json.loads(sp.read_text())
            article_path = args.articles_dir / f"{slug}.json"
            article = json.loads(article_path.read_text()) if article_path.exists() else {}
            rendered = render_one(spec, slug, article, template, args.pattern)
        except Exception as e:
            print(f"  [FAIL] {slug}: {e}")
            fail += 1
            continue

        out = args.out_dir / f"{slug}.astro"
        if args.dry_run:
            print(f"  [DRY]  {slug} -> {out} ({len(rendered)} bytes)")
        else:
            out.write_text(rendered)
            print(f"  [OK]   {slug} -> {out} ({len(rendered)} bytes)")
        ok += 1

    print(f"\nDone: ok={ok} fail={fail}")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
