const ESCAPE: Record<string, string> = {
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
};

function escapeHtml(s: string): string {
    return s.replace(/[&<>"']/g, c => ESCAPE[c]);
}

const MD_LINK = /\[([^\]]+)\]\((\/[^\s)]+)\)/g;

export function mdLinks(text: string | null | undefined): string {
    if (!text) return '';
    const escaped = escapeHtml(text);
    return escaped.replace(MD_LINK, (_m, label, href) =>
        `<a href="${href}" class="brand-link">${label}</a>`,
    );
}
