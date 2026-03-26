// @ts-check
import { defineConfig } from 'astro/config';
import optimizeIntegration from './vite-plugin-optimize.mjs';
import bunnyDeployIntegration from './bunny-deploy-integration.mjs';
import cmsSubdomain from './vite-plugin-cms.mjs';

// https://astro.build/config
export default defineConfig({
    integrations: [optimizeIntegration(), bunnyDeployIntegration()],
    vite: {
        plugins: [cmsSubdomain()],
    },
});
