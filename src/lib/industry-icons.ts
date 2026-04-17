// Shared config for industry icon URLs on the Bunny CDN.
// Some industry-landing slugs differ from the filenames in the storage zone;
// map the exceptions here and use `industryIconUrl()` everywhere.
export const ICON_CDN = "https://sophie-industry-icons.b-cdn.net";

export const ICON_FILENAMES: Record<string, string> = {
    'air-conditioning-hvac': 'hvac',
    'carpenters': 'carpentry',
    'cleaners': 'cleaning',
    'concreting': 'concrete-paving',
    'electricians': 'electrical',
    'handyman-property-maintenance': 'handyman',
    'plumber': 'plumbing',
    'pool-maintenance': 'pool-service',
    'professional-painters': 'painting',
};

export function industryIconUrl(slug: string): string {
    return `${ICON_CDN}/${ICON_FILENAMES[slug] ?? slug}.png`;
}
