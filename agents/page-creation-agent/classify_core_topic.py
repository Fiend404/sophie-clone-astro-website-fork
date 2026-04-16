"""Slug → core-topic classifier.

Pure, deterministic slug parser. Given a trade-page slug like
``pest-control-accounting-software``, returns:

    {
      "slug": "pest-control-accounting-software",
      "industry_slug": "pest-control",
      "industry_label": "Pest Control",
      "trade_noun": "pest control technicians",
      "topic_phrase": "accounting software",
      "archetype": "invoicing-billing",
      "aspects": [...7 concrete angle-phrases...],
      "forbidden_fillers": ["AI Phone Answering", ...],
      "feature_slots": [...5 slot hints...],
      "title_tokens": ["pest", "control", "accounting", "software"]
    }

The classifier is slug-only (no external data). Every trade JSON in
``src/data/trades`` can be passed through it without touching the cluster
pipeline. Heuristics are ordered most-specific first so compound trigger
tokens (``load-calculation``, ``quote-to-cash``) win over generic
``software`` / ``app`` fallbacks.

Usage:
    uv run python3 classify_core_topic.py --slug pest-control-accounting-software
    uv run python3 classify_core_topic.py --all
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

TRADES_DIR = Path("/Users/jasper/Desktop/sophie/website/src/data/trades")

# ── Industry detection ──────────────────────────────────────────────────────

# Longest-prefix-first so ``lawn-care`` wins over ``lawn``, etc.
INDUSTRY_PREFIXES: list[tuple[str, str, str]] = [
    # (slug-token-prefix, human label, trade noun used in copy)
    ("appliance-repair", "Appliance Repair", "appliance repair technicians"),
    ("auto-detailing", "Auto Detailing", "auto detailers"),
    ("mobile-auto-detailing", "Mobile Auto Detailing", "mobile auto detailers"),
    ("commercial-flooring", "Commercial Flooring", "commercial flooring contractors"),
    ("retail-flooring", "Retail Flooring", "retail flooring contractors"),
    ("commercial-hvac", "Commercial HVAC", "commercial HVAC contractors"),
    ("commercial-pest-control", "Commercial Pest Control", "commercial pest control operators"),
    ("commercial-cleaning", "Commercial Cleaning", "commercial cleaning services"),
    ("mold-remediation", "Mold Remediation", "mold remediation contractors"),
    ("water-damage-restoration", "Water Damage Restoration", "water damage restoration contractors"),
    ("outdoor-lighting", "Outdoor Lighting", "outdoor lighting installers"),
    ("pest-control", "Pest Control", "pest control operators"),
    ("lawn-care", "Lawn Care", "lawn care crews"),
    ("junk-removal", "Junk Removal", "junk removal operators"),
    ("pressure-washing", "Pressure Washing", "pressure washing operators"),
    ("window-cleaning", "Window Cleaning", "window cleaning crews"),
    ("window-cleaner", "Window Cleaners", "window cleaning crews"),
    ("window-cleaners", "Window Cleaners", "window cleaning crews"),
    ("pool-service", "Pool Service", "pool service technicians"),
    ("concrete-paving", "Concrete & Paving", "concrete and paving contractors"),
    ("concrete-contractor", "Concrete Contractors", "concrete contractors"),
    ("concreting", "Concreting", "concreting contractors"),
    ("paving", "Paving", "paving contractors"),
    ("fence-contractor", "Fence Contractors", "fence contractors"),
    ("fencing", "Fencing", "fencing contractors"),
    ("carpentry", "Carpentry", "carpenters"),
    ("carpenter", "Carpentry", "carpenters"),
    ("cleaning-service", "Cleaning Services", "cleaning service teams"),
    ("cleaning-services", "Cleaning Services", "cleaning service teams"),
    ("cleaning", "Cleaning Services", "cleaning service teams"),
    ("carpet-cleaner", "Carpet Cleaners", "carpet cleaners"),
    ("locksmith", "Locksmith", "locksmiths"),
    ("roofer", "Roofing", "roofers"),
    ("roofing", "Roofing", "roofers"),
    ("roofers", "Roofing", "roofers"),
    ("hvac", "HVAC", "HVAC technicians"),
    ("air-conditioning", "Air Conditioning", "air conditioning technicians"),
    ("handyman", "Handyman", "handyman businesses"),
    ("painter", "Painters", "painters"),
    ("painters", "Painters", "painters"),
    ("painting", "Painting", "painting contractors"),
    ("flooring", "Flooring", "flooring contractors"),
    ("electrician", "Electricians", "electricians"),
    ("electricians", "Electricians", "electricians"),
    ("electrical", "Electrical", "electricians"),
    ("plumber", "Plumbers", "plumbers"),
    ("plumbers", "Plumbers", "plumbers"),
    ("plumbing", "Plumbing", "plumbers"),
    ("landscaper", "Landscapers", "landscapers"),
    ("landscapers", "Landscapers", "landscapers"),
    ("landscaping", "Landscaping", "landscapers"),
    ("arborist", "Arborists", "arborists"),
    ("arborists", "Arborists", "arborists"),
    ("solar-installer", "Solar Installers", "solar installers"),
    ("solar", "Solar", "solar installers"),
    ("tradie", "Tradies", "tradies"),
    ("tradies", "Tradies", "tradies"),
]

# Fallback "for-X" patterns (e.g. crm-for-plumbers, software-for-roofers)
FOR_PATTERNS: list[tuple[str, str, str]] = [
    ("-for-plumbers", "Plumbers", "plumbers"),
    ("-for-electricians", "Electricians", "electricians"),
    ("-for-hvac", "HVAC", "HVAC technicians"),
    ("-for-roofers", "Roofing", "roofers"),
    ("-for-landscapers", "Landscapers", "landscapers"),
    ("-for-lawn-care", "Lawn Care", "lawn care crews"),
    ("-for-painters", "Painters", "painters"),
    ("-for-cleaning-services", "Cleaning Services", "cleaning service teams"),
    ("-for-cleaners", "Cleaners", "cleaners"),
    ("-for-appliance-repair", "Appliance Repair", "appliance repair technicians"),
    ("-for-pest-control", "Pest Control", "pest control operators"),
    ("-for-fencing-business", "Fencing", "fencing contractors"),
    ("-for-fencing-contractors", "Fencing", "fencing contractors"),
    ("-for-concrete-contractors", "Concrete Contractors", "concrete contractors"),
    ("-for-solar-installers", "Solar", "solar installers"),
    ("-for-mobile-auto-detailing-services", "Mobile Auto Detailing", "mobile auto detailers"),
    ("-for-auto-detailing", "Auto Detailing", "auto detailers"),
    ("-for-arborists", "Arborists", "arborists"),
    ("-for-tradies", "Tradies", "tradies"),
    ("-for-carpet-cleaners", "Carpet Cleaners", "carpet cleaners"),
    ("-for-paving-contractors", "Paving Contractors", "paving contractors"),
    ("-for-small-business", "Small Business", "small businesses"),
    ("-for-roofer", "Roofing", "roofers"),
    ("-for-landscapers-to-book-clients", "Landscapers", "landscapers"),
]


def detect_industry(slug: str) -> tuple[str, str, str]:
    """Return ``(industry_slug, industry_label, trade_noun)``."""
    # Check -for-X patterns first (handle "crm-for-plumbers")
    for pat, label, noun in FOR_PATTERNS:
        if slug.endswith(pat):
            industry_slug = pat.lstrip("-").removeprefix("for-")
            return industry_slug, label, noun

    # Prefix match (longest-first ordering in INDUSTRY_PREFIXES)
    for prefix, label, noun in INDUSTRY_PREFIXES:
        if slug == prefix or slug.startswith(prefix + "-"):
            return prefix, label, noun

    # Suffix match for "after-hours-X", "ai-X", "apps-for-X", etc.
    for prefix, label, noun in INDUSTRY_PREFIXES:
        if slug.endswith("-" + prefix):
            return prefix, label, noun

    # Contains match — "mobile-pest-control-software", "enterprise-pest-control-software"
    for prefix, label, noun in INDUSTRY_PREFIXES:
        if ("-" + prefix + "-") in ("-" + slug + "-"):
            return prefix, label, noun

    # Last resort — unknown industry
    return "", "", "service businesses"


# ── Archetype detection ─────────────────────────────────────────────────────

ARCHETYPES: dict[str, dict] = {
    "invoicing-billing": {
        "triggers": [
            "invoicing-software", "invoice-software", "invoice-app", "invoicing",
            "billing-software", "billing",
            "accounting-software", "accounting", "bookkeeping-software", "bookkeeping",
            "payroll-software", "payroll",
            "quote-to-cash", "automated-billing",
            "pos-software",
        ],
        "topic_phrase_override": "{topic}",
        "aspects": [
            "Automated invoice generation the moment a {trade_short} job closes",
            "GST/tax calculation with BAS-ready quarterly reporting",
            "Recurring billing for service contracts and maintenance plans",
            "Two-way Xero, MYOB and QuickBooks sync so books stay clean",
            "Online payment links and automatic bank reconciliation",
            "SMS and email payment reminders that lift on-time pay rates",
            "Branded invoice templates with itemised labour, materials and GST lines",
        ],
        "forbidden_fillers": [
            "AI Phone Answering", "AI Website Chatbot", "AI Messaging",
            "AI Field Management", "Smart Scheduling",
        ],
        "feature_slots": [
            "Core invoice generation + delivery",
            "Accounting-software sync (Xero/MYOB/QuickBooks)",
            "GST / BAS / tax compliance",
            "Payment collection + online pay + reminders",
            "Recurring billing or subscription plans",
        ],
    },
    "estimating-quoting": {
        "triggers": [
            "estimating-software", "estimate-software", "estimate-app", "estimates",
            "estimating", "estimate",
            "quoting-software", "quote-software", "quoting", "quotes",
            "proposal-software", "proposals", "proposal",
            "bid-tracking", "bidding-software", "bid",
            "takeoff-software", "takeoff",
            "pricing-software", "pricing",
        ],
        "aspects": [
            "Digital on-screen takeoffs with {trade_short}-specific measurements",
            "Material, labour and margin calculators tuned to {trade_short} jobs",
            "Branded quote templates with line items, photos and optional extras",
            "Instant-turnaround quotes captured straight from the AI intake",
            "Markup, margin and discount controls that protect the job",
            "Electronic e-signature acceptance that timestamps the deal",
            "One-click quote-to-invoice conversion when the job is done",
        ],
        "forbidden_fillers": [
            "AI Phone Answering", "AI Website Chatbot", "AI Messaging",
            "AI Field Management",
        ],
        "feature_slots": [
            "Takeoff or measurement capture",
            "Material + labour cost calculators",
            "Quote / estimate template + delivery",
            "Pricing / margin controls",
            "E-sign acceptance + quote-to-invoice conversion",
        ],
    },
    "routing": {
        "triggers": [
            "routing-software", "route-software", "routing",
            "fleet-tracking", "fleet-software",
            "logistics-software",
        ],
        "aspects": [
            "Multi-stop route optimisation across the full {trade_short} day",
            "Suburb and zone clustering that cuts fuel and drive time",
            "Real-time re-routing when emergency or cancellation jobs hit",
            "Per-crew route sheets with turn-by-turn navigation handoff",
            "Fuel, mileage and vehicle-cost analytics per route",
            "Recurring route templates for weekly or fortnightly runs",
            "Map-based dispatch board showing every truck's progress",
        ],
        "forbidden_fillers": [
            "AI Phone Answering", "AI Website Chatbot", "AI Messaging",
        ],
        "feature_slots": [
            "Multi-stop optimisation engine",
            "Zone / suburb clustering",
            "Real-time re-routing for urgent jobs",
            "Navigation handoff + driver app",
            "Fuel / mileage analytics",
        ],
    },
    "crm": {
        "triggers": [
            "crm",
            "customer-management", "customer-management-software", "customer-support",
            "marketing-crm", "customer-crm",
        ],
        "aspects": [
            "Single customer profile with every call, SMS, email and job thread",
            "Pipelines that track leads from first enquiry to won {trade_short} work",
            "Tags and segments for recurring, commercial and high-value accounts",
            "Automated follow-up cadences that revive cold leads",
            "Custom fields for {trade_short}-specific service history",
            "Bulk SMS and email campaigns to targeted customer segments",
            "Lifetime-value and repeat-rate reporting on every account",
        ],
        "forbidden_fillers": [
            "AI Phone Answering", "AI Website Chatbot",
        ],
        "feature_slots": [
            "Unified customer profile + timeline",
            "Pipeline + deal stages",
            "Segmentation / tagging",
            "Automated follow-up sequences",
            "Campaign / bulk messaging + reporting",
        ],
    },
    "inventory-tracking": {
        "triggers": [
            "inventory-management", "inventory-software", "inventory",
            "asset-tracking", "tool-tracking", "tool-management",
            "equipment-tracking",
        ],
        "aspects": [
            "Barcode and QR-coded stock counts across every warehouse and van",
            "Van-stock management that follows each {trade_short} truck",
            "Tool check-in / check-out by technician with photo proof",
            "Low-stock alerts that auto-raise purchase orders",
            "Asset depreciation and replacement scheduling",
            "Purchase-order sync with Xero, MYOB or QuickBooks",
            "Job costing that deducts consumables the moment parts are used",
        ],
        "forbidden_fillers": [
            "AI Phone Answering", "AI Website Chatbot", "AI Messaging",
        ],
        "feature_slots": [
            "Stock / parts count + barcode scanning",
            "Van stock / mobile inventory",
            "Tool or asset check-in/out",
            "Reorder alerts + PO automation",
            "Job-costing / consumables deduction",
        ],
    },
    "scheduling-dispatch": {
        "triggers": [
            "scheduling-software", "scheduling-app", "scheduling",
            "appointment-scheduling", "booking-software", "booking",
            "dispatch-software", "dispatch-app", "dispatch",
            "calendar", "scheduler",
        ],
        "aspects": [
            "Live technician availability board with drag-and-drop assignment",
            "Smart dispatch weighing skill, licensing, travel time and job urgency",
            "Same-day emergency slot-insertion that re-shuffles the run",
            "SMS confirmations and on-the-way alerts that cut no-shows",
            "Recurring-job auto-scheduling for maintenance and service plans",
            "Two-way calendar sync with Google, Outlook and ServiceM8",
            "Route-aware booking that fills geographic gaps first",
        ],
        "forbidden_fillers": [
            "AI Website Chatbot", "AI Messaging",
        ],
        "feature_slots": [
            "Availability / calendar board",
            "Smart-dispatch assignment logic",
            "Emergency / same-day triage",
            "Customer confirmations + reminders",
            "Recurring-job auto-scheduling",
        ],
    },
    "answering-receptionist": {
        "triggers": [
            "answering-service", "ai-answering-service",
            "virtual-receptionist", "receptionist",
            "call-center", "call-centre",
            "phone-ai", "ai-phone", "phone-answering",
            "ai-receptionist", "ai-receptionists",
        ],
        "aspects": [
            "24/7 natural-voice call answering with no hold queue",
            "Job qualification by {trade_short} service type and urgency",
            "Emergency vs standard triage that dispatches the right crew",
            "Direct calendar booking during the call, not after",
            "Transcripts, summary and sentiment scored on every call",
            "After-hours overflow that rolls over from your day receptionist",
            "Caller identification tied to past {trade_short} jobs",
        ],
        "forbidden_fillers": [],
        "feature_slots": [
            "24/7 natural-voice call answering",
            "Job qualification + triage",
            "Live calendar booking mid-call",
            "After-hours overflow / rollover",
            "Transcripts + call analytics",
        ],
    },
    "chatbot-messaging": {
        "triggers": [
            "chatbot", "bot",
            "sms", "text-messaging", "messaging",
            "conversational-ai",
        ],
        "aspects": [
            "Web chatbot on your {trade_short} site with lead capture",
            "SMS auto-responders that thread replies back to the job",
            "Appointment confirmations and on-the-way notifications",
            "Post-job review and feedback SMS to lift Google rating",
            "Unified SMS + email inbox tied to the customer timeline",
            "Missed-call text-back that recovers lost leads inside a minute",
            "Out-of-hours chat that books jobs while you sleep",
        ],
        "forbidden_fillers": ["AI Phone Answering"],
        "feature_slots": [
            "Web chat widget + lead capture",
            "SMS auto-responders",
            "Reminders / confirmations",
            "Review / feedback requests",
            "Unified inbox + missed-call text-back",
        ],
    },
    "lead-gen-marketing": {
        "triggers": [
            "lead-generation", "lead-management", "leads", "lead-prospecting",
            "marketing-software", "marketing-automation",
            "marketing-for", "ai-marketing", "marketing-tools", "marketing-solutions",
            "marketing",
            "sales-software", "sales",
            "review-management", "online-review-management",
            "reputation-management",
            "website-builder",
        ],
        "aspects": [
            "Google Business Profile and map-pack optimisation for {trade_short}",
            "Automated SMS review requests after every completed job",
            "Lead-capture web forms with instant SMS and call follow-up",
            "Paid-ad landing pages wired straight into the calendar",
            "Referral tracking and reward campaigns for existing customers",
            "Missed-call text-back that saves lost leads in real time",
            "Per-channel lead attribution (Google, Facebook, referral, organic)",
        ],
        "forbidden_fillers": ["AI Phone Answering"],
        "feature_slots": [
            "Lead capture + attribution",
            "Review generation + reputation",
            "Paid-ad / landing-page conversion",
            "Referral / retention campaigns",
            "Missed-call text-back recovery",
        ],
    },
    "load-calc-technical": {
        "triggers": [
            "load-calculation", "load-calc",
            "design-software",
            "measure-software", "measurement-software",
            "calculator",
        ],
        "aspects": [
            "Manual-J style room-by-room heat-load calculations",
            "BTU sizing and equipment-selection guidance",
            "Duct, pipe or electrical sizing calculators",
            "Energy-efficiency and code-compliance outputs",
            "Stamped engineering PDFs and submittal-ready reports",
            "Version control on every calculation revision",
            "Direct import of measurements from field-capture apps",
        ],
        "forbidden_fillers": [
            "AI Phone Answering", "AI Website Chatbot", "AI Messaging",
        ],
        "feature_slots": [
            "Core calculation engine",
            "Sizing / selection recommendations",
            "Code-compliance / standards output",
            "Reporting / PDF export",
            "Measurement import / revisions",
        ],
    },
    "training-hr": {
        "triggers": [
            "training",
            "staff-scheduling", "staffing",
        ],
        "aspects": [
            "Onboarding checklists for new {trade_short} technicians",
            "Certification and licence-expiry tracking with renewal alerts",
            "Scenario-based SOP libraries searchable on mobile",
            "Knowledge base that travels to the van and the job site",
            "Shift rostering with availability and leave requests",
            "Per-technician performance dashboards tied to job outcomes",
            "Compliance audit trails for insurance and ATO record-keeping",
        ],
        "forbidden_fillers": [],
        "feature_slots": [
            "Onboarding + SOP library",
            "Certification / licence tracking",
            "Knowledge base / field reference",
            "Shift rostering + availability",
            "Performance dashboards + compliance",
        ],
    },
    "field-service-management": {
        # Broad catch-all for "management-software", "business-software",
        # "contractor-software", "app", "platform", "system", "tool", "portal"
        "triggers": [
            "management-software", "business-software", "contractor-software",
            "service-software", "shop-software", "company-software",
            "software-solution", "software",
            "work-order", "work-order-software",
            "job-management", "job-costing", "job-tracking", "job-costing-software",
            "field-service", "field-service-software", "field-management",
            "app", "platform", "system", "tool", "portal", "center", "centre",
            "automation-tools", "workflow-automation",
            "service-agreement", "service-agreement-software",
            "inspection-software",
            "daily-log", "daily-log-app",
            "change-order", "time-and-expense-tracking",
            "reporting-software",
            "financing",
        ],
        "aspects": [
            "End-to-end {trade_short} job lifecycle from enquiry to paid",
            "Before, during and after photos attached to every job record",
            "Digital sign-off and proof-of-service the customer signs on-site",
            "Team timesheets, labour tracking and job-costing in one view",
            "Service history, warranty and maintenance-contract renewals",
            "Mobile app that gives on-site technicians the full job pack",
            "Role-based dashboards for owners, dispatchers and field crews",
        ],
        "forbidden_fillers": [],
        "feature_slots": [
            "Job lifecycle / work-order management",
            "On-site capture (photos, notes, sign-off)",
            "Timesheets + labour / job costing",
            "Service history + maintenance contracts",
            "Mobile field app + dashboards",
        ],
    },
    "ai-generic": {
        # Slug like "ai-for-plumbers" — broad AI pitch for the trade as a whole
        "triggers": [
            "ai-for-",
        ],
        "aspects": [
            "24/7 AI phone answering with {trade_short} job qualification",
            "AI-powered scheduling that slots jobs into the right calendar gap",
            "AI field management that keeps jobs, photos and notes on one timeline",
            "AI SMS and email messaging threading replies back to the job",
            "AI web chatbot that converts browsing {trade_short} visitors into booked jobs",
            "AI quote and invoice automation that closes the loop after every job",
            "AI customer timeline unifying every call, message and service visit",
        ],
        "forbidden_fillers": [],
        "feature_slots": [
            "AI phone answering + triage",
            "AI scheduling / dispatch",
            "AI field management + records",
            "AI SMS / email threading",
            "AI web chat + quote/invoice automation",
        ],
    },
}


def detect_archetype(slug: str) -> str:
    """Return the archetype key. Most-specific triggers win."""
    s = slug

    # Priority 1 — ai-for-X is a distinct archetype
    if s.startswith("ai-for-"):
        return "ai-generic"

    # Priority 2 — longest trigger tokens first (sort triggers by length desc)
    trigger_matches: list[tuple[int, str]] = []
    for arch, spec in ARCHETYPES.items():
        for trig in spec["triggers"]:
            if trig == "ai-for-":
                continue
            # Must match on a slug boundary (hyphen or end)
            pattern = rf"(?:^|-){re.escape(trig)}(?:$|-)"
            if re.search(pattern, s):
                trigger_matches.append((len(trig), arch))

    if trigger_matches:
        # Longest, most specific trigger wins
        trigger_matches.sort(key=lambda t: t[0], reverse=True)
        return trigger_matches[0][1]

    # Priority 3 — slug starts with "ai-" (ai-plumber, ai-handyman, ai-painters)
    if s.startswith("ai-"):
        return "ai-generic"

    # Priority 4 — fallback
    return "field-service-management"


# ── Topic-phrase extraction ────────────────────────────────────────────────

def extract_topic_phrase(slug: str, industry_slug: str, archetype: str) -> str:
    """Strip the industry prefix and ``-for-trade`` suffix to yield the topic."""
    s = slug

    # Strip industry prefix if present
    if industry_slug and s.startswith(industry_slug + "-"):
        s = s[len(industry_slug) + 1:]

    # Strip "-for-<trade>" / "for-<trade>" suffix
    s = re.sub(r"-for-[a-z-]+$", "", s)

    # Strip redundant industry keywords if they snuck in
    if industry_slug and s.endswith("-" + industry_slug):
        s = s[: -(len(industry_slug) + 1)]

    if not s or s == industry_slug:
        # e.g. slug == "electricians" or "plumbers" — bare trade page
        return ""

    return s.replace("-", " ")


# ── Title token extraction ─────────────────────────────────────────────────

STOPWORDS = {
    "for", "and", "the", "to", "with", "of", "on", "in", "a", "an", "is",
    "ai",  # too generic to require in pageTitle
}


def title_tokens(slug: str) -> list[str]:
    """Tokens that pageTitle must contain (core topic keywords, no stopwords)."""
    toks = [t for t in slug.split("-") if t not in STOPWORDS and len(t) > 1]
    return toks


# ── Main classifier ─────────────────────────────────────────────────────────

def classify(slug: str) -> dict:
    industry_slug, industry_label, trade_noun = detect_industry(slug)
    archetype = detect_archetype(slug)
    spec = ARCHETYPES[archetype]
    topic_phrase = extract_topic_phrase(slug, industry_slug, archetype)

    # Short-form trade name for aspect templating ("plumbers", "HVAC", ...)
    trade_short = (
        industry_label.lower()
        if industry_label
        else "service business"
    )

    aspects = [a.format(trade_short=trade_short) for a in spec["aspects"]]

    return {
        "slug": slug,
        "industry_slug": industry_slug,
        "industry_label": industry_label,
        "trade_noun": trade_noun,
        "topic_phrase": topic_phrase,
        "archetype": archetype,
        "aspects": aspects,
        "forbidden_fillers": list(spec["forbidden_fillers"]),
        "feature_slots": list(spec["feature_slots"]),
        "title_tokens": title_tokens(slug),
    }


# ── Topic-coverage scoring for validation ──────────────────────────────────

def aspect_keywords(aspects: list[str]) -> list[str]:
    """Extract lowercase keyword terms from aspect phrases for coverage scoring."""
    keywords: set[str] = set()
    for phrase in aspects:
        for tok in re.findall(r"[A-Za-z][A-Za-z-]+", phrase):
            t = tok.lower()
            if len(t) > 3 and t not in STOPWORDS and t not in {
                "with", "that", "from", "into", "your", "every", "right",
                "real", "per", "the", "and", "this", "they", "them", "when",
                "then", "also", "after", "before", "across", "over",
            }:
                keywords.add(t)
    return sorted(keywords)


def score_coverage(page_json: dict, classification: dict) -> dict:
    """Return coverage stats for a generated page against its classification."""
    # Collect all text the user would read
    blob = " ".join([
        page_json.get("pageTitle", ""),
        page_json.get("metaDescription", ""),
        page_json.get("heroTitle", ""),
        page_json.get("heroSubtitle", ""),
        page_json.get("featuresHeading", ""),
        *[f.get("title", "") + " " + f.get("desc", "") for f in page_json.get("features", [])],
        *[s.get("title", "") + " " + s.get("desc", "") for s in page_json.get("steps", [])],
        *[q.get("q", "") + " " + q.get("a", "") for q in page_json.get("faqs", [])],
    ]).lower()

    # Score title token coverage
    tokens = classification["title_tokens"]
    title_text = page_json.get("pageTitle", "").lower()
    missing_title_tokens = [t for t in tokens if t not in title_text]

    # Score aspect coverage (how many of the 5-7 aspect concepts appear somewhere)
    aspect_hits: list[dict] = []
    for aspect in classification["aspects"]:
        # Use 2-3 distinctive nouns from the aspect as proxy
        nouns = [
            w.lower() for w in re.findall(r"[A-Za-z][A-Za-z-]{4,}", aspect)
            if w.lower() not in STOPWORDS
            and w.lower() not in {
                "across", "every", "right", "jobs", "this", "with",
                "that", "from", "into", "your",
            }
        ][:4]
        hit = any(n in blob for n in nouns)
        aspect_hits.append({"aspect": aspect, "nouns": nouns, "hit": hit})

    covered = sum(1 for a in aspect_hits if a["hit"])

    # Forbidden-filler detection in feature titles
    feature_titles = [
        (f.get("title") or "").lower() for f in page_json.get("features", [])
    ]
    forbidden_hits = []
    for ff in classification["forbidden_fillers"]:
        ff_lower = ff.lower()
        for idx, ft in enumerate(feature_titles):
            if ff_lower in ft:
                forbidden_hits.append({"feature_index": idx, "filler": ff})

    return {
        "aspect_coverage": f"{covered}/{len(aspect_hits)}",
        "aspect_covered_count": covered,
        "aspect_total": len(aspect_hits),
        "aspect_hits": aspect_hits,
        "missing_title_tokens": missing_title_tokens,
        "forbidden_filler_hits": forbidden_hits,
    }


# ── CLI ─────────────────────────────────────────────────────────────────────

def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--slug", help="Classify a single slug")
    g.add_argument("--all", action="store_true", help="Classify every slug in src/data/trades/")
    p.add_argument("--score", action="store_true", help="When --all, also print coverage against the existing JSON")
    p.add_argument("--archetypes", action="store_true", help="List all archetypes and their triggers")
    args = p.parse_args()

    if args.archetypes:
        out = {k: v["triggers"] for k, v in ARCHETYPES.items()}
        print(json.dumps(out, indent=2))
        return

    if args.slug:
        print(json.dumps(classify(args.slug), indent=2, ensure_ascii=False))
        return

    if args.all:
        slugs = sorted(p.stem for p in TRADES_DIR.glob("*.json") if p.stem != "trades")
        summary = {"total": len(slugs), "by_archetype": {}, "rows": []}
        for slug in slugs:
            c = classify(slug)
            summary["by_archetype"].setdefault(c["archetype"], 0)
            summary["by_archetype"][c["archetype"]] += 1
            row = {
                "slug": slug,
                "industry": c["industry_label"],
                "archetype": c["archetype"],
                "topic_phrase": c["topic_phrase"],
            }
            if args.score:
                try:
                    data = json.loads((TRADES_DIR / f"{slug}.json").read_text())
                    row["coverage"] = score_coverage(data, c)["aspect_coverage"]
                except Exception as e:
                    row["coverage"] = f"ERR: {e}"
            summary["rows"].append(row)
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return

    p.print_help()


if __name__ == "__main__":
    main()
