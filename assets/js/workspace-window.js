/* Movable, resizable workspace window and chat split controller. */
export function install() {
  const body = document.body;
  const shell = document.querySelector('.workspace-shell');
  const panel = shell?.querySelector('.workspace-panel');
  const toolbar = shell?.querySelector('.workspace-toolbar');
  if (!body || !shell || !panel || !toolbar || shell.dataset.windowController) return;
  shell.dataset.windowController = 'ready';
  const storageKey = 'openlens.workspace-window.v1';
  const read = () => { try { return JSON.parse(localStorage.getItem(storageKey) || '{}'); } catch { return {}; } };
  const saved = read();
  const state = {
    split: saved.split === true,
    floating: saved.floating === true,
    left: Number.isFinite(saved.left) ? saved.left : 16,
    top: Number.isFinite(saved.top) ? saved.top : 12,
    width: Number.isFinite(saved.width) ? saved.width : null,
    height: Number.isFinite(saved.height) ? saved.height : null
  };
  const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
  const persist = () => { try { localStorage.setItem(storageKey, JSON.stringify(state)); } catch {} };
  const makeIcon = path => '<svg class="ws-window-icon" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' + path + '"/></svg>';
  const splitButton = document.createElement('button');
  splitButton.type = 'button';
  splitButton.id = 'ws-split-chat';
  splitButton.className = 'workspace-window-action';
  splitButton.setAttribute('aria-label', 'Split workspace with chat');
  splitButton.setAttribute('aria-pressed', 'false');
  splitButton.title = 'Split workspace with chat';
  splitButton.innerHTML = makeIcon('M3 3h14v14H3zM10 3v14');
  const grip = document.createElement('button');
  grip.type = 'button';
  grip.id = 'ws-window-grip';
  grip.className = 'workspace-window-grip';
  grip.setAttribute('aria-label', 'Move workspace window');
  grip.title = 'Drag to move workspace';
  grip.innerHTML = makeIcon('M7 4h.01M7 10h.01M7 16h.01M13 4h.01M13 10h.01M13 16h.01');
  const resizeHandle = document.createElement('div');
  resizeHandle.id = 'ws-window-resize';
  resizeHandle.className = 'workspace-window-resize';
  resizeHandle.setAttribute('role', 'separator');
  resizeHandle.setAttribute('aria-label', 'Resize workspace window');
  resizeHandle.setAttribute('aria-orientation', 'both');
  resizeHandle.title = 'Resize workspace';
  resizeHandle.innerHTML = makeIcon('M10 14 14 18M14 10 18 14M14 14 18 18');
  toolbar.insertBefore(grip, toolbar.firstChild);
  const close = toolbar.querySelector('#ws-chat');
  if (close) toolbar.insertBefore(splitButton, close);
  panel.append(resizeHandle);

  function applyWindowState() {
    body.classList.toggle('workspace-split', state.split);
    shell.classList.toggle('workspace-split', state.split);
    shell.classList.toggle('workspace-floating', state.floating && !state.split);
    splitButton.setAttribute('aria-pressed', String(state.split));
    splitButton.title = state.split ? 'Return workspace to window' : 'Split workspace with chat';
    splitButton.setAttribute('aria-label', state.split ? 'Return workspace to window' : 'Split workspace with chat');
    resizeHandle.hidden = state.split;
    if (state.floating && !state.split) {
      if (state.width != null) panel.style.width = state.width + 'px'; else panel.style.removeProperty('width');
      if (state.height != null) panel.style.height = state.height + 'px'; else panel.style.removeProperty('height');
      panel.style.left = state.left + 'px';
      panel.style.top = state.top + 'px';
      panel.style.right = 'auto';
      panel.style.bottom = 'auto';
    } else {
      panel.style.removeProperty('width');
      panel.style.removeProperty('height');
      panel.style.removeProperty('left');
      panel.style.removeProperty('top');
      panel.style.removeProperty('right');
      panel.style.removeProperty('bottom');
    }
  }
  function enterFloating(rect, shellRect) {
    if (state.floating) return;
    state.floating = true;
    state.left = rect.left - shellRect.left;
    state.top = rect.top - shellRect.top;
    state.width = rect.width;
    state.height = rect.height;
    applyWindowState();
  }
  function beginPointer(event, kind) {
    if (state.split || event.button !== 0) return;
    const shellRect = shell.getBoundingClientRect();
    const rect = panel.getBoundingClientRect();
    enterFloating(rect, shellRect);
    const start = {x: event.clientX, y: event.clientY, left: state.left, top: state.top, width: state.width || rect.width, height: state.height || rect.height};
    const move = next => {
      const current = shell.getBoundingClientRect();
      if (kind === 'drag') {
        state.left = clamp(start.left + next.clientX - start.x, 8, Math.max(8, current.width - start.width - 8));
        state.top = clamp(start.top + next.clientY - start.y, 8, Math.max(8, current.height - start.height - 8));
      } else {
        state.width = clamp(start.width + next.clientX - start.x, 360, Math.max(360, current.width - state.left - 8));
        state.height = clamp(start.height + next.clientY - start.y, 260, Math.max(260, current.height - state.top - 8));
      }
      applyWindowState();
    };
    const finish = () => { document.removeEventListener('pointermove', move); document.removeEventListener('pointerup', finish); document.removeEventListener('pointercancel', finish); panel.classList.remove('is-window-moving'); persist(); };
    panel.classList.add('is-window-moving');
    document.addEventListener('pointermove', move);
    document.addEventListener('pointerup', finish, {once: true});
    document.addEventListener('pointercancel', finish, {once: true});
    event.preventDefault();
  }
  grip.addEventListener('pointerdown', event => beginPointer(event, 'drag'));
  resizeHandle.addEventListener('pointerdown', event => beginPointer(event, 'resize'));
  toolbar.addEventListener('pointerdown', event => {
    if (event.target.closest('button,input,select,a,[role=tab]')) return;
    beginPointer(event, 'drag');
  });
  splitButton.addEventListener('click', () => { state.split = !state.split; applyWindowState(); persist(); });
  document.addEventListener('keydown', event => {
    if ((event.ctrlKey || event.metaKey) && event.altKey && event.key.toLowerCase() === 's' && !shell.hidden) { event.preventDefault(); splitButton.click(); }
  });
  window.addEventListener('resize', () => {
    if (!state.floating || state.split) return;
    const current = shell.getBoundingClientRect();
    const rect = panel.getBoundingClientRect();
    state.left = clamp(state.left, 8, Math.max(8, current.width - rect.width - 8));
    state.top = clamp(state.top, 8, Math.max(8, current.height - rect.height - 8));
    state.width = clamp(state.width || rect.width, 360, Math.max(360, current.width - state.left - 8));
    state.height = clamp(state.height || rect.height, 260, Math.max(260, current.height - state.top - 8));
    applyWindowState();
  });
  document.querySelector('#ws-folder')?.remove();
  applyWindowState();
  window.OpenLensWorkspaceWindow = {toggleSplit: () => splitButton.click(), isSplit: () => state.split, move: (left, top) => { state.floating = true; state.left = Number(left) || 16; state.top = Number(top) || 12; applyWindowState(); persist(); }};
}
