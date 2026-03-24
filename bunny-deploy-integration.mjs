import { readdir, readFile, writeFile, stat } from 'node:fs/promises';
import { join, relative, extname } from 'node:path';
import { homedir } from 'node:os';
import { existsSync } from 'node:fs';

const API_BASE = 'https://api.bunny.net';
const ENV_FILE = join(homedir(), '.env');
const BUNNY_EMAIL = 'jasperfyfe4@gmail.com';
const BUNNY_PASSWORD = '@@EWWjf15css';

const MIME_TYPES = {
    '.html': 'text/html', '.css': 'text/css', '.js': 'application/javascript',
    '.json': 'application/json', '.svg': 'image/svg+xml', '.avif': 'image/avif',
    '.webp': 'image/webp', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
    '.png': 'image/png', '.gif': 'image/gif', '.ico': 'image/x-icon',
    '.woff2': 'font/woff2', '.woff': 'font/woff', '.ttf': 'font/ttf',
    '.br': 'application/octet-stream', '.mp3': 'audio/mpeg', '.mp4': 'video/mp4',
    '.xml': 'application/xml', '.txt': 'text/plain', '.webmanifest': 'application/manifest+json',
};

let authToken = null;

async function getAuthToken() {
    if (!existsSync(ENV_FILE)) return null;
    const content = await readFile(ENV_FILE, 'utf-8');
    for (const line of content.split('\n')) {
        if (line.startsWith('BUNNY_AUTH_TOKEN=')) return line.split('=').slice(1).join('=').trim();
    }
    return null;
}

async function saveAuthToken(token) {
    let lines = [];
    if (existsSync(ENV_FILE)) {
        lines = (await readFile(ENV_FILE, 'utf-8')).split('\n');
    }
    const idx = lines.findIndex(l => l.startsWith('BUNNY_AUTH_TOKEN='));
    if (idx >= 0) lines[idx] = `BUNNY_AUTH_TOKEN=${token}`;
    else lines.push(`BUNNY_AUTH_TOKEN=${token}`);
    await writeFile(ENV_FILE, lines.join('\n'));
}

async function refreshToken(logger) {
    const resp = await fetch(`${API_BASE}/auth/jwt`, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'Origin': 'https://dash.bunny.net',
            'Referer': 'https://dash.bunny.net/',
        },
        body: JSON.stringify({ Email: BUNNY_EMAIL, Password: BUNNY_PASSWORD, Utm: {} }),
    });
    if (!resp.ok) throw new Error(`Auth failed: ${resp.status}`);
    const data = await resp.json();
    const token = data.Token;
    if (!token) throw new Error('No token in auth response');
    await saveAuthToken(token);
    logger.info('Token refreshed');
    return token;
}

function getHeaders(token) {
    return {
        'accept': 'application/json',
        'authorization': token,
        'content-type': 'application/json',
        'origin': 'https://dash.bunny.net',
        'referer': 'https://dash.bunny.net/',
    };
}

async function apiGet(path, logger) {
    let resp = await fetch(`${API_BASE}${path}`, { headers: getHeaders(authToken) });
    if (resp.status === 401) {
        logger.info('Token expired, refreshing...');
        authToken = await refreshToken(logger);
        resp = await fetch(`${API_BASE}${path}`, { headers: getHeaders(authToken) });
    }
    return resp;
}

async function apiPost(path, body, logger) {
    const opts = { method: 'POST', headers: getHeaders(authToken) };
    if (body) opts.body = JSON.stringify(body);
    let resp = await fetch(`${API_BASE}${path}`, opts);
    if (resp.status === 401) {
        logger.info('Token expired, refreshing...');
        authToken = await refreshToken(logger);
        opts.headers = getHeaders(authToken);
        resp = await fetch(`${API_BASE}${path}`, opts);
    }
    return resp;
}

async function getStoragePassword(name, logger) {
    const resp = await apiGet('/storagezone?page=1&perPage=100', logger);
    const data = await resp.json();
    for (const z of (data.Items || [])) {
        if (z.Name === name) return z.Password;
    }
    throw new Error(`Storage zone "${name}" not found`);
}

async function findPullZone(name, logger) {
    const resp = await apiGet('/pullzone', logger);
    const data = await resp.json();
    const zones = Array.isArray(data) ? data : (data.Items || []);
    for (const z of zones) {
        if (z.Name?.toLowerCase() === name.toLowerCase()) return z.Id;
    }
    return null;
}

async function collectFiles(dir) {
    const files = [];
    async function walk(d) {
        const entries = await readdir(d, { withFileTypes: true });
        for (const entry of entries) {
            const full = join(d, entry.name);
            if (entry.isDirectory()) await walk(full);
            else files.push(relative(dir, full));
        }
    }
    await walk(dir);
    return files;
}

async function uploadFile(storageName, password, distDir, relPath) {
    const localPath = join(distDir, relPath);
    const data = await readFile(localPath);
    const ext = extname(relPath).toLowerCase();
    const contentType = MIME_TYPES[ext] || 'application/octet-stream';
    const url = `https://storage.bunnycdn.com/${storageName}/${relPath}`;

    for (let attempt = 0; attempt < 3; attempt++) {
        try {
            const resp = await fetch(url, {
                method: 'PUT',
                headers: { 'AccessKey': password, 'Content-Type': contentType },
                body: data,
                signal: AbortSignal.timeout(60000),
            });
            return { path: relPath, status: resp.status };
        } catch {
            if (attempt === 2) return { path: relPath, status: 0 };
            await new Promise(r => setTimeout(r, 1000 * (2 ** attempt)));
        }
    }
}

async function uploadAll(storageName, password, distDir, files, logger, concurrency = 20) {
    let completed = 0;
    let success = 0;
    let failed = [];
    const total = files.length;

    async function worker(queue) {
        while (queue.length > 0) {
            const relPath = queue.shift();
            if (!relPath) continue;
            const result = await uploadFile(storageName, password, distDir, relPath);
            completed++;
            if (result.status === 201) success++;
            else failed.push(result.path);
            if (completed % 50 === 0 || completed === total) {
                logger.info(`Uploaded ${completed}/${total} (${success} ok, ${failed.length} failed)`);
            }
        }
    }

    const queue = [...files];
    const workers = Array.from({ length: Math.min(concurrency, files.length) }, () => worker(queue));
    await Promise.all(workers);

    // Retry failed files
    if (failed.length > 0) {
        logger.info(`Retrying ${failed.length} failed files...`);
        const retryQueue = [...failed];
        failed = [];
        const retryWorkers = Array.from({ length: Math.min(concurrency, retryQueue.length) }, () => {
            return (async () => {
                while (retryQueue.length > 0) {
                    const relPath = retryQueue.shift();
                    if (!relPath) continue;
                    const result = await uploadFile(storageName, password, distDir, relPath);
                    if (result.status === 201) success++;
                    else failed.push(result.path);
                }
            })();
        });
        await Promise.all(retryWorkers);
    }

    return { success, failed: failed.length, total };
}

export default function bunnyDeployIntegration(options = {}) {
    const storageName = options.name || 'sophiie-clone';

    return {
        name: 'bunny-deploy',
        hooks: {
            'astro:build:done': async ({ dir, logger }) => {
                if (process.env.BUNNY_DEPLOY !== 'true') {
                    logger.info('Skipping deploy (set BUNNY_DEPLOY=true or use npm run deploy)');
                    return;
                }

                const distDir = dir.pathname;
                logger.info(`Deploying ${storageName} from ${distDir}`);

                authToken = await getAuthToken();
                if (!authToken) {
                    authToken = await refreshToken(logger);
                }

                const password = await getStoragePassword(storageName, logger);
                const files = await collectFiles(distDir);
                logger.info(`Found ${files.length} files`);

                const result = await uploadAll(storageName, password, distDir, files, logger);
                logger.info(`Upload complete: ${result.success}/${result.total} succeeded, ${result.failed} failed`);

                const pullZoneId = await findPullZone(storageName, logger);
                if (pullZoneId) {
                    const resp = await apiPost(`/pullzone/${pullZoneId}/purgeCache`, null, logger);
                    if (resp.status === 204) logger.info('Cache purged');
                    else logger.warn(`Cache purge failed: ${resp.status}`);
                } else {
                    logger.warn('Pull zone not found, skipping cache purge');
                }

                logger.info(`Done! https://${storageName}.b-cdn.net/`);
            }
        }
    };
}
