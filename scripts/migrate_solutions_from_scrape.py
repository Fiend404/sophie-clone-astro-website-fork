"""
Convert /solutions/{slug}.json stubs to full SolutionFull pages by parsing
live-site scrapes saved at /tmp/solutions/{slug}.json.

Usage:
    uv run --with beautifulsoup4 --with lxml --with pydantic python scripts/migrate_solutions_from_scrape.py [--dry-run] [--slug SLUG]
"""
import argparse
import json
import re
import sys
from pathlib import Path
from typing import Optional, Any
from urllib.parse import urlparse

from bs4 import BeautifulSoup, Tag
from pydantic import BaseModel, ValidationError, conlist

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRAPE_DIR = Path("/tmp/solutions")
TARGET_DIR = REPO_ROOT / "src" / "data" / "solutions"

SLUGS = [
    "ai-receptionist",
    "customer-service-and-support",
    "frequently-asked-questions",
    "survey-and-insights",
    "troubleshooting",
]


class Feature(BaseModel):
    title: str
    desc: str
    img: str


class Benefit(BaseModel):
    title: str
    desc: str
    icon: str


class Faq(BaseModel):
    q: str
    a: str


class DarkCta(BaseModel):
    title: str
    text: str
    image: str = ""
    buttonText: str = "Learn More"
    buttonHref: str = "/free-demo-alt"


class BottomCta(BaseModel):
    title: str
    text: str
    buttonText: str = "Learn More"
    buttonHref: str = "/free-demo-alt"


class BlogPost(BaseModel):
    href: str
    img: str
    category: str = ""
    title: str
    desc: Optional[str] = None


class SolutionFull(BaseModel):
    slug: str
    pageTitle: str
    metaDescription: str
    heroTitle: str
    heroSubtitle: str
    heroDescription: str = ""
    heroImg: str
    heroButtonText: str = "Learn More"
    heroButtonHref: str = "/free-demo-alt"
    meetTitle: str
    meetDesc: str
    meetImg: str
    featuresTitle: str
    featuresSubtitle: str = ""
    features: conlist(Feature, min_length=3, max_length=6)
    darkCta: DarkCta
    whyChooseTitle: str
    whyChooseSubtitle: str = ""
    whyChoose: conlist(Benefit, min_length=3, max_length=6)
    blogTitle: str = "Latest Blog"
    blogPosts: list[BlogPost] = []
    faqTitle: str = "Frequently asked questions"
    faqSubtitle: str = "Find quick answers to common questions about how Sophiie AI works"
    faqs: conlist(Faq, min_length=5, max_length=8)
    bottomCta: BottomCta


def text(el: Optional[Tag]) -> str:
    if not el:
        return ""
    # Use a space separator so inline <a>/<span>/<strong> tags don't concatenate
    # adjacent words. Collapse runs of whitespace afterwards to keep titles tidy.
    return re.sub(r"\s+", " ", el.get_text(separator=" ", strip=True)).strip()


def is_chrome_asset(src: str, alt: str = "") -> bool:
    """Skip only the obvious chrome assets, not the chrome CDN entirely (it hosts real content too)."""
    if not src:
        return True
    if alt in ("Brand Logo", "arrow", "play icon", "pause icon"):
        return True
    if any(k in src for k in ["dropdwn-arr", "play-icon", "pause.svg", "_brand.svg", "_arrow.svg"]):
        return True
    return False


def first_real_img(container: Optional[Tag]) -> str:
    if not container:
        return ""
    for img in container.find_all("img"):
        src = img.get("src", "")
        alt = img.get("alt", "")
        if not is_chrome_asset(src, alt):
            return src
    return ""


def parse_one(slug: str, scrape: dict) -> tuple[Optional[dict], dict[str, bool]]:
    html = scrape.get("fullHtml") or ""
    soup = BeautifulSoup(html, "lxml")
    status: dict[str, bool] = {}
    out: dict[str, Any] = {"slug": slug}

    meta = scrape.get("meta", {})
    out["pageTitle"] = meta.get("title", "").strip()
    out["metaDescription"] = meta.get("description", "").strip()
    status["meta"] = bool(out["pageTitle"] and out["metaDescription"])

    # 1. Hero — .solution-banner-sec
    hero = soup.select_one(".solution-banner-sec")
    if hero:
        h1 = hero.find("h1")
        h2 = hero.find("h2")
        # First non-empty <p> after the heading
        hero_p = ""
        rich = hero.select_one(".solution-bnr-rich") or hero
        for p in rich.find_all("p"):
            t = text(p)
            if t and len(t) > 8:
                hero_p = t
                break
        out["heroTitle"] = text(h1)
        out["heroSubtitle"] = text(h2)
        out["heroDescription"] = hero_p
        out["heroImg"] = first_real_img(hero.select_one(".solution-bnr-rgt-clm")) or first_real_img(hero)
        # Hero button text — pick from .serv-bnr-btn-wpr if present
        btn = hero.select_one(".serv-bnr-btn-wpr .cmn-btn-txt") or hero.select_one(".cmn-btn-txt")
        out["heroButtonText"] = text(btn) or "Learn More"
        out["heroButtonHref"] = "/free-demo-alt"
    else:
        out["heroTitle"] = out["heroSubtitle"] = out["heroDescription"] = out["heroImg"] = ""
        out["heroButtonText"] = "Learn More"
        out["heroButtonHref"] = "/free-demo-alt"
    status["hero"] = all([out["heroTitle"], out["heroSubtitle"], out["heroImg"]])

    # 2. Meet section — .industries-about-wpr or H2 with "Sophiie, the X That Y"
    meet = soup.select_one(".industries-about-wpr")
    if meet:
        out["meetTitle"] = text(meet.find("h2"))
        out["meetDesc"] = text(meet.find("p"))
        out["meetImg"] = first_real_img(meet)
    else:
        out["meetTitle"] = out["meetDesc"] = out["meetImg"] = ""
    status["meet"] = all([out["meetTitle"], out["meetDesc"], out["meetImg"]])

    # 3. Features — .sec-head.suprt-industrs heading + .support-industries-row × 4
    feat_head = soup.select_one(".sec-head.suprt-industrs")
    out["featuresTitle"] = text(feat_head.find("h2")) if feat_head else ""
    out["featuresSubtitle"] = text(feat_head.find("p")) if feat_head and feat_head.find("p") else ""

    features: list[dict] = []
    seen_f = set()
    for row in soup.select(".support-industries-row"):
        h3 = row.find(["h3", "h4"])
        p = row.find("p")
        img = first_real_img(row)
        if h3 and p and img:
            t = text(h3)
            if t in seen_f:
                continue
            seen_f.add(t)
            features.append({"title": t, "desc": text(p), "img": img})
    out["features"] = features[:6]
    status["features"] = bool(out["featuresTitle"]) and 3 <= len(out["features"]) <= 6

    # 4. Dark CTA — H2 containing "Elevate" or in .work-smarter-sec
    dark_h2 = None
    for h2 in soup.find_all("h2"):
        t = text(h2)
        if any(k in t for k in ["Elevate", "Empower", "Power Up", "Take Control"]):
            dark_h2 = h2
            break
    if not dark_h2:
        # fallback: in .work-smarter-sec
        ws = soup.select_one(".work-smarter-sec")
        if ws:
            dark_h2 = ws.find("h2")
    if dark_h2:
        sec = dark_h2
        for _ in range(8):
            sec = sec.parent
            if sec is None:
                break
            if "work-smarter" in " ".join(sec.get("class") or []) or "combine-upr" in " ".join(sec.get("class") or []):
                break
        p = dark_h2.find_next("p")
        # Find the combine-upr-img inside the .work-smarter-sec section
        ws_sec = soup.select_one(".work-smarter-sec")
        cta_img = ""
        if ws_sec:
            cta_img_el = ws_sec.select_one(".combine-upr-img") or ws_sec.select_one(".combine-upr-img-wpr img")
            if cta_img_el:
                cta_img = cta_img_el.get("src", "")
        btn_text = ""
        if ws_sec:
            btn_el = ws_sec.select_one(".work-smarter-btn-wpr .cmn-btn-txt") or ws_sec.select_one(".cmn-btn-txt")
            btn_text = text(btn_el)
        out["darkCta"] = {
            "title": text(dark_h2),
            "text": text(p),
            "image": cta_img,
            "buttonText": btn_text or "Learn More",
            "buttonHref": "/free-demo-alt",
        }
    else:
        out["darkCta"] = {"title": "", "text": "", "image": "", "buttonText": "Learn More", "buttonHref": "/free-demo-alt"}
    status["darkCta"] = bool(out["darkCta"]["title"]) and bool(out["darkCta"]["text"])

    # 5. Why Choose — .combine-lower-sec-hd + .bnft-indust-card × 4
    why_head = soup.select_one(".combine-lower-sec-hd") or soup.select_one(".sec-head.indst-benefits-hd")
    out["whyChooseTitle"] = text(why_head.find("h2")) if why_head else ""
    out["whyChooseSubtitle"] = text(why_head.find("p")) if why_head and why_head.find("p") else ""

    benefits: list[dict] = []
    seen_b = set()
    for card in soup.select(".bnft-indust-card"):
        h3 = card.find(["h3", "h4"])
        p = card.find("p")
        icon = first_real_img(card)
        if h3 and p and icon:
            t = text(h3)
            if t in seen_b:
                continue
            seen_b.add(t)
            benefits.append({"title": t, "desc": text(p), "icon": icon})
    out["whyChoose"] = benefits[:6]
    status["whyChoose"] = bool(out["whyChooseTitle"]) and 3 <= len(out["whyChoose"]) <= 6

    # 6. FAQs — already extracted in scrape
    out["faqs"] = [{"q": f["q"], "a": f["a"]} for f in scrape.get("faqs", [])][:8]
    out["faqTitle"] = "Frequently asked questions"
    # FAQ subtitle — first <p> inside .faq-lft-wpr / .faq-sec
    faq_sec = soup.select_one(".faq-sec") or soup.select_one(".faq-lft-wpr")
    faq_subtitle = ""
    if faq_sec:
        for p in faq_sec.find_all("p"):
            t = text(p)
            if t and "Frequently asked" not in t:
                faq_subtitle = t
                break
    out["faqSubtitle"] = faq_subtitle or "Find quick answers to common questions about how Sophiie AI works"
    status["faqs"] = 5 <= len(out["faqs"]) <= 8

    # 6b. Latest Blog — .solution-blog-sec → .news-cloum items
    blog_posts: list[dict] = []
    blog_sec = soup.select_one(".solution-blog-sec")
    if blog_sec:
        for card in blog_sec.select(".news-cloum.w-dyn-item"):
            a = card.select_one("a.news-card")
            img_el = card.select_one("img.news-card-img")
            cat_el = card.select_one(".news-card-ctgry-itm-txt")
            title_el = card.select_one("h3.news-card-title")
            desc_el = card.select_one("p.news-card-para")
            if a and title_el:
                href = a.get("href", "").split("?")[0]
                if href.startswith("https://www.sophiie.ai"):
                    href = href[len("https://www.sophiie.ai"):]
                entry = {
                    "href": href,
                    "img": img_el.get("src", "") if img_el else "",
                    "category": text(cat_el),
                    "title": text(title_el),
                }
                desc_val = text(desc_el)
                if desc_val:
                    entry["desc"] = desc_val
                blog_posts.append(entry)
    out["blogTitle"] = "Latest Blog"
    out["blogPosts"] = blog_posts[:9]

    # 7. Bottom CTA — .ready-to-meet-sophiie
    bot = soup.select_one(".ready-to-meet-sophiie") or soup.select_one(".ready-to-meet-sophiie-sec")
    if bot:
        btn = bot.select_one(".cmn-btn-txt")
        out["bottomCta"] = {
            "title": text(bot.find("h2")),
            "text": text(bot.find("p")),
            "buttonText": text(btn) or "Learn More",
            "buttonHref": "/free-demo-alt",
        }
    else:
        out["bottomCta"] = {"title": "", "text": "", "buttonText": "Learn More", "buttonHref": "/free-demo-alt"}
    status["bottomCta"] = bool(out["bottomCta"]["title"]) and bool(out["bottomCta"]["text"])

    if not all(status.values()):
        return None, status
    return out, status


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--slug")
    args = ap.parse_args()

    slugs = [args.slug] if args.slug else SLUGS
    summary = []
    for slug in slugs:
        scrape_path = SCRAPE_DIR / f"{slug}.json"
        if not scrape_path.exists():
            print(f"[{slug}] SCRAPE NOT FOUND at {scrape_path}", file=sys.stderr)
            summary.append((slug, "no-scrape", "skipped"))
            continue
        with open(scrape_path) as f:
            scrape = json.load(f)

        parsed, status = parse_one(slug, scrape)
        ok_marks = " ".join(f"{k}={'OK' if v else 'MISSING'}" for k, v in status.items())
        print(f"\n[{slug}]\n  {ok_marks}")

        if parsed is None:
            print(f"  -> SKIPPED")
            summary.append((slug, "incomplete", "skipped"))
            continue

        try:
            model = SolutionFull.model_validate(parsed)
        except ValidationError as e:
            print(f"  -> PYDANTIC FAIL\n{e}")
            summary.append((slug, "pydantic-fail", "skipped"))
            continue

        out_dict = model.model_dump()
        ordered_keys = [
            "slug", "pageTitle", "metaDescription",
            "heroTitle", "heroSubtitle", "heroDescription", "heroImg", "heroButtonText", "heroButtonHref",
            "meetTitle", "meetDesc", "meetImg",
            "featuresTitle", "featuresSubtitle", "features",
            "darkCta",
            "whyChooseTitle", "whyChooseSubtitle", "whyChoose",
            "blogTitle", "blogPosts",
            "faqTitle", "faqSubtitle", "faqs",
            "bottomCta",
        ]
        out_ordered = {k: out_dict[k] for k in ordered_keys if k in out_dict}

        if args.dry_run:
            print(
                f"  -> DRY-RUN OK"
                f" features={len(out_ordered['features'])}"
                f" whyChoose={len(out_ordered['whyChoose'])}"
                f" faqs={len(out_ordered['faqs'])}"
            )
            summary.append((slug, "valid", "dry-run"))
        else:
            target = TARGET_DIR / f"{slug}.json"
            with open(target, "w") as f:
                json.dump(out_ordered, f, indent=2, ensure_ascii=False)
            print(f"  -> WROTE {target.relative_to(REPO_ROOT)}")
            summary.append((slug, "valid", "wrote"))

    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"{'slug':35} {'state':18} {'action':10}")
    for slug, state, action in summary:
        print(f"{slug:35} {state:18} {action:10}")

    if any(state != "valid" for _, state, _ in summary):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
