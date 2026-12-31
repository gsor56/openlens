from pathlib import Path
import re
r=Path(r'C:\Users\DELL\AppData\Local\Temp\openlens-build')
def footer(prefix=''):
 return '''<footer class="footer wrap"><div class="footer-about"><a class="brand" href="PREFIXindex.html"><span class="footer-mark" aria-hidden="true">◉</span> OpenLens</a><p>A small AI workspace.<br>Ask, explore, and check the sources.</p></div><nav class="footer-column" aria-label="Product"><h2>Product</h2><a href="PREFIXchat.html">Start a chat</a><button type="button" class="menu-link" data-open-menu>Topics</button><a href="PREFIXarchitecture.html">How it works</a><a href="PREFIXarchitecture.html#setup">Self-hosting</a><a href="PREFIXarchitecture.html#api">API</a></nav><nav class="footer-column" aria-label="Project"><h2>Project</h2><a href="PREFIXarchitecture.html#terms">Usage &amp; privacy</a><a href="PREFIXtopics/accessibility.html">Accessibility</a><a href="https://github.com/gsor56/openlens/blob/main/LICENSE">License</a><a href="https://github.com/gsor56/openlens/issues">Feedback</a><a href="https://github.com/gsor56/openlens">Source on GitHub</a></nav></footer>'''.replace('PREFIX',prefix)
for name in ['index.html','architecture.html']:
 p=r/name;p.write_text(re.sub(r'<footer class="footer wrap">.*?</footer>',footer(),p.read_text(encoding='utf-8'),flags=re.S),encoding='utf-8')
p=r/'scripts/build_topics.py';s=p.read_text(encoding='utf-8');s=re.sub(r'<footer class="footer wrap">.*?</footer>',footer('{prefix}'),s,flags=re.S);p.write_text(s,encoding='utf-8')
