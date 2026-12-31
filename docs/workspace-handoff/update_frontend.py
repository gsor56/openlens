from pathlib import Path
import re
r=Path(r'C:\Users\DELL\AppData\Local\Temp\openlens-build')
p=r/'scripts/build_topics.py'
s=p.read_text(encoding='utf-8')
s=s.replace('<script src="{prefix}assets/js/topics.js" defer></script>','')
s=s.replace('<a href="{prefix}topics.html" aria-current="{\'false\' if nested else \'page\'}">Topics</a>','')
s=s.replace('<a href="{prefix}topics.html">All topics</a>','<button type="button" class="menu-link" data-open-menu>All topics</button>')
s=s.replace('<a href="../topics.html">Topics</a>','<button type="button" class="menu-link" data-open-menu>Topics</button>')
a=s.index('    groups = list('); b=s.index("    folder = ROOT / 'topics'",a)
s=s[:a]+"    # The directory lives in the shared hamburger; never recreate a standalone index.\n"+s[b:]
s=s.replace("print(f'Built topics index and {len(TOPICS)} topic pages.')", "print(f'Built {len(TOPICS)} topic pages and the menu catalog.')")
p.write_text(s,encoding='utf-8')
for name in ['index.html','architecture.html','chat.html']:
 p=r/name;s=p.read_text(encoding='utf-8');s=s.replace('<a href="topics.html">Topics</a>','' if name!='chat.html' else '<button type="button" data-open-menu>Topics</button>')
 if name=='chat.html':
  s=s.replace('<div class="header-tools">','<div class="header-tools"><button type="button" class="icon-button nav-toggle" aria-label="Open menu" aria-expanded="false">&#9776;</button>')
  s=s.replace('aria-label="Send message">↑</button>','aria-label="Send message"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5m-6 6 6-6 6 6"/></svg></button>')
 p.write_text(s,encoding='utf-8')
p=r/'assets/js/chat.js';s=p.read_text(encoding='utf-8')
s=s.replace('<span class="brandmark" aria-hidden="true">◉</span>', '<button type="button" class="brandmark assistant-orbit" aria-label="Pulse OpenLens dot"><span class="orbit-core" aria-hidden="true"></span></button>')
s=s.replace("$('#send-button').textContent=value?'■':'↑';", "$('#send-button').innerHTML=value?'<svg viewBox=\"0 0 24 24\" aria-hidden=\"true\"><rect x=\"7\" y=\"7\" width=\"10\" height=\"10\" rx=\"1\" fill=\"currentColor\" stroke=\"none\"/></svg>':'<svg viewBox=\"0 0 24 24\" aria-hidden=\"true\"><path d=\"M12 19V5m-6 6 6-6 6 6\"/></svg>';")
s=s.replace("$('#messages').replaceChildren(...(chat?.messages||[]).map(messageElement));", "const orbit=busy?$('#messages .assistant:last-child .assistant-orbit'):null;$('#messages').replaceChildren(...(chat?.messages||[]).map(messageElement));const nextOrbit=$('#messages .assistant:last-child .assistant-orbit');if(orbit&&nextOrbit)nextOrbit.replaceWith(orbit);")
p.write_text(s,encoding='utf-8')
(r/'topics.html').unlink()
(r/'assets/js/topics.js').unlink()
