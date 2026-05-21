// @ts-check
import { defineConfig } from 'astro/config';
import sitemap from '@astrojs/sitemap';
import bunnyDeployIntegration from './bunny-deploy-integration.mjs';
import cmsSubdomain from './vite-plugin-cms.mjs';

// https://astro.build/config
export default defineConfig({
    site: 'https://www.sophiie.ai',
    integrations: [
        sitemap({ filter: (page) => !page.includes('/industries-why-sophiies/') && !page.endsWith('/industries/trades/') }),
        bunnyDeployIntegration(),
    ],
    server: { port: 4321 },
    vite: {
        plugins: [cmsSubdomain()],
        server: { strictPort: true },
    },
});
