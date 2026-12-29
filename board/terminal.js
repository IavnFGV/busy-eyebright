// The terminal of a chat, drawn by xterm.js. Only the window of the program has one: it runs the terminal, and this page passes what is drawn and what is typed.
// A page in a browser has nobody to ask, so there is no terminal in it.
const TERMINALS=(HOST,tr)=>{
const COLS=80,FONTS=[14,13,12],FACE='"Cascadia Mono",Consolas,"Courier New",monospace';
// Dark in both themes of the board: agents choose their colors for a dark screen.
const COLORS={background:'#151413',foreground:'#E9E5E0',cursor:'#E9E5E0',cursorAccent:'#151413',selectionBackground:'#5B5550',black:'#151413',brightBlack:'#8F8983',red:'#FF6B6B',brightRed:'#FF9B9B',green:'#1FE0AC',brightGreen:'#6DF0CB',yellow:'#FFB83D',brightYellow:'#FFD07A',blue:'#7FA6FF',brightBlue:'#A9C3FF',magenta:'#E48FD0',brightMagenta:'#F3B6E4',cyan:'#5FD6DC',brightCyan:'#98E8EC',white:'#D5CFC8',brightWhite:'#FFFFFF'};
const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e};
const UNSEEN=8000;       // milliseconds: by then a program has asked its terminal all it wants to know
const QUIET=250,LITTLE=2000,PATIENCE=3000;       // a program that has said less than so many bytes in so many milliseconds has drawn its page; one that never stops is shown anyway
const views=new Map(),told=new Set();
let kept=new Map(),ready=null,heard=false;
const say=(term,key,more)=>HOST.postMessage({term,key,...more});
const load=()=>ready??=new Promise((yes,no)=>{const s=el('script'),l=el('link');l.rel='stylesheet';l.href='/xterm.css';s.src='/xterm.js';s.onload=yes;s.onerror=()=>{ready=null;no()};document.head.append(l,s)});
const bytes=text=>Uint8Array.from(atob(text),c=>c.charCodeAt(0));

HOST.addEventListener('message',e=>{const d=e.data;if(!d||typeof d!='object'||!d.term)return;
 if(d.term=='all'){heard=true;kept=new Map(d.all.map(x=>[x.key,x.code]));for(const f of told)f();return}
 const v=views.get(d.key);if(!v)return;if(d.term=='said')v.said(bytes(d.data));else if(d.term=='sized')v.sized(d.cols,d.rows);else if(d.term=='live')v.live();else if(d.term=='state')v.state(d)});

// An arrow to the left at the very beginning of the empty line of Claude and of Codex leads to the list of all its chats: the terminal of one chat would show another.
const PROMPT={claude:'❯',codex:'›'};
function first(x,agent){if(!PROMPT[agent])return false;const b=x.buffer.active,line=n=>b.getLine(b.baseY+n)?.translateToString(true)||'';return b.cursorX<=2&&line(b.cursorY).startsWith(PROMPT[agent])&&line(b.cursorY-1).startsWith('──')}

/** agent: whose chat it is; how: open starts what is not there, look only looks at a chat in the background, join at one that is kept; over: called when there is nothing to look at any more, with why when it was refused;
 * entered: called when the person has pressed Enter there. */
function view(box,key,agent,how,over,entered){
 let x=null,fit=null,gone=false,state='opens',size='',later=0,live=false,seen=false,lid=0,came=0,drawn=0,slow=0;
 const screen=el('div','scr'),wait=el('p','note twait',tr('term_opens')),stop=el('div','tstop'),words=el('span'),again=el('button','',tr('term_again'));
 stop.hidden=true;stop.setAttribute('role','alert');stop.append(words,again);box.replaceChildren(stop,wait,screen);
 // The letters are as large as they can be while a line holds what agents draw for.
 function measure(){if(!x||!screen.clientWidth||!screen.clientHeight)return null;let d;for(const f of FONTS){if(x.options.fontSize!=f)x.options.fontSize=f;d=fit.proposeDimensions();if(d&&d.cols>=COLS)break}return d&&d.cols&&d.rows?d:null}
 function settle(){if(!live&&state=='works')return;const d=measure();if(!d)return;x.resize(d.cols,d.rows);const now=d.cols+'x'+d.rows;if(now!=size){size=now;if(state=='works')say('size',key,{cols:d.cols,rows:d.rows})}}
 const eye=new ResizeObserver(()=>{clearTimeout(later);later=setTimeout(settle,80)});
 async function open(){state='opens';shut();stop.hidden=true;wait.hidden=false;
  try{await load()}catch{return over(tr('term_no_page'))}
  if(gone)return;if(x)x.reset();else make();settle();say(how,key,{cols:x.cols,rows:x.rows})}
 function make(){
  x=new Terminal({fontFamily:FACE,fontSize:FONTS[0],theme:COLORS,cursorBlink:!matchMedia('(prefers-reduced-motion:reduce)').matches,scrollback:5000,minimumContrastRatio:4.5,allowProposedApi:true,linkHandler:{activate:(e,to)=>window.open(to)}});
  fit=new FitAddon.FitAddon();x.loadAddon(fit);x.loadAddon(new Unicode11Addon.Unicode11Addon());x.unicode.activeVersion='11';x.open(screen);x.textarea.setAttribute('aria-label',tr('term_what'));
  x.onData(text=>{if(state!='works'||!live)return;say('type',key,{text});if(text.includes('\r'))entered?.()});
  x.attachCustomKeyEventHandler(e=>{const ctrl=e.ctrlKey&&!e.altKey&&!e.metaKey;
   if(ctrl&&e.keyCode==86)return false;                              // the browser pastes, as text
   if(ctrl&&e.keyCode==67&&x.hasSelection())return false;            // and copies what is chosen
   if(e.key=='Enter'&&e.shiftKey&&!ctrl){if(e.type=='keydown'&&state=='works')say('type',key,{text:'\n'});e.preventDefault();return false}        // a new line, not the end of the message
   if(e.key=='ArrowLeft'&&!e.shiftKey&&!ctrl&&!e.altKey&&first(x,agent)){e.preventDefault();return false}
   return true});
  // A picture is taken by Claude itself from the clipboard, by a key of its own.
  screen.addEventListener('paste',e=>{const d=e.clipboardData;if(agent!='claude'||!d||d.getData('text/plain')||![...d.items].some(i=>i.type.startsWith('image/')))return;e.preventDefault();e.stopPropagation();if(state=='works')say('type',key,{text:'\x1bv'})},true);
  eye.observe(screen)}
 // A person who opens a chat wants its last page, not all of it played again. So it is drawn out of sight until the program has had its say:
 // the past comes from the keeper, and after it Claude may print the whole conversation itself, at its start or for another width.
 // Transparent and not hidden, or it could not take the focus.
 function shut(){live=seen=false;clearInterval(lid);screen.classList.toggle('past',true)}
 function show(){seen=true;clearInterval(lid);screen.classList.toggle('past',false);x.scrollToBottom();if(state=='works')wait.hidden=true}
 function settled(){clearInterval(lid);came=0;let from=0;lid=setInterval(()=>{const much=came;came=0;if(state!='works'||!written())return;from||=Date.now();if(much<LITTLE||Date.now()-from>=PATIENCE)show()},QUIET)}
 // A program in a Linux is silent for seconds: till its first word the page says that the terminal opens.
 function written(){const b=x?.buffer.active;if(b)for(let i=0;i<b.length;i++)if(b.getLine(i).translateToString(true).trim())return true;return false}
 function tell(){if(drawn&&!gone)say('ack',key,{bytes:drawn});drawn=0}
 const api={key,get state(){return state},
  // The program waits when the page is far behind, so it hears how much is drawn, but not of every letter.
  said(data){came+=data.length;x?.write(data,()=>{drawn+=data.length;clearTimeout(slow);drawn>=5000?tell():slow=setTimeout(tell,50)})},
  // What was said before this window came is drawn in the sizes it was said for. The questions of the past have been answered long ago: a new answer would be typed into the program.
  sized(cols,rows){x?.write('',()=>{if(!live&&!gone)x.resize(cols,rows)})},
  live(){x?.write('',()=>{if(gone)return;live=true;size='';settle();settled()})},
  state(d){if(d.state=='lost'){how='join';return void open()}state=d.state;wait.hidden=state!='works'||seen;if(state=='works'){if(how=='open')how='look';if(x&&d.windows)x.options.windowsPty={backend:'conpty',buildNumber:d.windows};size='';settle();if(box.contains(document.activeElement)||api.wants)x.focus();api.wants=false}
   else if(state=='refused')over(d.why);
   else if(state=='ended'){if(!d.code)return over();live=true;show();words.textContent=tr('term_ended',{code:d.code})+' '+tr('term_ended_more');stop.hidden=false;x.options.cursorBlink=false}},
  focus(){api.wants=state=='opens';x?.focus()},
  /** The window was hidden: the program looked away meanwhile. */
  back(){if(state=='ended')return;if(kept.has(key))how='join';open()},
  close(){gone=true;clearTimeout(later);clearInterval(lid);eye.disconnect();if(views.get(key)==api){views.delete(key);say('leave',key)}x?.dispose();box.replaceChildren()}};
 again.onclick=()=>{say('calm',key);how='open';open();x?.focus()};
 views.get(key)?.close();views.set(key,api);open();return api}

let hidden=document.hidden;
document.addEventListener('visibilitychange',()=>{if(hidden&&!document.hidden)for(const v of views.values())v.back();hidden=document.hidden});
say('all','');
return {view,
 /** Whether a program of this chat is kept and works. */
 works:key=>kept.has(key)&&kept.get(key)==null,
 /** With what code its terminal has fallen; undefined when it has not. */
 fell:key=>kept.get(key)??undefined,
 /** Whether the window has already told which terminals there are. */
 get knows(){return heard},
 /** Begins the program of a chat with nobody looking: a terminal out of sight answers its first questions, then the keeper goes on alone. */
 start(key,agent){if(views.has(key))return;const box=el('div','unseen');box.setAttribute('aria-hidden','true');box.inert=true;document.body.append(box);let v=null,late=0;
  const leave=()=>{clearInterval(late);if(views.get(key)==v)v.close();box.remove()},from=Date.now();v=view(box,key,agent,'open',leave);late=setInterval(()=>{if(views.get(key)!=v||kept.has(key)&&Date.now()-from>UNSEEN||Date.now()-from>60000)leave()},500)},
 calm:key=>say('calm',key),
 /** Ends the program of a chat that is being looked at. */
 end:key=>say('end',key),
 heard:f=>told.add(f)};
};
