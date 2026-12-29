// A chat is being born, the table BA in docs/motion.md. The flower in the header of the window throws a flame, the flower in the new card catches it
// and charges until the agent has said its first word. A chat that has not started withers or falls to ash. The start itself never waits for this.
const BIRTH=(()=>{
// Seconds by their names in timings.json of the garden; a test compares them.
const T={'hover':.6,'hero-run':1.2,'flight':.42,'kindle':.6,'lap':2.4,'load-hold':1.6,'load-fade':.35,'shake':.4,'bud-open':1.6};
const FIRE=T['hover']+T['hero-run'],LAND=FIRE+T['flight'],LOST=20,TAU=Math.PI*2,SIZE=132;        // LOST: seconds without a card before the flower gives up
const mix=(a,b,t)=>a+(b-a)*t,sat=t=>Math.min(1,Math.max(0,t)),smooth=t=>(t=sat(t),t*t*(3-2*t)),pairs=/(-?[\d.]+) (-?[\d.]+)/g;
// Half of the flower, the same lines as in eyebright.json of the garden; the other half is its mirror.
const EDGE='M100 50Q97 20 79 25Q57 31 61 62Q36 45 19 63Q5 82 29 93Q3 106 20 126Q39 143 67 119Q49 152 66 173Q87 193 100 162';
const VEINS=['M93 60C92 52 91 45 90 38','M86 62C84 52 81 43 79 35','M78 66C75 57 72 48 70 41','M65 77C54 69 44 66 35 65','M61 84C48 77 34 73 22 74','M59 92C52 92 46 92 40 93','M60 100C48 104 34 108 20 112','M64 107C54 114 42 121 31 125','M92 126C91 142 89 158 86 172','M84 123C79 137 74 151 71 163','M78 121C73 130 69 138 66 146'];
const both=(d,more='')=>`<path d="${d}"${more}/><path d="${d}"${more} transform="matrix(-1 0 0 1 200 0)"/>`;
// Withering: the petals shrink and hang, the farther from the eye the lower.
const droop=(d,p)=>p?d.replace(pairs,(_,a,b)=>{const x=a-100,y=b-93,k=1-.25*p;return `${(100+x*k).toFixed(1)} ${(93+(y<0?y*(1-.5*p):y*k)+p*(x*x*.0048+10)).toFixed(1)}`}):d;
let made=0;
const frame=body=>`<svg aria-hidden="true" width="${SIZE}" height="${SIZE}" viewBox="8 14 184 184">${body}</svg>`;
// open: the lid; glow: the shine around the eye; wave: where the light runs along the veins; charge: how far they burn; dry: withered; tilt: degrees.
function flower({open=1,glow=0,wave=-1,tilt=0,charge=0,dry=0}={}){
 const id='birth'+made++,edge=36*open*(1-open),peak=mix(24,-22,open)*(1-.4*dry),half=34*(1-.4*dry),y=93+10*dry,lid=`M${100-half} ${y+edge}Q100 ${y+2*peak-edge} ${100+half} ${y+edge}`;
 const veins=VEINS.map(d=>droop(d,dry)),tint=c=>dry?`color-mix(in srgb,var(--dry) ${Math.round(100*dry)}%,var(--${c}))`:`var(--${c})`,stop=(at,c,o=1)=>`<stop offset="${at}" stop-opacity="${o}" style="stop-color:${c}"/>`;
 const light=(dash,from,o)=>`<g stroke="var(--gold)" stroke-width="5" stroke-dasharray="${dash} 2" stroke-dashoffset="${from}" opacity="${o}">${veins.map(d=>both(d,' pathLength="1"')).join('')}</g>`;
 return frame(`<defs><linearGradient id="${id}" gradientUnits="userSpaceOnUse" x1="20" y1="0" x2="180" y2="0">${stop(0,tint('accent'))}${stop(1,tint('other'))}</linearGradient><radialGradient id="${id}g">${stop(0,'var(--gold)',.75)}${stop(1,'var(--gold)',0)}</radialGradient><clipPath id="${id}c"><path d="${lid}V160H${100-half}Z"/></clipPath></defs>`
  +`<g transform="rotate(${tilt} 100 100)">${glow>0?`<circle cx="100" cy="93" r="${mix(50,96,glow)}" fill="url(#${id}g)" opacity="${glow}"/>`:''}<g fill="none" stroke="url(#${id})" stroke-linecap="round" stroke-linejoin="round"><g stroke-width="5">${both(droop(EDGE,dry))}</g><g stroke-width="2.6">${veins.map(d=>both(d)).join('')}</g>${charge>0?light(charge,0,1):''}${wave<0?'':light(.45,mix(.45,-1,wave),Math.min(1,4*wave,4*(1-wave)))}</g>`
  +`<g clip-path="url(#${id}c)"><circle cx="100" cy="93" r="23" fill="var(--gold)"/><circle cx="100" cy="93" r="10" fill="#171513"/></g><path d="${lid}" fill="none" stroke="url(#${id})" stroke-width="6" stroke-linecap="round"/></g>`)}
// Ash: the lines taken apart into grains [x, y, width, when it comes off, where it flies]. They come off from the left to the right.
const GRAINS=[];
function grind(){const put=(x,y,w)=>[x,200-x].forEach(x=>{const a=Math.sin(x*12.99+y*78.23)*43758.5,q=a-Math.floor(a);GRAINS.push([x,y,w,.38*sat((x-15)/170)+.14*q,q])});
 for(const [list,w,step] of [[[EDGE],5,2],[VEINS,2.6,3]])for(const d of list){const v=d.match(/-?[\d.]+/g).map(Number),n=d.includes('C')?3:2;let a=v.slice(0,2);
  for(let i=2;i<v.length;i+=2*n){const c=v.slice(i,i+2*n),e=c.slice(-2),many=Math.ceil(Math.hypot(e[0]-a[0],e[1]-a[1])*1.3/step);
   for(let j=0;j<many;j++){const t=j/many,u=1-t,at=k=>n==2?u*u*a[k]+2*u*t*c[k]+t*t*c[2+k]:u**3*a[k]+3*u*u*t*c[k]+3*u*t*t*c[2+k]+t**3*c[4+k];put(at(0),at(1),w)}a=e}}
 for(let i=0;i<=34;i+=2)put(100+i,93+24*(1-(i/34)**2),6)}
function ash(p){if(!GRAINS.length)grind();const by={};
 for(const [x,y,w,from,q] of GRAINS){const t=sat((p-from)/.48);if(t<1){const k=w+' '+Math.round((1-t)*5)/5;by[k]=(by[k]??'')+`M${(x+t*t*(40+90*q)).toFixed(1)} ${(y+t*(14*Math.sin(q*20+t*4)+34*t)).toFixed(1)}h0`}}
 return frame(`<g fill="none" stroke-linecap="round" style="stroke:color-mix(in srgb,var(--muted) ${Math.round(sat(p*5)*100)}%,var(--accent))">${Object.entries(by).map(([k,d])=>{const [w,o]=k.split(' ');return `<path d="${d}" stroke-width="${w*(.5+.5*o)}" opacity="${o}"/>`}).join('')}</g>`)}
// What is seen t seconds after the press. end: when it became known how the start has gone, null while it is not; ends: 'opens', 'withers' or 'ash'.
function look(t,end,ends,still,way='breath'){
 if(still)return end==null?{pose:{open:0},there:1}:{there:0};
 const c=t-LAND,e=end==null?-1:t-Math.max(end,LAND+T['load-hold']),lit=smooth(c/T['kindle']),level=c<0?0:.9*(1-Math.exp(-c/3)),near={lit:mix(.35,1,lit),grey:1-lit},shake=T['shake'];
 if(e<0){const wave=c<0?1:c%T['lap']/T['hero-run'];return {pose:{open:0,charge:level,glow:lit*(.85+.15*Math.cos(c*TAU/T['lap']))*mix(.35,1,level),wave:wave<1?wave:-1},there:1,...near}}
 if(ends=='opens'){const b=e-T['hover']-.35,full=smooth(e/T['load-fade']),pose={open:smooth(e/T['hover']),charge:mix(level,1,full),glow:mix(level,1,full)};
  return b<0?{pose,there:1}:{pose,there:b<WAYS[way].end?1:0,breath:b,tall:1-smooth((b-.25)/.75),lit:1-smooth(b/.35)}}
 const u=sat(e/shake),dry=ends=='ash'?0:smooth((e-shake)/T['bud-open']),there=1-smooth((e-shake-T['bud-open']-.4)/T['load-fade']);
 if(ends=='ash'&&e>shake+.3)return {ash:sat((e-shake-.3)/T['bud-open']),there};
 return {pose:{open:.6*smooth(u)*(1-smooth((e-shake)/(ends=='ash'?.3:T['bud-open']*.7))),charge:level*(1-smooth(u)),glow:.5*(1-smooth(u)),dry,tilt:u<1?Math.sin(u*TAU*2)*(1-u)*9:6*dry},there}}
const draw=s=>s.ash!=null?ash(s.ash):s.pose?flower(s.pose):'';

// ---- The breath of life: the flower turns to dust and the dust wakes the card, one way after another. At the end the card flashes in the bright color of the pair.
// A way: [end] and [flash] in seconds from the first grain, halo: how strong the shine around the card is, move: where a grain is [x, y, opacity, size],
// card: [scale, golden shine], more: what is drawn besides the grains, lit: the flash (q goes from 0 to 1). p: the places on the card, new in every frame.
const out=t=>1-(1-sat(t))**3,bump=(t,a,b)=>t<=a||t>=b?0:Math.sin((t-a)/(b-a)*Math.PI),AIR=60;
const edge=(p,s)=>{const d=Math.abs(s)*2*(p.w+p.h),k=Math.sign(s)||1,a=p.w/2;return d<a?[a+k*d,p.h]:d<a+p.h?[a+k*a,p.h-(d-a)]:[a+k*(a-(d-a-p.h)),0]};       // 0 is the middle of the bottom, 1/2 the middle of the top
const box=(c,p,g=0)=>{c.beginPath();c.roundRect(-g,-g,p.w+2*g,p.h+2*g,8+g)};
const glow=(c,x,y,r,color,o)=>{const g=c.createRadialGradient(x,y,0,x,y,r);g.addColorStop(0,'#fff');g.addColorStop(.25,color);g.addColorStop(1,color+'00');c.globalAlpha=o;c.fillStyle=g;c.beginPath();c.arc(x,y,r,0,TAU);c.fill()};
const WAYS={
breath:{end:2.9,flash:1.3,halo:1,card:e=>[1-.03*bump(e,.5,1.3)+.045*bump(e,1.3,2.3),bump(e,1,2.5)],
 move(e,g,p){const u=sat((e-.45*g.q)/1.05),k=out(u),a=g.a+u*u*6,r=g.r*(1+.35*Math.sin(u*Math.PI))*(1-smooth(u));return [mix(p.x,p.w/2,k)+Math.cos(a)*r*1.25,mix(p.y,p.h/2,k)+Math.sin(a)*r,1-sat((u-.88)/.12),1.5]}},
writing:{end:3,flash:1.55,halo:.35,
 move(e,g,p){const l=p.lines[Math.floor(g.z*p.lines.length)],x=l.x+g.q*l.w,u=sat((e-.75*g.q*l.w/p.wide)/.75),k=smooth(u);return [mix(g.x,x,k)-50*Math.sin(k*Math.PI)*(1-g.q),mix(g.y,l.y+l.h*(.25+.5*(g.z*7%1)),k)-26*Math.sin(k*Math.PI),1-sat((u-.92)/.08),mix(1.6,1,k)]},
 more(c,e,p){const at=(e-.55)/.95;if(at>0&&at<1)for(const l of p.lines)if(at*p.wide<l.w)glow(c,l.x+at*p.wide,l.y+l.h/2,16,p.gold,.9)},
 lit(c,q,p){c.strokeStyle=c.shadowColor=p.lit;c.shadowBlur=12;c.lineWidth=2.5;c.lineCap='round';for(const l of p.lines){c.beginPath();c.moveTo(l.x,l.y+l.h);c.lineTo(l.x+l.w*out(q*2.2),l.y+l.h);c.stroke()}}},
heart:{end:3.1,flash:1.55,halo:.5,card:e=>[1+.035*bump(e,1.55,1.8)+.025*bump(e,1.85,2.1),.7*bump(e,1.5,2.5)],
 move(e,g,p){const u=smooth((e-.35*g.q)/.45),v=sat((e-.45-.35*g.q)/.8);if(!v)return [mix(g.x,p.w/2,u),mix(g.y,p.h,u),1,1.5];const [x,y]=edge(p,(g.x<p.x?-1:1)*smooth(v)/2);return [x+(g.z-.5)*5,y+(g.q-.5)*5,1-sat((v-.94)/.06),1.4]},
 more(c,e,p){const v=smooth((e-.55)/.95);if(e<.55)return;c.globalAlpha=1-smooth((e-1.9)/.7);c.strokeStyle=c.shadowColor=p.gold;c.shadowBlur=12;c.lineWidth=2.5;c.lineCap='round';for(const s of [-1,1]){c.beginPath();for(let i=0;i<=60;i++)c.lineTo(...edge(p,s*v/2*i/60));c.stroke()}},
 lit(c,q,p){c.strokeStyle=c.shadowColor=p.lit;c.shadowBlur=10;for(const from of [0,.2]){const k=sat((q-from)/.65);if(k<=0||k>=1)continue;c.globalAlpha=1-k;c.lineWidth=5*(1-k)+1;box(c,p,26*out(k));c.stroke()}}},
soul:{end:2.8,flash:1.23,halo:.5,
 move(e,g,p){const u=sat((e-.25*g.q)/.5),k=u*u,r=g.r*(1-k);return [p.x+Math.cos(g.a+k*2.5)*r,p.y+Math.sin(g.a+k*2.5)*r,1-sat((u-.9)/.1),1.5]},
 more(c,e,p){const b=p.plate,u=smooth((e-.8)/.45);if(e>.3&&e<1.27)for(let i=7;i>=0;i--){const k=Math.max(0,u-i*.035);glow(c,mix(p.x,b.x+b.w/2,k)+50*Math.sin(k*Math.PI),mix(p.y,b.y+b.h/2,k)-10*Math.sin(k*Math.PI),mix(4,20,smooth((e-.3)/.5))*(1-i*.1),p.gold,1-i*.12)}
  for(const from of [0,.18]){const q=((e-1.23)/.8-from)/(1-from),g=18*out(q);if(q<=0||q>=1)continue;c.strokeStyle=p.gold;c.globalAlpha=1-q;c.lineWidth=3*(1-q)+.5;c.beginPath();c.roundRect(b.x-g,b.y-g,b.w+2*g,b.h+2*g,8+g);c.stroke()}},
 lit(c,q,p){const x=p.plate.x+p.plate.w/2,y=p.plate.y+p.plate.h/2,g=c.createRadialGradient(x,y,0,x,y,Math.max(1,Math.hypot(p.w,p.h)*1.1*out(q*1.5)));[[0,'22'],[.7,'40'],[.9,'AA'],[1,'00']].forEach(([at,o])=>g.addColorStop(at,p.lit+o));c.fillStyle=g;box(c,p);c.fill()}},
dawn:{end:3.1,flash:1.5,halo:.7,card:e=>[1,.6*bump(e,1.2,2.7)],
 move(e,g,p){const u=sat((e-.5*g.q)/.7);return [mix(g.x,p.w*(.03+.94*g.z),smooth(u)),mix(g.y,p.h-3-5*g.q,u*u),1-sat((e-1.1-.4*g.q)/.3),1.6]},
 more(c,e,p){const k=smooth((e-.55)/1.1),top=p.h*(1-k*1.15);if(k<=0||e>1.8)return;const g=c.createLinearGradient(0,top-30,0,p.h);g.addColorStop(0,p.gold+'00');g.addColorStop(Math.min(.9,30/(p.h-top+30)),p.gold+'66');g.addColorStop(1,p.gold+'33');c.globalAlpha=1-smooth((e-1.4)/.4);c.save();box(c,p);c.clip();c.fillStyle=g;c.fillRect(0,top-30,p.w,p.h);c.fillRect(0,top-30+p.h,p.w,Math.max(0,30-top));c.restore()},
 lit(c,q,p){const g=c.createLinearGradient(0,0,0,p.h);g.addColorStop(0,p.lit+'10');g.addColorStop(1,p.lit+'50');c.fillStyle=g;box(c,p);c.fill()}}};
const NAMES=Object.keys(WAYS);let turn=Math.floor(Math.random()*NAMES.length);
// The next way, never the same twice in a row, also after the page is opened again.
function next(){try{turn=+(localStorage.breath??turn)}catch{}turn=(turn+1||0)%NAMES.length;try{localStorage.breath=turn}catch{}return NAMES[turn]}
function dust(){if(!GRAINS.length)grind();return GRAINS.filter((_,i)=>i%3==0).map(([x,y,,,q])=>{const z=Math.sin(x*78.23+y*3.7)*43758.5,k=SIZE/184;return {dx:(x-100)*k,dy:(y-93)*k,a:Math.atan2(y-93,x-100),r:Math.hypot(x-100,y-93)*k,q,z:z-Math.floor(z),other:x>100}})}
const words=card=>card.querySelector(':scope>.top+span');
function calm(card){if(!card)return;card.classList.remove('alive');card.style.transform=card.style.borderColor=card.style.boxShadow='';const plate=card.querySelector('.plate');if(plate)plate.style.transform='';words(card)?.removeAttribute('style');free()}
// The board scrolls to the side and would cut the shine by a straight line; when there is nothing to scroll, it lets it out.
function free(){const b=document.querySelector('#board');if(b)b.classList.toggle('free',!!b.querySelector('.alive')&&b.scrollWidth<=b.clientWidth+(b.classList.contains('free')?AIR:0))}
function breathe(s,e){const card=s.art.parentNode,way=WAYS[s.way],text=card&&words(card),plate=card?.querySelector('.plate');if(!card?.clientWidth||!text)return;
 if(!s.air){s.air=document.createElement('canvas');s.air.className='air';s.grains=dust()}if(s.air.parentNode!=card)card.append(s.air);card.classList.add('alive');free();
 const style=getComputedStyle(document.documentElement),color=n=>style.getPropertyValue('--'+n).trim(),at=card.getBoundingClientRect(),range=document.createRange(),b=plate??text;range.selectNodeContents(text);
 const p={w:card.clientWidth,h:card.clientHeight-s.art.offsetHeight,x:s.art.offsetLeft+s.art.offsetWidth/2,y:s.art.offsetTop+79*SIZE/184,plate:{x:b.offsetLeft,y:b.offsetTop,w:b.offsetWidth,h:b.offsetHeight},gold:color('gold'),lit:color('lit'),accent:color('accent'),other:color('other')};
 p.lines=[...range.getClientRects()].map(r=>({x:r.left-at.left-1,y:r.top-at.top-1,w:r.width,h:r.height}));if(!p.lines.length)p.lines=[{x:12,y:p.h/2,w:p.w-24,h:18}];p.wide=Math.max(...p.lines.map(l=>l.w));
 const [scale,shine]=way.card?.(e)??[1,0],q=(e-way.flash)/(way.end-way.flash),o=q<=0?0:smooth(q/.14)*(1-smooth((q-.4)/.6)),h=o*way.halo,part=(n,x)=>`color-mix(in srgb,var(--${n}) ${(100*x).toFixed(1)}%,transparent)`;
 card.style.transform=scale==1?'':`scale(${scale})`;card.style.borderColor=o?`color-mix(in srgb,var(--lit) ${(100*o).toFixed(1)}%,var(--line))`:'';
 card.style.boxShadow=o?`0 0 0 ${2*o}px ${part('lit',o)},0 0 ${14+34*h}px ${2+9*h}px ${part('lit',.85*h)},inset 0 0 ${30*h}px ${part('lit',.5*h)}`:shine?`0 0 ${34*shine}px ${6*shine}px ${part('gold',.55*shine)},inset 0 0 ${40*shine}px ${part('gold',.45*shine)}`:'';
 if(s.way=='soul'&&plate)plate.style.transform=`scale(${1+.22*bump(e,1.22,1.6)})`;
 if(s.way=='writing'){const x=(e-.55)/.95*p.wide;text.style.cssText=e<.55?'':q<.05?`color:transparent;background:linear-gradient(90deg,var(--gold) ${x}px,var(--ink) ${x+12}px);-webkit-background-clip:text;background-clip:text`:`color:color-mix(in srgb,var(--accent) ${(100*(1-smooth((q-.4)/.6))).toFixed(1)}%,var(--ink));text-shadow:0 0 12px ${part('lit',o)}`}
 const c=s.air.getContext('2d'),dots=devicePixelRatio,W=Math.round((p.w+2*AIR)*dots),H=Math.round((card.clientHeight+2*AIR)*dots);if(s.air.width!=W||s.air.height!=H){s.air.width=W;s.air.height=H;s.air.style.width=W/dots+'px';s.air.style.height=H/dots+'px'}
 c.setTransform(1,0,0,1,0,0);c.clearRect(0,0,W,H);c.setTransform(dots,0,0,dots,AIR*dots,AIR*dots);
 c.save();way.more?.(c,e,p);c.restore();if(o&&way.lit){c.save();c.globalAlpha=o;way.lit(c,q,p);c.restore()}
 for(const g of s.grains){g.x=p.x+g.dx;g.y=p.y+g.dy;const [x,y,seen,size]=way.move(e,g,p);if(seen<.01)continue;c.globalAlpha=seen*smooth(e/.12);c.fillStyle=g.z<smooth(e/.5)?p.gold:g.other?p.other:p.accent;c.beginPath();c.arc(x,y,size*(.6+.7*g.q),0,TAU);c.fill()}}

// ---- On the page. A scene belongs to a card by its key; the cards are made anew all the time, so it puts its flower into the new one.
const scenes=new Map(),now=()=>performance.now()/1e3;let find=()=>null,running=false,from=[37,-25];
const flames=()=>{const all=Array.from({length:6},()=>{const i=document.createElement('i');i.className='flame';i.hidden=true;return i});all.at(-1).classList.add('head');document.body.append(...all);return all};
function gone(key){const s=scenes.get(key);scenes.delete(key);if(s?.air){s.air.remove();calm(s.art.parentNode)}if(s?.art.nextSibling?.style)s.art.nextSibling.style.marginTop='';s?.art.remove();s?.flames?.forEach(f=>f.remove())}
function dress(){for(const [key,s] of scenes){const card=find(key);if(!card)continue;s.met=now();if(s.art.parentNode!=card)card.insertBefore(s.art,card.querySelector(':scope>.foot'))}}
function step(){dress();const at=now();
 for(const [key,s] of scenes){if(s.start==null)continue;const t=at-s.start,seen=look(t,s.end,s.ends,s.still,s.way);
  if(!seen.there||at-s.met>LOST){gone(key);continue}
  if(s.still?!s.art.firstChild:!(seen.breath>.35))s.art.innerHTML=draw(seen);s.art.style.height=140*(seen.tall??seen.there)+'px';if(s.art.nextSibling?.style)s.art.nextSibling.style.marginTop=-4*(1-(seen.tall??seen.there))+'px';s.art.style.opacity=seen.there*(seen.lit??1);s.art.style.filter=seen.grey>0?`grayscale(${seen.grey})`:'';
  if(seen.breath!=null)breathe(s,seen.breath);if(s.still)continue;if(t>LAND+.3){s.flames?.forEach(f=>f.remove());s.flames=null;continue}
  const b=s.art.getBoundingClientRect();s.flames??=flames();
  s.flames.forEach((f,i)=>{const back=s.flames.length-1-i,u=(t-FIRE-back*.025)/T['flight'],p=smooth(u);f.hidden=u<0||u>=1||!b.width;if(!f.hidden)f.style.transform=`translate(${mix(s.from[0],b.left+b.width/2,p)+Math.sin(p*Math.PI)*60}px,${mix(s.from[1],b.top+b.height/2,p)}px) scale(${1-back*.15})`})}
 running=scenes.size>0;if(running)requestAnimationFrame(step)}
return {T,FIRE,LAND,NAMES,WAYS,look,next,draw,dress,
 /** ask: tells the window that its flower should throw. It answers with throws(); without a window the page throws by itself. */
 begin(key,how,ask){find=how;if(scenes.has(key))gone(key);const art=document.createElement('span');art.className='birth';scenes.set(key,{art,start:null,end:null,met:now()});if(ask)ask();else this.throws(!matchMedia('(prefers-reduced-motion:reduce)').matches)},
 throws(moves,x,y){if(x!=null)from=[x,y];for(const s of scenes.values())if(s.start==null){s.start=now();s.still=!moves;s.from=from}if(!running&&scenes.size){running=true;requestAnimationFrame(step)}},
 /** A planned task has become a chat: the same flower goes on in its new card. */
 rename(key,to){const s=scenes.get(key);if(!s)return;scenes.delete(key);if(to)scenes.set(to,s);else{scenes.set(key,s);gone(key)}},
 end(key,well){const s=scenes.get(key);if(!s||s.end!=null)return;s.end=s.start==null?0:now()-s.start;s.way=next();s.ends=well?'opens':Math.random()<.5?'withers':'ash'},
 /** The board has been read: whose agent has said a word, and who has stopped before it. */
 heard(cards){for(const [key] of scenes){const c=cards.find(c=>(c.term||c.session)==key);if(c&&!c.begins)this.end(key,c.col!='stuck')}},
}})();
