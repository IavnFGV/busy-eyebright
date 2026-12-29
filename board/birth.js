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
function look(t,end,ends,still){
 if(still)return end==null?{pose:{open:0},there:1}:{there:0};
 const c=t-LAND,e=end==null?-1:t-Math.max(end,LAND+T['load-hold']),lit=smooth(c/T['kindle']),level=c<0?0:.9*(1-Math.exp(-c/3)),near={lit:mix(.35,1,lit),grey:1-lit},shake=T['shake'];
 if(e<0){const wave=c<0?1:c%T['lap']/T['hero-run'];return {pose:{open:0,charge:level,glow:lit*(.85+.15*Math.cos(c*TAU/T['lap']))*mix(.35,1,level),wave:wave<1?wave:-1},there:1,...near}}
 if(ends=='opens')return {pose:{open:smooth(e/T['hover']),charge:mix(level,1,smooth(e/T['load-fade'])),glow:mix(level,1,smooth(e/T['load-fade']))},there:1-smooth((e-T['hover']-.5)/T['load-fade'])};
 const u=sat(e/shake),dry=ends=='ash'?0:smooth((e-shake)/T['bud-open']),there=1-smooth((e-shake-T['bud-open']-.4)/T['load-fade']);
 if(ends=='ash'&&e>shake+.3)return {ash:sat((e-shake-.3)/T['bud-open']),there};
 return {pose:{open:.6*smooth(u)*(1-smooth((e-shake)/(ends=='ash'?.3:T['bud-open']*.7))),charge:level*(1-smooth(u)),glow:.5*(1-smooth(u)),dry,tilt:u<1?Math.sin(u*TAU*2)*(1-u)*9:6*dry},there}}
const draw=s=>s.ash!=null?ash(s.ash):s.pose?flower(s.pose):'';

// ---- On the page. A scene belongs to a card by its key; the cards are made anew all the time, so it puts its flower into the new one.
const scenes=new Map(),now=()=>performance.now()/1e3;let find=()=>null,running=false,from=[37,-25];
const flames=()=>{const all=Array.from({length:6},()=>{const i=document.createElement('i');i.className='flame';i.hidden=true;return i});all.at(-1).classList.add('head');document.body.append(...all);return all};
function gone(key){const s=scenes.get(key);scenes.delete(key);s?.art.remove();s?.flames?.forEach(f=>f.remove())}
function dress(){for(const [key,s] of scenes){const card=find(key);if(!card)continue;s.met=now();if(s.art.parentNode!=card)card.insertBefore(s.art,card.querySelector(':scope>.foot'))}}
function step(){dress();const at=now();
 for(const [key,s] of scenes){if(s.start==null)continue;const t=at-s.start,seen=look(t,s.end,s.ends,s.still);
  if(!seen.there||at-s.met>LOST){gone(key);continue}
  if(!s.still||!s.art.firstChild)s.art.innerHTML=draw(seen);s.art.style.height=140*seen.there+'px';s.art.style.opacity=seen.there*(seen.lit??1);s.art.style.filter=seen.grey>0?`grayscale(${seen.grey})`:'';
  if(s.still)continue;if(t>LAND+.3){s.flames?.forEach(f=>f.remove());s.flames=null;continue}
  const b=s.art.getBoundingClientRect();s.flames??=flames();
  s.flames.forEach((f,i)=>{const back=s.flames.length-1-i,u=(t-FIRE-back*.025)/T['flight'],p=smooth(u);f.hidden=u<0||u>=1||!b.width;if(!f.hidden)f.style.transform=`translate(${mix(s.from[0],b.left+b.width/2,p)+Math.sin(p*Math.PI)*60}px,${mix(s.from[1],b.top+b.height/2,p)}px) scale(${1-back*.15})`})}
 running=scenes.size>0;if(running)requestAnimationFrame(step)}
return {T,FIRE,LAND,look,draw,dress,
 /** ask: tells the window that its flower should throw. It answers with throws(); without a window the page throws by itself. */
 begin(key,how,ask){find=how;if(scenes.has(key))gone(key);const art=document.createElement('span');art.className='birth';scenes.set(key,{art,start:null,end:null,met:now()});if(ask)ask();else this.throws(!matchMedia('(prefers-reduced-motion:reduce)').matches)},
 throws(moves,x,y){if(x!=null)from=[x,y];for(const s of scenes.values())if(s.start==null){s.start=now();s.still=!moves;s.from=from}if(!running&&scenes.size){running=true;requestAnimationFrame(step)}},
 /** A planned task has become a chat: the same flower goes on in its new card. */
 rename(key,to){const s=scenes.get(key);if(!s)return;scenes.delete(key);if(to)scenes.set(to,s);else{scenes.set(key,s);gone(key)}},
 end(key,well){const s=scenes.get(key);if(!s||s.end!=null)return;s.end=s.start==null?0:now()-s.start;s.ends=well?'opens':Math.random()<.5?'withers':'ash'},
 /** The board has been read: whose agent has said a word, and who has stopped before it. */
 heard(cards){for(const [key] of scenes){const c=cards.find(c=>(c.term||c.session)==key);if(c&&!c.begins)this.end(key,c.col!='stuck')}},
}})();
