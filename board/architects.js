// Architects on the board: their plans, the builds over the columns and the chats they have begun. docs/page.md
// The page tells what it has heard (hear) and what the person looks at (draw), what to change is decided here: a piece of a plan is drawn again only when its own words have changed.
// So a card of another chat touches nothing here: not the focus, not the chosen text, not how far a plan is scrolled.
/** box: {plans, builds, panel}, the places on the page. use: what the page knows, act: what it can do; both are written out where the page calls this. */
const ARCHITECTS=(box,use,act)=>{
const {tr,LOC,el,long,find}=use;

// What is known.
let D={leads:[],builds:{rows:[]},now:0},left=new Set,own=new Map,led=new Map,view={};
/** An answer of /api/board. An older service does not name builds, marks or what is left. */
function hear(d){D={leads:d.leads||[],builds:d.builds||{rows:[]},now:d.now};left=new Set((d.left||[]).map(x=>x.id));own=new Map;led=new Map;
 for(const l of D.leads){if(l.session&&!own.has(l.session))own.set(l.session,l);for(const j of l.jobs)if(j.session&&!led.has(j.session))led.set(j.session,l)}}
// An architect and the chats it has begun. While the work is open they are in its plan, afterwards the service remembers them.
const work_of=c=>c.session&&own.get(c.session)||c.kids,kids_of=c=>(work_of(c)?.jobs||[]).filter(j=>j.session),boss_of=c=>c.session&&led.get(c.session)||c.lead,led_by_it=c=>c.architect||!!work_of(c);
// The finished work of a chat that is still open.
const finished=c=>D.leads.find(l=>l.session&&l.session==c.session&&l.stage=='done');
// Every filter counts: a work is seen when its architect or one of its helpers is.
const seen=l=>(!view.project||l.project==view.project)&&(!view.account&&!view.agent||[l,...l.jobs].some(x=>{const c=x.session&&find(x.session);return!!c&&(!view.account||c.account==view.account)&&(!view.agent||c.agent==view.agent)}));

// What it is called.
const model_name=m=>{const g=/^gpt-([\d.]+)-(\w+)$/.exec(m||''),a=/^gemini-(?:[\d.]+-)?(\w+)/.exec(m||'');return g?g[2][0].toUpperCase()+g[2].slice(1)+' '+g[1]:a?'Gemini '+a[1][0].toUpperCase()+a[1].slice(1):m?m[0].toUpperCase()+m.slice(1):''};
const JOB={wait:'·',works:'●',back:'↺',done:'…',asks:'?',stuck:'!',stopped:'!',ok:'✓',hand:'◆',undone:'–',left:'–',bug:'↺'},job_says=j=>({wait:()=>tr('job_wait'),works:()=>tr('job_works')+(j.at?' '+long(j.at,D.now):''),back:()=>tr('job_back',{time:long(j.at||D.now,D.now),n:j.returns,text:j.said}),done:()=>tr(j.checks?'job_checks':'job_done',{time:long(j.checks||j.at,D.now)}),asks:()=>tr('job_asks'),stuck:()=>tr('job_stuck',{text:j.said}),stopped:()=>tr('job_stopped'),ok:()=>tr(j.yours?'job_yours':'job_ok',{text:j.said}),hand:()=>tr('job_hand',{text:j.said}),undone:()=>tr('job_undone',{text:j.said}),left:()=>tr('job_left'),bug:()=>tr('job_bug',{text:j.said})})[j.state]();
// How many jobs came to what. While all goes on, one number is enough.
function lead_sum(jobs){const n=k=>jobs.filter(j=>j.state==k).length,ok=n('ok'),hand=n('hand'),undone=n('undone'),left=n('left'),rest=jobs.length-ok-hand-undone-left;if(!hand&&!undone&&!left)return tr('lead_count',{n:ok,all:jobs.length});
 return[ok&&tr('lead_n_ok',{n:ok}),hand&&(new Intl.PluralRules(LOC).select(hand)=='one'?tr('lead_n_hand_one',{n:hand}):tr('lead_n_hand',{n:hand})),undone&&tr('lead_n_undone',{n:undone}),left&&tr('lead_n_left',{n:left}),rest&&tr('lead_n_rest',{n:rest})].filter(Boolean).join(', ')}
// What an architect does now, in our words. Its questions are read and answered in its own chat.
const lead_now=l=>{const j=l.jobs.find(j=>j.checks),asks=l.stage=='asks';return tr(asks?'lead_asks':j?'lead_checks':l.again?'lead_again':l.split?'lead_splits':l.stage=='waits'?'lead_waits':'lead_works',{title:j?.title})};
// A number of a mark says nothing to the person: its title stands there instead, and leads to the job, to the list of what is left or to its page.
function parts(text,l,own){const all=[];let done=0;for(const m of(text||'').matchAll(/\[([a-z2-9]{5})\]|(?<![\w./-])[a-z2-9]{5}(?![\w/-])/g)){const id=m[1]||m[0],x=l.marks?.[id];if(!x)continue;
  const mine=own&&x.job==own,to=x.job&&!mine&&l.jobs.some(j=>j.id==x.job)?{job:'job-'+l.id+'-'+x.job}:!mine&&left.has(id)?{left:id}:x.link&&!mine&&use.aim(x.link)?{link:use.aim(x.link)}:{};
  all.push(text.slice(done,m.index),{shown:tr('mark_name',{title:x.title}),...to});done=m.index+m[0].length}return[...all,(text||'').slice(done)].filter(x=>x!=='')}
function worded(e,all){for(const x of all){if(typeof x=='string'){e.append(x);continue}let a=x.shown;if(x.link)a=use.link(x.link,x.shown,{});else if(x.job||x.left){const go=()=>x.job?use.goto(document.getElementById(x.job)):act.to_left(x.left);a=el('a','lnk',x.shown);a.tabIndex=0;a.setAttribute('role','button');a.onclick=go;a.onkeydown=e=>{if(e.key=='Enter'||e.key==' '){e.preventDefault();go()}}}e.append(a)}return e}
const named=(e,text,l,own)=>worded(e,parts(text,l,own));

// What a person does.
/** Whether the service has done it; if not, its words are in the toast too. */
async function led_it(l,what,said,more){let bad='';try{await act.call('led',{id:l.id,what,...more});if(said)act.toast(said)}catch(e){act.toast(bad=act.why(e))}await act.load();return bad}
function led_bug(l,j){const P=box.panel,f=el('form','in'),q=el('textarea','inp'),m=el('div','acts'),no=el('button','',tr('cancel')),er=el('p','bad'),k=use.token(),ask=tr(j?'job_bug_ask':'lead_bug_ask');er.hidden=true;er.setAttribute('role','alert');q.required=true;q.maxLength=2000;q.setAttribute('aria-label',ask);no.type='button';no.onclick=()=>P.close();const go=el('button','primary',tr(j?'job_bug_go':'bug_go'));m.append(go,no);f.append(el('h2','',tr('left_broken')+': '+(j||l).title),el('p','',ask),q,er,m);
 f.onsubmit=async e=>{e.preventDefault();if(!q.value.trim())return q.focus();go.disabled=true;const bad=await led_it(l,'bug',j?tr('job_returned',{title:j.title}):'',{text:q.value,key:k,...j&&{job:j.id}});if(!bad)P.close();else{er.textContent=bad;er.hidden=false}go.disabled=false};P.replaceChildren(f);P.showModal();q.focus()}
// What waits for the person is not closed in silence.
function led_close(l,said){const left=l.jobs.filter(j=>j.state=='hand');if(!left.length)return led_it(l,'close',said);const P=box.panel,f=el('form','in'),u=el('ul'),m=el('div','acts'),go=el('button','',tr('lead_unchecked_go')),no=el('button','primary',tr('cancel'));no.type='button';no.onclick=()=>P.close();for(const j of left){const li=el('li','',j.title+': ');named(li,j.said,l,j.id);u.append(li)}
 m.append(no,go);f.append(el('h2','',tr('lead_unchecked_head')),el('p','',tr('lead_unchecked')),u,m);f.onsubmit=async e=>{e.preventDefault();go.disabled=true;await led_it(l,'close',said,{sure:true});P.close()};P.replaceChildren(f);P.showModal();no.focus()}
// The button stays the same one, so after the answer it can be pressed again and has the focus it had.
const once=does=>async e=>{const b=e.currentTarget,held=document.activeElement===b;b.disabled=true;try{await does()}finally{b.disabled=false;if(held&&b.isConnected&&document.activeElement===document.body)b.focus({preventScroll:true})}};
const stop=x=>once(async()=>{try{await act.call('stop',{session:x.session})}catch(e){act.toast(act.why(e))}await act.load()});

// How it is drawn. A piece: {k: its name among its neighbours, t and c: its tag and class, has: attributes, of: what it is drawn from, draw: how, inside: pieces of its own, go: what a press does} or {k, node: made by the page}.
const piece=(k,t,c,x,more)=>({k,t,c,of:x,draw:n=>n.append(x),...more}),group=(k,t,c,inside,more)=>({k,t,c,inside,...more});
function fill(n,of,draw){const was=JSON.stringify(of);if(n.was===was)return;n.was=was;n.replaceChildren();draw(n)}
function fit(into,all){const P=all.filter(Boolean),names=new Set(P.map(p=>p.k)),had=new Map;for(const n of [...into.childNodes])if(names.has(n.k)&&!had.has(n.k))had.set(n.k,n);else n.remove();
 let at=into.firstChild;for(const p of P){let n=had.get(p.k);had.delete(p.k);
  if(p.node){if(!n?.isEqualNode(p.node)){const old=n;n=p.node.cloneNode(true);n.k=p.k;if(old){old.replaceWith(n);if(at===old)at=n}}}
  else{if(!n){n=el(p.t);n.k=p.k}if(n.className!=p.c)n.className=p.c;for(const k in p.has)if(n.getAttribute(k)!==p.has[k])n.setAttribute(k,p.has[k]);if(p.go)n.onclick=p.go;if(p.inside)fit(n,p.inside);else fill(n,p.of,p.draw)}
  if(n===at)at=at.nextSibling;else into.insertBefore(n,at)}}
// The focus stays where it was. When its own piece is gone, it goes to the job or the plan around and never to another button: the next press would do what nobody has asked for.
function steady(into,change){const at=document.activeElement;if(at===into||!into.contains(at))return change();const up=[],nth=[...at.parentNode.querySelectorAll('a')].indexOf(at);for(let n=at;n!==into;n=n.parentNode)up.push(n);change();
 if(document.activeElement===at)return;const near=up.find(n=>into.contains(n)),to=near===at?at:near&&near===up[1]&&nth>=0&&near.querySelectorAll('a')[nth]||up.findLast(n=>n!==at&&into.contains(n)&&n.matches('li'))||up.findLast(n=>n!==at&&into.contains(n)&&n.matches('section'))||into;if(to!==at&&to.tagName!='A'&&!to.hasAttribute('tabindex'))to.tabIndex=-1;to.focus({preventScroll:true})}
const said=(k,t,c,text,l,own)=>{const all=parts(text,l,own);return{k,t,c,of:all,draw:n=>worded(n,all)}};
const button=(k,name,of,go,c='')=>piece(k,'button',c,name,{has:{'aria-label':name+': '+of},go});
// Whose a chat is. The same few accounts stand in all plans, so each is made once for a drawing.
let plates=new Map;
const whose=x=>{const k=x.agent+' '+x.account;if(!plates.has(k))plates.set(k,use.plate({agent:x.agent,email:x.account}));const node=plates.get(k);return node&&{k:'who',node}};
// What a chat does this very minute, one line. A call to Eyebright itself says nothing to the person.
function does_now(session){const c=session&&find(session);if(!c?.works||!c.doing||/^eyebright\b/.test(c.doing[1]))return null;const a=tr('doing')+': ',b=tr('now_'+c.doing[0],{what:c.doing[1]});return{k:'now',t:'span',c:'note does-now',has:{title:a+b},of:[a,b],draw:n=>n.append(el('b','',a),b)}}
const opens=x=>{const c=x.session&&find(x.session);return c&&(()=>act.show(c))};
function job(l,j){const goes=['works','back'].includes(j.state),talk=opens(j),acts=[];
 if(j.state=='hand')acts.push(button('works',tr('job_works_ok'),j.title,once(()=>led_it(l,'works',tr('job_checked',{title:j.title}),{job:j.id}))),button('bug',tr('left_broken'),j.title,()=>led_bug(l,j)));
 if(talk)acts.push(button('open',tr('job_open'),j.title,talk));if(goes)acts.push(button('stop',tr('job_stop'),j.title,stop(j),'quiet'));
 return group(j.id,'li',j.state,[piece('m','span','m',JOB[j.state],{has:{'aria-hidden':'true'}}),
  group('b','div','b',[piece('t','span','t',j.title),said('said','span',['stuck','stopped'].includes(j.state)?'said bad':j.state=='hand'?'note need':'note',job_says(j),l,j.id),goes&&does_now(j.session)]),
  group('w','div','w',j.agent?[whose(j),piece('model','span','note',model_name(j.model))]:[]),group('acts','div','acts',acts)],{has:{id:'job-'+l.id+'-'+j.id,tabindex:'-1'}})}
// An architect and the chats it has begun stand together over the columns: the person reads what goes on and presses only when something is asked.
function plan(l){const bad=l.stage=='stopped',asks=l.stage=='asks',done=l.stage=='done',acts=[],add=(k,name,go,c)=>acts.push(button(k,name,l.title,go,c)),talk=opens(l);
 if(bad)add('again',tr('lead_go_on'),()=>act.again(l),'primary');if(done){add('ok',tr('left_ok'),()=>led_close(l,tr('left_closed',{title:l.title})),l.jobs.some(j=>j.state=='hand')?'':'primary');add('bug',tr('left_broken'),()=>led_bug(l))}
 if(l.split&&l.put)add('left',tr('lead_see'),()=>act.left_of(l.project));if(talk)add('open',tr('lead_open'),talk,asks?'primary':'');if(l.stage=='works'||l.busy||l.jobs.some(j=>['works','back'].includes(j.state)))add('stop',tr('lead_stop'),()=>led_it(l,'stop',tr('lead_halted')),'quiet');if(bad||asks)add('close',tr('lead_close'),()=>led_close(l,tr('lead_closed',{title:l.title})),'quiet');
 return group(l.id,'section','lead'+(view.open&&view.open==l.session?' on':''),[
  group('top','div','top',[piece('h','h2','',l.title),piece('n','span','n',l.project+' · '+(l.split?tr('lead_put',{n:l.put}):l.jobs.length?lead_sum(l.jobs):tr('lead_plans')))]),
  group('by','div','by',[whose(l),piece('role','span','',[tr('lead_role'),model_name(l.model)].filter(Boolean).join(' · '))]),
  said('says','p','says'+(bad?' warn':asks?' ask':''),['works','waits','asks'].includes(l.stage)?lead_now(l):bad?[tr('lead_stopped'),l.text].filter(Boolean).join(' '):l.text,l),
  l.stage=='works'&&does_now(l.session),l.before&&said('before','p','note',tr('lead_before',{text:l.before}),l),l.hand&&done&&said('hand','p','says',tr('lead_hand',{text:l.hand}),l),
  l.letters&&!l.asleep&&piece('letter','p','says',tr('lead_letter')),l.asleep&&piece('asleep','p','says warn',tr('lead_asleep',{why:tr(l.asleep.code,l.asleep.given)})),
  group('acts','div','acts',acts),l.jobs.length&&group('jobs','ul','jobs',l.jobs.map(j=>job(l,j)))],{has:{'data-s':l.session||''}})}
// The builds that Eyebright waits for instead of the chats.
function builds(){const R=D.builds.rows.filter(x=>!view.project||x.shown==view.project),H=box.builds,n=(...k)=>R.filter(x=>k.includes(x.kind)).length,goes=n('goes'),bad=n('call','fix'),s=H.firstChild,sum=[tr('builds_head',{n:R.length}),goes&&['goes',tr('builds_goes',{n:goes})],bad&&['call',tr('builds_bad',{n:bad})]].filter(Boolean);if(H.hidden!=!R.length)H.hidden=!R.length;if(H.open!=!D.builds.folded)H.open=!D.builds.folded;
 fill(s,sum,()=>s.append(sum[0],...sum.slice(1).map(([c,t])=>el('span',c,t))));s.onclick=e=>{e.preventDefault();const folded=H.open;H.open=!folded;D.builds.folded=folded;act.call('builds',{folded}).catch(()=>{})};
 steady(H.lastChild,()=>fit(H.lastChild,R.map(x=>{const go=opens(x),[say,...rest]=use.built(x);return group(x.id,'div',x.kind,[go?piece('chat','button','quiet',x.shown,{has:{'data-k':x.id},go}):piece('name','strong','',x.shown),piece('say','b','',say),...rest.map((t,i)=>piece('t'+i,'span','',t)),x.url&&{k:'url',node:use.link({web:x.url},tr('build_open'),{})}])})))}
/** now: {project, account, agent} the chosen filters, open: the session beside the board. */
function draw(now){view=now;plates=new Map;builds();steady(box.plans,()=>fit(box.plans,D.leads.filter(seen).map(plan)))}
/** Another chat is opened beside the board. */
function mark(open){view.open=open;for(const b of box.plans.children){const on=!!open&&b.dataset.s==open;if(b.classList.contains('on')!=on)b.classList.toggle('on',on)}}

// On the card of a chat and over its conversation.
const chats_n=n=>{const k=new Intl.PluralRules(LOC).select(n);return k=='one'?tr('lead_chats_one',{n}):k=='few'?tr('lead_chats_few',{n}):tr('lead_chats_many',{n})},role=c=>el('span','role',kids_of(c).length?tr('lead_role')+' · '+chats_n(kids_of(c).length):tr('lead_role'));
function helps(c,reach){const l=boss_of(c),s=el('span','helps',tr('lead_helps')+' '),a=el('a','lnk',l.title);if(reach){a.tabIndex=0;a.setAttribute('role','button')}a.onclick=e=>{e.stopPropagation();act.reveal(l.session)};a.onkeydown=e=>{if(e.key=='Enter'||e.key==' '){e.preventDefault();a.click()}};s.append(a);return s}
function kids(c,H){const l=work_of(c),J=kids_of(c),d=el('details','kids'),u=el('ul'),was=H.querySelector('.kids');d.open=was?was.open:true;d.append(el('summary','',tr('lead_kids',{n:J.length})),u);
 for(const j of J){const li=el('li',['stuck','stopped'].includes(j.state)?'off':''),b=el('button'),m=el('span','m',JOB[j.state]);m.setAttribute('aria-hidden','true');b.append(m,el('span','',j.title),el('small','',use.name(j)+' · '+named(el('span'),job_says(j),l,j.id).textContent));b.title=tr('lead_kid_show');b.onclick=()=>act.reveal(j.session);li.append(b);u.append(li)}
 const y=was?.querySelector('ul').scrollTop;if(y)requestAnimationFrame(()=>u.scrollTop=y);return d}

return {hear,draw,mark,led_by_it,boss_of,kids_of,finished,led_close,role,helps,kids,/** For the tests. */words:{JOB,job_says,lead_sum,named}};
};
