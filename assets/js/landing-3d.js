(() => {
 'use strict';
 const reduced = matchMedia('(prefers-reduced-motion: reduce)');
 const saver = navigator.connection?.saveData === true;
 const videos = [...document.querySelectorAll('[data-atmosphere-video]')];
 const visible = new Map();
 const observer = new IntersectionObserver(entries => {
  for (const entry of entries) {
   visible.set(entry.target, entry.isIntersecting);
   sync(entry.target);
  }
 }, { threshold: .01 });
 function sync(video) {
  const task = video.closest('.chat-main');
  const allowed = !reduced.matches && !saver && !document.hidden && visible.get(video) !== false && (!task || task.classList.contains('is-empty'));
  if (!allowed) { video.pause(); return; }
  if (!video.getAttribute('src')) { video.src = video.dataset.src; video.load(); }
  video.playbackRate = video.parentElement.classList.contains('hero-art') ? .58 : 1;
  video.play().catch(() => {});
 }
 for (const video of videos) {
  video.muted = true;
  video.addEventListener('playing', () => video.parentElement.classList.add('atmosphere-playing'));
  video.addEventListener('error', () => video.parentElement.classList.remove('atmosphere-playing'));
  observer.observe(video);
  const task = video.closest('.chat-main');
  if (task) new MutationObserver(() => sync(video)).observe(task, { attributes: true, attributeFilter: ['class'] });
 }
 reduced.addEventListener('change', () => videos.forEach(sync));
 document.addEventListener('visibilitychange', () => videos.forEach(sync));
 addEventListener('pagehide', () => videos.forEach(video => video.pause()));
 addEventListener('pageshow', () => videos.forEach(sync));
 requestAnimationFrame(() => dispatchEvent(new Event('openlens:lens-ready')));
})();
