"""The plans of architects before and after: whether the page looks the same, and what a card of another chat costs. docs/page.md

python -X utf8 scripts/plans.py                      the look and the cost against origin/main, about a minute
python -X utf8 scripts/plans.py look --before v1.31.2-build.0056
    --out results.json

The chats are made up. The page is the real one, in Edge without a window; the answers are of the real service, today's and two released ones.
"""
import argparse
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "scripts" / "core")]
import pages  # noqa: E402
import world  # noqa: E402

# Everything a plan can look like, one after another; {step: what stands in the page}.
LOOK = """
const A=STAND.answer,out={},
 // A piece that stays gets its attributes in another order than a new one, and an empty class is no class.
 flat=n=>n.nodeType==3?n.data:`<${n.tagName} ${[...n.attributes].filter(a=>a.name!='class'||a.value).map(a=>a.name+'='+a.value).sort().join(' ')}${n.hidden?' hidden':''}${n.disabled?' disabled':''}>${[...n.childNodes].map(flat).join('')}</>`,
 keep=name=>{out[name]=['#leads','#builds','#board'].map(q=>flat($(q)))},step=async name=>{await load();keep(name)};
const l=A.leads[0],js=l.jobs,one=structuredClone(js[0]),states=['wait','works','back','done','asks','stuck','stopped','ok','hand','undone','left','bug'];await step('as it came');
for(const stage of ['works','waits','asks','stopped','done'])for(const how of [{},{split:true,put:2,jobs:[]},{jobs:[]},{again:true},{busy:true}]){Object.assign(l,{stage,split:false,put:0,jobs:js,again:false,busy:false},how);await step(stage+' '+Object.keys(how))}
Object.assign(l,{stage:'waits',jobs:states.map((state,i)=>({...one,id:'s'+i,state,said:'Слова '+i,title:'Грядка '+i,returns:i,agent:['claude','codex','antigravity',null][i%4],model:['opus','gpt-6.3-astra','gemini-4-carbon-high',null][i%4]}))});await step('every state');
for(const j of l.jobs){j.checks=A.now-60;j.yours=true}await step('checked');for(const j of l.jobs)j.checks=null;
Object.assign(l,{stage:'done',text:'Вот abcde, [fghjk] и mnpqr, но не a/abcde.\\nЕщё строка',hand:'Посмотреть abcde',before:'Было так',letters:1,marks:{abcde:{title:'Первая',job:'s1'},fghjk:{title:'Вторая',job:null,link:'https://example.com/a'},mnpqr:{title:'Третья',job:null}}});A.left=[{id:'mnpqr',project:l.project,kind:'a',title:'Третья',at:A.now-500,agent:'claude',email:l.account}];await step('marks');
Object.assign(l,{stage:'waits',asleep:{code:'board.lead_gone',given:{}}});await step('asleep');
const c=A.cards.find(c=>c.session==js[1].session);if(c){l.jobs=js;js[1].state='works';for(const doing of [['run','tests'],['edit','a.py'],['run','eyebright state'],null]){Object.assign(c,{works:true,doing});await step('does '+doing)}}
A.limits=[{key:'k',service:'claude',account:'anna',email:'anna@example.com',name:'Мой сад',group:null,at:A.now,windows:[]},{key:'m',service:'claude',account:'ivan',email:'ivan@example.com',name:'Мой дом',group:null,at:A.now,windows:[]}];await step('names of accounts');
A.builds={folded:false,rows:['goes','blind','green','call','fix','off'].map((kind,i)=>({id:'b'+i,kind,why:kind=='call'?'twice':null,title:'Сад 1.'+i,what:i%2?['Розы','Грядки']:[],failed:kind=='fix'?['tests']:[],fails:2,out:i>2,follows:null,url:i%2?'https://github.com/a/b':null,at:A.now-300,ended:A.now-60,session:i%2?null:A.cards[i].session,project:'garden',shown:i%3?'garden':'garden-0'}))};await step('builds');A.builds.folded=true;await step('folded');
for(const [p,a,g] of [['garden-0','',''],['garden-1','',''],['','anna@example.com',''],['','','claude'],['','','codex'],['garden','','']]){fp=p;fa=a;fg=g;draw();keep('filter '+p+a+g)}fp=fa=fg='';draw();
A.leads.reverse();await step('another order');A.leads.splice(1,1);await step('one is gone');
const own=D.cards.find(c=>c.session==A.leads[0].session);if(own){show(own);await wait(30);draw();keep('a chat is open');out.head=[...document.querySelectorAll('#feed .kids,#feed .role,#feed .helps')].map(flat)}
if(STAND.broken.length)throw Error(STAND.broken.join('; '));return out;"""

# One card of another chat changes its name; then the same when one job has changed.
COST = """
const A=STAND.answer,mid=a=>a.sort((x,y)=>x-y)[a.length>>1],most=a=>a.sort((x,y)=>x-y)[Math.ceil(a.length*.95)-1],changes=[];
const o=new MutationObserver(l=>changes.push(...l));for(const q of ['#leads','#builds'])o.observe($(q),{childList:true,subtree:true,attributes:true,characterData:true});
const made=()=>{let nodes=0;const n=changes.length;for(const m of changes)for(const x of m.addedNodes)nodes+=1+(x.querySelectorAll?.('*').length||0);changes.length=0;return[n,nodes]};
const round=async change=>{const ms=[],plans=[],n=[],nodes=[];for(let i=0;i<25;i++){change(i);if(window.PLANS||typeof PLANS!='undefined')PLANS.hear(D);const a=performance.now();draw();document.body.offsetHeight;ms.push(performance.now()-a);await wait(0);const [c,k]=made();n.push(c);nodes.push(k)}
 for(let i=0;i<25;i++){const a=performance.now();if(typeof PLANS!='undefined')PLANS.draw({project:'',account:'',agent:'',open:null});else renew($('#leads'),...(D.leads||[]).filter(led_seen).map(led_by));document.body.offsetHeight;plans.push(performance.now()-a)}await wait(0);made();
 return{draw_ms:+mid(ms).toFixed(1),draw_p95_ms:+most(ms).toFixed(1),plans_ms:+mid(plans).toFixed(1),changes:mid(n),new_nodes:mid(nodes)}};
const at=$('#leads').firstElementChild,last=D.cards.findLast(c=>!D.leads.some(l=>l.session==c.session||l.jobs.some(j=>j.session==c.session)))||(D.cards.push({...D.cards.at(-1),id:'other',session:'other',kids:null,lead:null,architect:false}),D.cards.at(-1));
const other=await round(i=>last.title='Чужая карточка '+i),same=$('#leads').firstElementChild===at;
const j=D.leads[0]?.jobs[1],own=j&&await round(i=>{j.state=i%2?'ok':'back';j.said='Слова '+i});
return{cards:D.cards.length,plans:D.leads.length,jobs:D.leads.reduce((n,l)=>n+l.jobs.length,0),another_card:other,plan_is_the_same_node:at?same:null,own_job:own||null};"""


def unpacked(name, into):
    """The program of another commit, in a folder of its own."""
    packed = subprocess.run(["git", "archive", name, "bin", "board", "skills"], cwd=ROOT, capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(packed)) as files:
        files.extractall(into, filter="data")
    return into


def told(root, home):
    """What the service of `root` says to its page about a made-up home. It works as on the stand: no network, no agents."""
    data = home / "stand"
    process = subprocess.Popen([sys.executable, "-B", "-X", "utf8", str(root / "bin" / "claude-board"), "--child", "--stand", "--port", "0", "--data", str(data)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={**os.environ, **world.dressed(home), "PATH": str(home)})
    try:
        port = json.loads(process.stdout.readline())["port"]
        threading.Thread(target=process.stdout.read, daemon=True).start()
        for _ in range(200):
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/board?lang=ru", timeout=20) as said:
                answer = json.load(said)
            if answer.get("ready"):
                return answer
            time.sleep(.1)
        raise TimeoutError("the service has not read its chats")
    finally:
        process.kill()
        process.wait(10)


def look(window, before, work):
    """{whose answer: how many looks are the same, and the names of those that are not}"""
    tags = subprocess.run(["git", "tag", "--sort=-creatordate"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    found = {}
    for version in ("today", "1.31.2", "1.26.0"):
        tag = next((t for t in tags if t.startswith(f"v{version}-")), None)
        if version != "today" and not tag:
            found[version] = "no such tag here"
            continue
        home = work / f"home-{version}"
        world.home(home, 120, 4, 2)
        (home / "stand").mkdir()
        (home / "stand" / "board-leads.json").write_text(json.dumps(world.plans(3, 4, 120), ensure_ascii=False), encoding="utf-8")
        answer = told(ROOT if version == "today" else unpacked(tag, work / version), home)
        old, new = (window.run(LOOK, {"board": answer}, board=root / "board") for root in (before, ROOT))
        found[version] = {"plans": len(answer["leads"]), "looks": len(new), "same": sum(old[k] == new.get(k) for k in old), "differ": [k for k in old if old[k] != new.get(k)]}
        for k in found[version]["differ"][:1]:
            a, b = "".join(old[k]), "".join(new[k])
            n = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), 0)
            found[version]["the first"] = [a[max(0, n - 100):n + 100], b[max(0, n - 100):n + 100]]
    return found


def cost(window, before, work):
    found = []
    for chats, leads in ((200, 10), (800, 0), (800, 10), (800, 40)):
        home = work / f"cost-{chats}"
        home.mkdir(exist_ok=True)
        answer = world.answer(home, chats, leads, 10)
        runs = {"before": [], "after": []}
        for name in ("before", "after", "after", "before"):         # the computer may be busier at one of the ends
            runs[name].append(window.run(COST, {"board": answer}, board=(before if name == "before" else ROOT) / "board"))
        found.append({"chats": chats, "plans": leads, "cards": runs["after"][0]["cards"], **{k: [{x: y for x, y in r.items() if x not in ("cards", "plans")} for r in v] for k, v in runs.items()}})
    return found


@contextmanager
def folder():
    """A folder for one run. What stays of it is an error, not a silence."""
    work, failed = tempfile.mkdtemp(prefix="eyebright-plans-"), True
    try:
        yield work
        failed = False
    finally:
        trouble = pages.remove(work, 20)
        if trouble:
            print(f"Not taken away: {work}: {trouble}", file=sys.stderr)
            if not failed:              # what went wrong before is more important
                sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("parts", nargs="*", metavar="part", help="look, cost")
    parser.add_argument("--before", default="origin/main")
    parser.add_argument("--out", type=Path)
    a = parser.parse_args()
    parts = {"look": look, "cost": cost}
    if set(a.parts) - set(parts):
        parser.error("there are only: look, cost")
    git = lambda *what: subprocess.run(["git", *what], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    found = {"before": git("rev-parse", "--short", a.before), "after": git("rev-parse", "--short", "HEAD") + (" and what is not committed" if git("status", "--porcelain", "--", "board", "bin") else ""), "day": time.strftime("%Y-%m-%d"), "processors": os.cpu_count()}
    with folder() as work, pages.Window() as window:
        own = {k: os.environ.get(k) for k in world.dressed("")}
        os.environ.update(world.dressed(Path(work) / "nobody"))
        try:
            before = unpacked(a.before, Path(work) / "before")
            for name in a.parts or parts:
                found[name] = parts[name](window, before, Path(work))
                print(json.dumps({name: found[name]}, ensure_ascii=False, indent=1), flush=True)
                if a.out:
                    a.out.write_text(json.dumps(found, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        finally:
            for k, v in own.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    if any(isinstance(v, dict) and v["differ"] for v in found.get("look", {}).values()):
        sys.exit("The page looks different.")


if __name__ == "__main__":
    main()
