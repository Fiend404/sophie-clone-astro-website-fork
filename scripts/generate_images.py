import argparse
import base64
import json
import re
import shutil
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from bs4 import BeautifulSoup
from curl_cffi import requests
from PIL import Image, ImageDraw
from tqdm import tqdm

API_KEY = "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"
MODEL = "google/gemini-3.1-flash-image-preview"
API_URL = "https://openrouter.ai/api/v1/chat/completions"

GENERATED_DIR = Path(__file__).parent / "generated-articles"
PUBLIC_IMAGES = Path(__file__).parent / "public" / "images" / "articles"
BODIES_DIR = Path(__file__).parent / "src" / "data" / "bodies" / "general"
ARTICLES_DIR = Path(__file__).parent / "src" / "data" / "articles"
WATERMARK_PATH = Path(__file__).parent / "public" / "images" / "sophiie-watermark.svg"

MAX_RETRIES = 2


def extract_prompts(html_path: Path) -> dict[str, str]:
    """Extract image prompts from HTML data-prompt attributes and return {name: prompt}."""
    soup = BeautifulSoup(html_path.read_text(), "html.parser")
    prompts = {}
    for img in soup.find_all("img", attrs={"data-prompt": True}):
        prompt = img["data-prompt"]
        src = img.get("src", "")
        # e.g. /images/articles/section-1.jpg -> section-1
        name = Path(src).stem if src else f"section-{len(prompts) + 1}"
        prompts[name] = prompt
    return prompts


def extract_hero_prompt(md_path: Path) -> str | None:
    """Extract hero_image_prompt from frontmatter."""
    text = md_path.read_text()
    m = re.search(r'hero_image_prompt:\s*"(.+?)"', text)
    return m.group(1) if m else None


def generate_image(prompt: str, name: str) -> bytes | None:
    """Call Gemini 3 Pro via OpenRouter to generate an image. Returns raw JPEG bytes."""
    messages = [{"role": "user", "content": [{"type": "text", "text": prompt}]}]

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = requests.post(
                API_URL,
                impersonate="chrome",
                headers={
                    "Authorization": f"Bearer {API_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": MODEL,
                    "messages": messages,
                    "modalities": ["text", "image"],
                },
                timeout=120,
            )
            data = resp.json()

            if "error" in data:
                print(f"    [{name}] API error attempt {attempt}: {data['error']}")
                continue

            msg = data["choices"][0]["message"]
            images = msg.get("images", [])
            if not images:
                print(f"    [{name}] No images returned attempt {attempt}")
                continue

            b64_data = images[0]["image_url"]["url"].split(",", 1)[1]
            return base64.b64decode(b64_data)

        except Exception as e:
            print(f"    [{name}] Exception attempt {attempt}: {e}")

    return None


def watermark_image(img_bytes: bytes, output_path: Path) -> None:
    """Save image with a subtle bottom-left watermark bar."""
    img = Image.open(__import__("io").BytesIO(img_bytes)).convert("RGB")

    # Simple text watermark since SVG rendering needs extra deps
    draw = ImageDraw.Draw(img, "RGBA")
    w, h = img.size
    bar_height = 32
    draw.rectangle([(0, h - bar_height), (180, h)], fill=(0, 0, 0, 100))
    draw.text((8, h - bar_height + 8), "sophiie.com.au", fill=(255, 255, 255, 160))

    img.save(output_path, "JPEG", quality=85)


def update_html_paths(html_path: Path, slug: str) -> None:
    """Replace generic /images/articles/section-X.jpg with slug-specific paths."""
    text = html_path.read_text()
    # Replace src="/images/articles/section-N.jpg" with slug-prefixed path
    updated = re.sub(
        r'src="/images/articles/(section-\d+\.jpg)"',
        f'src="/images/articles/{slug}/\\1"',
        text,
    )
    html_path.write_text(updated)


def update_articles_json(slug: str, hero_path: str) -> None:
    """Update heroImg for this slug in src/data/articles/{slug}.json."""
    path = ARTICLES_DIR / f"{slug}.json"
    article = json.loads(path.read_text())
    article["heroImg"] = hero_path
    path.write_text(json.dumps(article, indent=4, ensure_ascii=False) + "\n")


def process_article(slug: str) -> dict:
    """Generate all images for one article. Returns status dict."""
    article_dir = GENERATED_DIR / slug
    html_path = article_dir / f"{slug}.html"
    md_path = article_dir / f"{slug}.md"

    if not html_path.exists():
        return {"slug": slug, "status": "skip", "reason": "no HTML"}

    # Output dirs
    img_dir = PUBLIC_IMAGES / slug
    img_dir.mkdir(parents=True, exist_ok=True)

    results = {"slug": slug, "status": "ok", "images": 0, "failed": 0}

    # Extract section image prompts from HTML
    prompts = extract_prompts(html_path)

    # Extract hero prompt from markdown frontmatter
    hero_prompt = extract_hero_prompt(md_path) if md_path.exists() else None
    if hero_prompt:
        prompts["hero"] = hero_prompt

    for name, prompt in prompts.items():
        out_path = img_dir / f"{name}.jpg"
        if out_path.exists():
            results["images"] += 1
            continue

        img_bytes = generate_image(prompt, f"{slug}/{name}")
        if img_bytes:
            watermark_image(img_bytes, out_path)
            results["images"] += 1
        else:
            results["failed"] += 1

    # Update HTML with slug-specific image paths
    update_html_paths(html_path, slug)

    # Copy updated HTML to bodies/general
    shutil.copy2(html_path, BODIES_DIR / f"{slug}.html")

    # Update heroImg in articles.json if hero was generated
    hero_file = img_dir / "hero.jpg"
    if hero_file.exists():
        update_articles_json(slug, f"/images/articles/{slug}/hero.jpg")

    return results


def main():
    parser = argparse.ArgumentParser(
        description="Generate images for Sophie blog articles using Gemini 3 Pro via OpenRouter"
    )
    parser.add_argument("--slug", nargs="+", help="Specific slug(s) to process, or omit for all")
    parser.add_argument("--workers", type=int, default=5, help="Max concurrent workers (default: 5, keep low for image API)")
    parser.add_argument("--dry-run", action="store_true", help="List prompts without generating")
    args = parser.parse_args()

    if args.slug:
        slugs = args.slug
    else:
        slugs = sorted(
            d.name for d in GENERATED_DIR.iterdir()
            if d.is_dir() and (d / f"{d.name}.html").exists()
        )

    print(f"Articles: {len(slugs)}")
    print(f"Workers: {args.workers}")
    print(f"Image output: {PUBLIC_IMAGES}")
    print()

    if args.dry_run:
        total_prompts = 0
        for slug in slugs:
            html_path = GENERATED_DIR / slug / f"{slug}.html"
            md_path = GENERATED_DIR / slug / f"{slug}.md"
            prompts = extract_prompts(html_path) if html_path.exists() else {}
            hero = extract_hero_prompt(md_path) if md_path.exists() else None
            if hero:
                prompts["hero"] = hero
            total_prompts += len(prompts)
            print(f"  {slug}: {len(prompts)} images")
        print(f"\nTotal images to generate: {total_prompts}")
        return

    # Sequential articles.json updates to avoid race conditions
    # but parallel image generation within each article
    results_all = {}
    errors = {}

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(process_article, s): s for s in slugs}
        pbar = tqdm(total=len(futures), desc="Generating images", unit="article")
        for future in as_completed(futures):
            slug = futures[future]
            try:
                result = future.result()
                results_all[slug] = result
                status = f"{result['images']} img" + (f", {result['failed']} fail" if result['failed'] else "")
                pbar.set_postfix_str(f"{slug} ({status})", refresh=True)
            except Exception as e:
                errors[slug] = str(e)
                pbar.set_postfix_str(f"FAIL: {slug}", refresh=True)
            pbar.update(1)
        pbar.close()

    total_images = sum(r["images"] for r in results_all.values())
    total_failed = sum(r["failed"] for r in results_all.values())

    print(f"\n{'=' * 60}")
    print(f"COMPLETE: {len(results_all)} articles, {total_images} images generated, {total_failed} failed")
    print(f"{'=' * 60}")
    if errors:
        for slug, err in sorted(errors.items()):
            print(f"  {slug} -> ERROR: {err}")


if __name__ == "__main__":
    main()
