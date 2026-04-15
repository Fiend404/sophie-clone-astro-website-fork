Sophie clone — Astro website

A clone of the Sophiie marketing site built with Astro, deployed via Bunny CDN. Long-tail SEO pages are generated from JSON data files in `src/data/`.

Project structure

```
website/
├── astro.config.mjs
├── bunny-deploy-integration.mjs
├── package.json, package-lock.json, pyproject.toml, uv.lock
├── README.md, CLAUDE.md, tsconfig.json
├── vite-plugin-cms.mjs, vite-plugin-optimize.mjs
├── cms/                      __init__.py, api.py, index.html, link-graph-cache.json
├── scripts/
│   ├── generate_articles_with_kimi.py     long-form articles via Kimi K2.5 on OpenRouter
│   ├── generate_images.py                 article images via Gemini 3 Flash Image
│   ├── generate_industry_images.py        7-image industry packs + Bunny CDN upload
│   ├── run_moonshot_write_page.py         trade-page JSON via Moonshot API
│   ├── run_moonshot_write_industry_page.py industry landing JSON via Moonshot API
│   └── run_internal_linking.py            inserts otherTrades + inline links across trades
├── src/
│   ├── components/           ArticleCard, Footer, FromTheBlog, Header, IndustryCard
│   ├── data/
│   │   ├── articles/         1 json
│   │   ├── authors/          1 json (jacob-banks)
│   │   ├── bodies/           ai-invoice-follow-up, ai-invoice-sendout, ai-receptionist, general
│   │   ├── industries/       9 industry jsons (automotive, financial, health, legal, ...)
│   │   ├── industry-landing/ 23 trade jsons (electrical, plumbing, hvac, ...)
│   │   ├── services/         7 jsons (ai-chatbot, ai-phone-answering, ...)
│   │   ├── trades/           421 jsons + trades.json (long-tail SEO pages)
│   │   └── trades.json
│   ├── pages/
│   │   ├── [slug].astro, about-us, acceptable-use-policy, brand-kit, contact-us,
│   │   │   free-demo-alt, index, privacy-policy, terms-of-service
│   │   ├── author/[slug].astro
│   │   ├── industries/[slug].astro, index.astro
│   │   ├── industries-why-sophiies/[slug].astro
│   │   ├── industry/[slug].astro
│   │   ├── news/[slug].astro, index.astro
│   │   ├── services/[...slug].astro, [slug].astro, _archive/
│   │   └── trade/[...slug].astro, _archive/
│   └── styles/tailwind.css
└── (excluded: node_modules, dist, generated-articles, src-bk, public)
```

Key folders

- `src/pages/` — Astro routes. Dynamic `[slug].astro` files render long-tail pages from JSON in `src/data/`.
- `src/data/trades/` — 421 long-tail SEO landing pages (one JSON per page).
- `src/data/bodies/` — Reusable HTML/MD body content fragments.
- `cms/` — Lightweight Python CMS (`api.py`) with link-graph cache for internal linking.
- `scripts/` — Page, article, and image generation pipelines (Moonshot Kimi K2.5, OpenRouter Gemini 3) plus the internal-linking pass that mutates trade JSONs in place.

Generation pipeline

1. `run_moonshot_write_page.py` / `run_moonshot_write_industry_page.py` — produce validated `TradePage` / `IndustryLanding` JSON in `src/data/trades/` and `src/data/industry-landing/`. Pydantic enforces field counts (5 features, 4 steps, 4 faqs, etc.) with auto-retry on validation failure.
2. `run_internal_linking.py` — reads every trade JSON, builds same-industry + cross-industry candidate pools, asks Kimi for `otherTrades` cards and inline anchor links, and writes the linked output to a target dir.
3. `generate_articles_with_kimi.py` — turns SEO briefs into long-form HTML articles in `generated-articles/`.
4. `generate_images.py` / `generate_industry_images.py` — render hero/feature images via OpenRouter and (for industry packs) push them to a Bunny storage zone.

Required environment variables: `MOONSHOT_API_KEY`, `OPENROUTER_API_KEY`, `BUNNY_AUTH_TOKEN` (or email/password fallback).

Notes

- `15th-april/` has been moved one level up to `sophie/15th-april/` (keyword research workspace, kept out of the deploy bundle).
- Excluded from the tree above: `node_modules/`, `dist/`, `generated-articles/`, `src-bk/`, `public/`.
