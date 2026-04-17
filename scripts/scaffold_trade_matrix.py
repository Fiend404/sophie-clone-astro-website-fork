#!/usr/bin/env python3
"""
Scaffold skeleton trade JSONs for every {service} x {industry} combination
that should live under src/data/trades/.

Writes the fields that scripts/rewrite_trade_json.py does NOT touch:
  slug, pageTitle, heroTitle,
  heroSideImg, phoneSectionImg,
  features[].img, steps[].num, steps[].lottie,
  otherTrades (full 6-entry deterministic link graph)

Leaves the fields rewrite_trade_json.py will fill in as short placeholders
(so the JSON is still renderable by Astro even before rewrite):
  metaDescription, heroSubtitle, featuresHeading,
  features[].title, features[].desc,
  steps[].title, steps[].desc,
  faqs[].q, faqs[].a

Usage:
    uv run scripts/scaffold_trade_matrix.py --dry-run
    uv run scripts/scaffold_trade_matrix.py
    uv run scripts/scaffold_trade_matrix.py --services ai-phone-answering
    uv run scripts/scaffold_trade_matrix.py --industries plumber,electricians
"""
import argparse
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TRADES_DIR = REPO_ROOT / "src" / "data" / "trades"
INDUSTRY_LANDING_DIR = REPO_ROOT / "src" / "data" / "industry-landing"
SERVICES_DIR = REPO_ROOT / "src" / "data" / "services"

# 9 services — drops `train-sophiie` (meta-product, poor cross-industry fit)
DEFAULT_SERVICES = [
    "ai-phone-answering",
    "ai-text-messaging",
    "ai-chatbot",
    "ai-email-responder",
    "smart-scheduling",
    "quoting",
    "invoicing",
    "customer-crm",
    "jobs-manager",
]

# industry-landing slug -> Bunny CDN folder token (also used in page slugs).
# Each token must have a folder at sophie-trade-images.b-cdn.net/{token}/.
INDUSTRY_TOKEN_MAP = {
    "air-conditioning-hvac":            "hvac",
    "appliance-repair":                 "appliance-repair",
    "arborist":                         "arborists",
    "auto-detailing":                   "auto-detailing",
    "bricklaying":                      "bricklayers",
    "builders-job":                     "builders",
    "carpenters":                       "carpenters",
    "cleaners":                         "cleaning-services",
    "concreting":                       "concrete-paving",
    "electricians":                     "electricians",
    "fencing":                          "fencing",
    "fire-services":                    "fire-services",
    "flooring":                         "flooring",
    "handyman-property-maintenance":    "handyman",
    "junk-removal":                     "junk-removal",
    "landscaping":                      "landscapers",
    "lawn-care":                        "lawn-care",
    "locksmith":                        "locksmiths",
    "mold-water-damage":                "mold-water-damage",
    "pest-control":                     "pest-control",
    "plastering":                       "plasterers",
    "plumber":                          "plumbers",
    "pool-maintenance":                 "pool-services",
    "pressure-washing":                 "pressure-washing",
    "professional-painters":            "painters",
    "roofing":                          "roofers",
    "solar":                            "solar-installers",
    "window-cleaning":                  "window-cleaners",
}

CDN_BASE = "https://sophie-trade-images.b-cdn.net"

# Lottie animations (4 steps, reused across all skeletons — values frozen).
# Taken from existing trade JSONs (e.g. plumber-invoicing.json steps[].lottie).
LOTTIES = [
    "https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68f1ef53a94fab750c43fb75_ele-anim-1.json",
    "https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68f1f026c410d388038f8318_ele-anim-2.json",
    "https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68f1f06ff9da6bd30333a269_ele-anim-3.json",
    "https://cdn.prod.website-files.com/68d290d293affc6bb3574aeb/68f1f09fed7bfca785fc8da9_ele-anim-4.json",
]

FEATURE_IMG_SLOTS = ["content-5", "content-3", "ai-office", "ai-msg", "improve-customer"]
HERO_SIDE_SLOT = "sec-image"
PHONE_SECTION_SLOT = "ai-office"
OTHER_TRADES_SLOT = "trade-banner"


def load_service(slug: str) -> dict:
    return json.loads((SERVICES_DIR / f"{slug}.json").read_text())


def load_industry(slug: str) -> dict:
    return json.loads((INDUSTRY_LANDING_DIR / f"{slug}.json").read_text())


def make_slug(service_slug: str, industry_token: str) -> str:
    return f"{service_slug}-for-{industry_token}"


def cdn(token: str, slot: str) -> str:
    ext = "jpg"
    return f"{CDN_BASE}/{token}/{slot}.{ext}"


def pick_other_trades(
    service_slug: str,
    industry_slug: str,
    industry_token: str,
    service_title: str,
    industry_label: str,
    all_services: list,
    all_industries: list,
) -> list:
    """Deterministic 6-entry otherTrades link graph:
       - 2 same-industry column mates (other services, this industry)
       - 2 same-service row mates (this service, other industries)
       - 2 hero anchors (industry-landing + service-page)
    """
    entries = []

    # 2 column mates — pick next 2 services in order, wrap around
    idx = all_services.index(service_slug)
    col_mates = [all_services[(idx + 1) % len(all_services)],
                 all_services[(idx + 2) % len(all_services)]]
    for s in col_mates:
        svc = load_service(s)
        svc_title = svc.get("heroTitle", s)
        target_slug = make_slug(s, industry_token)
        entries.append({
            "href": f"/industries-why-sophiies/{target_slug}",
            "img": cdn(industry_token, OTHER_TRADES_SLOT),
            "alt": f"{svc_title} for {industry_label}",
            "title": f"{svc_title} for {industry_label}",
            "description": f"24/7 AI Office Manager for {industry_label}",
        })

    # 2 row mates — pick next 2 industries in order, wrap around
    idx = all_industries.index(industry_slug)
    row_mates = [all_industries[(idx + 1) % len(all_industries)],
                 all_industries[(idx + 2) % len(all_industries)]]
    for i in row_mates:
        ind = load_industry(i)
        ind_label = ind.get("industryLabel", i)
        ind_token = INDUSTRY_TOKEN_MAP[i]
        target_slug = make_slug(service_slug, ind_token)
        entries.append({
            "href": f"/industries-why-sophiies/{target_slug}",
            "img": cdn(ind_token, OTHER_TRADES_SLOT),
            "alt": f"{service_title} for {ind_label}",
            "title": f"{service_title} for {ind_label}",
            "description": f"24/7 AI Office Manager for {ind_label}",
        })

    # 2 hero anchors — industry-landing slug + the service canonical
    entries.append({
        "href": f"/industries-why-sophiies/{industry_slug}",
        "img": cdn(industry_token, OTHER_TRADES_SLOT),
        "alt": f"AI Office Manager for {industry_label}",
        "title": f"AI Office Manager for {industry_label}",
        "description": f"24/7 AI Office Manager for {industry_label} Businesses",
    })
    entries.append({
        "href": f"/{service_slug}",
        "img": cdn(industry_token, OTHER_TRADES_SLOT),
        "alt": service_title,
        "title": service_title,
        "description": f"Sophiie's {service_title} for Australian trade businesses",
    })

    return entries


def build_skeleton(
    service_slug: str,
    industry_slug: str,
    all_services: list,
    all_industries: list,
) -> dict:
    svc = load_service(service_slug)
    ind = load_industry(industry_slug)

    service_title = svc.get("heroTitle", service_slug)
    industry_label = ind.get("industryLabel", industry_slug)
    industry_token = INDUSTRY_TOKEN_MAP[industry_slug]

    slug = make_slug(service_slug, industry_token)
    hero = f"{service_title} for {industry_label}"

    features = []
    for i in range(5):
        features.append({
            "title": f"{service_title} Feature {i+1}",
            "desc": f"Placeholder description for {service_title} in {industry_label}. Rewrite step fills this.",
            "img": cdn(industry_token, FEATURE_IMG_SLOTS[i]),
        })

    steps = []
    for i in range(4):
        steps.append({
            "num": f"{i+1:02d}",
            "title": f"Step {i+1}",
            "desc": f"Placeholder step {i+1} description. Rewrite step fills this.",
            "lottie": LOTTIES[i],
        })

    faqs = []
    for i in range(4):
        faqs.append({
            "q": f"Placeholder FAQ {i+1} for {service_title} in {industry_label}?",
            "a": f"Placeholder answer {i+1}. Rewrite step fills this.",
        })

    other_trades = pick_other_trades(
        service_slug, industry_slug, industry_token,
        service_title, industry_label,
        all_services, all_industries,
    )

    return {
        "slug": slug,
        "pageTitle": f"{hero} | Sophiie AI",
        "metaDescription": f"Sophiie's {service_title.lower()} for {industry_label.lower()} businesses — 24/7 AI office manager that captures, qualifies and books every job.",
        "heroTitle": hero,
        "heroSubtitle": f"24/7 {service_title} for {industry_label} Businesses",
        "featuresHeading": f"Why choose Sophiie's {hero.lower()}?",
        "heroSideImg": cdn(industry_token, HERO_SIDE_SLOT),
        "phoneSectionImg": cdn(industry_token, PHONE_SECTION_SLOT),
        "features": features,
        "steps": steps,
        "faqs": faqs,
        "otherTrades": other_trades,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--services", default=",".join(DEFAULT_SERVICES),
                   help="Comma-separated service slugs (default: 9 services)")
    p.add_argument("--industries", default=",".join(INDUSTRY_TOKEN_MAP.keys()),
                   help="Comma-separated industry-landing slugs (default: all 28)")
    p.add_argument("--out-dir", default=str(TRADES_DIR),
                   help=f"Output directory (default: {TRADES_DIR})")
    p.add_argument("--skip-existing", action="store_true", default=True,
                   help="Skip if target file already exists (default: true)")
    p.add_argument("--overwrite", action="store_true",
                   help="Overwrite existing files")
    p.add_argument("--dry-run", action="store_true",
                   help="Print planned slugs without writing")
    args = p.parse_args()

    out_dir = Path(args.out_dir)
    services = [s.strip() for s in args.services.split(",") if s.strip()]
    industries = [i.strip() for i in args.industries.split(",") if i.strip()]

    # Validate industries are in the token map
    unknown = [i for i in industries if i not in INDUSTRY_TOKEN_MAP]
    if unknown:
        raise SystemExit(f"Unknown industry slugs (not in INDUSTRY_TOKEN_MAP): {unknown}")

    planned = 0
    written = 0
    skipped = 0
    for service_slug in services:
        for industry_slug in industries:
            industry_token = INDUSTRY_TOKEN_MAP[industry_slug]
            slug = make_slug(service_slug, industry_token)
            target = out_dir / f"{slug}.json"
            planned += 1

            if target.exists() and not args.overwrite:
                skipped += 1
                if args.dry_run:
                    print(f"  SKIP (exists)  {slug}")
                continue

            if args.dry_run:
                print(f"  WRITE          {slug}")
                continue

            data = build_skeleton(service_slug, industry_slug, services, industries)
            target.write_text(json.dumps(data, indent=2) + "\n")
            written += 1

    print(f"\nPlanned: {planned}  Written: {written}  Skipped (exists): {skipped}")


if __name__ == "__main__":
    main()
