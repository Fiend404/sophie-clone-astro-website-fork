// @ts-check
import { defineConfig } from 'astro/config';
import optimizeIntegration from './vite-plugin-optimize.mjs';
import bunnyDeployIntegration from './bunny-deploy-integration.mjs';

// https://astro.build/config
export default defineConfig({
    integrations: [optimizeIntegration(), bunnyDeployIntegration()]
});
