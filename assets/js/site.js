/* OpenLens — MIT License */
document.querySelector('.nav-toggle')?.addEventListener('click', function () { const open = this.getAttribute('aria-expanded') !== 'true'; this.setAttribute('aria-expanded', String(open)); document.querySelector('.nav nav').classList.toggle('expanded', open); });
const revealObserver = new IntersectionObserver(entries => entries.forEach(e => { if (e.isIntersecting) { e.target.classList.add('visible'); revealObserver.unobserve(e.target); } }), { threshold: .08 });
document.querySelectorAll('.reveal').forEach(el => revealObserver.observe(el));
document.querySelector('.copy-command')?.addEventListener('click', async function () { try { await navigator.clipboard.writeText(document.querySelector('#install-command').textContent); this.textContent = 'Copied ✓'; setTimeout(() => this.textContent = 'Copy ↗', 1800); } catch { this.textContent = 'Select text to copy'; } });
const canvas = document.querySelector('#lens-canvas');
if (canvas) {
 const ctx = canvas.getContext('2d'), motion = !matchMedia('(prefers-reduced-motion: reduce)').matches; let w = 600, h = 600, pointer = {x:0,y:0};
 function size() { const r = canvas.getBoundingClientRect(); w = r.width; h = r.height; const d = Math.min(devicePixelRatio || 1, 2); canvas.width = w*d; canvas.height = h*d; ctx.setTransform(d,0,0,d,0,0); }
 new ResizeObserver(size).observe(canvas); canvas.parentElement.addEventListener('pointermove', e => { const r=canvas.getBoundingClientRect(); pointer={x:(e.clientX-r.left-w/2)*.035,y:(e.clientY-r.top-h/2)*.035}; }); canvas.parentElement.addEventListener('pointerleave',()=>pointer={x:0,y:0});
 function draw(ms=0) { ctx.clearRect(0,0,w,h); const t=motion?ms*.00012:0,cx=w/2+pointer.x,cy=h/2+pointer.y,r=Math.min(w,h)*.36;
 ctx.save();ctx.translate(cx,cy);ctx.rotate(-.4); for(let i=0;i<19;i++){const k=i/18;ctx.beginPath();ctx.ellipse(0,0,r*(.3+.7*Math.sin(k*Math.PI/2)),r,0,0,Math.PI*2);ctx.strokeStyle=`rgba(210,255,114,${.08+.23*(1-k)})`;ctx.lineWidth=.7;ctx.stroke();} for(let i=0;i<11;i++){ctx.beginPath();ctx.ellipse(0,(i-5)*r*.17,r*Math.sqrt(1-Math.pow((i-5)*.17,2)),r*.14,0,0,Math.PI*2);ctx.strokeStyle='rgba(210,255,114,.13)';ctx.stroke();}
 for(let i=0;i<3;i++){ctx.save();ctx.rotate(t+i*Math.PI/3);ctx.beginPath();ctx.ellipse(0,0,r*1.23,r*.42,0,0,Math.PI*2);ctx.strokeStyle='rgba(210,255,114,.28)';ctx.stroke();const a=t*2+i*2;ctx.beginPath();ctx.arc(Math.cos(a)*r*1.23,Math.sin(a)*r*.42,3,0,Math.PI*2);ctx.fillStyle='#d2ff72';ctx.shadowBlur=14;ctx.shadowColor='#d2ff72';ctx.fill();ctx.restore();}ctx.restore(); if(motion)requestAnimationFrame(draw); }
 requestAnimationFrame(draw);
}
