website/
├── astro.config.mjs
├── bunny-deploy-integration.mjs
├── package.json, package-lock.json, pyproject.toml, uv.lock
├── README.md, readme.txt, CLAUDE.md, tsconfig.json
├── vite-plugin-cms.mjs, vite-plugin-optimize.mjs
├── cms/                     (__init__.py, api.py, index.html, link-graph-cache.json)
├── scripts/                 generate_articles_with_kimi.py, generate_images.py
├── src/
│   ├── components/          ArticleCard, Footer, FromTheBlog, Header, IndustryCard
│   ├── data/
│   │   ├── articles/        1 json
│   │   ├── authors/         1 json (jacob-banks)
│   │   ├── bodies/          ai-invoice-follow-up, ai-invoice-sendout, ai-receptionist, general
│   │   ├── industries/      9 industry jsons (automotive, financial, health, legal, ...)
│   │   ├── industry-landing/ 23 trade jsons (electrical, plumbing, hvac, ...)
│   │   ├── services/        7 jsons (ai-chatbot, ai-phone-answering, ...)
│   │   ├── trades/          421 jsons + trades.json (long-tail SEO pages)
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

Note: 15th-april/ moved one level up to sophie/15th-april/.
