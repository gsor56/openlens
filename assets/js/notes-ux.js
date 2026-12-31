/* Layer 3 section 0: Notes menu and reversible Trash affordances. */
export function install() {
  const $ = selector => document.querySelector(selector);
  const shell = $('.workspace-shell'), toolbar = $('.workspace-toolbar'), noteNew = $('#ws-note-new');
  if (!shell || !toolbar || !noteNew || shell.dataset.notesUx) return;
  shell.dataset.notesUx = 'ready';
  const icon = path => '<svg class="ws-notes-icon" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' + path + '"/></svg>';
  const caret = document.createElement('button');
  caret.type = 'button'; caret.id = 'ws-note-menu-trigger'; caret.className = 'workspace-tab-caret';
  caret.setAttribute('aria-label', 'More note actions'); caret.setAttribute('aria-haspopup', 'menu'); caret.setAttribute('aria-expanded', 'false'); caret.title = 'More note actions';
  caret.innerHTML = icon('m6 8 4 4 4-4');
  noteNew.after(caret);
  const menu = document.createElement('div');
  menu.id = 'ws-note-menu'; menu.className = 'workspace-actions-menu workspace-note-menu'; menu.setAttribute('role', 'menu'); menu.hidden = true;
  menu.innerHTML = '<button type="button" role="menuitem" data-note-action="new">' + icon('M10 4v12M4 10h12') + '<span>New page</span></button><button type="button" role="menuitem" data-note-action="database">' + icon('M3 5c0-1 3-2 7-2s7 1 7 2-3 2-7 2-7-1-7-2Zm0 0v5c0 1 3 2 7 2s7-1 7-2V5m-14 5v5c0 1 3 2 7 2s7-1 7-2v-5') + '<span>New database</span></button><button type="button" role="menuitem" data-note-action="import">' + icon('M10 3v10m-4-4 4 4 4-4M4 16h12') + '<span>Import notes</span></button>';
  shell.append(menu);
  const closeMenu = () => { menu.hidden = true; caret.setAttribute('aria-expanded', 'false'); };
  const openMenu = () => { menu.hidden = false; caret.setAttribute('aria-expanded', 'true'); menu.querySelector('button')?.focus(); };
  caret.addEventListener('click', event => { event.stopPropagation(); menu.hidden ? openMenu() : closeMenu(); });
  menu.addEventListener('click', event => {
    const action = event.target.closest('[data-note-action]')?.dataset.noteAction;
    if (!action) return;
    closeMenu();
    if (action === 'new') document.dispatchEvent(new CustomEvent('openlens-new-note'));
    if (action === 'database') document.dispatchEvent(new CustomEvent('openlens-new-database'));
    if (action === 'import') $('#ws-import')?.click();
  });
  document.addEventListener('pointerdown', event => { if (!event.composedPath().includes(menu) && !event.composedPath().includes(caret)) closeMenu(); });
  document.addEventListener('keydown', event => { if (event.key === 'Escape' && !menu.hidden) { event.preventDefault(); closeMenu(); caret.focus(); } });

  function updateTrash() {
    const button = $('#ws-trash'), pages = window.OpenLensWorkspace?.pages || [], count = pages.filter(page => page.deletedAt).length;
    if (!button) return;
    const nextLabel = count ? 'Trash (' + count + ')' : 'Trash';
    if (button.textContent !== nextLabel) button.textContent = nextLabel;
    button.setAttribute('aria-label', count ? 'Trash, ' + count + ' items' : 'Trash');
  }
  function persistentDelete(batch, title) {
    if (!batch || !window.confirm('Permanently delete ' + title + ' and its nested pages?')) return;
    const remove = pages => pages.filter(page => page.trashBatch !== batch);
    try { localStorage.setItem('openlens.workspace.v1', JSON.stringify(remove(JSON.parse(localStorage.getItem('openlens.workspace.v1') || '[]')))); } catch {}
    if (indexedDB) {
      const request = indexedDB.open('OpenLensWorkspace', 1);
      request.onsuccess = () => { const db = request.result, tx = db.transaction('state', 'readwrite'); const get = tx.objectStore('state').get('pages'); get.onsuccess = () => tx.objectStore('state').put(remove(Array.isArray(get.result) ? get.result : []), 'pages'); tx.oncomplete = () => location.reload(); };
      request.onerror = () => location.reload();
    } else location.reload();
  }
  function enhanceTrash() {
    updateTrash();
    const crumb = $('#ws-crumb');
    if (!crumb || crumb.textContent !== 'Trash') return;
    const pages = window.OpenLensWorkspace?.pages || [];
    document.querySelectorAll('.ws-trash-row').forEach(row => {
      if (row.querySelector('.ws-trash-permanent')) return;
      const title = row.querySelector('span')?.textContent || 'this page';
      const item = pages.find(page => page.deletedAt && page.title === title);
      if (!item?.trashBatch) return;
      const button = document.createElement('button'); button.type = 'button'; button.className = 'ws-trash-permanent'; button.textContent = 'Delete permanently';
      button.onclick = () => persistentDelete(item.trashBatch, title); row.append(button);
    });
  }
  const observer = new MutationObserver(enhanceTrash);
  observer.observe(shell, {subtree:true, childList:true});
  document.addEventListener('openlens-notes-render', updateTrash);
  enhanceTrash();
}
