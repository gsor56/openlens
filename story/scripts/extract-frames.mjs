import { existsSync, mkdirSync, readdirSync, rmSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';

const root = fileURLToPath(new URL('..', import.meta.url));
const ffmpeg = process.env.FFMPEG || 'ffmpeg';
const sequences = ['seq1', 'seq2'];
const count = 84;
const size = '1600x900';
const quality = '78';
const probe = process.env.FFPROBE || 'ffprobe';

function durationOf(input) {
  const result = spawnSync(probe, ['-v', 'error', '-show_entries', 'format=duration', '-of', 'default=noprint_wrappers=1:nokey=1', input], { encoding: 'utf8', windowsHide: true });
  const duration = Number.parseFloat(result.stdout);
  if (result.status !== 0 || !Number.isFinite(duration) || duration <= 0) throw new Error('Could not read video duration: ' + input);
  return duration;
}

function run(args) {
  const result = spawnSync(ffmpeg, args, { stdio: 'inherit', windowsHide: true });
  if (result.status !== 0) throw new Error(`ffmpeg failed for ${args.join(' ')}`);
}
function clean(dir) {
  mkdirSync(dir, { recursive: true });
  for (const name of readdirSync(dir)) if (/^frame_\d+\.webp$/.test(name)) rmSync(join(dir, name));
}
function extract(name) {
  const input = join(root, 'media', `${name}.mp4`);
  const out = join(root, 'frames', name);
  clean(out);
  const pattern = join(out, 'frame_%04d.webp');
  if (existsSync(input)) {
    const rate = (count / durationOf(input)).toFixed(6);
    run(['-y', '-i', input, '-vf', `fps=${rate},scale=${size}:force_original_aspect_ratio=decrease:flags=lanczos,pad=${size}:(ow-iw)/2:(oh-ih)/2:color=#06120e`, '-frames:v', String(count), '-c:v', 'libwebp', '-quality', quality, pattern]);
  } else {
    const accent = name === 'seq1' ? '#0a1c16' : '#103d2b';
    const filter = `drawbox=x='(iw-620)*(0.5+0.33*sin(t*2))':y='(ih-620)*(0.5+0.28*cos(t*1.4))':w=620:h=620:color=${accent}:t=fill,drawbox=x='(iw-270)*(0.5+0.38*cos(t*1.7))':y='(ih-270)*(0.5+0.34*sin(t*1.9))':w=270:h=270:color=#10b981@0.32:t=fill,drawbox=x=40:y=40:w=1520:h=820:color=#10b981@0.12:t=2`;
    run(['-y', '-f', 'lavfi', '-i', `color=c=#06120e:s=${size}:r=24:d=3.5`, '-vf', filter, '-frames:v', String(count), '-c:v', 'libwebp', '-quality', quality, pattern]);
  }
  const frames = readdirSync(out).filter(name => /^frame_\d+\.webp$/.test(name)).sort();
  if (!frames.length) throw new Error(`No frames generated for ${name}`);
  return { frames, source: existsSync(input) ? `${name}.mp4` : 'procedural placeholder', count: frames.length };
}

const manifest = {};
for (const name of sequences) manifest[name] = extract(name);
await import('node:fs/promises').then(({ writeFile }) => writeFile(join(root, 'frames', 'manifest.json'), JSON.stringify(manifest, null, 2)));
console.log(`Generated ${manifest.seq1.count} seq1 frames and ${manifest.seq2.count} seq2 frames.`);
