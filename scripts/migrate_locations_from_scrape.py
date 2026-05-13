"""
Convert variant-A location stubs to full LocationFull pages by parsing the
live-site scrapes saved at /tmp/locations/{slug}.json.

Usage:
    uv run --with beautifulsoup4 --with lxml --with pydantic python scripts/migrate_locations_from_scrape.py [--dry-run] [--slug SLUG]

Source pages: https://www.sophiie.ai/location/{au,nz,uk,us}
"""
import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Any
from urllib.parse import urlparse, urlunparse

from bs4 import BeautifulSoup, Tag
from pydantic import BaseModel, ValidationError, conlist

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRAPE_DIR = Path("/tmp/locations")
TARGET_DIR = REPO_ROOT / "src" / "data" / "locations"

SLUGS = ["au", "nz", "uk", "us"]

WEBFLOW_CHROME_CDN = "68d290d293affc6bb3574aeb"


class WorkflowItem(BaseModel):
    title: str
    desc: str
    img: str = ""
    ctaText: str = "Learn more"
    ctaHref: str = ""


class Region(BaseModel):
    title: str
    desc: str
    img: str = ""


class Stat(BaseModel):
    value: str
    label: str


class Pillar(BaseModel):
    title: str
    desc: str
    href: str
    img: str


class AudioSample(BaseModel):
    name: str
    role: str
    img: str
    audio: str


class Faq(BaseModel):
    q: str
    a: str


class DarkCta(BaseModel):
    title: str
    subtitle: str


class BottomCta(BaseModel):
    title: str
    subtitle: str
    ctaText: str
    ctaHref: str


class LocationFull(BaseModel):
    slug: str
    countryName: str
    countryCode: str
    flag: str
    pageTitle: str
    metaDescription: str

    heroH1: str
    heroSubtitle: str
    heroBgImg: str
    heroPhotoImg: str = ""
    heroChips: list[str] = []
    phoneFormTitle: str = "Receive a phone call from Sophiie"

    workflowTitle: str
    workflowSubtitle: str = ""
    workflowItems: conlist(WorkflowItem, min_length=4, max_length=4)

    regionsTitle: str
    regionsSubtitle: str = ""
    regions: conlist(Region, min_length=4, max_length=4)

    stats: conlist(Stat, min_length=4, max_length=4)

    pillarsTitle: str
    pillarsSubtitle: str
    pillars: conlist(Pillar, min_length=15, max_length=24)

    audioTitle: str
    audioSubtitle: str
    audioSamples: conlist(AudioSample, min_length=3, max_length=6)

    darkCta: DarkCta
    faqTitle: str = "Frequently asked questions"
    faqs: conlist(Faq, min_length=5, max_length=8)
    bottomCta: BottomCta


COUNTRY_DEFAULTS = {
    "au": ("Australia", "AU", "/flags/au.svg"),
    "nz": ("New Zealand", "NZ", "/flags/nz.svg"),
    "uk": ("United Kingdom", "UK", "/flags/gb.svg"),
    "us": ("United States", "US", "/flags/us.svg"),
}


def text(el: Optional[Tag]) -> str:
    return el.get_text(strip=True) if el else ""


def strip_tracking_qs(url: str) -> str:
    if not url:
        return url
    try:
        p = urlparse(url)
        return urlunparse((p.scheme, p.netloc, p.path, "", "", ""))
    except Exception:
        return url


def parse_one(slug: str, scrape: dict) -> tuple[Optional[dict], dict[str, bool]]:
    html = scrape.get("fullHtml") or ""
    soup = BeautifulSoup(html, "lxml")
    status: dict[str, bool] = {}
    out: dict[str, Any] = {"slug": slug}

    country_name, country_code, flag = COUNTRY_DEFAULTS[slug]
    out["countryName"] = country_name
    out["countryCode"] = country_code
    out["flag"] = flag

    meta = scrape.get("meta", {})
    out["pageTitle"] = meta.get("title", "").strip()
    out["metaDescription"] = meta.get("description", "").strip()
    status["meta"] = bool(out["pageTitle"] and out["metaDescription"])

    # 1. Hero
    hero = soup.select_one(".banner-sec.location-banner")
    if hero:
        h1 = hero.find("h1")
        phone = hero.select_one(".receive-ph-box-outer")
        subtitle = ""
        for p in hero.find_all("p"):
            if phone and phone in p.parents:
                continue
            t = text(p)
            if t and len(t) > 30:
                subtitle = t
                break
        out["heroH1"] = text(h1)
        out["heroSubtitle"] = subtitle
        bg_src = ""
        for img in hero.find_all("img"):
            src = img.get("src", "")
            if not src:
                continue
            if phone and phone in img.parents:
                continue
            if "play-icon" in src or "pause" in src:
                continue
            bg_src = src
            break
        out["heroBgImg"] = bg_src
    else:
        out["heroH1"] = out["heroSubtitle"] = out["heroBgImg"] = ""
    status["hero"] = all([out["heroH1"], out["heroSubtitle"], out["heroBgImg"]])

    # 1b. Hero chips (banner-upper bullet list: "Never Miss a Call", etc.)
    out["heroChips"] = [text(li) for li in soup.select(".loc-banner-white-list-item") if text(li)]
    status["heroChips"] = len(out["heroChips"]) >= 2

    # 1c. Hero photo (in trade-form-sec.for-location alongside the phone form)
    photo_src = ""
    tf = soup.select_one(".trade-form-sec.for-location")
    if tf:
        for img in tf.find_all("img"):
            s = img.get("src", "")
            if not s or ".svg" in s or "play-icon" in s or "pause" in s:
                continue
            photo_src = s
            break
    out["heroPhotoImg"] = photo_src
    status["heroPhoto"] = bool(photo_src)

    out["phoneFormTitle"] = "Receive a phone call from Sophiie"

    # 3. Workflow — find H2 in .seco-rich-txt that is NOT inside the regions section
    workflow_h2 = None
    workflow_subtitle = ""
    for rt in soup.select(".seco-rich-txt"):
        cls_list = rt.get("class") or []
        if "sm" in cls_list:
            continue
        h2 = rt.find("h2")
        if h2 and "Workflow" in text(h2) or (h2 and "Sophiie" in text(h2) and "What Sophiie" in text(h2) or "How Sophiie" in text(h2)):
            workflow_h2 = h2
            workflow_subtitle = text(rt.find("p"))
            break
    # If not found, fall back to first non-sm seco-rich-txt
    if workflow_h2 is None:
        for rt in soup.select(".seco-rich-txt"):
            cls_list = rt.get("class") or []
            if "sm" in cls_list:
                continue
            h2 = rt.find("h2")
            if h2:
                workflow_h2 = h2
                workflow_subtitle = text(rt.find("p"))
                break
    out["workflowTitle"] = text(workflow_h2) if workflow_h2 else ""
    out["workflowSubtitle"] = workflow_subtitle

    cards: list[Tag] = []
    if workflow_h2:
        sec = workflow_h2
        for _ in range(10):
            sec = sec.parent
            if sec is None:
                break
            found_cards = sec.select(".elctrcns-hw-it-rgt-clm")
            if len(found_cards) >= 4:
                cards = found_cards[:4]
                break
    # Per-card CTA hrefs are consistent across slugs (verified via js_exec re-scrape).
    WORKFLOW_CTA_HREFS = [
        "/services/ai-phone-answering",
        "/services/smart-scheduling",
        "/services/ai-phone-answering",
        "/services/ai-email-responder",
    ]
    workflow_items: list[dict] = []
    for i, c in enumerate(cards):
        h3 = c.find(["h3", "h4"])
        p = c.find("p")
        row = c.parent
        img_src = ""
        if row is not None:
            img_el = row.select_one(".elctrcns-hw-it-lft-img-wpr img")
            if img_el:
                img_src = img_el.get("src", "")
        # Find a CTA anchor inside the right-column card; fall back to canonical href list
        cta_href = WORKFLOW_CTA_HREFS[i] if i < len(WORKFLOW_CTA_HREFS) else ""
        a = c.find("a", href=True)
        if a:
            href = strip_tracking_qs(a.get("href"))
            if "sophiie.ai" in href:
                href = urlparse(href).path
            if href:
                cta_href = href
        if h3 and p:
            workflow_items.append({
                "title": text(h3),
                "desc": text(p),
                "img": img_src,
                "ctaText": "Learn more",
                "ctaHref": cta_href,
            })
    out["workflowItems"] = workflow_items[:4]
    status["workflow"] = bool(out["workflowTitle"]) and len(out["workflowItems"]) == 4

    # 4. Regions
    regions_h2 = None
    regions_subtitle = ""
    for rt in soup.select(".seco-rich-txt"):
        cls_list = rt.get("class") or []
        if "sm" in cls_list:
            h2 = rt.find("h2")
            if h2:
                regions_h2 = h2
                regions_subtitle = text(rt.find("p"))
                break
    if not regions_h2:
        sa = soup.select_one(".serving-area")
        if sa:
            regions_h2 = sa.find("h2")
    out["regionsTitle"] = text(regions_h2)
    out["regionsSubtitle"] = regions_subtitle

    seen_r = set()
    regions: list[dict] = []
    for box in soup.select(".serving-area-wrp-box"):
        h3 = box.find(["h3", "h4"])
        p = box.find("p")
        img_el = box.select_one(".serving-area-wrp-figure-img") or box.find("img")
        img_src = img_el.get("src", "") if img_el else ""
        if h3 and p:
            t = text(h3)
            if t in seen_r:
                continue
            seen_r.add(t)
            regions.append({"title": t, "desc": text(p), "img": img_src})
    out["regions"] = regions[:4]
    status["regions"] = bool(out["regionsTitle"]) and len(out["regions"]) == 4

    # 5. Stats
    stats: list[dict] = []
    for box in soup.select(".location-counting-box"):
        title_el = box.select_one(".location-counting-title") or box.find(["h3", "h4"])
        label_el = box.select_one(".location-counting-para") or box.find("p")
        if title_el and label_el:
            stats.append({"value": text(title_el), "label": text(label_el)})
    out["stats"] = stats[:4]
    status["stats"] = len(out["stats"]) == 4

    # 6. Pillars
    pillars: list[dict] = []
    seen_p = set()
    for c in soup.select(".hm-industry-sldr-card"):
        h3 = c.find("h3")
        if not h3:
            continue
        t = text(h3)
        if t in seen_p or not t:
            continue
        seen_p.add(t)
        p_desc = c.find("p")
        a = c.find("a", href=True)
        img_src = ""
        for im in c.find_all("img"):
            s = im.get("src", "")
            if s and WEBFLOW_CHROME_CDN not in s:
                img_src = s
                break
        href = strip_tracking_qs(a.get("href")) if a else ""
        if "sophiie.ai" in href:
            href = urlparse(href).path
        pillars.append({
            "title": t,
            "desc": text(p_desc),
            "href": href,
            "img": img_src,
        })
    out["pillars"] = pillars[:24]

    industry_hd = soup.select_one(".industry-hd-lft")
    pillar_h2 = industry_hd.find("h2") if industry_hd else None
    pillar_subtitle = ""
    if industry_hd:
        p_sub = industry_hd.find("p")
        if p_sub:
            pillar_subtitle = text(p_sub)
    out["pillarsTitle"] = text(pillar_h2)
    out["pillarsSubtitle"] = pillar_subtitle
    status["pillars"] = bool(out["pillarsTitle"]) and 15 <= len(out["pillars"]) <= 24

    # 7. Audio
    audio_samples: list[dict] = []
    seen_audio = set()
    for c in soup.select(".listen-sldr-card.audio-player"):
        name_el = c.select_one(".listen-sldr-cd-title") or c.find("h3")
        role_el = c.select_one(".listen-sldr-cd-para") or c.find("p")
        img_el = c.select_one(".listen-sldr-cd-img") or c.find("img")
        source_el = c.find("source")
        if name_el and role_el and source_el:
            name = text(name_el)
            if name in seen_audio:
                continue
            seen_audio.add(name)
            audio_samples.append({
                "name": name,
                "role": text(role_el),
                "img": img_el.get("src", "") if img_el else "",
                "audio": source_el.get("src", ""),
            })
    out["audioSamples"] = audio_samples[:6]

    audio_hd = soup.select_one(".listen-hd-lft")
    out["audioTitle"] = text(audio_hd.find("h2")) if audio_hd else ""
    audio_p = audio_hd.find("p") if audio_hd else None
    out["audioSubtitle"] = text(audio_p) if audio_p else ""
    status["audio"] = bool(out["audioTitle"]) and 3 <= len(out["audioSamples"]) <= 6

    # 8. Dark CTA
    dc = soup.select_one(".location-cta-box-inner-content")
    if dc:
        out["darkCta"] = {"title": text(dc.find("h2")), "subtitle": text(dc.find("p"))}
    else:
        out["darkCta"] = {"title": "", "subtitle": ""}
    status["darkCta"] = all(out["darkCta"].values())

    # 9. FAQ
    out["faqs"] = [{"q": f["q"], "a": f["a"]} for f in scrape.get("faqs", [])][:8]
    out["faqTitle"] = "Frequently asked questions"
    status["faqs"] = 5 <= len(out["faqs"]) <= 8

    # 10. Bottom CTA
    agt = soup.select_one(".agt-content")
    if agt:
        h2 = agt.find("h2")
        p = agt.find("p")
        a = agt.find("a")
        cta_href = strip_tracking_qs(a.get("href", "")) if a else ""
        if "sophiie.ai" in cta_href:
            cta_href = urlparse(cta_href).path
        out["bottomCta"] = {
            "title": text(h2),
            "subtitle": text(p),
            "ctaText": text(a) if a else "",
            "ctaHref": cta_href or "/free-demo-alt",
        }
    else:
        out["bottomCta"] = {"title": "", "subtitle": "", "ctaText": "", "ctaHref": ""}
    status["bottomCta"] = all([
        out["bottomCta"]["title"],
        out["bottomCta"]["subtitle"],
        out["bottomCta"]["ctaText"],
        out["bottomCta"]["ctaHref"],
    ])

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
            print(f"  -> SKIPPED (one or more sections MISSING)")
            summary.append((slug, "incomplete", "skipped"))
            continue

        try:
            model = LocationFull.model_validate(parsed)
        except ValidationError as e:
            print(f"  -> PYDANTIC FAIL\n{e}")
            summary.append((slug, "pydantic-fail", "skipped"))
            continue

        out_dict = model.model_dump()
        ordered_keys = [
            "slug", "countryName", "countryCode", "flag",
            "pageTitle", "metaDescription",
            "heroH1", "heroSubtitle", "heroBgImg", "heroPhotoImg", "heroChips",
            "phoneFormTitle",
            "workflowTitle", "workflowSubtitle", "workflowItems",
            "regionsTitle", "regionsSubtitle", "regions",
            "stats",
            "pillarsTitle", "pillarsSubtitle", "pillars",
            "audioTitle", "audioSubtitle", "audioSamples",
            "darkCta",
            "faqTitle", "faqs",
            "bottomCta",
        ]
        out_ordered = {k: out_dict[k] for k in ordered_keys if k in out_dict}

        if args.dry_run:
            print(
                f"  -> DRY-RUN OK"
                f" workflow={len(out_ordered['workflowItems'])}"
                f" regions={len(out_ordered['regions'])}"
                f" stats={len(out_ordered['stats'])}"
                f" pillars={len(out_ordered['pillars'])}"
                f" audio={len(out_ordered['audioSamples'])}"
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
    print(f"{'slug':6} {'state':18} {'action':10}")
    for slug, state, action in summary:
        print(f"{slug:6} {state:18} {action:10}")

    if any(state != "valid" for _, state, _ in summary):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
