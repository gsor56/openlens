const root = document.documentElement;
const canvas = document.querySelector('#story-canvas');
const context = canvas ? canvas.getContext('2d', { alpha: false }) : null;
const stage = document.querySelector('[data-stage]');
const stageCaption = document.querySelector('[data-stage-caption]');
const loader = document.querySelector('[data-stage-loader]');
const header = document.querySelector('[data-header]');
const acts = Array.from(document.querySelectorAll('[data-act]'));
const storyPage = document.querySelector('.story-page');
const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');

const state = {
  targetFrame: 0,
  currentFrame: 0,
  frameCount: 1,
  frameNames: [],
  images: [],
  loaded: new Set(),
  requested: new Set(),
  dpr: 1,
  width: 0,
  height: 0,
  targetProgress: 0,
  pointerX: 0,
  pointerY: 0,
  visible: true,
  reduced: reducedMotion.matches,
  lastTime: performance.now(),
  activeAct: 'hero'
};

const clamp = (value, min = 0, max = 1) => Math.min(max, Math.max(min, value));
const damp = (current, target, lambda, dt) => current + (target - current) * (1 - Math.exp(-lambda * dt));

function frameUrl(name) {
  return new URL(name, new URL('./assets/frames/', window.location.href)).href;
}

function setCanvasSize() {
  if (!canvas || !context) return;
  state.dpr = Math.min(window.devicePixelRatio || 1, 2);
  state.width = Math.max(1, window.innerWidth);
  state.height = Math.max(1, window.innerHeight);
  canvas.width = Math.floor(state.width * state.dpr);
  canvas.height = Math.floor(state.height * state.dpr);
  canvas.style.width = state.width + 'px';
  canvas.style.height = state.height + 'px';
  draw();
}

function coverRect(image) {
  const iw = image.naturalWidth || image.width || 1;
  const ih = image.naturalHeight || image.height || 1;
  const scale = Math.max(state.width / iw, state.height / ih);
  const width = iw * scale;
  const height = ih * scale;
  const shiftX = state.reduced ? 0 : state.pointerX * Math.min(18, state.width * 0.014);
  const shiftY = state.reduced ? 0 : state.pointerY * Math.min(12, state.height * 0.012);
  return { x: (state.width - width) / 2 + shiftX, y: (state.height - height) / 2 + shiftY, width, height };
}

function nearestLoaded(index) {
  if (state.loaded.has(index)) return index;
  let best = 0;
  let distance = Number.POSITIVE_INFINITY;
  state.loaded.forEach((candidate) => {
    const nextDistance = Math.abs(candidate - index);
    if (nextDistance < distance) { best = candidate; distance = nextDistance; }
  });
  return best;
}

function drawImage(image, alpha) {
  if (!image || !image.complete || !image.naturalWidth || !context) return;
  const rect = coverRect(image);
  context.globalAlpha = alpha;
  context.drawImage(image, rect.x, rect.y, rect.width, rect.height);
}

function draw() {
  if (!canvas || !context || !state.width || !state.height) return;
  context.save();
  context.setTransform(state.dpr, 0, 0, state.dpr, 0, 0);
  context.globalAlpha = 1;
  context.fillStyle = '#050607';
  context.fillRect(0, 0, state.width, state.height);
  const base = Math.floor(state.currentFrame);
  const next = Math.min(state.frameCount - 1, base + 1);
  const fraction = state.currentFrame - base;
  const baseIndex = nearestLoaded(base);
  const nextIndex = nearestLoaded(next);
  drawImage(state.images[baseIndex], 1);
  if (nextIndex !== baseIndex && fraction > 0.001) drawImage(state.images[nextIndex], fraction);
  context.restore();
}

function revealCanvas() {
  canvas?.classList.add('is-ready');
  loader?.classList.add('is-hidden');
}

function requestFrame(index) {
  if (index < 0 || index >= state.frameCount || state.requested.has(index)) return;
  const name = state.frameNames[index];
  if (!name) return;
  state.requested.add(index);
  const image = state.images[index] || new Image();
  state.images[index] = image;
  image.decoding = 'async';
  image.onload = () => { state.loaded.add(index); if (index === 0) revealCanvas(); };
  image.onerror = () => { state.requested.delete(index); };
  image.src = frameUrl(name);
}

function requestPriorityFrames() {
  const step = Math.max(1, Math.floor(state.frameCount / 12));
  for (let i = Math.max(1, step); i < state.frameCount; i += step) requestFrame(i);
  window.setTimeout(() => {
    for (let i = 1; i < state.frameCount; i += 1) requestFrame(i);
  }, 80);
}

async function loadSequence() {
  const fallback = new Image();
  fallback.decoding = 'async';
  fallback.onload = () => { state.images[0] = fallback; state.loaded.add(0); revealCanvas(); draw(); };
  fallback.src = './outputs/start_frame.png';
  state.images[0] = fallback;
  state.loaded.add(0);
  try {
    const response = await fetch('./assets/frames/frames.json', { cache: 'no-store' });
    if (!response.ok) throw new Error('frames manifest unavailable');
    const manifest = await response.json();
    const names = Array.isArray(manifest) ? manifest : manifest.frames;
    if (!Array.isArray(names) || names.length < 2) throw new Error('no extracted sequence');
    state.frameNames = names;
    state.frameCount = names.length;
    state.images = new Array(state.frameCount);
    state.images[0] = fallback;
    state.loaded = new Set([0]);
    requestPriorityFrames();
  } catch {
    state.frameNames = [];
    state.frameCount = 1;
    revealCanvas();
  }
}

function updateScrollTarget() {
  const range = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
  state.targetProgress = clamp(window.scrollY / range);
  state.targetFrame = state.targetProgress * Math.max(0, state.frameCount - 1);
  header?.classList.toggle('is-scrolled', window.scrollY > 28);
}

function setAct(act) {
  if (!act || state.activeAct === act.dataset.act) return;
  state.activeAct = act.dataset.act || 'hero';
  acts.forEach((candidate) => candidate.classList.toggle('is-active', candidate === act));
  if (stageCaption) stageCaption.textContent = 'OpenLens - ' + (act.dataset.label || 'illustrative render');
}

function initActObservers() {
  const observer = new IntersectionObserver((entries) => {
    const visible = entries.filter((entry) => entry.isIntersecting).sort((a, b) => b.intersectionRatio - a.intersectionRatio);
    if (visible[0]) setAct(visible[0].target);
  }, { threshold: [0.35, 0.55, 0.75] });
  acts.forEach((act) => observer.observe(act));
  acts[0]?.classList.add('is-active');
  const pageObserver = new IntersectionObserver((entries) => { state.visible = entries.some((entry) => entry.isIntersecting); }, { threshold: 0.02 });
  if (storyPage) pageObserver.observe(storyPage);
}

function resizeTextarea(textarea) {
  textarea.style.height = 'auto';
  textarea.style.height = Math.min(textarea.scrollHeight, 160) + 'px';
}

document.querySelector('[data-composer]')?.addEventListener('submit', (event) => {
  event.preventDefault();
  const prompt = document.querySelector('#story-prompt')?.value.trim();
  const destination = new URL('../chat/', window.location.href);
  if (prompt) destination.searchParams.set('prompt', prompt);
  window.location.href = destination.href;
});
document.querySelector('#story-prompt')?.addEventListener('input', (event) => resizeTextarea(event.currentTarget));
window.addEventListener('scroll', updateScrollTarget, { passive: true });
window.addEventListener('resize', () => { setCanvasSize(); updateScrollTarget(); }, { passive: true });
window.addEventListener('pointermove', (event) => {
  if (state.reduced) return;
  state.pointerX = (event.clientX / Math.max(1, window.innerWidth) - 0.5) * 2;
  state.pointerY = (event.clientY / Math.max(1, window.innerHeight) - 0.5) * 2;
}, { passive: true });
reducedMotion.addEventListener?.('change', (event) => { state.reduced = event.matches; });
document.addEventListener('visibilitychange', () => { state.visible = document.visibilityState === 'visible'; });

function loop(now) {
  const dt = Math.min(0.1, Math.max(0.001, (now - state.lastTime) / 1000));
  state.lastTime = now;
  if (state.visible) {
    if (!state.reduced) state.currentFrame = damp(state.currentFrame, state.targetFrame, 9, dt);
    else state.currentFrame = 0;
    draw();
  }
  requestAnimationFrame(loop);
}

setCanvasSize();
updateScrollTarget();
initActObservers();
loadSequence();
requestAnimationFrame(loop);
