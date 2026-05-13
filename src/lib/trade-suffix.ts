export const INDUSTRY_TO_TRADE_SUFFIX: Record<string, string> = {
    'plumber': 'plumbers',
    'electricians': 'electricians',
    'air-conditioning-hvac': 'hvac',
    'appliance-repair': 'appliance-repair',
    'arborist': 'arborists',
    'auto-detailing': 'auto-detailing',
    'bricklaying': 'bricklayers',
    'builders-job': 'builders',
    'carpenters': 'carpenters',
    'cleaners': 'cleaning-services',
    'concreting': 'concrete-paving',
    'fencing': 'fencing',
    'fire-services': 'fire-services',
    'flooring': 'flooring',
    'handyman-property-maintenance': 'handyman',
    'junk-removal': 'junk-removal',
    'landscaping': 'landscapers',
    'lawn-care': 'lawn-care',
    'locksmith': 'locksmiths',
    'mold-water-damage': 'mold-water-damage',
    'pest-control': 'pest-control',
    'plastering': 'plasterers',
    'pool-maintenance': 'pool-services',
    'pressure-washing': 'pressure-washing',
    'professional-painters': 'painters',
    'roofing': 'roofers',
    'solar': 'solar-installers',
    'window-cleaning': 'window-cleaners',
};

export function resolveTradeSuffix(slug: string): string {
    return INDUSTRY_TO_TRADE_SUFFIX[slug] ?? `${slug}s`;
}

// Reverse-lookup: given a sub-trade slug (e.g. "accounting-software-for-electricians"
// or "plumber-invoicing"), return the parent industry-landing slug. Prefers the
// `-for-X` suffix match over `X-` prefix match to disambiguate ambiguous slugs
// like "fire-services-for-plumbers" (which would otherwise match both `fire-services-`
// and `-for-plumbers`).
export function resolveParentLandingSlug(subSlug: string): string | null {
    for (const [industrySlug, suffix] of Object.entries(INDUSTRY_TO_TRADE_SUFFIX)) {
        if (subSlug.endsWith(`-for-${suffix}`)) return industrySlug;
    }
    for (const [industrySlug, suffix] of Object.entries(INDUSTRY_TO_TRADE_SUFFIX)) {
        const singular = suffix.replace(/s$/, '');
        if (subSlug.startsWith(`${singular}-`)) return industrySlug;
    }
    return null;
}
