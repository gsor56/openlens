/* Layer 3 section 0: consolidate project and file actions into one Explorer menu. */
export function install(context) {
  const $ = selector => document.querySelector(selector);
  const explorer = $('.code-explorer'), head = $('.code-explorer-head'), label = $('.code-toolbar-label');
  if (!explorer || !head || !label || explorer.dataset.projectMenu) return;
  explorer.dataset.projectMenu = 'ready';
  const icon = path => '<svg class="ws-code-icon" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' + path + '"/></svg>';
  const projectSelect = $('#code-project-select'), newProject = label.querySelector('[data-code-action="new-project"]');
  const rename = [...label.querySelectorAll('button')].find(button => button.textContent.trim() === 'Rename');
  const menuButton = document.createElement('button'); menuButton.type='button'; menuButton.id='code-explorer-menu'; menuButton.className='code-explorer-menu-trigger'; menuButton.setAttribute('aria-label','Project actions'); menuButton.setAttribute('aria-haspopup','menu'); menuButton.setAttribute('aria-expanded','false'); menuButton.title='Project actions'; menuButton.innerHTML=icon('M4 6h12M4 10h12M4 14h12');
  const menu = document.createElement('div'); menu.id='code-project-menu'; menu.className='code-project-menu'; menu.setAttribute('role','menu'); menu.hidden=true;
  const current = document.createElement('strong'); current.className='code-project-menu-title'; current.textContent=projectSelect?.selectedOptions?.[0]?.textContent||'Project';
  menu.append(current);
  if(projectSelect){projectSelect.removeAttribute('aria-label');projectSelect.setAttribute('aria-label','Switch project');menu.append(projectSelect);projectSelect.addEventListener('change',()=>{current.textContent=projectSelect.selectedOptions?.[0]?.textContent||'Project';});}
  if(rename){rename.className='code-project-menu-item';rename.setAttribute('role','menuitem');menu.append(rename);}
  if(newProject){newProject.className='code-project-menu-item';newProject.textContent='New project';newProject.setAttribute('role','menuitem');menu.append(newProject);}
  const item = (action,labelText,symbol) => { const button=document.createElement('button');button.type='button';button.className='code-project-menu-item';button.setAttribute('role','menuitem');button.dataset.codeAction=action;button.innerHTML=icon(symbol)+'<span>'+labelText+'</span>';return button; };
  menu.append(item('import','Upload files','M10 3v10m-4-4 4 4 4-4M4 16h12'),item('import-folder','Open folder','M3 6h5l2 2h7v8H3z'),item('download','Download ZIP','M10 2v11m-4-4 4 4 4-4M3 14v3h14v-3'));
  head.append(menuButton); explorer.append(menu);
  const close=()=>{menu.hidden=true;menuButton.setAttribute('aria-expanded','false');};
  menuButton.addEventListener('click',event=>{event.stopPropagation();menu.hidden?(()=>{menu.hidden=false;menuButton.setAttribute('aria-expanded','true');menu.querySelector('select,button')?.focus();})():close();});
  document.addEventListener('pointerdown',event=>{if(!event.composedPath().includes(menu)&&!event.composedPath().includes(menuButton))close();});
  document.addEventListener('keydown',event=>{if(event.key==='Escape'&&!menu.hidden){close();menuButton.focus();}});
  context.save?.();
}
