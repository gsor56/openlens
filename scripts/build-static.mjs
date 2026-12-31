import { mkdir, readdir, copyFile } from 'node:fs/promises';
import { dirname, extname, resolve, join } from 'node:path';
import { fileURLToPath } from 'node:url';
const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const destination = resolve(root, 'dist');
const allowed = new Set(['.html','.css','.js','.mjs','.json','.svg','.png','.jpg','.jpeg','.webp','.gif','.ico','.mp4','.woff2','.txt','.xml','.webmanifest']);
const excluded = new Set(['backend','scripts','tests','dist','node_modules','local-ops','kaggle_gpu','altare-server','workspace-handoff']);
const publicRoot = new Set(['index.html','404.html','config.json','CNAME','favicon.svg','robots.txt','humans.txt','llms.txt','sitemap.xml','sitemap.txt','manifest.webmanifest']);
let count = 0;
async function copy(directory, target) {
  await mkdir(target, { recursive:true });
  for (const entry of await readdir(directory, { withFileTypes:true })) {
    if (entry.name.startsWith('.') || excluded.has(entry.name) || ['package.json','package-lock.json'].includes(entry.name)) continue;
    if (directory === root && entry.isFile() && !publicRoot.has(entry.name) && !entry.name.endsWith('.html')) continue;
    if (entry.isDirectory()) await copy(join(directory,entry.name),join(target,entry.name));
    else if (allowed.has(extname(entry.name).toLowerCase()) || entry.name === 'CNAME') { await copyFile(join(directory,entry.name),join(target,entry.name)); count++; }
  }
}
await copy(root, destination);
await mkdir(join(destination,'backend'), { recursive:true });
await copyFile(join(root,'backend','nvidia_models.json'),join(destination,'backend','nvidia_models.json'));
console.log('Static build: ' + count + ' files plus the public model catalog in dist/. No deployment performed.');
