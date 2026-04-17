"""Generate industry-specific trade page images using nano banana (Gemini 3 Flash Image).

Creates 7 images per industry matching the electrician template compositions and
exact dimensions, then uploads them to a single Bunny storage+pull zone so the
resulting URLs can be dropped straight into industries-why-sophiies JSON files.

Usage:
  uv run --with curl_cffi --with pillow --with tqdm python3 generate_industry_images.py --all
  uv run --with curl_cffi --with pillow --with tqdm python3 generate_industry_images.py --industry electricians
  uv run --with curl_cffi --with pillow --with tqdm python3 generate_industry_images.py --industry electricians --slot trade-banner
  uv run --with curl_cffi --with pillow --with tqdm python3 generate_industry_images.py --dry-run --industry electricians

Outputs:
  ./generated-images/{industry}/{slot}.jpg   local copy (resized to exact target dims)
  https://{zone}.b-cdn.net/{industry}/{slot}.jpg  CDN URL (written to industry_images.json)
"""
import argparse
import base64
import io
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from curl_cffi import requests
from PIL import Image
from tqdm import tqdm

SCRIPT_DIR = Path(__file__).parent
OUTPUT_DIR = SCRIPT_DIR / "generated-images"
URL_MAP_PATH = SCRIPT_DIR / "industry_images.json"
SCORES_PATH = SCRIPT_DIR / "verification_scores.json"

OPENROUTER_API_KEY = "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"
OPENROUTER_MODEL = "google/gemini-3-pro-image-preview"
VERIFY_MODEL = "google/gemini-2.5-flash"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_THRESHOLD = 75
DEFAULT_MAX_ATTEMPTS = 3

BUNNY_STORAGE_ZONE = "sophie-trade-images"
BUNNY_API_BASE = "https://api.bunny.net"
BUNNY_STORAGE_BASE = "https://storage.bunnycdn.com"
ENV_FILE = os.path.expanduser("~/.env")
BUNNY_EMAIL = "jasperfyfe4@gmail.com"
BUNNY_PASSWORD = "@@EWWjf15css"

MAX_RETRIES = 2

INDUSTRIES = [
    "appliance-repair",
    "arborists",
    "auto-detailing",
    "bricklayers",
    "builders",
    "carpenters",
    "carpet-cleaners",
    "cleaning-services",
    "concreting",
    "electricians",
    "fencing",
    "fire-services",
    "flooring",
    "handyman",
    "hvac",
    "junk-removal",
    "landscapers",
    "lawn-care",
    "locksmiths",
    "mold-remediation",
    "outdoor-lighting",
    "painters",
    "paving-contractors",
    "pest-control",
    "plasterers",
    "plumbers",
    "pool-services",
    "pressure-washing",
    "roofers",
    "solar-installers",
    "tradies",
    "water-damage-restoration",
    "window-cleaners",
]

INDUSTRY_CONTEXT = {
    "appliance-repair": {
        "worker": "appliance repair technician",
        "ppe": "branded polo shirt and cap",
        "core_activity": "repairing a residential front-loader washing machine with the front panel open",
        "site": "inside a tidy laundry room",
        "tools": "multimeter, screwdrivers and replacement parts",
        "service_question": "How much to fix my fridge?",
    },
    "auto-detailing": {
        "worker": "auto detailer",
        "ppe": "polo shirt and black gloves",
        "core_activity": "polishing the bonnet of a luxury car with a dual-action buffer",
        "site": "inside a bright detailing workshop",
        "tools": "microfibre cloths, polish and a buffing machine",
        "service_question": "How much for a full interior and exterior detail?",
    },
    "cleaning-services": {
        "worker": "professional cleaner",
        "ppe": "branded polo shirt and rubber gloves",
        "core_activity": "wiping down a kitchen benchtop to a streak-free finish",
        "site": "in a bright modern residential kitchen",
        "tools": "spray bottles, microfibre cloths and a vacuum",
        "service_question": "How much for a weekly house clean?",
    },
    "electricians": {
        "worker": "electrician",
        "ppe": "hi-vis vest and hardhat",
        "core_activity": "testing a residential switchboard with a multimeter",
        "site": "at an open residential switchboard",
        "tools": "multimeter, insulated screwdrivers and cable",
        "service_question": "What's the price to upgrade a switchboard?",
    },
    "junk-removal": {
        "worker": "junk removal worker",
        "ppe": "hi-vis shirt and work gloves",
        "core_activity": "loading an old couch into the back of a branded removal truck",
        "site": "on a suburban driveway",
        "tools": "moving straps, a dolly and a removal truck",
        "service_question": "How much to haul away old furniture?",
    },
    "landscapers": {
        "worker": "landscaper",
        "ppe": "work shirt and leather gloves",
        "core_activity": "planting fresh shrubs in a newly mulched garden bed",
        "site": "in a landscaped suburban backyard",
        "tools": "spade, wheelbarrow and mulch",
        "service_question": "How much for a full backyard landscape?",
    },
    "lawn-care": {
        "worker": "lawn care professional",
        "ppe": "branded polo and cap",
        "core_activity": "operating a commercial ride-on mower on a lush green front lawn",
        "site": "on a pristine suburban lawn",
        "tools": "ride-on mower, line trimmer and blower",
        "service_question": "How much for a weekly mow and edge?",
    },
    "painters": {
        "worker": "house painter",
        "ppe": "stark bright-white painter overalls (the overalls must be pure bright paper-white — NOT cream, NOT eggshell, NOT off-white, NOT beige, NOT tan, NOT grey, NOT stained; they should look brand-new and freshly laundered)",
        "core_activity": "rolling a fresh coat of pale paint onto an interior feature wall using a paint roller on an extension pole",
        "site": "inside a freshly renovated residential living room with drop sheets on the floor",
        "tools": "paint roller, brushes, paint tray and drop sheets",
        "service_question": "How much to repaint my living room?",
    },
    "pest-control": {
        "worker": "pest control technician",
        "ppe": "branded uniform, gloves and respirator",
        "core_activity": "treating the skirting boards with a pressurised spray wand",
        "site": "inside a residential living space",
        "tools": "pressure spray tank, wand and protective gear",
        "service_question": "How much for a termite inspection?",
    },
    "plumbers": {
        "worker": "plumber",
        "ppe": "work shirt and tool belt",
        "core_activity": "fitting a new mixer tap under a kitchen sink",
        "site": "inside a modern residential kitchen",
        "tools": "pipe wrench, PTFE tape and shifter",
        "service_question": "How much to fix a leaking tap?",
    },
    "pressure-washing": {
        "worker": "pressure washing technician",
        "ppe": "hi-vis shirt, safety goggles and gloves",
        "core_activity": "blasting grime off a concrete driveway with a commercial pressure washer",
        "site": "on a residential driveway",
        "tools": "pressure washer, surface cleaner and hose",
        "service_question": "How much to pressure wash my driveway?",
    },
    "roofers": {
        "worker": "terracotta roof tile repair roofer (NOT a solar installer, NOT a metal roofer)",
        "ppe": "hi-vis shirt, hardhat and safety harness",
        "core_activity": "nailing a new terracotta clay roof tile into place alongside rows of matching terracotta tiles (absolutely no solar panels, no metal sheeting, no corrugated iron anywhere in the scene)",
        "site": "on a residential pitched roof completely covered in orange-red terracotta clay tiles — NOT metal sheeting, NOT corrugated iron, NOT solar panels",
        "tools": "nail gun, hammer, terracotta clay roof tiles and safety harness (no solar panels, no metal sheeting)",
        "service_question": "How much to replace broken roof tiles?",
    },
    "solar-installers": {
        "worker": "solar installer",
        "ppe": "hi-vis shirt, hardhat and safety harness",
        "core_activity": "mounting a solar panel onto a roof rail",
        "site": "on a residential roof under bright blue sky",
        "tools": "solar panels, mounting rails and an impact driver",
        "service_question": "How much for a 6.6kW solar system?",
    },
    "arborists": {
        "worker": "arborist / tree surgeon (NOT a gardener, NOT a landscaper)",
        "ppe": "climbing harness, hardhat with face shield and hi-vis shirt",
        "core_activity": "using a chainsaw mid-cut on a large branch while roped into the trunk",
        "site": "high in the canopy of a mature Australian eucalyptus tree in a suburban backyard",
        "tools": "chainsaw, climbing ropes, throw line and harness",
        "service_question": "How much to remove a large gum tree?",
    },
    "carpenters": {
        "worker": "residential carpenter (NOT a general handyman, NOT a flooring installer)",
        "ppe": "hi-vis shirt, tool belt and safety glasses",
        "core_activity": "nailing framing timber into a new stud wall with a framing nail gun",
        "site": "inside a framed-out residential new-build with exposed timber studs",
        "tools": "nail gun, circular saw, framing timber and a carpenter's square",
        "service_question": "How much to frame a new extension?",
    },
    "carpet-cleaners": {
        "worker": "carpet cleaning technician",
        "ppe": "branded polo shirt and shoe covers",
        "core_activity": "pulling a hot-water extraction wand across a residential lounge carpet, leaving a visibly clean stripe behind it",
        "site": "in a suburban Australian residential living room with furniture pushed aside",
        "tools": "hot-water extraction wand with hose running out to a van-mounted unit",
        "service_question": "How much to steam clean three bedrooms?",
    },
    "concreting": {
        "worker": "concreter (NOT a bricklayer, NOT a paver, NOT a handyman)",
        "ppe": "hi-vis shirt, gumboots and work gloves",
        "core_activity": "screeding a fresh pour of wet grey concrete across a residential driveway with a long aluminium screed bar",
        "site": "on a freshly poured residential driveway with wet grey concrete visible across the slab",
        "tools": "screed bar, bull float, concrete rake and gumboots",
        "service_question": "How much to pour a new concrete driveway?",
    },
    "fencing": {
        "worker": "fencing contractor",
        "ppe": "hi-vis shirt and work gloves",
        "core_activity": "fitting a Colorbond fence panel between steel posts along a residential boundary",
        "site": "on a suburban backyard boundary line with partially installed Colorbond fencing",
        "tools": "post-hole digger, cordless impact driver, Colorbond panels and a spirit level",
        "service_question": "How much for a new Colorbond fence?",
    },
    "flooring": {
        "worker": "flooring installer (NOT a carpenter, NOT a tiler)",
        "ppe": "kneepads, polo shirt and safety glasses",
        "core_activity": "clicking engineered timber floorboards into place on an underlay, kneeling on a partially laid floor",
        "site": "inside an empty residential living room with a partially laid engineered timber floor",
        "tools": "pull bar, tapping block, rubber mallet and engineered timber planks",
        "service_question": "How much to install timber floors in my lounge?",
    },
    "handyman": {
        "worker": "residential handyman (generic small-job tradesperson, NOT specifically an electrician or plumber)",
        "ppe": "casual work shirt and tool belt",
        "core_activity": "mounting a wall-bracket TV mount onto a stud using a cordless drill and spirit level",
        "site": "inside a modern suburban residential living room",
        "tools": "cordless drill, stud finder, spirit level and a tool belt",
        "service_question": "How much to hang a TV and fix a sticky door?",
    },
    "hvac": {
        "worker": "HVAC / air conditioning technician",
        "ppe": "branded polo shirt and work pants",
        "core_activity": "servicing a wall-mounted split-system air conditioner indoor unit with a digital manifold gauge",
        "site": "inside a residential living room, on a small step ladder at the indoor split-system head unit",
        "tools": "digital manifold gauge, coil cleaner, vacuum pump and refrigerant hoses",
        "service_question": "How much to service my split system?",
    },
    "locksmiths": {
        "worker": "residential locksmith",
        "ppe": "branded polo shirt and tool apron",
        "core_activity": "rekeying a deadbolt at a residential front door while the door is ajar",
        "site": "at the front door of a suburban Australian home",
        "tools": "pin kit, key cutting tools, picks and a mobile key cutter",
        "service_question": "How much to rekey all the locks in my house?",
    },
    "mold-remediation": {
        "worker": "mould remediation specialist",
        "ppe": "white disposable Tyvek coveralls, half-face respirator mask and nitrile gloves",
        "core_activity": "HEPA vacuuming visible black mould off a residential bathroom wall",
        "site": "inside a residential bathroom with visible dark mould staining on the wall and ceiling",
        "tools": "HEPA vacuum, biocide spray, air scrubber and moisture meter",
        "service_question": "How much to remove mould from my bathroom?",
    },
    "outdoor-lighting": {
        "worker": "outdoor lighting installer (landscape lighting specialist, NOT a generic electrician)",
        "ppe": "polo shirt and work gloves",
        "core_activity": "installing a low-voltage garden path light into a mulched garden bed at dusk",
        "site": "in a landscaped residential garden at dusk, with other warm path lights glowing along the path",
        "tools": "path light fittings, low-voltage transformer, buried cable and a spade",
        "service_question": "How much for path lights across my garden?",
    },
    "paving-contractors": {
        "worker": "paving contractor (NOT a concreter, NOT a bricklayer)",
        "ppe": "hi-vis shirt, kneepads and work gloves",
        "core_activity": "tapping a concrete paver into place on a compacted sand bed with a rubber mallet, next to a tensioned string line",
        "site": "on a half-laid residential backyard patio with pavers stacked nearby on compacted sand",
        "tools": "rubber mallet, string line, spirit level and stacks of pavers",
        "service_question": "How much to pave my backyard patio?",
    },
    "pool-services": {
        "worker": "pool service technician",
        "ppe": "branded polo shirt and cap",
        "core_activity": "holding a water test kit up to the light beside a residential backyard swimming pool while a manual pool vacuum sits in the water",
        "site": "on the paved edge of a clean residential backyard swimming pool",
        "tools": "water test kit, telescopic pole, manual pool vacuum head and skimmer net",
        "service_question": "How much for a weekly pool service?",
    },
    "tradies": {
        "worker": "generic Australian tradie (residential tradesperson, not tied to a single specialty)",
        "ppe": "hi-vis polo, tool belt and work boots",
        "core_activity": "crouching to read a tape measure against a timber stud on a residential worksite",
        "site": "on a tidy residential renovation site inside a partially built room",
        "tools": "tape measure, cordless drill, pencil and a tool belt",
        "service_question": "How much to hire a tradie for a weekend job?",
    },
    "water-damage-restoration": {
        "worker": "water damage restoration technician (NOT a plumber, NOT a cleaner)",
        "ppe": "branded polo shirt, shoe covers and nitrile gloves",
        "core_activity": "placing a commercial air mover onto a wet residential carpet while holding a moisture meter against the skirting board",
        "site": "inside a flooded residential living room with visible water staining on the skirting board",
        "tools": "air movers, dehumidifier, moisture meter and extraction wand",
        "service_question": "How much to dry out my flooded house?",
    },
    "window-cleaners": {
        "worker": "residential window cleaner",
        "ppe": "branded polo shirt, bucket belt and shoe covers",
        "core_activity": "drawing a professional squeegee across a large residential window, leaving a streak-free line of clean glass behind the blade",
        "site": "outside a suburban Australian home at a front bay window",
        "tools": "squeegee, extension pole, bucket and microfibre scrim",
        "service_question": "How much to clean all the windows on my house?",
    },
    "bricklayers": {
        "worker": "bricklayer (NOT a concreter, NOT a paver, NOT a plasterer)",
        "ppe": "hi-vis shirt, work gloves and a tool belt",
        "core_activity": "laying a fresh course of red clay bricks on a bed of mortar with a tensioned string line along the top",
        "site": "on a residential brick wall mid-build in a suburban Australian backyard, with partially completed brickwork and stacked bricks nearby",
        "tools": "brick trowel, spirit level, line pins, string line and stacks of red clay bricks",
        "service_question": "How much to build a brick retaining wall?",
    },
    "builders": {
        "worker": "Australian residential builder / construction site supervisor (NOT a carpenter, NOT a handyman)",
        "ppe": "hi-vis shirt, hardhat and work boots",
        "core_activity": "reviewing house plans on a clipboard while standing beside a framed-out residential new-build",
        "site": "on a residential construction site with a partially framed two-storey home and timber framing visible in the background",
        "tools": "clipboard, house plans, tape measure and a tool belt",
        "service_question": "How much to build a new home?",
    },
    "fire-services": {
        "worker": "commercial fire safety technician (NOT a firefighter, NOT an electrician)",
        "ppe": "branded polo shirt, hi-vis vest and work gloves",
        "core_activity": "inspecting and tagging a wall-mounted red fire extinguisher with a service tag and clipboard",
        "site": "inside a commercial office corridor next to a mounted red fire extinguisher and an exit sign",
        "tools": "inspection tag, torch, pressure gauge and a clipboard",
        "service_question": "How much to service my fire extinguishers each year?",
    },
    "plasterers": {
        "worker": "plasterer (NOT a painter, NOT a bricklayer)",
        "ppe": "white work shirt and knee pads",
        "core_activity": "skimming a smooth coat of wet plaster onto an interior wall with a stainless-steel hawk and trowel",
        "site": "inside a residential room mid-renovation, with partially plastered gyprock walls and drop sheets on the floor",
        "tools": "hawk, plastering trowel, mud pan and a bucket of fresh plaster",
        "service_question": "How much to plaster a bedroom ceiling?",
    },
}

SLOTS = {
    "trade-banner": {
        "size": (640, 760),
        "prompt": "Photorealistic portrait-orientation photograph of an Australian {worker} wearing {ppe}, mid-action {core_activity}, {site}. Tight framing on the worker and {tools}. Natural lighting, sharp focus, clean modern stock-photo aesthetic. Vertical 4:5 framing.",
    },
    "sec-image": {
        "size": (600, 605),
        "prompt": "Photorealistic near-square photograph of an Australian {worker} wearing {ppe} working {site}. Mid-action wide shot showing tool belt and surrounding worksite context. Bright natural daylight, editorial stock-photo style. Roughly 1:1 framing.",
    },
    "content-5": {
        "size": (1716, 1200),
        "prompt": "Photorealistic landscape photograph of a friendly female Australian customer indoors in soft natural light, holding a mobile phone to her ear with her other hand raised mid-gesture as she asks a question. CRITICAL COMPOSITION: the customer must be positioned on the right third of the frame. The entire left 60% of the image — and especially the upper-left quadrant — MUST be a plain, completely out-of-focus soft wall, empty colour-wash or bokeh backdrop. ABSOLUTELY NOTHING on the left: no plants, no flowerpots, no shelves, no bookshelves, no furniture, no cabinets, no door frames, no windows, no pictures, no lamps, no architectural details. The left half is deliberately empty negative space reserved for a rounded chat-bubble overlay saying \"{service_question}\" to be composited on top. Editorial stock-photo style. Landscape 1716x1200 framing.",
    },
    "content-3": {
        "size": (1716, 1200),
        "prompt": "Photorealistic landscape photograph of an Australian {worker} wearing {ppe}, smiling warmly while looking down at a smartphone held in one hand. Shot indoors at a residential worksite ({site}) — NOT in a desert, farm, open field, safari or generic outdoor setting. {tools} softly blurred in the background to signal their trade. CRITICAL COMPOSITION: the worker must be positioned on the right third of the frame (NOT left, NOT centred). The entire left 60% of the image — and especially the upper-left quadrant — MUST be a plain, completely out-of-focus soft wall, empty colour-wash or bokeh backdrop. ABSOLUTELY NOTHING on the left: no door frames, no windows, no cabinets, no furniture, no shelves, no plants, no pictures, no tools, no architectural details. The left half is deliberately empty negative space reserved for a rectangular calendar/booking UI overlay to be composited on top. Warm natural indoor lighting, editorial stock-photo style. Landscape 1716x1200 framing.",
    },
    "ai-office": {
        "size": (572, 400),
        "prompt": "Photorealistic landscape photograph of an Australian {worker} wearing {ppe} holding a rugged tablet and tapping the screen, {site}. CRITICAL CONTEXT: the background must be the correct trade setting for this {worker} ({site}) — NOT a desert, farm, safari, open field, generic construction site or unrelated workshop. {tools} visible but soft-focused in the background to confirm the trade. Bright daylight, editorial stock-photo style. Landscape 3:2 framing.",
    },
    "ai-msg": {
        "size": (572, 400),
        "prompt": "Photorealistic natural landscape photograph of a friendly young Australian customer smiling at a smartphone while holding a takeaway coffee cup, casual outdoor setting near a glass-fronted modern building. No tradesperson in frame — this is the customer side of a text conversation with a {worker}. Bright daylight, editorial stock-photo style. IMPORTANT: raw scene only — NO text overlays, NO chat bubbles, NO speech balloons, NO visible app UI on the phone screen, NO graphics, NO watermarks, NO captions composited onto the image. Landscape 3:2 framing.",
    },
    "improve-customer": {
        "size": (572, 400),
        "prompt": "Photorealistic landscape photograph of an Australian {worker} wearing {ppe}, mid-action using {tools} in a clean modern residential setting. Bright natural light, editorial stock-photo composition. Landscape 3:2 framing.",
    },
}


def build_prompt(industry: str, slot: str) -> str:
    return SLOTS[slot]["prompt"].format(**INDUSTRY_CONTEXT[industry])


def generate_image(prompt: str, label: str) -> bytes | None:
    messages = [{"role": "user", "content": [{"type": "text", "text": prompt}]}]
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = requests.post(
                OPENROUTER_URL,
                impersonate="chrome",
                headers={
                    "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": OPENROUTER_MODEL,
                    "messages": messages,
                    "modalities": ["text", "image"],
                    "max_tokens": 2000,
                },
                timeout=180,
            )
            data = resp.json()
            if "error" in data:
                print(f"    [{label}] API error attempt {attempt}: {data['error']}")
                continue
            msg = data["choices"][0]["message"]
            images = msg.get("images", [])
            if not images:
                print(f"    [{label}] No images returned attempt {attempt}")
                continue
            b64_data = images[0]["image_url"]["url"].split(",", 1)[1]
            return base64.b64decode(b64_data)
        except Exception as e:
            print(f"    [{label}] Exception attempt {attempt}: {e}")
    return None


def resize_to_target(img_bytes: bytes, size: tuple[int, int]) -> bytes:
    img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    tw, th = size
    sw, sh = img.size
    target_ratio = tw / th
    source_ratio = sw / sh
    if source_ratio > target_ratio:
        new_w = int(sh * target_ratio)
        left = (sw - new_w) // 2
        img = img.crop((left, 0, left + new_w, sh))
    elif source_ratio < target_ratio:
        new_h = int(sw / target_ratio)
        top = (sh - new_h) // 2
        img = img.crop((0, top, sw, top + new_h))
    img = img.resize(size, Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=88)
    return out.getvalue()


def _extract_json(text: str) -> dict | None:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1]
        if text.endswith("```"):
            text = text.rsplit("```", 1)[0]
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None


def verify_image(img_bytes: bytes, industry: str, slot: str, label: str) -> tuple[int, dict]:
    ctx = INDUSTRY_CONTEXT[industry]
    slot_prompt = SLOTS[slot]["prompt"].format(**ctx)

    if slot == "content-5":
        facts = (
            "- Subject: friendly female Australian customer holding a mobile phone to her ear, indoors, soft natural light.\n"
            "- The tradesperson must NOT appear in this image — the subject is the customer side of a phone call.\n"
            "- Composition: customer on the right third; ENTIRE left 60% must be plain out-of-focus wall / bokeh / empty colour-wash with NOTHING on it (no plants, furniture, shelves, windows, pictures, door frames).\n"
            "- Left half is reserved as empty negative space for a chat-bubble overlay.\n"
        )
        rubric_prose = (
            "Score each criterion 0-100 (integer). Compute `overall` as the mean of the five criteria.\n"
            "trade_identity = is the subject a female customer on a phone (NOT a tradesperson)?\n"
            "activity_match = is she mid-call, raised-gesture, asking a question?\n"
            "setting_correct = indoor, soft natural light, clean stock-photo aesthetic?\n"
            "ppe_correct = N/A for this slot — score 100 unless the subject is wearing tradesperson PPE.\n"
            "composition = left 60% is empty negative space with nothing on it; customer on right third.\n"
        )
    elif slot == "ai-msg":
        facts = (
            "- Subject: young Australian customer smiling at a smartphone while holding a takeaway coffee cup, casual outdoor setting near a glass-fronted modern building.\n"
            "- The tradesperson must NOT appear in this image — this is the customer side of a text conversation.\n"
            "- RAW SCENE ONLY: no text overlays, no chat bubbles, no speech balloons, no visible app UI on the phone screen, no graphics, no captions, no watermarks.\n"
        )
        rubric_prose = (
            "Score each criterion 0-100 (integer). Compute `overall` as the mean of the five criteria.\n"
            "trade_identity = is the subject a customer (NOT a tradesperson)?\n"
            "activity_match = smiling at a phone while holding coffee?\n"
            "setting_correct = outdoor near modern glass-fronted building, bright daylight?\n"
            "ppe_correct = N/A for this slot — score 100 unless the subject is wearing tradesperson PPE.\n"
            "composition = NO text overlays, NO chat bubbles, NO app UI graphics visible anywhere — penalise hard if any appear.\n"
        )
    else:
        facts = (
            f"- Worker: {ctx['worker']}\n"
            f"- PPE: {ctx['ppe']}\n"
            f"- Activity: {ctx['core_activity']}\n"
            f"- Setting: {ctx['site']}\n"
            f"- Visible tools: {ctx['tools']}\n"
        )
        rubric_prose = (
            "Score each criterion 0-100 (integer). Compute `overall` as the mean of the five criteria.\n"
            "If the image shows the WRONG trade (e.g. wrong specialty, wrong setting type), "
            "push trade_identity and setting_correct below 50.\n"
        )

    rubric = (
        "You are verifying a generated stock photo against its brief.\n\n"
        f"Brief: {slot_prompt}\n\n"
        "Critical facts this image MUST match:\n"
        f"{facts}\n"
        f"{rubric_prose}\n"
        "Return ONLY a JSON object, no prose, no markdown fence:\n"
        "{\n"
        '  "trade_identity": <0-100>,\n'
        '  "activity_match": <0-100>,\n'
        '  "setting_correct": <0-100>,\n'
        '  "ppe_correct": <0-100>,\n'
        '  "composition": <0-100>,\n'
        '  "overall": <0-100>,\n'
        '  "notes": "<one short sentence describing any mismatch>"\n'
        "}"
    )

    b64 = base64.b64encode(img_bytes).decode()
    messages = [{
        "role": "user",
        "content": [
            {"type": "text", "text": rubric},
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
        ],
    }]

    try:
        resp = requests.post(
            OPENROUTER_URL,
            impersonate="chrome",
            headers={
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": VERIFY_MODEL,
                "messages": messages,
                "response_format": {"type": "json_object"},
            },
            timeout=90,
        )
        data = resp.json()
        if "error" in data:
            return 0, {"error": data["error"]}
        content = data["choices"][0]["message"]["content"]
        scores = _extract_json(content) or {}
        if not scores:
            return 0, {"error": "unparsable", "raw": content[:200]}
        overall = int(scores.get("overall") or 0)
        return overall, scores
    except Exception as e:
        return 0, {"error": str(e)}


def get_auth_token():
    if not os.path.exists(ENV_FILE):
        return None
    with open(ENV_FILE) as f:
        for line in f:
            if line.startswith("BUNNY_AUTH_TOKEN="):
                return line.strip().split("=", 1)[1]
    return None


def save_auth_token(token):
    lines = []
    if os.path.exists(ENV_FILE):
        with open(ENV_FILE) as f:
            lines = f.readlines()
    found = False
    for i, line in enumerate(lines):
        if line.startswith("BUNNY_AUTH_TOKEN="):
            lines[i] = f"BUNNY_AUTH_TOKEN={token}\n"
            found = True
            break
    if not found:
        lines.append(f"BUNNY_AUTH_TOKEN={token}\n")
    with open(ENV_FILE, "w") as f:
        f.writelines(lines)


def refresh_token():
    resp = requests.post(
        f"{BUNNY_API_BASE}/auth/jwt",
        json={"Email": BUNNY_EMAIL, "Password": BUNNY_PASSWORD, "Utm": {}},
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Origin": "https://dash.bunny.net",
            "Referer": "https://dash.bunny.net/",
        },
        impersonate="chrome",
    )
    if resp.status_code != 200:
        raise Exception(f"Auth failed: {resp.status_code} - {resp.text[:200]}")
    token = resp.json().get("Token")
    if not token:
        raise Exception("No token in auth response")
    save_auth_token(token)
    return token


def bunny_headers(token):
    return {
        "accept": "application/json",
        "authorization": token,
        "content-type": "application/json",
        "origin": "https://dash.bunny.net",
        "referer": "https://dash.bunny.net/",
    }


def bunny_get(path, token):
    resp = requests.get(f"{BUNNY_API_BASE}{path}", headers=bunny_headers(token), impersonate="chrome")
    if resp.status_code == 401:
        token = refresh_token()
        resp = requests.get(f"{BUNNY_API_BASE}{path}", headers=bunny_headers(token), impersonate="chrome")
    return resp, token


def bunny_post(path, token, json_data):
    resp = requests.post(f"{BUNNY_API_BASE}{path}", headers=bunny_headers(token), json=json_data, impersonate="chrome")
    if resp.status_code == 401:
        token = refresh_token()
        resp = requests.post(f"{BUNNY_API_BASE}{path}", headers=bunny_headers(token), json=json_data, impersonate="chrome")
    return resp, token


def find_zone(resp_data, name: str):
    items = resp_data.get("Items", []) if isinstance(resp_data, dict) else resp_data
    for item in items or []:
        if item.get("Name") == name:
            return item
    return None


def ensure_zones(name: str):
    token = get_auth_token() or refresh_token()

    resp, token = bunny_get(f"/storagezone?search={name}", token)
    storage = find_zone(resp.json(), name) if resp.status_code == 200 else None
    if storage is None:
        resp, token = bunny_post("/storagezone", token, {
            "Name": name,
            "ReplicationRegions": ["NY", "SG", "SYD", "BR"],
            "Region": "DE",
            "ZoneTier": 1,
            "StorageZoneType": 0,
        })
        if resp.status_code != 201:
            raise Exception(f"Create storage failed: {resp.status_code} - {resp.text}")
        storage = resp.json()

    resp, token = bunny_get(f"/pullzone?search={name}", token)
    pullzone = find_zone(resp.json(), name) if resp.status_code == 200 else None
    if pullzone is None:
        resp, token = bunny_post("/pullzone", token, {
            "EnableGeoZoneEU": True,
            "EnableGeoZoneASIA": True,
            "EnableGeoZoneUS": True,
            "EnableGeoZoneAF": True,
            "EnableGeoZoneSA": True,
            "Name": name,
            "OriginUrl": "",
            "OriginHostHeader": "",
            "OriginType": 2,
            "StorageZoneId": storage["Id"],
            "Type": 0,
        })
        if resp.status_code != 201:
            raise Exception(f"Create pullzone failed: {resp.status_code} - {resp.text}")
        pullzone = resp.json()

    cdn_url = None
    for h in pullzone.get("Hostnames", []) or []:
        if h.get("IsSystemHostname"):
            cdn_url = f"https://{h['Value']}"
            break
    if not cdn_url and pullzone.get("Hostnames"):
        cdn_url = f"https://{pullzone['Hostnames'][0]['Value']}"
    if not cdn_url:
        cdn_url = f"https://{name}.b-cdn.net"

    return storage["Name"], storage["Password"], cdn_url


def upload_image(storage_name: str, storage_password: str, remote_path: str, data: bytes):
    url = f"{BUNNY_STORAGE_BASE}/{storage_name}/{remote_path}"
    resp = requests.put(
        url,
        headers={"AccessKey": storage_password, "Content-Type": "image/jpeg"},
        data=data,
        impersonate="chrome",
    )
    if resp.status_code != 201:
        raise Exception(f"Upload failed for {remote_path}: {resp.status_code} - {resp.text}")


def process_slot(industry, slot, storage_name, storage_password, cdn_url, force, threshold, max_attempts, verify):
    label = f"{industry}/{slot}"
    local_path = OUTPUT_DIR / industry / f"{slot}.jpg"
    local_path.parent.mkdir(parents=True, exist_ok=True)
    remote_path = f"{industry}/{slot}.jpg"
    url = f"{cdn_url}/{remote_path}"

    if local_path.exists() and not force:
        try:
            upload_image(storage_name, storage_password, remote_path, local_path.read_bytes())
        except Exception as e:
            print(f"    [{label}] re-upload skipped ({e})")
        return industry, slot, str(local_path), url, None

    prompt = build_prompt(industry, slot)
    best_score = -1
    best_bytes = None
    best_scores = None
    for attempt in range(1, max_attempts + 1):
        raw = generate_image(prompt, f"{label} a{attempt}")
        if raw is None:
            continue
        resized = resize_to_target(raw, SLOTS[slot]["size"])
        if not verify:
            best_bytes = resized
            best_scores = {"verified": False}
            break
        score, details = verify_image(resized, industry, slot, f"{label} a{attempt}")
        note = details.get("notes") or details.get("error") or ""
        print(f"    [{label}] attempt {attempt} score={score} {note}")
        if score > best_score:
            best_score = score
            best_bytes = resized
            best_scores = {"attempt": attempt, "score": score, **details}
        if score >= threshold:
            break

    if best_bytes is None:
        return industry, slot, None, None, None

    local_path.write_bytes(best_bytes)
    upload_image(storage_name, storage_password, remote_path, best_bytes)
    return industry, slot, str(local_path), url, best_scores


def load_url_map():
    if URL_MAP_PATH.exists():
        return json.loads(URL_MAP_PATH.read_text())
    return {}


def save_url_map(data):
    URL_MAP_PATH.write_text(json.dumps(data, indent=2))


def load_scores_map():
    if SCORES_PATH.exists():
        return json.loads(SCORES_PATH.read_text())
    return {}


def save_scores_map(data):
    SCORES_PATH.write_text(json.dumps(data, indent=2))


NEW_INDUSTRIES = [
    "arborists",
    "carpenters",
    "carpet-cleaners",
    "concreting",
    "fencing",
    "flooring",
    "handyman",
    "hvac",
    "locksmiths",
    "mold-remediation",
    "outdoor-lighting",
    "paving-contractors",
    "pool-services",
    "tradies",
    "water-damage-restoration",
    "window-cleaners",
]


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--all", action="store_true", help="Process every industry in INDUSTRIES")
    parser.add_argument("--new", action="store_true", help="Process only the 16 NEW_INDUSTRIES (skip the 13 already generated)")
    parser.add_argument("--industry", help="Process one industry (e.g. electricians)")
    parser.add_argument("--slot", help="Limit to one slot (e.g. trade-banner)")
    parser.add_argument("--pair", action="append", default=[], help="Specific industry/slot pair (e.g. painters/trade-banner). Can be repeated.")
    parser.add_argument("--workers", type=int, default=4, help="Concurrent generations (default 4)")
    parser.add_argument("--force", action="store_true", help="Regenerate even if local file exists")
    parser.add_argument("--dry-run", action="store_true", help="Print prompts without calling APIs")
    parser.add_argument("--threshold", type=int, default=DEFAULT_THRESHOLD, help=f"Pass threshold 0-100 (default {DEFAULT_THRESHOLD})")
    parser.add_argument("--max-attempts", type=int, default=DEFAULT_MAX_ATTEMPTS, help=f"Max generate+verify attempts per slot (default {DEFAULT_MAX_ATTEMPTS})")
    parser.add_argument("--no-verify", action="store_true", help="Skip Gemini Flash verification (accept first successful generation)")

    if len(sys.argv) == 1:
        parser.print_help()
        return
    args = parser.parse_args()

    if not (args.all or args.new or args.industry or args.pair):
        parser.print_help()
        return

    if args.pair:
        jobs = []
        for p in args.pair:
            if "/" not in p:
                print(f"Bad pair '{p}': expected industry/slot")
                sys.exit(1)
            ind, slot = p.split("/", 1)
            if ind not in INDUSTRY_CONTEXT:
                print(f"Unknown industry in pair '{p}': {ind}")
                sys.exit(1)
            if slot not in SLOTS:
                print(f"Unknown slot in pair '{p}': {slot}")
                sys.exit(1)
            jobs.append((ind, slot))
        industries = sorted({ind for ind, _ in jobs})
        slots = sorted({slot for _, slot in jobs})
    else:
        if args.new:
            industries = list(NEW_INDUSTRIES)
        elif args.all:
            industries = list(INDUSTRIES)
        else:
            industries = [args.industry]
        for ind in industries:
            if ind not in INDUSTRY_CONTEXT:
                print(f"Unknown industry: {ind}")
                print(f"Valid: {', '.join(INDUSTRIES)}")
                sys.exit(1)
        slots = [args.slot] if args.slot else list(SLOTS.keys())
        for s in slots:
            if s not in SLOTS:
                print(f"Unknown slot: {s}")
                print(f"Valid: {', '.join(SLOTS)}")
                sys.exit(1)
        jobs = [(ind, slot) for ind in industries for slot in slots]

    if args.dry_run:
        for ind in industries:
            for slot in slots:
                w, h = SLOTS[slot]["size"]
                print(f"=== {ind} / {slot} ({w}x{h}) ===")
                print(build_prompt(ind, slot))
                print()
        return

    print(f"Ensuring Bunny zone: {BUNNY_STORAGE_ZONE}")
    storage_name, storage_password, cdn_url = ensure_zones(BUNNY_STORAGE_ZONE)
    print(f"Storage: {storage_name}")
    print(f"CDN:     {cdn_url}")
    print()

    url_map = load_url_map()
    scores_map = load_scores_map()
    verify = not args.no_verify
    print(f"Generating {len(jobs)} image(s) with {args.workers} worker(s) "
          f"(verify={'on' if verify else 'off'}, threshold={args.threshold}, max_attempts={args.max_attempts})")

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {
            pool.submit(
                process_slot,
                ind,
                slot,
                storage_name,
                storage_password,
                cdn_url,
                args.force,
                args.threshold,
                args.max_attempts,
                verify,
            ): (ind, slot)
            for ind, slot in jobs
        }
        for fut in tqdm(as_completed(futures), total=len(futures), desc="images"):
            ind, slot = futures[fut]
            try:
                _, _, local_path, url, scores = fut.result()
                if url is None:
                    print(f"  FAILED {ind}/{slot}")
                    continue
                url_map.setdefault(ind, {})[slot] = url
                save_url_map(url_map)
                if scores is not None:
                    scores_map.setdefault(ind, {})[slot] = scores
                    save_scores_map(scores_map)
            except Exception as e:
                print(f"  ERROR {ind}/{slot}: {e}")

    print(f"\nURL map written to {URL_MAP_PATH}")
    print(f"Scores written to {SCORES_PATH}")


if __name__ == "__main__":
    main()
