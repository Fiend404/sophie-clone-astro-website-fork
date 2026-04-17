# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "pydantic>=2.7",
#   "curl_cffi>=0.7",
#   "beautifulsoup4>=4.12",
#   "lxml>=4.9",
# ]
# ///
"""
generate_tool_specs.py
======================

Extract tool specifications from article body HTML using an LLM, one per slug.
Currently supports the `calculator` pattern (Phase C). Other patterns (generator,
quiz, comparison, configurator) plug in by adding a new Spec subclass + prompt.

Usage:
  uv run generate_tool_specs.py \\
      --pattern calculator \\
      --articles-dir ../../src/data/articles \\
      --bodies-dir   ../../src/data/bodies/general \\
      --out-dir      specs/tools \\
      --workers 10

  # Limit to a subset
  uv run generate_tool_specs.py \\
      --pattern calculator \\
      --only ai-receptionist-roi-calculator
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Literal

from bs4 import BeautifulSoup
from curl_cffi import requests
from pydantic import BaseModel, Field, ValidationError, field_validator

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL  = "anthropic/claude-opus-4.7"


# ==========================================================================
# Pydantic schema — calculator pattern
# ==========================================================================

class Input(BaseModel):
    id: str = Field(description="JS-safe identifier: camelCase, start with letter")
    label: str
    type: Literal["number", "slider"]
    default: float
    min: float | None = None
    max: float | None = None
    step: float | None = None
    prefix: str | None = None
    suffix: str | None = None
    hint: str | None = None

    @field_validator("id")
    @classmethod
    def _valid_id(cls, v: str) -> str:
        if not re.match(r"^[a-zA-Z][a-zA-Z0-9_]*$", v):
            raise ValueError(f"input id {v!r} is not a valid JS identifier")
        return v


class Result(BaseModel):
    label: str
    format: Literal["money", "percent", "number", "hours", "days", "calls"]
    tone: Literal["primary", "success", "warning"] = "primary"
    sublabel: str | None = None


class CalculatorSpec(BaseModel):
    title: str
    icon: str
    inputs: list[Input] = Field(min_length=2, max_length=6)
    formula: str
    result: Result
    notes: str = Field(description="1-3 sentences citing which article paragraphs the formula + constants came from")


# ---- Generator pattern ----------------------------------------------------

class GeneratorInput(BaseModel):
    id: str
    label: str
    type: Literal["text", "textarea", "select"]
    default: str
    placeholder: str | None = None
    options: list[str] | None = None   # required when type == "select"
    hint: str | None = None

    @field_validator("id")
    @classmethod
    def _valid_id(cls, v: str) -> str:
        if not re.match(r"^[a-zA-Z][a-zA-Z0-9_]*$", v):
            raise ValueError(f"input id {v!r} is not a valid JS identifier")
        return v


class TemplateVariant(BaseModel):
    id: str           # JS-safe, e.g. "professional"
    label: str        # UI label, e.g. "Professional"
    text: str         # contains {{input_id}} placeholders

    @field_validator("id")
    @classmethod
    def _valid_id(cls, v: str) -> str:
        if not re.match(r"^[a-zA-Z][a-zA-Z0-9_]*$", v):
            raise ValueError(f"variant id {v!r} is not a valid JS identifier")
        return v


class GeneratorSpec(BaseModel):
    title: str
    icon: str
    inputs: list[GeneratorInput] = Field(min_length=2, max_length=6)
    templates: list[TemplateVariant] = Field(min_length=1, max_length=4)
    output_label: str
    notes: str


# ---- Quiz pattern ---------------------------------------------------------

class QuizOption(BaseModel):
    label: str
    score: int = Field(ge=-20, le=20)


class QuizQuestion(BaseModel):
    id: str
    text: str
    options: list[QuizOption] = Field(min_length=2, max_length=5)

    @field_validator("id")
    @classmethod
    def _valid_id(cls, v: str) -> str:
        if not re.match(r"^[a-zA-Z][a-zA-Z0-9_]*$", v):
            raise ValueError(f"question id {v!r} is not a valid JS identifier")
        return v


class QuizThreshold(BaseModel):
    min: int
    max: int
    tier: str                                          # e.g. "Strong fit"
    recommendation: str                                # 1-2 sentences of actionable advice
    tone: Literal["primary", "success", "warning"] = "primary"


class QuizSpec(BaseModel):
    title: str
    icon: str
    intro: str                                         # short paragraph above the questions
    questions: list[QuizQuestion] = Field(min_length=4, max_length=10)
    thresholds: list[QuizThreshold] = Field(min_length=2, max_length=5)
    result_label: str                                  # e.g. "Your AI readiness score"
    notes: str


# ---- Comparison pattern ---------------------------------------------------

class ComparisonCriterion(BaseModel):
    id: str
    label: str
    description: str | None = None       # tooltip/hint text

    @field_validator("id")
    @classmethod
    def _valid_id(cls, v: str) -> str:
        if not re.match(r"^[a-zA-Z][a-zA-Z0-9_]*$", v):
            raise ValueError(f"criterion id {v!r} is not a valid JS identifier")
        return v


class ComparisonVendor(BaseModel):
    name: str
    tagline: str | None = None           # short 1-line positioning
    price: str | None = None             # display string, e.g. "$15/user/mo"
    best_for: str | None = None
    features: dict[str, bool]            # maps criterion.id → True/False
    pros: list[str] | None = None        # 1-3 short bullets
    cons: list[str] | None = None        # 0-3 short bullets


class ComparisonSpec(BaseModel):
    title: str
    icon: str
    intro: str
    criteria: list[ComparisonCriterion] = Field(min_length=4, max_length=10)
    vendors: list[ComparisonVendor] = Field(min_length=3, max_length=10)
    notes: str


# ---- Configurator pattern (incl. builder / setup-guide / optimizer) -------

class ConfiguratorOption(BaseModel):
    id: str
    label: str
    instructions: str                               # 1-4 sentences of concrete guidance
    detail: str | None = None                       # optional short tooltip

    @field_validator("id")
    @classmethod
    def _valid_id(cls, v: str) -> str:
        if not re.match(r"^[a-zA-Z][a-zA-Z0-9_]*$", v):
            raise ValueError(f"option id {v!r} is not a valid JS identifier")
        return v


class ConfiguratorStep(BaseModel):
    id: str
    label: str                                      # short heading (e.g. "1. Your carrier")
    question: str                                   # full question
    options: list[ConfiguratorOption] = Field(min_length=2, max_length=6)

    @field_validator("id")
    @classmethod
    def _valid_id(cls, v: str) -> str:
        if not re.match(r"^[a-zA-Z][a-zA-Z0-9_]*$", v):
            raise ValueError(f"step id {v!r} is not a valid JS identifier")
        return v


class ConfiguratorSpec(BaseModel):
    title: str
    icon: str
    intro: str
    steps: list[ConfiguratorStep] = Field(min_length=2, max_length=6)
    output_label: str                               # heading above the output panel
    final_tips: str | None = None                   # optional paragraph shown below output
    notes: str


# ==========================================================================
# Formula safety validation (runs after LLM returns)
# ==========================================================================

FORMULA_ALLOWED = re.compile(r"^[\w\s+\-*/()%.,:?<>!=&|]+$")
FORMULA_BANNED = (
    "eval", "Function", "constructor", "window", "document", "globalThis",
    "import", "require", ";", "=>", "return",
)
FORMULA_BUILTINS = {"Math", "Infinity", "NaN", "true", "false", "null", "Number", "Object"}


def validate_formula(formula: str, allowed_ids: set[str]) -> list[str]:
    """Return list of validation errors (empty == OK)."""
    errors: list[str] = []
    if not FORMULA_ALLOWED.match(formula):
        errors.append("contains disallowed characters")
    for banned in FORMULA_BANNED:
        if banned in formula:
            errors.append(f"banned token: {banned!r}")
    # Extract identifiers not preceded by '.' (to ignore Math.foo properties)
    idents = set(re.findall(r"(?<![\w.])[a-zA-Z_]\w*", formula))
    bad = idents - allowed_ids - FORMULA_BUILTINS
    if bad:
        errors.append(f"unknown identifiers: {sorted(bad)}")
    # Disallow assignment
    if re.search(r"(?<![<>!=])=(?!=)", formula):
        errors.append("assignment not allowed")
    return errors


# ==========================================================================
# Article body extraction
# ==========================================================================

def extract_article_text(html_path: Path) -> str:
    """Return clean plain text of the body HTML, preserving paragraph breaks."""
    html = html_path.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "lxml")
    # Remove chart + style blocks
    for t in soup.find_all(("style", "script", "svg")):
        t.decompose()
    # Collapse whitespace, keep paragraph/heading line breaks
    lines: list[str] = []
    for el in soup.find_all(["h1", "h2", "h3", "h4", "p", "li"]):
        text = el.get_text(" ", strip=True)
        if not text:
            continue
        if el.name in ("h1", "h2", "h3", "h4"):
            lines.append(f"\n# {text}")
        elif el.name == "li":
            lines.append(f"- {text}")
        else:
            lines.append(text)
    return "\n".join(lines).strip()


# ==========================================================================
# LLM prompts per pattern
# ==========================================================================

CALCULATOR_SYSTEM_PROMPT = """You design interactive business calculators for a blog article.

Given an article body, output a JSON spec for a client-side calculator that matches the article's claims.

HARD REQUIREMENTS:
1. Extract numeric baselines (prices, percentages, rates) ONLY from the article body — do not invent values not present in the text.
2. The `formula` must be a valid JavaScript expression using ONLY the declared input ids, arithmetic operators (+-*/%()), Math.* functions, ternary (?:), and literal numbers that appear in the article.
3. NO side effects, NO assignments, NO `eval`, NO semicolons.
4. 2-6 inputs. Prefer sliders for percentages/rates; numbers for counts/dollars.
5. Output must be valid JSON matching the schema exactly, NO markdown fences, NO commentary.

SCHEMA:
{
  "title": string,                                   // short, matches article intent
  "icon": string,                                    // single emoji
  "inputs": [
    {
      "id": string,                                  // camelCase, starts with letter
      "label": string,                               // human-readable
      "type": "number" | "slider",
      "default": number,                             // sensible starting value from article
      "min": number | null,
      "max": number | null,
      "step": number | null,
      "prefix": string | null,                       // e.g. "$"
      "suffix": string | null,                       // e.g. "calls/mo", "%"
      "hint": string | null                          // optional tooltip
    }, ...
  ],
  "formula": string,                                 // JS expression; references input ids only
  "result": {
    "label": string,                                 // what the big number means
    "format": "money" | "percent" | "number" | "hours" | "days" | "calls",
    "tone": "primary" | "success" | "warning",      // primary=blue, success=green, warning=amber
    "sublabel": string | null                        // optional small caption under the number
  },
  "notes": string                                    // cite which article paragraphs inform the formula + constants
}

EXAMPLE (for an ROI calculator):
{
  "title": "AI Receptionist ROI Calculator",
  "icon": "💰",
  "inputs": [
    {"id":"calls","label":"Calls per month","type":"number","default":300,"min":0,"max":10000,"step":10,"prefix":null,"suffix":"calls","hint":null},
    {"id":"avgJobValue","label":"Average job value","type":"number","default":300,"min":0,"max":100000,"step":10,"prefix":"$","suffix":null,"hint":null},
    {"id":"missedPct","label":"% calls currently missed","type":"slider","default":30,"min":0,"max":100,"step":1,"prefix":null,"suffix":"%","hint":"Industry average is 27% for tradies"},
    {"id":"conversionPct","label":"Lead \u2192 booking rate","type":"slider","default":33,"min":0,"max":100,"step":1,"prefix":null,"suffix":"%","hint":null}
  ],
  "formula": "calls * (missedPct/100) * (conversionPct/100) * avgJobValue - 300",
  "result": {"label":"Monthly revenue recovered","format":"money","tone":"primary","sublabel":"Net of the $300/mo Sophiie subscription"},
  "notes": "Article paragraph 2 states missed-call rate baseline of 30% and job value $300 for tradies. $300/mo Sophiie subscription stated in paragraph 5."
}

Respond with ONLY the JSON object, no other text.
"""


GENERATOR_SYSTEM_PROMPT = """You design interactive copy/message generators for a blog article.

Given an article body, output a JSON spec for a client-side generator that lets a user fill in a short form, then produces one or more ready-to-use templates with their values substituted in.

HARD REQUIREMENTS:
1. Inputs must capture the *variables* that change per user (business name, dates, contact info, tone, scenario). 2-6 inputs total.
2. Produce 2-4 template variants (different tones / scenarios / channels) — variant ids must be camelCase.
3. Each template's `text` uses mustache-style placeholders referencing input ids: `{{businessName}}`, `{{duration}}`, etc. NO other syntax.
4. Every placeholder in every template.text MUST correspond to a declared input.id.
5. Template text should be complete, paste-ready copy — no meta-commentary, no "[insert X]" style gaps.
6. Keep templates concise: <200 words for SMS/voicemail, <350 words for emails / scripts.
7. Output must be valid JSON matching the schema exactly, NO markdown fences, NO commentary.

SCHEMA:
{
  "title": string,
  "icon": string,                                    // single emoji
  "inputs": [
    {
      "id": string,                                  // camelCase
      "label": string,
      "type": "text" | "textarea" | "select",
      "default": string,                             // sensible starting value
      "placeholder": string | null,
      "options": [string] | null,                    // required when type=="select"
      "hint": string | null
    }, ...
  ],
  "templates": [
    {
      "id": string,                                  // camelCase, e.g. "professional"
      "label": string,                               // UI tab label
      "text": string                                 // body with {{input_id}} placeholders
    }, ...
  ],
  "output_label": string,                            // heading above the output box, e.g. "Your out-of-office message"
  "notes": string                                    // 1-3 sentences on where you got the template patterns (article paragraphs)
}

EXAMPLE (for an auto-reply generator):
{
  "title": "Auto-Reply / Out of Office Message Generator",
  "icon": "✉️",
  "inputs": [
    {"id":"businessName","label":"Business name","type":"text","default":"Sophiie Plumbing","placeholder":"Your business name","options":null,"hint":null},
    {"id":"returnDate","label":"Return date","type":"text","default":"Monday 21 April","placeholder":"e.g. Monday 21 April","options":null,"hint":null},
    {"id":"altContact","label":"Alternate contact","type":"text","default":"0400 123 456 or admin@sophiie.ai","placeholder":"phone or email","options":null,"hint":"Who can customers reach while you're away?"},
    {"id":"tone","label":"Tone","type":"select","default":"Professional","placeholder":null,"options":["Professional","Friendly","Brief"],"hint":null}
  ],
  "templates": [
    {"id":"professional","label":"Professional (email)","text":"Thanks for contacting {{businessName}}.\\n\\nI'm currently out of the office and will return on {{returnDate}}. For urgent matters, please contact {{altContact}}.\\n\\nI'll respond to your message as soon as I'm back.\\n\\nKind regards,\\n{{businessName}}"},
    {"id":"friendly","label":"Friendly (email)","text":"Hi there! 👋\\n\\nThanks for your message — I'm taking a short break and back on {{returnDate}}. In the meantime, {{altContact}} can help you out.\\n\\nTalk soon,\\nThe {{businessName}} team"},
    {"id":"brief","label":"Brief (SMS)","text":"Hi, this is {{businessName}}. I'm away until {{returnDate}}. For urgent jobs please contact {{altContact}}. Thanks!"}
  ],
  "output_label": "Your auto-reply message",
  "notes": "Template patterns follow the structure described in the 'Auto-Reply Examples' section. Professional / friendly / brief variants cover email + SMS channels per the article's channel-matrix table."
}

Respond with ONLY the JSON object, no other text.
"""


QUIZ_SYSTEM_PROMPT = """You design interactive quizzes / needs-assessments / scorecards for a blog article.

Given an article body, output a JSON spec for a client-side quiz where users answer multiple-choice questions, each scored, and the total score maps to a tiered recommendation.

HARD REQUIREMENTS:
1. 4-10 questions, each with 2-5 options, each option carrying an integer `score` (0-10 typical; negative OK if relevant).
2. Questions must be derived from the diagnostic criteria the article uses to qualify/disqualify a business. Do not invent criteria the article doesn't discuss.
3. 2-5 `thresholds` covering the full score range contiguously (min..max). Each has a `tier` label and a 1-2 sentence `recommendation`. Assign a `tone`: "success" for low-need/ready tiers, "primary" for strong-fit, "warning" for urgent/high-need.
4. Question and option wording must be concise (question < 140 chars, option labels < 80 chars).
5. Output must be valid JSON matching the schema exactly, NO markdown fences, NO commentary.

SCHEMA:
{
  "title": string,
  "icon": string,                                    // single emoji
  "intro": string,                                   // 1-2 sentence lead-in
  "questions": [
    {
      "id": string,                                  // camelCase
      "text": string,
      "options": [
        {"label": string, "score": integer}
        /* 2-5 options */
      ]
    }
    /* 4-10 questions */
  ],
  "thresholds": [
    {
      "min": integer,
      "max": integer,
      "tier": string,
      "recommendation": string,
      "tone": "primary" | "success" | "warning"
    }
    /* 2-5 thresholds covering full range */
  ],
  "result_label": string,                            // e.g. "Your AI readiness score"
  "notes": string
}

EXAMPLE (shortened):
{
  "title": "Do You Need an AI Receptionist? Quiz",
  "icon": "📞",
  "intro": "Answer 5 quick questions to see whether an AI receptionist would pay for itself in your business.",
  "questions": [
    {"id":"callVolume","text":"How many inbound calls does your business receive per day?","options":[
      {"label":"Fewer than 5","score":0},
      {"label":"5-15","score":2},
      {"label":"16-30","score":4},
      {"label":"More than 30","score":6}]},
    {"id":"missedRate","text":"What % of calls do you typically miss?","options":[
      {"label":"<10%","score":0},{"label":"10-25%","score":2},{"label":"25-50%","score":4},{"label":"More than 50%","score":6}]},
    {"id":"afterHours","text":"Do customers call outside business hours?","options":[
      {"label":"Rarely","score":0},{"label":"Sometimes","score":2},{"label":"Often","score":4}]},
    {"id":"avgJobValue","text":"Average value per new customer?","options":[
      {"label":"<$100","score":0},{"label":"$100-500","score":2},{"label":"$500-2000","score":4},{"label":">$2000","score":6}]}
  ],
  "thresholds": [
    {"min":0,"max":6,"tier":"Low priority","recommendation":"Your current volume doesn't justify AI spend yet. Revisit when daily calls exceed 15 or missed-call rate crosses 25%.","tone":"success"},
    {"min":7,"max":14,"tier":"Strong fit","recommendation":"An AI receptionist will likely pay for itself within 2-3 months. Start with after-hours coverage first.","tone":"primary"},
    {"min":15,"max":22,"tier":"Urgent fit","recommendation":"You're losing significant revenue to missed calls. An AI receptionist should be deployed this month.","tone":"warning"}
  ],
  "result_label": "Your AI receptionist fit score",
  "notes": "Questions map to the 'Do You Need One?' diagnostic section. Scoring bands align with the article's 3-tier recommendation model."
}

Respond with ONLY the JSON object, no other text.
"""


COMPARISON_SYSTEM_PROMPT = """You design interactive vendor-comparison tools for a blog article.

Given an article body, output a JSON spec for a client-side comparison tool where users tick must-have criteria and see vendors ranked by how many criteria they meet.

HARD REQUIREMENTS:
1. Extract vendors ONLY from the article body (tables, bullet lists, paragraphs). Do NOT invent vendors.
2. 3-10 vendors, 4-10 criteria.
3. Each vendor's `features` dict MUST include every criterion id (true | false). No undefined features.
4. Criterion ids and labels should be short, user-friendly (what a buyer would tick — not implementation details).
5. For each vendor include `tagline` (1 line), `price` (display string like "$15/user/mo" or "Free tier"), `best_for` (short phrase), and 1-3 `pros` + 0-3 `cons` from the article.
6. Output must be valid JSON matching the schema exactly, NO markdown fences, NO commentary.

SCHEMA:
{
  "title": string,
  "icon": string,                                    // single emoji
  "intro": string,                                   // 1-2 sentence lead-in
  "criteria": [
    {
      "id": string,                                  // camelCase
      "label": string,
      "description": string | null                   // optional short hint
    }
    /* 4-10 criteria */
  ],
  "vendors": [
    {
      "name": string,
      "tagline": string | null,
      "price": string | null,
      "best_for": string | null,
      "features": { "<criterionId>": boolean, ... }, // MUST cover every criterion
      "pros": [string] | null,                       // 1-3 bullets
      "cons": [string] | null                        // 0-3 bullets
    }
    /* 3-10 vendors */
  ],
  "notes": string                                    // cite article sections you drew vendor data from
}

EXAMPLE (shortened):
{
  "title": "Appointment Scheduling Software Comparison",
  "icon": "📅",
  "intro": "Tick the features you must have and see which scheduler fits your business best.",
  "criteria": [
    {"id":"mobileApp","label":"Native mobile app","description":null},
    {"id":"googleCal","label":"Google Calendar sync","description":null},
    {"id":"stripePay","label":"Stripe / online payment","description":null},
    {"id":"teamPlans","label":"Multi-user team plans","description":null},
    {"id":"aiAssist","label":"AI-powered rescheduling","description":null}
  ],
  "vendors": [
    {"name":"Calendly","tagline":"Industry-standard 1-click scheduler","price":"Free \u2013 $15/user/mo","best_for":"Solo consultants","features":{"mobileApp":true,"googleCal":true,"stripePay":true,"teamPlans":true,"aiAssist":false},"pros":["Ubiquitous","Generous free tier"],"cons":["No AI yet"]},
    {"name":"Acuity","tagline":"Deep booking-flow customisation","price":"$16\u2013$49/mo","best_for":"Service businesses with complex intake","features":{"mobileApp":true,"googleCal":true,"stripePay":true,"teamPlans":true,"aiAssist":false},"pros":["Custom intake forms","Package pricing"],"cons":["Steeper learning curve"]},
    {"name":"Cal.com","tagline":"Open-source self-hostable scheduler","price":"Free self-host; $15/user/mo cloud","best_for":"Devs + privacy-conscious teams","features":{"mobileApp":false,"googleCal":true,"stripePay":true,"teamPlans":true,"aiAssist":true},"pros":["Self-host option","Adds AI routing"],"cons":["Mobile app still beta"]}
  ],
  "notes": "Vendors + feature grid extracted from the article's 'Top Scheduling Platforms Compared' table."
}

Respond with ONLY the JSON object, no other text.
"""


CONFIGURATOR_SYSTEM_PROMPT = """You design interactive configurators (setup walkthroughs, builders, optimisers) for a blog article.

Given an article body, output a JSON spec for a client-side tool where the user picks ONE option per step, and the chosen options' instructions aggregate into a personalised setup guide.

HARD REQUIREMENTS:
1. 2-6 sequential `steps`. Each represents a decision point (e.g. "Which carrier?", "How many departments?", "What scenario?").
2. Each step has 2-6 `options`. Each option carries actionable, concrete `instructions` (1-4 sentences) the user should follow if they pick that option.
3. Instructions must be derived from the article body. Do not invent steps, carriers, providers, or codes not mentioned.
4. Step `label` is a short heading ("1. Your carrier"); `question` is the full prompt to the user; `id` is camelCase.
5. Option labels are short (<40 chars); `detail` is an optional 1-line expansion; `instructions` contain the full guidance.
6. Output must be valid JSON matching the schema exactly, NO markdown fences, NO commentary.

SCHEMA:
{
  "title": string,
  "icon": string,
  "intro": string,                                   // 1-2 sentence lead-in
  "steps": [
    {
      "id": string,                                  // camelCase
      "label": string,                               // heading e.g. "1. Your carrier"
      "question": string,
      "options": [
        {
          "id": string,                              // camelCase
          "label": string,
          "instructions": string,                    // 1-4 sentences, concrete
          "detail": string | null                    // optional tooltip
        }
        /* 2-6 options */
      ]
    }
    /* 2-6 steps */
  ],
  "output_label": string,                            // e.g. "Your personalised setup instructions"
  "final_tips": string | null,                       // optional paragraph shown beneath output
  "notes": string
}

EXAMPLE (shortened — call forwarding configurator):
{
  "title": "Call Forwarding Setup Configurator",
  "icon": "🔀",
  "intro": "Answer 3 quick questions to get the exact forwarding codes for your carrier and scenario.",
  "steps": [
    {"id":"carrier","label":"1. Your mobile carrier","question":"Who is your current mobile carrier?","options":[
      {"id":"telstra","label":"Telstra","instructions":"Dial **21*<number># and press call. To confirm, dial *#21# and look for 'Voice forwarding: ON'.","detail":null},
      {"id":"optus","label":"Optus","instructions":"Dial **21*<number># and press call. To cancel later, dial ##21#.","detail":null},
      {"id":"vodafone","label":"Vodafone","instructions":"Dial **21*<number># for unconditional forwarding. Use **67*<number># for forward-on-busy only.","detail":null}
    ]},
    {"id":"scenario","label":"2. When to forward","question":"When should calls forward to the new number?","options":[
      {"id":"always","label":"Always (24/7)","instructions":"Use the unconditional forwarding code from step 1. All calls will route immediately.","detail":null},
      {"id":"noAnswer","label":"Only when I don't answer","instructions":"Use **61*<number># instead — calls will ring for ~25 seconds, then forward.","detail":null},
      {"id":"busyOnly","label":"Only when I'm on another call","instructions":"Use **67*<number># — this keeps you reachable first, and redirects only concurrent callers.","detail":null}
    ]},
    {"id":"testing","label":"3. Confirming it works","question":"How will you test forwarding?","options":[
      {"id":"fromOther","label":"Call from another phone","instructions":"Use any other phone (landline or a friend's mobile) to dial your number. Confirm the forwarded line answers within 3 rings.","detail":null},
      {"id":"network","label":"Carrier check code","instructions":"Dial *#21# from your own phone. The screen should display 'Voice forwarding: ON' and show the destination number.","detail":null}
    ]}
  ],
  "output_label": "Your personalised forwarding setup",
  "final_tips": "Keep your original SIM active — you can dial ##21# at any time to disable forwarding and route calls back to yourself.",
  "notes": "Carrier codes extracted from the article's 'Carrier-specific setup' section. Scenarios + testing match the body's tiered setup table."
}

Respond with ONLY the JSON object, no other text.
"""


# ==========================================================================
# OpenRouter call with retry
# ==========================================================================

def call_llm(
    *,
    model: str,
    system_prompt: str,
    user_content: str,
    api_key: str,
    timeout: int = 120,
) -> tuple[str | None, str]:
    """Return (response_text, error). On success error is empty."""
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
        "response_format": {"type": "json_object"},
    }
    r = requests.post(
        OPENROUTER_URL,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        data=json.dumps(payload),
        impersonate="chrome",
        timeout=timeout,
    )
    if r.status_code != 200:
        return None, f"HTTP {r.status_code}: {r.text[:200]}"
    resp = r.json()
    if "error" in resp:
        return None, f"API error: {str(resp['error'])[:200]}"
    content = resp.get("choices", [{}])[0].get("message", {}).get("content", "")
    if not content:
        return None, "empty content"
    return content, ""


def _strip_fences(s: str) -> str:
    s = s.strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\n", "", s)
        s = re.sub(r"\n```$", "", s)
    return s


# ==========================================================================
# Pattern dispatch table
# ==========================================================================

class PatternConfig:
    """Holds per-pattern configuration: prompt, spec class, post-validation."""
    def __init__(self, system_prompt: str, spec_cls, post_validate):
        self.system_prompt = system_prompt
        self.spec_cls = spec_cls
        self.post_validate = post_validate  # (spec) -> list[str] of errors


def _calc_post_validate(spec: CalculatorSpec) -> list[str]:
    allowed = {i.id for i in spec.inputs}
    return validate_formula(spec.formula, allowed)


def _gen_post_validate(spec: GeneratorSpec) -> list[str]:
    errors: list[str] = []
    allowed = {i.id for i in spec.inputs}
    # Ensure select inputs declare options
    for i in spec.inputs:
        if i.type == "select" and not i.options:
            errors.append(f"input {i.id!r} is select but has no options")
    # Ensure every {{placeholder}} in every template references a declared input
    for t in spec.templates:
        placeholders = set(re.findall(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}", t.text))
        missing = placeholders - allowed
        if missing:
            errors.append(f"template {t.id!r} references unknown inputs: {sorted(missing)}")
    return errors


def _quiz_post_validate(spec: QuizSpec) -> list[str]:
    errors: list[str] = []
    ids = [q.id for q in spec.questions]
    if len(ids) != len(set(ids)):
        errors.append("duplicate question ids")
    # Check each question has unique option labels
    for q in spec.questions:
        labels = [o.label for o in q.options]
        if len(labels) != len(set(labels)):
            errors.append(f"question {q.id!r} has duplicate option labels")
    # Compute min/max possible score, check thresholds cover the range contiguously
    score_min = sum(min(o.score for o in q.options) for q in spec.questions)
    score_max = sum(max(o.score for o in q.options) for q in spec.questions)
    ths = sorted(spec.thresholds, key=lambda t: t.min)
    if ths[0].min > score_min:
        errors.append(f"thresholds don't cover minimum possible score ({score_min} < {ths[0].min})")
    if ths[-1].max < score_max:
        errors.append(f"thresholds don't cover maximum possible score ({score_max} > {ths[-1].max})")
    # Contiguity (thresholds shouldn't have gaps)
    for a, b in zip(ths, ths[1:]):
        if b.min != a.max + 1:
            errors.append(f"threshold gap between [{a.min},{a.max}] and [{b.min},{b.max}]")
    return errors


def _comparison_post_validate(spec: ComparisonSpec) -> list[str]:
    errors: list[str] = []
    crit_ids = {c.id for c in spec.criteria}
    if len(crit_ids) != len(spec.criteria):
        errors.append("duplicate criterion ids")
    for v in spec.vendors:
        missing = crit_ids - set(v.features.keys())
        if missing:
            errors.append(f"vendor {v.name!r} missing features: {sorted(missing)}")
        extra = set(v.features.keys()) - crit_ids
        if extra:
            errors.append(f"vendor {v.name!r} has undeclared features: {sorted(extra)}")
    # vendor names should be unique
    names = [v.name for v in spec.vendors]
    if len(names) != len(set(names)):
        errors.append("duplicate vendor names")
    return errors


def _configurator_post_validate(spec: ConfiguratorSpec) -> list[str]:
    errors: list[str] = []
    step_ids = [s.id for s in spec.steps]
    if len(step_ids) != len(set(step_ids)):
        errors.append("duplicate step ids")
    for st in spec.steps:
        opt_ids = [o.id for o in st.options]
        if len(opt_ids) != len(set(opt_ids)):
            errors.append(f"step {st.id!r} has duplicate option ids")
        labels = [o.label for o in st.options]
        if len(labels) != len(set(labels)):
            errors.append(f"step {st.id!r} has duplicate option labels")
    return errors


PATTERNS: dict[str, PatternConfig] = {
    "calculator":    PatternConfig(CALCULATOR_SYSTEM_PROMPT,    CalculatorSpec,    _calc_post_validate),
    "generator":     PatternConfig(GENERATOR_SYSTEM_PROMPT,     GeneratorSpec,     _gen_post_validate),
    "quiz":          PatternConfig(QUIZ_SYSTEM_PROMPT,          QuizSpec,          _quiz_post_validate),
    "comparison":    PatternConfig(COMPARISON_SYSTEM_PROMPT,    ComparisonSpec,    _comparison_post_validate),
    "configurator":  PatternConfig(CONFIGURATOR_SYSTEM_PROMPT,  ConfiguratorSpec,  _configurator_post_validate),
}


# ==========================================================================
# Per-slug worker
# ==========================================================================

def extract_spec_for_slug(
    slug: str,
    *,
    pattern: str,
    article_body: str,
    article_title: str,
    article_subtitle: str,
    model: str,
    api_key: str,
    max_retries: int = 3,
):
    """Try up to `max_retries`. Returns (spec, "") on success, (None, error) on failure."""
    cfg = PATTERNS[pattern]
    user_content = (
        f"Article title: {article_title}\n"
        f"Article subtitle: {article_subtitle}\n\n"
        f"=== ARTICLE BODY ===\n{article_body}\n=== END ARTICLE BODY ===\n\n"
        f"Generate the {pattern} JSON spec for this article."
    )

    last_error = ""
    for attempt in range(1, max_retries + 1):
        raw, err = call_llm(
            model=model, system_prompt=cfg.system_prompt,
            user_content=user_content, api_key=api_key,
        )
        if err:
            last_error = f"LLM call: {err}"
            continue
        try:
            doc = json.loads(_strip_fences(raw))
            spec = cfg.spec_cls.model_validate(doc)
        except (json.JSONDecodeError, ValidationError) as e:
            last_error = f"parse/validation: {str(e)[:200]}"
            user_content += f"\n\nYour previous attempt failed validation: {last_error}\nPlease fix and re-emit the full JSON."
            continue

        post_errors = cfg.post_validate(spec)
        if post_errors:
            last_error = f"post-validate: {post_errors}"
            user_content += (
                f"\n\nYour previous spec was rejected: {post_errors}. "
                f"Please fix and re-emit the full JSON."
            )
            continue

        return spec, ""

    return None, last_error


# ==========================================================================
# CLI
# ==========================================================================

def select_slugs(
    pattern: str,
    articles_dir: Path,
    bodies_dir: Path,
    only: list[str] | None,
) -> list[tuple[str, dict]]:
    """Return [(slug, article_json_dict), ...] for slugs matching the pattern."""
    KEYWORDS = {
        "calculator": ("calculator", "estimator"),
        "generator":  ("generator",),
        "quiz":       ("quiz", "assessment", "scorecard"),
        "comparison": ("comparison",),
        "configurator": ("configurator", "builder", "setup-guide", "optimizer"),
    }
    kw = KEYWORDS[pattern]

    out: list[tuple[str, dict]] = []
    for jp in sorted(articles_dir.glob("*.json")):
        doc = json.loads(jp.read_text())
        slug = doc.get("slug") or jp.stem
        if only and slug not in only:
            continue
        # Must have a tool and match pattern keywords
        if not doc.get("tool"):
            continue
        s = slug.lower()
        if not any(k in s for k in kw):
            continue
        out.append((slug, doc))
    return out


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--pattern", required=True, choices=list(PATTERNS.keys()),
                   help="Tool pattern to extract specs for.")
    p.add_argument("--articles-dir", type=Path, default=Path("../../src/data/articles"))
    p.add_argument("--bodies-dir",   type=Path, default=Path("../../src/data/bodies/general"))
    p.add_argument("--out-dir",      type=Path, default=Path("specs/tools"))
    p.add_argument("--only", nargs="*", default=None, help="Restrict to these slugs")
    p.add_argument("--workers", type=int, default=10)
    p.add_argument("--model",   default=DEFAULT_MODEL)
    p.add_argument("--api-key", default=os.environ.get("OPENROUTER_API_KEY"))
    p.add_argument("--overwrite", action="store_true", help="Regenerate specs that already exist")

    if not argv:
        p.print_help(); return 0
    args = p.parse_args(argv)

    if not args.api_key:
        print("error: --api-key or $OPENROUTER_API_KEY required", file=sys.stderr)
        return 2

    targets = select_slugs(args.pattern, args.articles_dir, args.bodies_dir, args.only)
    if not targets:
        print(f"no slugs matched pattern={args.pattern} --only={args.only}", file=sys.stderr)
        return 1

    # Per-pattern output subdirectory so renderers don't cross-read
    out_dir = args.out_dir / args.pattern
    out_dir.mkdir(parents=True, exist_ok=True)
    print("=" * 80)
    print(f"PHASE: {args.pattern}  |  slugs: {len(targets)}  |  workers: {args.workers}  |  model: {args.model}")
    print(f"Output: {out_dir}")
    print("=" * 80)

    lock = threading.Lock()
    ok = fail = skipped = 0
    done = 0
    t_start = time.time()

    def work(slug: str, doc: dict):
        body_path = args.bodies_dir / f"{slug}.html"
        if not body_path.exists():
            return slug, None, "body HTML missing"
        spec_path = out_dir / f"{slug}.json"
        if spec_path.exists() and not args.overwrite:
            return slug, None, "exists (use --overwrite)"
        body_text = extract_article_text(body_path)
        spec, err = extract_spec_for_slug(
            slug,
            pattern=args.pattern,
            article_body=body_text,
            article_title=doc.get("title", ""),
            article_subtitle=doc.get("subtitle", ""),
            model=args.model,
            api_key=args.api_key,
        )
        if spec is None:
            return slug, None, err
        spec_path.write_text(json.dumps(spec.model_dump(), indent=2, ensure_ascii=False) + "\n")
        return slug, spec, ""

    results: list[tuple[str, CalculatorSpec | None, str]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(work, slug, doc): slug for slug, doc in targets}
        for fut in concurrent.futures.as_completed(futs):
            slug, spec, err = fut.result()
            results.append((slug, spec, err))
            with lock:
                done += 1
                elapsed = time.time() - t_start
                if spec is not None:
                    ok += 1
                    summary_parts = []
                    if hasattr(spec, "inputs"):      summary_parts.append(f"inputs={len(spec.inputs)}")
                    if hasattr(spec, "formula"):     summary_parts.append(f"formula={spec.formula[:40]!r}")
                    if hasattr(spec, "templates"):   summary_parts.append(f"variants={len(spec.templates)}")
                    if hasattr(spec, "questions"):   summary_parts.append(f"questions={len(spec.questions)}")
                    if hasattr(spec, "thresholds"):  summary_parts.append(f"tiers={len(spec.thresholds)}")
                    if hasattr(spec, "criteria"):    summary_parts.append(f"criteria={len(spec.criteria)}")
                    if hasattr(spec, "vendors"):     summary_parts.append(f"vendors={len(spec.vendors)}")
                    if hasattr(spec, "steps"):       summary_parts.append(f"steps={len(spec.steps)}")
                    summary = " ".join(summary_parts)
                    print(f"  [{done:>2}/{len(targets)}] OK    {slug:<55} "
                          f"{summary} ({elapsed:.1f}s)", flush=True)
                elif err == "exists (use --overwrite)":
                    skipped += 1
                    print(f"  [{done:>2}/{len(targets)}] SKIP  {slug:<55} {err}", flush=True)
                else:
                    fail += 1
                    print(f"  [{done:>2}/{len(targets)}] FAIL  {slug:<55} {err}", flush=True)

    print("=" * 80)
    print(f"Done in {time.time() - t_start:.1f}s — ok={ok} skipped={skipped} fail={fail}")
    print(f"Specs written to: {out_dir}")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
