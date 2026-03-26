import { readFileSync } from 'node:fs';
import { request } from 'node:http';
import { resolve } from 'node:path';
import { spawn } from 'node:child_process';

const CMS_DIR = resolve(import.meta.dirname, 'cms');
const CMS_HTML = resolve(CMS_DIR, 'index.html');
const CMS_HOST = 'cms.localhost';
const API_PORT = 8000;
const API_TARGET = `http://localhost:${API_PORT}`;

export default function cmsSubdomain() {
    let apiProcess;

    return {
        name: 'cms-subdomain',
        configureServer(server) {
            // Spawn FastAPI backend
            apiProcess = spawn('uv', ['run', 'uvicorn', 'cms.api:app', '--reload', '--port', String(API_PORT)], {
                cwd: resolve(CMS_DIR, '..'),
                stdio: ['ignore', 'pipe', 'pipe'],
            });
            apiProcess.stdout.on('data', (d) => process.stdout.write(`[cms-api] ${d}`));
            apiProcess.stderr.on('data', (d) => process.stderr.write(`[cms-api] ${d}`));
            apiProcess.on('close', (code) => {
                if (code) console.error(`[cms-api] exited with code ${code}`);
            });

            server.httpServer?.on('close', () => {
                apiProcess?.kill();
            });

            // Middleware: intercept cms.localhost requests
            server.middlewares.use((req, res, next) => {
                const host = (req.headers.host || '').split(':')[0];
                if (host !== CMS_HOST) return next();

                // Proxy /api/* to FastAPI
                if (req.url.startsWith('/api')) {
                    const target = new URL(req.url, API_TARGET);
                    const proxyReq = request(target, {
                        method: req.method,
                        headers: { ...req.headers, host: `localhost:${API_PORT}` },
                    }, (proxyRes) => {
                        res.writeHead(proxyRes.statusCode, proxyRes.headers);
                        proxyRes.pipe(res);
                    });
                    req.pipe(proxyReq);
                    proxyReq.on('error', () => {
                        res.writeHead(502);
                        res.end('CMS API unavailable — is FastAPI running?');
                    });
                    return;
                }

                // Serve CMS frontend
                try {
                    const html = readFileSync(CMS_HTML, 'utf-8');
                    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
                    res.end(html);
                } catch {
                    res.writeHead(500);
                    res.end('CMS index.html not found');
                }
            });
        },
    };
}
