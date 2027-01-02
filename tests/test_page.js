// Runs in the page itself, see tests/test_page.py and scripts/pages.py. Returns {what was looked at: whether it is so}.
const {asked:ASKED,no:NO,broken:BROKEN,answer:ANSWER}=STAND,said={},is=(name,a,b=true)=>{said[name]=JSON.stringify(a)===JSON.stringify(b)||['is',a,'not',b]},box=$('#leads'),texts=e=>e?.textContent,
 button=(at,name)=>[...at.querySelectorAll('button')].find(b=>b.textContent==tr(name)),row=(l,j)=>document.getElementById(`job-${l.id}-${j.id}`),
 // What has changed in the plans and the builds meanwhile.
 during=async does=>{const all=[],o=new MutationObserver(l=>all.push(...l));for(const q of ['#leads','#builds'])o.observe($(q),{childList:true,subtree:true,attributes:true,characterData:true});await does();await wait(0);all.push(...o.takeRecords());o.disconnect();return all},
 other=()=>ANSWER.cards.filter(c=>!ANSWER.leads.some(l=>l.session==c.session||l.jobs.some(j=>j.session==c.session))).at(-1),
 chosen=e=>{const r=document.createRange();r.selectNodeContents(e);getSelection().removeAllRanges();getSelection().addRange(r);return String(getSelection())},
 posts=p=>ASKED.filter(([k])=>k==p).map(x=>x[1]);
// Another chat has changed: its words, its column, a new one has come.
const news=async n=>{const c=other();c.title='Another title '+n;c.note='Another note '+n;c.fresh=!c.fresh;c.col=n%2?'stuck':'ok';if(n==2)ANSWER.cards.push({...c,id:'born',session:'born-chat',title:'A new chat'});await load()};

if(PART=='others'){
 const nodes=[...box.querySelectorAll('*')],long_=box.querySelector('.says'),l=ANSWER.leads[0];is('plans',box.children.length,ANSWER.leads.length);
 // The focus and the chosen words are in a plan.
 const b=box.querySelector('button');b.focus();const words=chosen(box.querySelector('.jobs .t'));box.style.height='60px';box.style.overflow='auto';box.scrollTop=40;
 let all=await during(async()=>{for(let n=0;n<3;n++)await news(n)});
 is('nothing is touched',all.length,0);is('the same nodes',[...box.querySelectorAll('*')].every((n,i)=>n===nodes[i]));is('focus',document.activeElement===b);is('chosen words',String(getSelection()),words);is('scrolled',box.scrollTop,40);
 is('the board knows',[...document.querySelectorAll('#board .card')].some(b=>b.textContent.includes('A new chat')));
 // A chat is open beside the board with a letter that is not sent, and a dialog of a plan is filled in.
 const c=D.cards.find(c=>c.session==ANSWER.leads[1].session);c.reply=ANSWER.cards.find(x=>x.session==c.session).reply={how:'closed'};show(c);await wait(50);
 is('the plan of the open chat is marked',box.children[1].classList.contains('on')&&!box.children[0].classList.contains('on'));
 const letter=$('#feed textarea');letter.value='My draft';letter.focus();letter.setSelectionRange(3,5);
 all=await during(async()=>{for(let n=3;n<6;n++)await news(n)});
 is('nothing is touched beside a chat',all.length,0);is('draft',[letter.isConnected,letter.value,letter.selectionStart,letter.selectionEnd,document.activeElement===letter],[true,'My draft',3,5,true]);
 const mine=ANSWER.leads[0];mine.stage='done';await load();button(box.children[0],'left_broken').click();const q=$('#panel textarea');q.value='It leaks';q.setSelectionRange(1,2);
 all=await during(async()=>{for(let n=6;n<9;n++)await news(n)});
 is('nothing is touched under a dialog',all.length,0);is('the words in the dialog',[q.isConnected,q.value,q.selectionStart,document.activeElement===q],[true,'It leaks',1,true]);$('#panel').close();
 // The clock goes on: only the words about time change.
 ANSWER.leads[0].jobs[1].state='works';ANSWER.leads[0].jobs[1].at=ANSWER.now-600;await load();all=await during(async()=>{ANSWER.now+=120;drawn=0;await load()});
 is('the time goes on',texts(row(l,ANSWER.leads[0].jobs[1]).querySelector('.note')),tr('job_works')+' '+tr('minutes',{n:12}));is('only the words about time',all.every(m=>m.type=='childList'&&m.target.matches('span.note,b')&&!m.target.closest('.acts')));is('and there are some',all.length>0)}

if(PART=='news'){
 const l=ANSWER.leads[0],j=l.jobs[1],li=row(l,j),others=[...box.querySelectorAll('.jobs li')].filter(x=>x!==li),before=others.map(x=>x.innerHTML),sum=texts(box.querySelector('.top .n'));
 const held=others[0].querySelector('button')||others[0];held.focus();
 j.state='ok';j.said='It is wet';
 const all=await during(load);is('the same row',row(l,j)===li);is('its words',texts(li.querySelector('.note')),tr('job_ok',{text:'It is wet'}));is('its sign',texts(li.querySelector('.m')),'✓');is('its class',li.className,'ok');is('the sum is new',texts(box.querySelector('.top .n'))!=sum);
 is('other rows are not touched',all.every(m=>!others.some(x=>x.contains(m.target)))&&others.every((x,i)=>x.isConnected&&x.innerHTML==before[i]));is('focus',document.activeElement===held);
 // A button goes away under the focus: it must not jump to another button.
 j.state='hand';j.said='Look at it';await load();button(row(l,j),'job_works_ok').focus();j.state='ok';await load();is('the focus goes to the row',document.activeElement===row(l,j));
 l.stage='done';await load();const ok=button(box.children[0],'left_ok');ok.focus();l.stage='stopped';await load();is('the focus goes to the plan',document.activeElement===box.children[0]);l.stage='waits';
 // A new job in the middle, one is gone, and a new work above.
 const rows=[...box.children[0].querySelectorAll('li')],old=box.children[0];rows[3].focus();chosen(rows[3].querySelector('.t'));const words=String(getSelection());l.jobs.splice(1,1,{...j,id:'9',title:'A new bed',session:null});await load();
 is('jobs in order',[...box.children[0].querySelectorAll('.t')].map(texts),l.jobs.map(j=>j.title));is('the other jobs stay',[0,2,3].every(i=>box.children[0].querySelectorAll('li')[i]===rows[i])&&!rows[1].isConnected);is('focus in the row',document.activeElement===rows[3]);is('chosen words',String(getSelection()),words);
 ANSWER.leads.unshift({...structuredClone(l),id:'fresh',title:'A new garden',jobs:[],session:null});await load();is('a new plan is above',[texts(box.querySelector('h2')),box.children[1]===old,document.activeElement===rows[3]],['A new garden',true,true]);
 ANSWER.leads.shift();await load();is('and goes away',[box.children[0]===old,box.children.length],[true,3]);
 ANSWER.leads.reverse();await load();is('another order',[...box.children].map(s=>texts(s.querySelector('h2'))),ANSWER.leads.map(l=>l.title));is('the focus stays in a plan that has moved',document.activeElement===rows[3]);ANSWER.leads.reverse();await load();
 // The name of an account stands in the plans too.
 const mail=ANSWER.leads[0].account;ANSWER.limits=[{key:'k',service:'claude',account:mail.split('@')[0],email:mail,name:'My garden',group:null,at:ANSWER.now,windows:[]}];await load();is('a new name of an account',[...box.querySelectorAll('.plate')].every(p=>p.textContent.startsWith('My garden')));
 // What a chat does this minute.
 const c=ANSWER.cards.find(c=>c.session==l.jobs[2].session);if(c){l.jobs[2].state='works';c.works=true;c.doing=['run','tests'];await load();is('what it does',texts(row(l,l.jobs[2]).querySelector('.does-now')),tr('doing')+': '+tr('now_run',{what:'tests'}));c.doing=['run','eyebright state'];await load();is('a call to Eyebright is not told',row(l,l.jobs[2]).querySelector('.does-now'),null)}
 ANSWER.leads=[];await load();is('no plans',box.children.length,0);ANSWER.leads=null;ANSWER.builds=null;await load();is('an answer without them',[box.children.length,$('#builds').hidden],[0,true])}

if(PART=='states'){
 const l=ANSWER.leads[0],js=l.jobs,sample=structuredClone(js[0]);
 for(const stage of ['works','waits','asks','stopped','done'])for(const how of [{},{split:true,put:2,jobs:[]},{jobs:[]}]){Object.assign(l,{stage,split:false,put:0,jobs:js},how);await load();const s=box.children[0],has=k=>!!button(s,k);
  is(stage+JSON.stringify(Object.keys(how)),[has('lead_go_on'),has('left_ok'),has('left_broken'),has('lead_see'),has('lead_close'),!!s.querySelector('ul.jobs')],[stage=='stopped',stage=='done',stage=='done',!!how.split,['stopped','asks'].includes(stage),!how.jobs])}
 const states=['wait','works','back','done','asks','stuck','stopped','ok','hand','undone','left','bug'];Object.assign(l,{stage:'waits',split:false,put:0,jobs:states.map((state,i)=>({...sample,id:'s'+i,state,said:'words '+i,title:'Bed '+i,returns:1}))});await load();
 is('every state',[...box.children[0].querySelectorAll('li')].map(x=>[x.className,texts(x.querySelector('.m')),!!x.querySelector('.b').children[1].textContent]),states.map(s=>[s,PLANS.words.JOB[s],true]));
 Object.assign(l,{stage:'done',text:'See abcde and fghjk, [mnpqr]',hand:'To look at',before:'It was so',letters:1,marks:{abcde:{title:'First',job:'s1'},fghjk:{title:'Second',job:null,link:'https://example.com/a'},mnpqr:{title:'Third',job:null}}});ANSWER.left=[{id:'mnpqr',project:l.project,kind:'a',title:'Third',at:ANSWER.now-500,agent:'claude',email:l.account}];await load();
 const p=box.querySelector('.says'),a=[...p.querySelectorAll('a')];is('names of marks',texts(p),`See ${tr('mark_name',{title:'First'})} and ${tr('mark_name',{title:'Second'})}, `+tr('mark_name',{title:'Third'}));is('a page of a mark',a[1].href,'https://example.com/a');
 a[0].focus();a[0].dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));is('a mark leads to its job',document.activeElement?.id,`job-${l.id}-s1`);
 // The words are new, the same link in them keeps the focus.
 a[2].focus();l.text+='.';await load();is('focus on a link',[document.activeElement.textContent,document.activeElement!==a[2]],[tr('mark_name',{title:'Third'}),true]);document.activeElement.click();is('a mark leads to what is left',[$('#left').hidden,document.activeElement.id],[false,'pick-mnpqr']);tab('now');fp='';
 is('lines of a plan',[...box.children[0].children].map(x=>x.tagName+'.'+x.className),['DIV.top','DIV.by','P.says','P.note','P.says','P.says','DIV.acts','UL.jobs']);
 l.asleep={code:'board.lead_gone',given:{}};l.letters=0;await load();is('why it sleeps',!!box.children[0].querySelector('.says.warn'))}

if(PART=='presses'){
 const l=ANSWER.leads[0],j=l.jobs[1],s=()=>box.children[0],press=async(at,name)=>{button(at,name).click();await wait(30)};
 j.state='works';await load();const stops=button(row(l,j),'job_stop');stops.focus();NO.stop=[400,{error:'It cannot be stopped',code:'x'}];await press(row(l,j),'job_stop');
 is('a refusal is told',texts($('#toast')),'It cannot be stopped');is('and the button can be pressed again',[button(row(l,j),'job_stop')===stops,stops.disabled,document.activeElement===stops],[true,false,true]);delete NO.stop;await press(row(l,j),'job_stop');is('stop of a helper',posts('stop'),[{session:j.session},{session:j.session}]);
 await press(s(),'lead_stop');is('stop of an architect',posts('led').at(-1),{id:l.id,what:'stop'});
 j.state='hand';j.said='Look';await load();await press(row(l,j),'job_works_ok');is('it works',posts('led').at(-1),{id:l.id,what:'works',job:j.id});
 await press(row(l,j),'left_broken');$('#panel textarea').value='It leaks';NO.led=[400,{error:'Not now',code:'x'}];$('#panel form').requestSubmit();await wait(50);is('a refused word stays',[$('#panel').open,texts($('#panel .bad')),$('#panel textarea').value],[true,'Not now','It leaks']);
 delete NO.led;$('#panel form').requestSubmit();await wait(50);const bugs=posts('led').slice(-2);is('a bug',[bugs[1].what,bugs[1].text,bugs[1].job,bugs[0].key==bugs[1].key,$('#panel').open],['bug','It leaks',j.id,true,false]);
 l.stage='done';await load();const n=ASKED.length;await press(s(),'left_ok');is('what waits is asked about',[$('#panel').open,ASKED.length-n,texts($('#panel li'))],[true,0,j.title+': Look']);$('#panel form').requestSubmit();await wait(50);is('and closed',[posts('led').at(-1),$('#panel').open],[{id:l.id,what:'close',sure:true},false]);
 // The same from the chat of the architect.
 const c=D.cards.find(c=>c.session==l.session);is('the work of its chat',finished(c)?.id,l.id);
 l.stage='stopped';await load();await press(s(),'lead_go_on');is('goes on',[$('#task').open,$('#task').classList.contains('again'),batch.again.id],[true,true,l.id]);$('#task').close();
 Object.assign(l,{split:true,put:2});await load();await press(s(),'lead_see');is('what is left',[$('#left').hidden,fp],[false,l.project]);tab('now');fp='';Object.assign(l,{split:false,put:0});draw();
 await press(row(l,j),'job_open');is('its chat',beside.cur?.session,j.session);is('its helpers and its architect',boss_of(beside.cur).id,l.id);hide();
 await press(s(),'lead_open');is('the chat of the architect',[beside.cur?.session,s().classList.contains('on'),$('#feed .kids')?.querySelectorAll('li').length],[l.session,true,kids_of(c).length]);hide();is('not marked any more',s().classList.contains('on'),false);
 // The filters.
 is('filters',[['garden-0','',''],['garden-1','',''],['','nobody@example.com',''],['','','codex']].map(f=>{[fp,fa,fg]=f;draw();return[box.children.length>0,$('#builds').hidden]}),[[true,true],[false,true],[false,false],[false,false]]);fp=fa=fg='';draw();
 // The builds.
 const B=$('#builds'),rows=B.lastChild.children;is('builds',[B.hidden,B.open,rows.length,rows[0].className,rows[1].className,texts(B.firstChild).length>0],[false,true,2,'goes','call',true]);B.firstChild.click();await wait(10);is('folded',[B.open,posts('builds')],[false,[{folded:true}]]);
 ANSWER.builds.folded=true;const first=rows[0];ANSWER.builds.rows[1].title='Roses 2';await load();is('a build of its own',[rows[0]===first,rows[1].textContent.includes('Roses 2')]  ,[true,true]);rows[0].querySelector('button').click();is('the chat of a build',beside.cur?.session,ANSWER.builds.rows[0].session)}

if(PART=='terminal'){
 const c=ANSWER.cards.find(c=>c.session==ANSWER.leads[0].session),k=c.session;Object.assign(c,{job:'j1',live:true});
 const give=data=>HOST.heard.forEach(f=>f({data}));give({term:'all',all:[{key:k,code:null}]});await load();show(D.cards.find(x=>x.session==k));for(let i=0;i<100&&!$('#feed .xterm textarea');i++)await wait(50);
 const to={term:'x',key:k},write=text=>give({...to,term:'said',data:btoa(text)});give({...to,term:'state',state:'works'});give({...to,term:'live'});write('Made-up words of a program\r\n> half a line');await wait(600);
 const screen=$('#feed .xterm'),input=screen?.querySelector('textarea');is('a terminal',!!input);input.focus();const n=HOST.told.length,all=await during(async()=>{for(let n=0;n<4;n++)await news(n)});
 is('plans are not touched',all.map(m=>[m.type,m.target.className,m.attributeName,m.target.textContent.slice(0,80)]),[]);is('the same terminal',[$('#feed .xterm')===screen,document.activeElement===input,HOST.told.slice(n).filter(x=>['leave','open','join','look'].includes(x.term)).length],[true,true,0]);
 // The news of its own plan leave it alone too.
 ANSWER.leads[0].jobs[1].state='ok';ANSWER.leads[0].jobs[1].said='Wet';await load();is('nor by its own plan',[$('#feed .xterm')===screen,document.activeElement===input,texts(row(ANSWER.leads[0],ANSWER.leads[0].jobs[1]).querySelector('.note'))],[true,true,tr('job_ok',{text:'Wet'})])}
if(BROKEN.length)said.broken=BROKEN;
return said;
