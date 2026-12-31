/* Shared, interruptible disclosure motion for the chat workspace. */
(() => {
  'use strict';
  const states = new WeakMap();
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');

  function visible(element, show, options = {}) {
    if (!element) return Promise.resolve();
    const previous = states.get(element);
    if (previous?.show === show) return previous.promise;
    if (!previous && element.hidden === !show) return Promise.resolve();
    const surface = options.surface || element;
    const continuing = Boolean(previous);
    const style = getComputedStyle(surface);
    const from = continuing ? {opacity: style.opacity, transform: style.transform} : null;
    const containerOpacity = getComputedStyle(element).opacity;
    previous?.animations.forEach(animation => animation.cancel());
    element.hidden = false;
    element.inert = !show;
    element.dataset.motionState = show ? 'opening' : 'closing';
    const duration = reduced.matches ? 80 : options.duration || (show ? 260 : 180);
    const offset = reduced.matches ? 'none' : 'translateY(' + (options.offset ?? 6) + 'px) scale(' + (options.scale ?? .985) + ')';
    const start = from || (show ? {opacity: 0, transform: offset} : {opacity: 1, transform: 'none'});
    const end = show ? {opacity: 1, transform: 'none'} : {opacity: 0, transform: offset};
    const animations = [];
    const finish = () => {
      if (states.get(element) !== state) return;
      element.hidden = !show;
      element.inert = !show;
      delete element.dataset.motionState;
      states.delete(element);
      animations.forEach(animation => animation.cancel());
      options.onFinish?.();
    };
    let resolve;
    const promise = new Promise(done => { resolve = done; });
    const state = {show, animations, promise};
    states.set(element, state);
    if (surface.animate) {
      animations.push(surface.animate([start, end], {duration, easing: show ? 'cubic-bezier(.16,1,.3,1)' : 'cubic-bezier(.4,0,1,1)', fill: 'both'}));
      if (surface !== element) animations.push(element.animate([{opacity: show ? (continuing ? containerOpacity : 0) : containerOpacity}, {opacity: show ? 1 : 0}], {duration, easing: 'ease-out', fill: 'both'}));
      Promise.all(animations.map(animation => animation.finished.catch(() => {}))).then(() => { finish(); resolve(); });
    } else {
      finish();
      resolve();
    }
    return promise;
  }

  window.OpenLensMotion = {visible, isOpen: element => Boolean(element && !element.hidden && element.dataset.motionState !== 'closing')};
})();
