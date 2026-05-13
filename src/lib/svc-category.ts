export type SvcCategory =
    | 'ai-phone-answering'
    | 'ai-email-responder'
    | 'ai-text-messaging'
    | 'smart-scheduling'
    | 'ai-chatbot'
    | 'customer-crm'
    | 'jobs-manager'
    | 'invoicing'
    | 'quoting'
    | 'other';

export const SVC_TABS: ReadonlyArray<{ id: SvcCategory | 'all'; label: string }> = [
    { id: 'all', label: 'All' },
    { id: 'ai-phone-answering', label: 'Phone' },
    { id: 'ai-email-responder', label: 'Email' },
    { id: 'ai-text-messaging', label: 'Text' },
    { id: 'smart-scheduling', label: 'Scheduling' },
    { id: 'ai-chatbot', label: 'Chatbot' },
    { id: 'customer-crm', label: 'CRM' },
    { id: 'jobs-manager', label: 'Jobs' },
    { id: 'invoicing', label: 'Invoicing' },
    { id: 'quoting', label: 'Quoting' },
    { id: 'other', label: 'Software' },
];

export function categoriseTradeSlug(slug: string): SvcCategory {
    const s = slug.toLowerCase();
    if (/invoic/.test(s)) return 'invoicing';
    if (/(quot|estimat)/.test(s)) return 'quoting';
    if (/(scheduling|scheduler|appointment)/.test(s)) return 'smart-scheduling';
    if (/(chatbot|chat-bot)/.test(s)) return 'ai-chatbot';
    if (/(^|-)crm($|-)/.test(s)) return 'customer-crm';
    if (/(job|dispatch)/.test(s)) return 'jobs-manager';
    if (/(answering|phone|receptionist|call-center)/.test(s)) return 'ai-phone-answering';
    if (/email-responder/.test(s)) return 'ai-email-responder';
    if (/(text|messaging|sms)/.test(s)) return 'ai-text-messaging';
    return 'other';
}

import { resolveTradeSuffix } from './trade-suffix';

export type SvcCard = { slug: string; title: string; desc: string; cat: SvcCategory };

export function buildSvcCards(
    landing: { slug: string },
    allTrades: Record<string, any>,
): { svcCards: SvcCard[]; presentCats: Set<SvcCategory> } {
    const tradeSuffix = resolveTradeSuffix(landing.slug);
    const tradeSingular = tradeSuffix.replace(/s$/, '');
    const svcCards: SvcCard[] = Object.values(allTrades)
        .filter((t: any) => t.slug.endsWith(`-for-${tradeSuffix}`) || t.slug.startsWith(`${tradeSingular}-`))
        .map((t: any) => ({
            slug: t.slug,
            title: t.heroTitle,
            desc: t.metaDescription,
            cat: categoriseTradeSlug(t.slug),
        }));
    const presentCats = new Set<SvcCategory>(svcCards.map(c => c.cat));
    return { svcCards, presentCats };
}
