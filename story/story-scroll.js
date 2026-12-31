(() => {
  'use strict';

  const canvas = document.querySelector('#story-scroll-canvas');
  const rail = document.querySelector('.story-scroll-rail');
  const stage = document.querySelector('[data-scroll-stage]');
  const poster = document.querySelector('.story-scroll-poster');
  const title = document.querySelector('[data-scroll-title]');
  const body = document.querySelector('[data-scroll-body]');
  const status = document.querySelector('[data-scroll-status]');
  const steps = [...document.querySelectorAll('[data-step]')];
  const depthCards = [...document.querySelectorAll('[data-story-depth]')];
  const videoChapters = depthCards.map((card, index) => ({
    card,
    video: card.querySelector('video'),
    index,
    start: Number(card.dataset.storyStart ?? (index * 0.235)),
    end: Number(card.dataset.storyEnd ?? (0.30 + index * 0.235)),
    ready: false,
    lastTime: -1
  })).filter(item => item.video);
  const depthVideos = videoChapters.map(item => item.video);
  const context = canvas?.getContext('2d', { alpha: false });
  if (!canvas || !rail || !stage || !context) return;

  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const state = {
    width: 0,
    height: 0,
    dpr: 1,
    frameNames: [],
    images: [],
    requested: new Set(),
    loaded: new Set(),
    frameCount: 1,
    targetFrame: 0,
    currentFrame: 0,
    targetProgress: 0,
    currentProgress: 0,
    visible: true,
    reduced: reduced.matches,
    lastTime: performance.now(),
    activeStep: -1,
    activeVideo: -1
  };

  const copy = [
    ['Chat that keeps the work in view.', 'Ask a question, follow the answer, and keep the next step close.'],
    ['Research with the source beside you.', 'Search the live web, open a result, and keep the evidence attached to the turn.'],
    ['Build from the same conversation.', 'Move from an idea to notes, code, and a sandboxed task without losing the thread.'],
    ['Inspect what follows.', 'See the work, the route, and the state that OpenLens can show you.']
  ];

  const clamp = value => Math.max(0, Math.min(1, value));
  const damp = (current, target, speed, dt) => current + (target - current) * (1 - Math.exp(-speed * dt));
  const frameUrl = name => new URL('./assets/frames/' + name, window.location.href).href;

  function resize() {
    state.width = Math.max(1, stage.clientWidth);
    state.height = Math.max(1, stage.clientHeight);
    state.dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.floor(state.width * state.dpr);
    canvas.height = Math.floor(state.height * state.dpr);
    canvas.style.width = state.width + 'px';
    canvas.style.height = state.height + 'px';
    context.setTransform(state.dpr, 0, 0, state.dpr, 0, 0);
    draw();
  }

  function coverGeometry(image) {
    const scale = Math.max(state.width / image.width, state.height / image.height);
    const width = image.width * scale;
    const height = image.height * scale;
    return { x: (state.width - width) / 2, y: (state.height - height) / 2, width, height };
  }

  function nearestLoaded(index) {
    if (state.loaded.has(index)) return index;
    for (let distance = 1; distance < state.frameCount; distance += 1) {
      const before = index - distance;
      const after = index + distance;
      if (before >= 0 && state.loaded.has(before)) return before;
      if (after < state.frameCount && state.loaded.has(after)) return after;
    }
    return 0;
  }

  function drawImage(image, alpha = 1) {
    if (!image?.naturalWidth && !image?.width) return;
    const box = coverGeometry(image);
    context.globalAlpha = alpha;
    context.drawImage(image, box.x, box.y, box.width, box.height);
  }

  function draw() {
    if (!state.width || !state.height) return;
    context.save();
    context.clearRect(0, 0, state.width, state.height);
    context.fillStyle = getComputedStyle(document.documentElement).getPropertyValue('--bg').trim() || '#171717';
    context.fillRect(0, 0, state.width, state.height);
    const base = Math.floor(state.currentFrame);
    const next = Math.min(state.frameCount - 1, base + 1);
    const fraction = state.currentFrame - base;
    const baseIndex = nearestLoaded(base);
    const nextIndex = nearestLoaded(next);
    drawImage(state.images[baseIndex], 1);
    if (nextIndex !== baseIndex && fraction > 0.001) drawImage(state.images[nextIndex], fraction);
    context.globalAlpha = 1;
    context.restore();
  }

  function reveal() {
    canvas.classList.add('is-ready');
    stage.classList.add('has-sequence');
  }

  function requestFrame(index) {
    if (index < 0 || index >= state.frameCount || state.requested.has(index)) return;
    const name = state.frameNames[index];
    if (!name) return;
    state.requested.add(index);
    const image = new Image();
    image.decoding = 'async';
    image.onload = () => {
      state.images[index] = image;
      state.loaded.add(index);
      if (index === 0) reveal();
    };
    image.onerror = () => state.requested.delete(index);
    image.src = frameUrl(name);
  }

  async function loadSequence() {
    try {
      const response = await fetch('./assets/frames/frames.json', { cache: 'no-store' });
      if (!response.ok) throw new Error('Frame manifest unavailable');
      const manifest = await response.json();
      const names = Array.isArray(manifest) ? manifest : manifest.frames;
      if (!Array.isArray(names) || names.length < 2) throw new Error('No frame sequence');
      state.frameNames = names;
      state.frameCount = names.length;
      state.images = new Array(state.frameCount);
      requestFrame(0);
      const step = Math.max(1, Math.floor(state.frameCount / 14));
      for (let index = step; index < state.frameCount; index += step) requestFrame(index);
      window.setTimeout(() => {
        for (let index = 1; index < state.frameCount; index += 1) requestFrame(index);
      }, 90);
    } catch {
      const fallback = new Image();
      fallback.onload = () => {
        state.images[0] = fallback;
        state.loaded.add(0);
        reveal();
        draw();
      };
      fallback.src = poster?.currentSrc || poster?.src || '../assets/screenshots/showcase-chat-dark@2x.png';
      state.images[0] = fallback;
      state.loaded.add(0);
    }
  }

  function scrollProgress() {
    const start = window.scrollY + rail.getBoundingClientRect().top;
    const distance = Math.max(1, rail.offsetHeight - window.innerHeight);
    return clamp((window.scrollY - start) / distance);
  }

  function updateCopy(progress) {
    const step = Math.min(3, Math.floor(progress * 4.0001));
    if (step === state.activeStep) return;
    state.activeStep = step;
    const [nextTitle, nextBody] = copy[step];
    if (title) title.textContent = nextTitle;
    if (body) body.textContent = nextBody;
    if (status) status.textContent = step === 0 ? 'Illustrative product demo' : ['Chat surface', 'Research surface', 'Build surface', 'Inspect surface'][step];
    steps.forEach(item => item.classList.toggle('is-active', Number(item.dataset.step) === step));
  }

  function chapterProgress(progress, chapter) {
    return clamp((progress - chapter.start) / Math.max(0.001, chapter.end - chapter.start));
  }

  function videoProgress(progress, chapter) {
    const local = chapterProgress(progress, chapter);
    const before = progress < chapter.start;
    const after = progress > chapter.end;
    if (before) return clamp((progress / Math.max(0.001, chapter.start)) * 0.12 + chapter.index * 0.045);
    if (after) return clamp(0.84 + ((progress - chapter.end) / Math.max(0.001, 1 - chapter.end)) * 0.12 + chapter.index * 0.006);
    return local;
  }

  function setVideoTime(chapter, progress) {
    const video = chapter.video;
    if (!video || !Number.isFinite(video.duration) || video.duration <= 0) return;
    const next = Math.max(0, Math.min(video.duration - 0.001, video.duration * videoProgress(progress, chapter)));
    if (Math.abs(next - chapter.lastTime) < 0.025) return;
    chapter.lastTime = next;
    try { video.currentTime = next; } catch { /* metadata may still be settling */ }
  }

  function updateDepth(progress) {
    const angle = progress * Math.PI * 2;
    let active = 0;
    videoChapters.forEach((chapter, index) => {
      const card = chapter.card;
      const phase = angle + index * 1.65;
      const local = chapterProgress(progress, chapter);
      const inChapter = progress >= chapter.start && progress <= chapter.end;
      if (inChapter) active = index;
      const x = Math.sin(phase) * (18 + index * 4);
      const y = Math.cos(phase * .82) * (14 + index * 3);
      const z = Math.sin(phase * .64) * 42 + index * 9;
      const rotateX = Math.cos(phase) * 3.5;
      const rotateY = Math.sin(phase * .78) * 5.5;
      const rotateZ = Math.sin(phase * .46) * 1.4;
      const focus = inChapter ? 1 : 0;
      const scale = (0.91 + (Math.sin(phase * .55) + 1) * .035) + focus * .085;
      const lift = focus * 15;
      card.style.transform = 'translate3d(' + x.toFixed(2) + 'px,' + (y - lift).toFixed(2) + 'px,' + (z + focus * 26).toFixed(2) + 'px) rotateX(' + rotateX.toFixed(2) + 'deg) rotateY(' + rotateY.toFixed(2) + 'deg) rotateZ(' + rotateZ.toFixed(2) + 'deg) scale(' + scale.toFixed(3) + ')';
      card.style.opacity = String(inChapter ? .98 : .36 + (Math.sin(phase * .5) + 1) * .08);
      card.classList.toggle('is-active', inChapter);
      card.classList.toggle('is-past', progress > chapter.end);
      card.classList.toggle('is-upcoming', progress < chapter.start);
      setVideoTime(chapter, progress);
      if (!chapter.video.paused) chapter.video.pause();
      if (chapter.video.readyState >= 1) chapter.ready = true;
      card.style.setProperty('--chapter-progress', local.toFixed(3));
    });
    if (state.activeVideo !== active) {
      state.activeVideo = active;
      stage.dataset.activeChapter = videoChapters[active]?.card?.dataset?.storyVideo || '';
    }
  }

  function syncDepthVideos() {
    depthVideos.forEach(video => video.pause());
    updateDepth(state.currentProgress || state.targetProgress);
  }

  function updateTarget() {
    state.targetProgress = scrollProgress();
    state.targetFrame = state.targetProgress * Math.max(0, state.frameCount - 1);
    updateCopy(state.targetProgress);
    updateDepth(state.targetProgress);
  }

  const observer = new IntersectionObserver(entries => {
    state.visible = entries.some(entry => entry.isIntersecting);
  }, { threshold: 0.01 });
  observer.observe(rail);

  window.addEventListener('scroll', updateTarget, { passive: true });
  window.addEventListener('resize', () => { resize(); updateTarget(); }, { passive: true });
  document.addEventListener('visibilitychange', () => { state.visible = document.visibilityState === 'visible'; syncDepthVideos(); });
  reduced.addEventListener('change', event => { state.reduced = event.matches; updateTarget(); syncDepthVideos(); });

  function loop(now) {
    const dt = Math.min(0.1, Math.max(0.001, (now - state.lastTime) / 1000));
    state.lastTime = now;
    if (state.visible) {
      state.currentProgress = state.reduced ? state.targetProgress : damp(state.currentProgress, state.targetProgress, 9, dt);
      updateDepth(state.currentProgress);
      state.currentFrame = state.reduced ? 0 : damp(state.currentFrame, state.targetFrame, 9, dt);
      draw();
    }
    requestAnimationFrame(loop);
  }

  resize();
  updateTarget();
  loadSequence();
  syncDepthVideos();
  requestAnimationFrame(loop);
})();
