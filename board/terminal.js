// The terminal of a chat, drawn by xterm.js. Only the window of the program has one: it runs the terminal, and this page passes what is drawn and what is typed.
// A page in a browser has nobody to ask, so there is no terminal in it.
const TERMINALS=(HOST,tr)=>{
const COLS=80,FONTS=[14,13,12],FACE='"Cascadia Mono",Consolas,"Courier New",monospace';
// Dark in both themes of the board: agents choose their colors for a dark screen.
const COLORS={background:'#151413',foreground:'#E9E5E0',cursor:'#E9E5E0',cursorAccent:'#151413',selectionBackground:'#5B5550',black:'#151413',brightBlack:'#8F8983',red:'#FF6B6B',brightRed:'#FF9B9B',green:'#1FE0AC',brightGreen:'#6DF0CB',yellow:'#FFB83D',brightYellow:'#FFD07A',blue:'#7FA6FF',brightBlue:'#A9C3FF',magenta:'#E48FD0',brightMagenta:'#F3B6E4',cyan:'#5FD6DC',brightCyan:'#98E8EC',white:'#D5CFC8',brightWhite:'#FFFFFF'};
const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e};
const UNSEEN=8000;       // milliseconds: by then a program has asked its terminal all it wants to know
const QUIET=250,LITTLE=2000,PATIENCE=3000;       // a program that has said less than so many bytes in so many milliseconds has drawn its page; one that never stops is shown anyway
const LOADS={codex:'Resuming session…'},LOADING=30000,AFTER=1500;       // the line that stands on the screen while the agent silently reads its log; the conversation comes up to half a second after it is gone, and a short one or a question is not waited for longer
const TRUSTS=/do you trust|trust (the contents of )?this (folder|directory|project|workspace)/i,ELSEWHERE=/\ball \d+\s+needs you \d+/i;
const views=new Map(),told=new Set();
let kept=new Map(),ready=null,heard=false;
const say=(term,key,more)=>HOST.postMessage({term,key,...more});
const load=()=>ready??=new Promise((yes,no)=>{const s=el('script'),l=el('link');l.rel='stylesheet';l.href='/xterm.css';s.src='/xterm.js';s.onload=yes;s.onerror=()=>{ready=null;no()};document.head.append(l,s)});
const bytes=text=>Uint8Array.from(atob(text),c=>c.charCodeAt(0));

HOST.addEventListener('message',e=>{const d=e.data;if(!d||typeof d!='object'||!d.term)return;
 if(d.term=='all'){heard=true;kept=new Map(d.all.map(x=>[x.key,x.code]));for(const f of told)f();return}
 const v=views.get(d.key);if(!v)return;if(d.term=='said')v.said(bytes(d.data));else if(d.term=='sized')v.sized(d.cols,d.rows);else if(d.term=='live')v.live();else if(d.term=='state')v.state(d);else if(d.term=='paths')v.paths(d.text)});

// An arrow to the left at the very beginning of the empty line of Claude and of Codex leads to the list of all its chats: the terminal of one chat would show another.
const PROMPT={claude:'❯',codex:'›'};
function first(x,agent){if(!PROMPT[agent])return false;const b=x.buffer.active,line=n=>b.getLine(b.baseY+n)?.translateToString(true)||'';return b.cursorX<=2&&line(b.cursorY).startsWith(PROMPT[agent])&&line(b.cursorY-1).startsWith('──')}

// Agents ask for the whole mouse, and xterm.js then gives them every movement and forgets what is chosen, also each time they ask again, as Claude does every few seconds.
// So a drag chooses text here, as if with Shift, and a double click a word; a click without a drag and the wheel are for the agent. While something is chosen, the agent does not hear the mouse pass by, and what it asks about the mouse waits.
const MOUSE=new Set([9,1000,1001,1002,1003,1005,1006,1015,1016]),FAR=4;
function choosing(x,screen){
 let down=null,drags=false;const later=new Set(),end=new AbortController(),on=(where,what,f)=>where.addEventListener(what,f,{capture:true,signal:end.signal});
 const taken=()=>x.modes.mouseTrackingMode!='none',chosen=()=>drags||x.hasSelection();
 const press=(e,choose)=>{down=null;drags=choose;e.target.dispatchEvent(new MouseEvent('mousedown',{bubbles:true,cancelable:true,view:window,detail:e.detail,clientX:e.clientX,clientY:e.clientY,screenX:e.screenX,screenY:e.screenY,button:0,buttons:1,ctrlKey:e.ctrlKey,altKey:e.altKey,shiftKey:choose}))};
 const free=()=>{if(chosen()||!later.size)return;const all=[...later].join('');later.clear();x.write(all)},done=()=>setTimeout(()=>{drags=false;free()});
 for(const final of 'hl')x.parser.registerCsiHandler({prefix:'?',final},asked=>{if(!chosen()||!asked.every(n=>MOUSE.has(n)))return false;const all='\x1b[?'+asked.join(';')+final;later.delete(all);later.add(all);return true});
 x.onSelectionChange(free);
 on(screen,'mousedown',e=>{if(!e.isTrusted||!taken())return;if(e.button==2)return e.stopPropagation();        // its menu has Copy and Paste
  if(e.button)return;if(e.shiftKey){drags=true;return}e.preventDefault();e.stopPropagation();x.focus();if(e.detail>1)press(e,true);else down=e});
 on(document,'mousemove',e=>{if(!e.buttons){down=null;if(drags)done()}
  if(down){if(Math.hypot(e.clientX-down.clientX,e.clientY-down.clientY)<FAR)return e.stopPropagation();press(down,true)}
  else if(!e.buttons&&taken()&&x.hasSelection()&&screen.contains(e.target))e.stopPropagation()});
 on(document,'mouseup',e=>{if(e.button)return;if(down)press(down,false);if(drags)done()});
 return ()=>end.abort()}

/** agent: whose chat it is; how: open starts what is not there, look only looks at a chat in the background, join at one that is kept; over: called when there is nothing to look at any more, with why when it was refused;
 * entered: called when the person has pressed Enter there; linux: its program works in a Linux; brief: it is there for one question, so any end is just the end. */
function view(box,key,agent,how,over,entered,linux,brief){
 let x=null,fit=null,gone=false,mouse=null,state='opens',size='',later=0,live=false,seen=false,lid=0,came=0,undrawn=0,drawn=0,slow=0;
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
  x=new Terminal({fontFamily:FACE,fontSize:FONTS[0],theme:COLORS,cursorBlink:!matchMedia('(prefers-reduced-motion:reduce)').matches,scrollback:5000,minimumContrastRatio:4.5,allowProposedApi:true,linkHandler:{activate:(e,to)=>{if(!x.hasSelection())window.open(to)}}});
  fit=new FitAddon.FitAddon();x.loadAddon(fit);x.loadAddon(new Unicode11Addon.Unicode11Addon());x.unicode.activeVersion='11';x.open(screen);x.textarea.setAttribute('aria-label',tr('term_what'));
  x.onData(text=>{if(state!='works'||!live)return;say('type',key,{text});if(text.includes('\r'))entered?.()});
  x.attachCustomKeyEventHandler(e=>{const ctrl=e.ctrlKey&&!e.altKey&&!e.metaKey;
   if(ctrl&&e.keyCode==86)return false;                              // the browser pastes, as text
   if(ctrl&&e.keyCode==67&&(e.shiftKey||x.hasSelection())){if(e.shiftKey&&e.type=='keydown')document.execCommand('copy');return false}            // and copies what is chosen
   if(e.key=='Enter'&&e.shiftKey&&!ctrl){if(e.type=='keydown'&&state=='works')say('type',key,{text:'\n'});e.preventDefault();return false}        // a new line, not the end of the message
   if(e.key=='ArrowLeft'&&!e.shiftKey&&!ctrl&&!e.altKey&&first(x,agent)){e.preventDefault();return false}
   return true});
  screen.addEventListener('copy',()=>{if(x.hasSelection())setTimeout(()=>x.clearSelection())},true);        // copied once: the next Ctrl+C is for the agent
  // A picture is taken by the agent itself from the clipboard, by a key of its own: Claude in Windows leaves Ctrl+V to the terminal. The browser calls a picture without a file image.png.
  screen.addEventListener('paste',e=>{const d=e.clipboardData,files=[...d?.files||[]];if(!files.length||d.getData('text/plain'))return;e.preventDefault();e.stopPropagation();if(files.length>1||files[0].name!='image.png')give(files);else if(state=='works'&&live)say('type',key,{text:agent=='claude'&&!linux?'\x1bv':'\x16'})},true);
  const carried=e=>e.dataTransfer?.types.includes('Files');
  screen.addEventListener('dragover',e=>{if(carried(e)){e.preventDefault();e.dataTransfer.dropEffect=state=='works'?'copy':'none'}});
  screen.addEventListener('drop',e=>{if(carried(e)){e.preventDefault();give([...e.dataTransfer.files])}});
  mouse=choosing(x,screen);eye.observe(screen)}
 // The page does not know where a file lies, only the window does: it answers with the paths.
 function give(files){if(state=='works'&&live&&files.length)HOST.postMessageWithAdditionalObjects({term:'files',key,linux:!!linux},files)}
 // A person who opens a chat wants its last page, not all of it played again. So it is drawn out of sight until the program has had its say:
 // the past comes from the keeper, and after it Claude may print the whole conversation itself, at its start or for another width.
 // Transparent and not hidden, or it could not take the focus.
 function shut(){live=seen=false;clearInterval(lid);screen.classList.toggle('past',true)}
 function show(){seen=true;clearInterval(lid);screen.classList.toggle('past',false);x.scrollToBottom();if(state=='works')wait.hidden=true}
 function settled(){clearInterval(lid);came=0;let from=0,loaded=0,after=0;const began=Date.now();
  // A large piece counts when it comes and when it is drawn: only then the keeper sends the next one.
  lid=setInterval(()=>{const much=came,now=Date.now();came=0;if(state!='works'||!written())return;
   if(now-began<LOADING&&loads()){loaded=now;after=0;return}
   from||=now;after+=much;if(much<LITTLE&&!undrawn&&(!loaded||after>=LITTLE||now-loaded>=AFTER)||now-from>=PATIENCE)show()},QUIET)}
 // A program in a Linux is silent for seconds: till its first word the page says that the terminal opens.
 function written(){const b=x?.buffer.active;if(b)for(let i=0;i<b.length;i++)if(b.getLine(i).translateToString(true).trim())return true;return false}
 function loads(){const b=x?.buffer.active,line=LOADS[agent];if(b&&line)for(let i=b.baseY;i<b.length;i++)if(b.getLine(i)?.translateToString(true).trim()==line)return true;return false}
 // Whether the program asks on its screen about trust in the folder. Each of them says it in its own words.
 function shown(){const b=x?.buffer.active;let all='';if(b)for(let i=b.baseY;i<b.baseY+x.rows;i++)all+=(b.getLine(i)?.translateToString(true).trim()||'')+' ';return all}
 const asks=()=>TRUSTS.test(shown());
 // After a refusal Codex does not end: it goes to the list of its chats, and ours never begins.
 const refused=()=>{const all=shown();return !TRUSTS.test(all)&&ELSEWHERE.test(all)};
 function tell(){if(drawn&&!gone)say('ack',key,{bytes:drawn});drawn=0}
 const api={key,get state(){return state},asks,refused,/** Its screen can be read. */get drawn(){return state=='works'&&seen&&written()},
  // The program waits when the page is far behind, so it hears how much is drawn, but not of every letter.
  said(data){came+=data.length;undrawn+=data.length;x?.write(data,()=>{undrawn-=data.length;if(data.length>=LITTLE)came+=data.length;drawn+=data.length;clearTimeout(slow);drawn>=5000?tell():slow=setTimeout(tell,50)})},
  // What was said before this window came is drawn in the sizes it was said for. The questions of the past have been answered long ago: a new answer would be typed into the program.
  sized(cols,rows){x?.write('',()=>{if(!live&&!gone)x.resize(cols,rows)})},
  live(){x?.write('',()=>{if(gone)return;live=true;size='';settle();settled()})},
  state(d){if(d.state=='lost'){how='join';return void open()}state=d.state;wait.hidden=state!='works'||seen;if(state=='works'){if(how=='open')how='look';if(x&&d.windows)x.options.windowsPty={backend:'conpty',buildNumber:d.windows};size='';settle();if(box.contains(document.activeElement)||api.wants)x.focus();api.wants=false}
   else if(state=='refused')over(d.why);
   else if(state=='ended'){if(!d.code||brief)return over();live=true;show();words.textContent=tr('term_ended',{code:d.code})+' '+tr('term_ended_more');stop.hidden=false;x.options.cursorBlink=false}},
  paths(text){if(state!='works'||!live)return;x.paste(text);x.focus()},
  focus(){api.wants=state=='opens';x?.focus()},
  /** The window was hidden: the program looked away meanwhile. */
  back(){if(state=='ended')return;if(kept.has(key))how='join';open()},
  close(){gone=true;clearTimeout(later);clearInterval(lid);eye.disconnect();mouse?.();if(views.get(key)==api){views.delete(key);say('leave',key)}x?.dispose();box.replaceChildren()}};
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
 /** Begins the program of a chat with nobody looking: a terminal out of sight answers its first questions, then the keeper goes on alone. trust: called when it asks about the folder. */
 start(key,agent,trust){if(views.has(key))return;const box=el('div','unseen');box.setAttribute('aria-hidden','true');box.inert=true;document.body.append(box);let v=null,late=0;
  const leave=()=>{clearInterval(late);if(views.get(key)==v)v.close();box.remove()},from=Date.now();v=view(box,key,agent,'open',leave);late=setInterval(()=>{if(views.get(key)==v&&v.asks()){leave();return trust?.()}if(views.get(key)!=v||kept.has(key)&&Date.now()-from>UNSEEN||Date.now()-from>60000)leave()},500)},
 calm:key=>say('calm',key),
 /** Ends the program of a chat that is being looked at. */
 end:key=>say('end',key),
 heard:f=>told.add(f)};
};
