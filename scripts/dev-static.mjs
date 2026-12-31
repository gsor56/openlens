import http from 'node:http';
import { readFile, stat } from 'node:fs/promises';
import { dirname, extname, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const port = Number(process.env.OPENLENS_DEV_PORT || 4173);
const mime = { '.html':'text/html; charset=utf-8', '.css':'text/css; charset=utf-8', '.js':'text/javascript; charset=utf-8', '.mjs':'text/javascript; charset=utf-8', '.json':'application/json', '.svg':'image/svg+xml', '.png':'image/png', '.jpg':'image/jpeg', '.jpeg':'image/jpeg', '.webp':'image/webp', '.ico':'image/x-icon', '.mp4':'video/mp4', '.woff2':'font/woff2', '.txt':'text/plain; charset=utf-8' };
http.createServer(async (request, response) => {
  try {
    const pathname = decodeURIComponent(new URL(request.url, 'http://localhost').pathname);
    if (pathname.split('/').some(part => part.startsWith('.') || ['local-ops', 'scripts', 'tests', 'dist', 'altare-server', 'workspace-handoff'].includes(part)) || (pathname.includes('/backend/') && pathname !== '/backend/nvidia_models.json')) throw new Error('Private path');
    const rootName=pathname.split('/').filter(Boolean);
    if(rootName.length===1&&['.txt','.json'].includes(extname(pathname))&&!['config.json','robots.txt','humans.txt','llms.txt','sitemap.txt'].includes(rootName[0]))throw new Error('Private root file');
    let path = resolve(root, '.' + pathname);
    if (!path.startsWith(root + sep) && path !== root) throw new Error('Invalid path');
    if ((await stat(path)).isDirectory()) path = resolve(path, 'index.html');
    const type = mime[extname(path).toLowerCase()];
    if (!type) throw new Error('Unsupported file');
    response.writeHead(200, { 'Content-Type':type, 'Cache-Control':'no-store', 'X-Content-Type-Options':'nosniff' });
    response.end(await readFile(path));
  } catch { response.writeHead(404); response.end('Not found'); }
}).listen(port, '127.0.0.1', () => console.log('OpenLens preview: http://127.0.0.1:' + port + '/chat/'));
