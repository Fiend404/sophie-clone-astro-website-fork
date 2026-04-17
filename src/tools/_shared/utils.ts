// Shared utility functions for tool components.
// Intentionally framework-free — used via <script is:inline> or via Astro frontmatter.

export const formatMoney = (n: number, currency = "$"): string =>
  currency + Math.round(n).toLocaleString();

export const formatPct = (n: number, digits = 0): string =>
  n.toFixed(digits) + "%";

export const formatHours = (minutes: number): string => {
  const h = Math.floor(minutes / 60);
  const m = Math.round(minutes % 60);
  if (h === 0) return `${m} min`;
  if (m === 0) return `${h} hr`;
  return `${h} hr ${m} min`;
};

export const clamp = (n: number, min: number, max: number): number =>
  Math.max(min, Math.min(max, n));

export const debounce = <T extends (...args: any[]) => void>(
  fn: T,
  ms = 150,
): ((...args: Parameters<T>) => void) => {
  let t: ReturnType<typeof setTimeout> | null = null;
  return (...args) => {
    if (t) clearTimeout(t);
    t = setTimeout(() => fn(...args), ms);
  };
};

export const readNumber = (id: string, fallback = 0): number => {
  const el = document.getElementById(id) as HTMLInputElement | null;
  if (!el) return fallback;
  const n = parseFloat(el.value);
  return Number.isFinite(n) ? n : fallback;
};

export const setText = (id: string, text: string): void => {
  const el = document.getElementById(id);
  if (el) el.textContent = text;
};

export const onInputAll = (ids: string[], handler: () => void): void => {
  for (const id of ids) {
    const el = document.getElementById(id);
    if (el) el.addEventListener("input", handler);
  }
  handler(); // initial run
};
