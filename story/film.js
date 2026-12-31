(() => {
  'use strict';

  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const gsap = window.gsap;
  const ScrollTrigger = window.ScrollTrigger;

  function wrapCharacters(heading) {
    if (!heading || heading.dataset.wrapped) return;
    const text = heading.textContent || '';
    heading.setAttribute('aria-label', text);
    heading.textContent = '';
    text.split(/(\s+)/u).filter(Boolean).forEach((part) => {
      if (/^\s+$/u.test(part)) {
        heading.append(document.createTextNode(part));
        return;
      }
      const word = document.createElement('span');
      word.className = 'scrub-word';
      [...part].forEach((character) => {
        const span = document.createElement('span');
        span.className = 'scrub-char';
        span.textContent = character;
        word.appendChild(span);
      });
      heading.appendChild(word);
    });
    heading.dataset.wrapped = 'true';
  }

  function setupTextScrub() {
    const headings = [...document.querySelectorAll('[data-scrub-text]')];
    headings.forEach(wrapCharacters);
    if (!gsap || !ScrollTrigger || reducedMotion.matches) {
      headings.forEach((heading) => heading.querySelectorAll('.scrub-char').forEach((char) => { char.style.color = '#fff'; }));
      return;
    }
    headings.forEach((heading) => {
      gsap.to(heading.querySelectorAll('.scrub-char'), {
        color: '#fff', stagger: 0.2, ease: 'none',
        scrollTrigger: { trigger: heading, start: 'top 78%', end: 'bottom 38%', scrub: 0.5 }
      });
    });
  }

  function setupHeroVideo() {
    const video = document.querySelector('.hero-video');
    const hero = document.querySelector('#page1');
    const scrubImage = document.querySelector('.hero-scrub-image');
    if (!video || !hero || !scrubImage) return;
    video.autoplay = false;
    video.loop = false;
    video.muted = true;
    video.pause();
    video.addEventListener('play', () => video.pause());
    if (!gsap || !ScrollTrigger || reducedMotion.matches || scrubImage.dataset.ready) return;
    scrubImage.dataset.ready = 'true';

    // These 17 frames are sampled from the first 2.8 seconds of hero.mp4.
    // Static frame display avoids unreliable paused-video seeking on hosts
    // that stream MP4 without byte-range support.
    const frameCount = 17;
    const sources = Array.from({ length: frameCount }, (_, index) => './media/hero-frames/frame_' + String(index + 1).padStart(3, '0') + '.webp');
    const loaded = new Set();
    const images = sources.map((source, index) => {
      const image = new Image();
      image.decoding = 'async';
      image.onload = () => { loaded.add(index); renderFrame(); };
      image.onerror = () => {};
      image.src = source;
      return image;
    });
    const state = { progress: 0 };
    let lastFrame = -1;
    function renderFrame() {
      const target = Math.round(Math.max(0, Math.min(1, state.progress)) * (frameCount - 1));
      let frame = loaded.has(target) ? target : -1;
      if (frame < 0) {
        for (let distance = 1; distance < frameCount; distance += 1) {
          if (loaded.has(target - distance)) { frame = target - distance; break; }
          if (loaded.has(target + distance)) { frame = target + distance; break; }
        }
      }
      if (frame >= 0 && frame !== lastFrame) {
        scrubImage.src = images[frame].src;
        lastFrame = frame;
      }
    }
    gsap.to(state, {
      progress: 1,
      ease: 'none',
      onUpdate: renderFrame,
      scrollTrigger: {
        trigger: hero,
        start: 'top top',
        end: 'bottom top',
        scrub: 0.45,
        invalidateOnRefresh: true,
        onUpdate: renderFrame,
        onRefresh: renderFrame
      }
    });
  }

  function setupChatPresentation(section) {
    const windowEl = section.querySelector('.chat-window');
    const message = section.querySelector('.user-message');
    const typed = section.querySelector('[data-type-text]');
    const search = section.querySelector('[data-search-state]');
    const spinner = section.querySelector('.search-spinner');
    const chips = section.querySelector('[data-source-chips]');
    const answer = section.querySelector('[data-answer]');
    const answerCopy = section.querySelector('[data-answer-copy]');
    const answerCode = section.querySelector('[data-answer-code]');
    const beam = section.querySelector('.beam-line');
    if (!windowEl || !message || !typed || !search || !chips || !answer) return;
    const fullPrompt = typed.textContent.trim();
    if (reducedMotion.matches) { search.hidden = true; return; }
    if (!gsap || !ScrollTrigger) return;

    const chars = { value: 0 };
    gsap.set(windowEl, { autoAlpha: 1, y: 34, scale: 0.9, rotationX: 8, rotationY: -7, transformPerspective: 1400 });
    gsap.set(message, { autoAlpha: 0, y: 15 });
    gsap.set(search, { autoAlpha: 0, scale: 0.96 });
    gsap.set(chips, { autoAlpha: 0, y: 8 });
    gsap.set(answer, { autoAlpha: 0, y: 18 });
    if (answerCopy) gsap.set(answerCopy, { autoAlpha: 0, y: 8 });
    if (answerCode) gsap.set(answerCode, { autoAlpha: 0, y: 8 });
    if (beam) gsap.set(beam, { xPercent: -130 });
    typed.textContent = '';

    const timeline = gsap.timeline({
      scrollTrigger: {
        trigger: section, start: 'top top', end: () => '+=' + Math.round(window.innerHeight * 2.5),
        scrub: 0.65, pin: section, pinSpacing: true, anticipatePin: 1, invalidateOnRefresh: true
      }
    });
    timeline.to(windowEl, { autoAlpha: 1, y: 0, scale: 1, rotationX: 0, rotationY: 0, duration: 0.85, ease: 'power2.out' }, 0);
    timeline.to(message, { autoAlpha: 1, y: 0, duration: 0.38 }, 0.55);
    timeline.to(chars, {
      value: fullPrompt.length, duration: 1.25, ease: 'none',
      onUpdate: () => { typed.textContent = fullPrompt.slice(0, Math.floor(chars.value)); }
    }, 0.75);
    timeline.to(search, { autoAlpha: 1, scale: 1, duration: 0.2 }, 2.05);
    timeline.to(spinner, { rotation: 360, duration: 0.7, ease: 'none' }, 2.05);
    timeline.to(search, { scale: 1.035, duration: 0.25, ease: 'sine.inOut' }, 2.13);
    timeline.to(search, { scale: 1, duration: 0.25, ease: 'sine.inOut' }, 2.38);
    timeline.to(chips, { autoAlpha: 1, y: 0, duration: 0.35 }, 2.57);
    timeline.to(search, { autoAlpha: 0, duration: 0.22 }, 2.8);
    timeline.to(answer, { autoAlpha: 1, y: 0, duration: 0.4 }, 2.98);
    if (answerCopy) timeline.to(answerCopy, { autoAlpha: 1, y: 0, duration: 0.32 }, 3.23);
    if (answerCode) timeline.to(answerCode, { autoAlpha: 1, y: 0, duration: 0.32 }, 3.62);
    if (beam) timeline.to(beam, { xPercent: 620, duration: 1.25, ease: 'none' }, 2.85);
  }

  function setupWorkspacePresentation(section) {
    const chat = section.querySelector('.workspace-chat');
    const cards = [...section.querySelectorAll('[data-workspace-card]')];
    const ring = section.querySelector('.story-cir');
    if (!chat || !cards.length || !ring || !gsap || !ScrollTrigger || reducedMotion.matches) return;
    gsap.set(chat, { display: 'block', autoAlpha: 1, xPercent: -50, yPercent: -50, y: 38, scale: 1.04, rotationX: 6, rotationY: -8, transformPerspective: 1300 });
    gsap.set(cards, { autoAlpha: 0, y: 34, scale: 0.9, rotationY: 5 });
    gsap.set(ring, { scale: 0.68, autoAlpha: 0.35 });
    const timeline = gsap.timeline({
      scrollTrigger: {
        trigger: section, start: 'top top', end: () => '+=' + Math.round(window.innerHeight * 2.5),
        scrub: 0.7, pin: section, pinSpacing: true, anticipatePin: 1, invalidateOnRefresh: true
      }
    });
    timeline.to(chat, { autoAlpha: 1, y: 0, scale: 1, rotationX: 0, rotationY: 0, duration: 0.9, ease: 'power2.out' }, 0);
    timeline.to(ring, { scale: 1.45, autoAlpha: 0.86, duration: 1.8, ease: 'none' }, 0.65);
    timeline.to(chat, { scale: 0.73, y: -20, rotationZ: -2, duration: 0.75, ease: 'power2.inOut' }, 1.1);
    timeline.to(cards, { autoAlpha: 1, y: 0, scale: 1, rotationY: 0, duration: 0.9, stagger: 0.14, ease: 'power2.out' }, 1.55);
    timeline.to(chat, { autoAlpha: 0, scale: 0.6, y: -70, rotationZ: -3, duration: 0.6 }, 2.3);
    timeline.to(ring, { scale: 1.52, autoAlpha: 0.74, duration: 0.35 }, 2.5);
  }

  function setupLenis() {
    if (reducedMotion.matches || !window.Lenis || !gsap || !ScrollTrigger) return;
    const lenis = new window.Lenis({ lerp: 0.09, smoothWheel: true, syncTouch: false });
    lenis.on('scroll', ScrollTrigger.update);
    gsap.ticker.add((time) => lenis.raf(time * 1000));
    gsap.ticker.lagSmoothing(0);
    window.storyLenis = lenis;
  }

  function setupPromptHandoff() {
    const form = document.querySelector('[data-story-prompt]');
    if (!form) return;
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      const prompt = String(new FormData(form).get('prompt') || '').trim();
      if (!prompt) return;
      try {
        sessionStorage.setItem('openlens_handoff', JSON.stringify({ prompt, search: true, readPages: false, model: 'gpu', ts: Date.now() }));
      } catch (error) {
        console.warn('Chat handoff could not be stored in this browser session.', error);
      }
      window.location.assign('../chat/');
    });
  }

  function start() {
    if (gsap && ScrollTrigger) gsap.registerPlugin(ScrollTrigger);
    setupPromptHandoff();
    setupTextScrub();
    setupHeroVideo();
    if (reducedMotion.matches) document.querySelectorAll('[data-search-state]').forEach((element) => { element.hidden = true; });
    if (gsap && ScrollTrigger && !reducedMotion.matches) {
      document.querySelectorAll('[data-presentation="chat"]').forEach(setupChatPresentation);
      document.querySelectorAll('[data-presentation="workspace"]').forEach(setupWorkspacePresentation);
      setupLenis();
      ScrollTrigger.refresh();
      addEventListener('resize', () => ScrollTrigger.refresh(), { passive: true });
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true });
  else start();
})();
