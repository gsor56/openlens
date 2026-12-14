const canvas = document.querySelector('#lens-canvas');
const art = canvas?.parentElement;
const reduced = matchMedia('(prefers-reduced-motion: reduce)');
if (canvas && !reduced.matches) {
 try {
  const THREE = await import('https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.js');
  const renderer = new THREE.WebGLRenderer({canvas, alpha:true, antialias:true, powerPreference:'low-power'});
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.setClearColor(0, 0);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(36, 1, .1, 50);
  camera.position.set(0, .2, 7.6);
  const lens = new THREE.Group();
  lens.rotation.set(.36, -.38, -.35);
  scene.add(lens);
  for (const [position, color, intensity] of [ [[3,4,4],0xffffff,5], [[-4,1,2],0xb7caff,3], [[1,-4,-2],0xe9c2a4,4] ]) {
   const light = new THREE.DirectionalLight(color,intensity);
   light.position.set(...position); scene.add(light);
  }
  scene.add(new THREE.AmbientLight(0xffffff,.8));
  const glass = new THREE.MeshPhysicalMaterial({color:0xd2e3b8,metalness:.23,roughness:.22,clearcoat:1,clearcoatRoughness:.08,transparent:true,opacity:.72});
  const metal = new THREE.MeshStandardMaterial({color:0x899879,metalness:.72,roughness:.28});
  const rim = new THREE.MeshPhysicalMaterial({color:0xcedab9,metalness:.48,roughness:.2,clearcoat:.9});
  for (const [radius, tube, depth] of [[1.64,.145,-.28],[1.39,.16,-.10],[1.13,.13,.08],[.88,.10,.24]]) {
   const ring = new THREE.Mesh(new THREE.TorusGeometry(radius,tube,24,128),glass);
   ring.position.z=depth; lens.add(ring);
   const edge = new THREE.Mesh(new THREE.TorusGeometry(radius+.025,.012,8,128),rim);
   edge.position.z=depth+.12; lens.add(edge);
  }
  const barrel = new THREE.Mesh(new THREE.TorusGeometry(1.69,.045,12,128),metal);
  barrel.position.z=-.41;lens.add(barrel);
  const core = new THREE.Mesh(new THREE.SphereGeometry(.72,64,32),glass);
  core.scale.z=.20;core.position.z=.30;lens.add(core);
  const inner = new THREE.Mesh(new THREE.TorusGeometry(.53,.02,12,96),metal);
  inner.position.z=.33;lens.add(inner);
  for (let index=0; index<48; index++) {
   const angle=index/48*Math.PI*2;
   const marker=new THREE.Mesh(new THREE.BoxGeometry(.008,index%4===0?.09:.035,.01),metal);
   marker.position.set(Math.sin(angle)*1.71,Math.cos(angle)*1.71,-.37);marker.rotation.z=-angle;lens.add(marker);
  }
  const dustPositions=new Float32Array(90*3);
  for(let index=0;index<dustPositions.length;index++) dustPositions[index]=(Math.sin(index*127.1)*43758.5453%1)*6;
  const dustGeometry=new THREE.BufferGeometry();dustGeometry.setAttribute('position',new THREE.BufferAttribute(dustPositions,3));
  const dust=new THREE.Points(dustGeometry,new THREE.PointsMaterial({color:0x93a17d,size:.018,transparent:true,opacity:.55}));scene.add(dust);
  let pointerX=0,pointerY=0,impulse=0,frame=0,visible=true,last=0;
  const resize=()=>{const {width,height}=art.getBoundingClientRect();if(!width||!height)return;renderer.setSize(width,height,false);camera.aspect=width/height;camera.updateProjectionMatrix();};
  new ResizeObserver(resize).observe(art);resize();
  art.addEventListener('pointermove',event=>{const bounds=art.getBoundingClientRect();pointerX=(event.clientX-bounds.left)/bounds.width-.5;pointerY=(event.clientY-bounds.top)/bounds.height-.5;});
  art.addEventListener('pointerleave',()=>{pointerX=0;pointerY=0;});art.addEventListener('pointerdown',()=>{impulse=.12;});
  new IntersectionObserver(entries=>{visible=entries[0].isIntersecting;}).observe(art);
  const theme=()=>{const dark=document.documentElement.dataset.theme==='dark';glass.color.set(dark?0x91ad6e:0xc9d8af);metal.color.set(dark?0x768c60:0x829474);renderer.toneMappingExposure=dark?.75:1.12;};
  new MutationObserver(theme).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});theme();
  function draw(time){frame=requestAnimationFrame(draw);if(!visible||document.hidden||time-last<28)return;last=time;const seconds=time*.001;impulse*=.94;lens.rotation.x+=(.36+pointerY*.28-lens.rotation.x)*.055;lens.rotation.y+=(-.38+pointerX*.4-lens.rotation.y)*.055;lens.rotation.z=-.35+Math.sin(seconds*.28)*.035+impulse;lens.position.y=Math.sin(seconds*.65)*.055;dust.rotation.y=seconds*.014;renderer.render(scene,camera);art.dataset.webgl='ready';}
  frame=requestAnimationFrame(draw);
  const stop=()=>{cancelAnimationFrame(frame);renderer.dispose();scene.traverse(object=>{object.geometry?.dispose();});glass.dispose();metal.dispose();rim.dispose();};
  canvas.addEventListener('webglcontextlost',event=>{event.preventDefault();stop();art.dataset.webgl='fallback';});
  reduced.addEventListener('change',()=>{if(reduced.matches){stop();art.dataset.webgl='fallback';}},{once:true});
 } catch {art.dataset.webgl='fallback';}
}
