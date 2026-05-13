// Industry verticals — predefined 5-bucket grouping of the 29 known industries.
// Every industry is assigned to exactly one vertical.
//
// Used by /trade/[slug].astro and /services/[...slug].astro to render
// "Other Industries We Serve" with related-but-different industry PILLAR pages only.
// The adjacent "All Sophiie services for {industry}" section already covers
// same-industry cross-links, so this section deliberately excludes them.
//
// Each card links to the industry's pillar landing page (e.g. /trade/electricians,
// /trade/plumber, /trade/air-conditioning-hvac) sourced from src/data/industry-landing/.

import { INDUSTRY_TO_TRADE_SUFFIX } from './trade-suffix';

export type VerticalName =
    | 'building-construction'
    | 'outdoor-landscape'
    | 'cleaning-maintenance'
    | 'restoration-repair'
    | 'auto-security';

export const INDUSTRY_VERTICALS: Record<VerticalName, string[]> = {
    'building-construction': [
        'electricians', 'plumbers', 'hvac', 'builders', 'carpenters',
        'bricklayers', 'plasterers', 'concrete-paving', 'roofers',
        'flooring', 'painters', 'fencing', 'solar-installers',
    ],
    'outdoor-landscape': [
        'landscapers', 'lawn-care', 'arborists', 'pool-services',
    ],
    'cleaning-maintenance': [
        'cleaning-services', 'pressure-washing', 'window-cleaners',
        'handyman', 'junk-removal', 'pest-control',
    ],
    'restoration-repair': [
        'mold-water-damage', 'appliance-repair', 'fire-services',
    ],
    'auto-security': [
        'auto-detailing', 'locksmiths',
    ],
};

// Slug → industry keyword regexes (ported from scripts/run_internal_linking.py:_match_industry).
// First match wins. Order matters: place more specific patterns first.
export const INDUSTRY_KEYWORDS: Array<[string, RegExp]> = [
    ['electricians', /electric(ian|ians|al)?/i],
    ['plumbers', /plumb(er|ers|ing)/i],
    ['hvac', /(hvac|air[- ]?condition)/i],
    ['pest-control', /pest[- ]?control/i],
    ['landscapers', /landscap/i],
    ['lawn-care', /lawn[- ]?care|\blawn\b/i],
    ['cleaning-services', /cleaning|carpet[- ]?cleaner/i],
    ['roofers', /roof(er|ers|ing)/i],
    ['handyman', /handyman/i],
    ['painters', /paint(er|ers|ing)/i],
    ['carpenters', /carpent(er|ers|ry)/i],
    ['concrete-paving', /concret|paving/i],
    ['flooring', /flooring/i],
    ['fencing', /fenc(e|es|ing)/i],
    ['locksmiths', /locksmith/i],
    ['junk-removal', /junk[- ]?removal/i],
    ['pool-services', /pool[- ]?service|pool[- ]?maintenance|pool[- ]?cleaner/i],
    ['pressure-washing', /pressure[- ]?washing/i],
    ['mold-water-damage', /mold|water[- ]?damage/i],
    ['window-cleaners', /window[- ]?cleaner/i],
    ['appliance-repair', /appliance[- ]?repair/i],
    ['solar-installers', /solar/i],
    ['auto-detailing', /auto[- ]?detail/i],
    ['arborists', /arborist|tree[- ]?service|tree[- ]?surgeon/i],
    ['bricklayers', /bricklay/i],
    ['builders', /builders?|builder/i],
    ['fire-services', /fire[- ]?service/i],
    ['plasterers', /plaster(er|ers|ing)/i],
];

// Reverse map: industry → vertical, built once at module load.
const INDUSTRY_TO_VERTICAL: Record<string, VerticalName> = (() => {
    const out: Record<string, VerticalName> = {};
    for (const [vertical, industries] of Object.entries(INDUSTRY_VERTICALS) as [VerticalName, string[]][]) {
        for (const ind of industries) out[ind] = vertical;
    }
    return out;
})();

/** Infer an industry from a trade slug (single or multi-segment). */
export function inferIndustry(slug: string): string | null {
    if (!slug) return null;
    // For multi-segment slugs like "ai-chatbot/plumbing", prefer the last segment.
    const segments = slug.split('/');
    const candidates = segments.length > 1 ? [segments[segments.length - 1], slug] : [slug];
    for (const candidate of candidates) {
        for (const [industry, rx] of INDUSTRY_KEYWORDS) {
            if (rx.test(candidate)) return industry;
        }
    }
    return null;
}

/** Vertical name for an industry, or null if unknown. */
export function getVertical(industry: string | null): VerticalName | null {
    return industry ? (INDUSTRY_TO_VERTICAL[industry] ?? null) : null;
}

/** Other industries in the same vertical as `industry`, excluding `industry` itself. */
export function getRelatedIndustries(industry: string | null): string[] {
    const vertical = getVertical(industry);
    if (!vertical || !industry) return [];
    return INDUSTRY_VERTICALS[vertical].filter(i => i !== industry);
}

// Reverse map: industry tradeSuffix → industry-landing pillar slug (e.g. 'plumbers' → 'plumber',
// 'hvac' → 'air-conditioning-hvac'). Built once from INDUSTRY_TO_TRADE_SUFFIX.
const TRADE_SUFFIX_TO_PILLAR_SLUG: Record<string, string> = (() => {
    const out: Record<string, string> = {};
    for (const [pillarSlug, suffix] of Object.entries(INDUSTRY_TO_TRADE_SUFFIX)) {
        out[suffix] = pillarSlug;
    }
    return out;
})();

/** Pillar landing slug for an industry, or null if no pillar exists. */
export function getPillarSlug(industry: string | null): string | null {
    return industry ? (TRADE_SUFFIX_TO_PILLAR_SLUG[industry] ?? null) : null;
}

export type PillarLanding = {
    slug: string;
    industryLabel?: string;
    heroTitle?: string;
    pageTitle?: string;
    metaDescription?: string;
    heroImg?: string;
    heroSideImg?: string;
};

/**
 * Pick all related-industry PILLAR pages for the current trade.
 *
 * Returns at most one card per related industry (mapped via INDUSTRY_TO_TRADE_SUFFIX).
 * Industries without a corresponding pillar landing JSON are skipped silently.
 *
 * Card shape matches IndustryCard props: { href, img, alt, title, description }.
 */
export type PillarCard = {
    slug: string;
    href: string;
    img: string;
    alt: string;
    title: string;
    description: string;
};

function shortTagline(text: string | undefined, maxLen = 140): string {
    if (!text) return '';
    const t = text.trim();
    if (t.length <= maxLen) return t;
    const cut = t.slice(0, maxLen);
    const lastSpace = cut.lastIndexOf(' ');
    return (lastSpace > 60 ? cut.slice(0, lastSpace) : cut).trimEnd() + '…';
}

export function getRelatedIndustryPillars(
    currentTradeSlug: string,
    allLandings: Record<string, PillarLanding> | PillarLanding[],
    max: number | null = null,
): PillarCard[] {
    const currentIndustry = inferIndustry(currentTradeSlug);
    if (!currentIndustry) return [];
    const relatedIndustries = getRelatedIndustries(currentIndustry);
    if (relatedIndustries.length === 0) return [];

    const landingsBySlug: Record<string, PillarLanding> = Array.isArray(allLandings)
        ? Object.fromEntries(allLandings.map(l => [l.slug, l]))
        : allLandings;

    const cards: PillarCard[] = [];
    for (const industry of relatedIndustries) {
        const pillarSlug = getPillarSlug(industry);
        if (!pillarSlug) continue;
        const landing = landingsBySlug[pillarSlug];
        if (!landing) continue;
        const label = landing.industryLabel || landing.heroTitle || pillarSlug;
        cards.push({
            slug: pillarSlug,
            href: `/trade/${pillarSlug}`,
            img: landing.heroImg || landing.heroSideImg || '',
            alt: label,
            title: label,
            description: shortTagline(landing.metaDescription),
        });
    }
    // Stable alphabetical by title for deterministic ordering.
    cards.sort((a, b) => a.title.localeCompare(b.title));
    return max == null ? cards : cards.slice(0, max);
}

// ----- Sub-trade variant (legacy, kept for reference; not used after pillar refactor) -----

export type TradeLike = {
    slug: string;
    heroTitle?: string;
    metaDescription?: string;
    heroSideImg?: string;
};

export type RelatedTradeCard = {
    slug: string;
    href: string;
    img: string;
    alt: string;
    title: string;
    description: string;
};

/**
 * Pick up to `max` related-industry trades for the given current trade.
 *
 * Algorithm:
 *  1. Infer current industry from currentTradeSlug.
 *  2. Compute pool of trades whose inferred industry is in the same vertical
 *     but NOT the current industry.
 *  3. Round-robin across related industries (one per industry per pass)
 *     for a balanced spread.
 *  4. Stable alphabetical order within each industry.
 *  5. Cap at `max`. Empty result is acceptable.
 */
export function getRelatedTrades(
    currentTradeSlug: string,
    allTrades: Record<string, TradeLike> | TradeLike[],
    max = 8,
): RelatedTradeCard[] {
    const currentIndustry = inferIndustry(currentTradeSlug);
    if (!currentIndustry) return [];
    const relatedIndustries = new Set(getRelatedIndustries(currentIndustry));
    if (relatedIndustries.size === 0) return [];

    const tradeArray: TradeLike[] = Array.isArray(allTrades) ? allTrades : Object.values(allTrades);

    // Group trades by their inferred industry, only keeping related ones.
    const byIndustry: Record<string, TradeLike[]> = {};
    for (const t of tradeArray) {
        if (!t?.slug || t.slug === currentTradeSlug) continue;
        if (t.slug.includes('/')) continue; // skip multi-segment trade routes
        const ind = inferIndustry(t.slug);
        if (!ind || !relatedIndustries.has(ind) || ind === currentIndustry) continue;
        (byIndustry[ind] ||= []).push(t);
    }

    // Stable alphabetical order within each industry bucket.
    for (const ind of Object.keys(byIndustry)) {
        byIndustry[ind].sort((a, b) => a.slug.localeCompare(b.slug));
    }

    // Round-robin across industries to get a balanced spread.
    const orderedIndustries = [...relatedIndustries].filter(i => byIndustry[i]).sort();
    const out: RelatedTradeCard[] = [];
    let pass = 0;
    while (out.length < max) {
        let added = false;
        for (const ind of orderedIndustries) {
            const bucket = byIndustry[ind];
            if (bucket && bucket[pass]) {
                const t = bucket[pass];
                out.push({
                    slug: t.slug,
                    href: `/trade/${t.slug}`,
                    img: t.heroSideImg ?? '',
                    alt: t.heroTitle ?? t.slug,
                    title: t.heroTitle ?? t.slug,
                    description: t.metaDescription ?? '',
                });
                added = true;
                if (out.length >= max) break;
            }
        }
        if (!added) break;
        pass++;
    }
    return out;
}
