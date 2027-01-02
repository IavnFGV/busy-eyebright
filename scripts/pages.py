"""The real page of the board in Edge or Chrome without a window, with made-up answers instead of the service. Nothing outside this computer is asked. docs/page.md"""
import ctypes
import json
import os
import queue
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KINDS = {".js": "text/javascript", ".css": "text/css", ".ttf": "font/ttf", ".html": "text/html"}


def browser():
    """Edge of Windows, or Chrome or Chromium of a Linux; None when there is none."""
    for root in filter(None, (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"))):
        for name in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
            if (Path(root) / name).is_file():
                return str(Path(root) / name)
    return next(filter(None, map(shutil.which, ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"))), None)


def started(args):
    """Starts the browser and returns it and what ends all of it. Edge begins itself anew and leaves the first process, so in Windows its processes are kept in a job: they end with it, and with this program too."""
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name != "nt":
        process = subprocess.Popen(args, **quiet, start_new_session=True)
        return process, lambda: os.killpg(process.pid, signal.SIGKILL)
    kernel, null = ctypes.WinDLL("kernel32"), ctypes.c_void_p
    kernel.CreateJobObjectW.restype, kernel.CreateJobObjectW.argtypes = null, [null, null]
    kernel.SetInformationJobObject.argtypes, kernel.AssignProcessToJobObject.argtypes, kernel.CloseHandle.argtypes = [null, ctypes.c_int, null, ctypes.c_uint32], [null, null], [null]
    job, limits = kernel.CreateJobObjectW(None, None), (ctypes.c_uint32 * (36 if ctypes.sizeof(null) == 8 else 28))()
    limits[4] = 0x2000              # LimitFlags: they end when the job is closed
    process = subprocess.Popen(args, **quiet, creationflags=4)      # it does not run until it is in the job
    if not kernel.SetInformationJobObject(job, 9, limits, ctypes.sizeof(limits)) or not kernel.AssignProcessToJobObject(job, int(process._handle)):
        process.kill()
        raise OSError("no job for the browser")
    ctypes.WinDLL("ntdll").NtResumeProcess(null(int(process._handle)))
    return process, lambda: kernel.CloseHandle(job)


class Window:
    """One browser for many pages, one after another: it begins in two seconds and may end for a minute. `with Window() as w: w.run(...)`"""

    def __enter__(self):
        self.given, self.told, self.home = queue.Queue(), queue.Queue(), Path(tempfile.mkdtemp(prefix="eyebright-page-"))
        self.job, self.count, window = None, 0, self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def send(self, body, kind, code=200):
                self.send_response(code)
                self.send_header("Content-Type", f"{kind}; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                path = self.path.split("?")[0]
                if path == "/idle":
                    self.send(f"<script>{NEXT}</script>".encode(), "text/html")
                elif path == "/next":
                    self.send(window.given.get().encode(), "text/plain")
                elif path == "/":
                    self.send(window.job["page"], "text/html")
                elif not window.job:
                    self.send(b"", "text/plain", 404)
                else:
                    file = window.job["board"] / path[1:]
                    found = file.parent == window.job["board"] and file.suffix in KINDS and file.is_file()
                    self.send(file.read_bytes() if found else b"", KINDS.get(file.suffix, "text/plain"), 200 if found else 404)

            def do_POST(self):
                window.told.put(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send(b"{}", "application/json")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.process, self.end = started([browser(), "--headless=new", "--disable-gpu", "--no-first-run", "--no-sandbox", "--disable-extensions", "--disable-sync", "--disable-background-networking", "--disable-component-update", "--disable-backgrounding-occluded-windows",
                            f"--user-data-dir={self.home}", "--window-size=1400,1000", f"http://127.0.0.1:{self.server.server_address[1]}/idle"])
        return self

    def __exit__(self, *_):
        self.end()
        self.server.shutdown()
        self.server.server_close()
        for _ in range(40):             # a browser leaves its files later than it ends
            shutil.rmtree(self.home, ignore_errors=True)
            if self.process.poll() is not None and not self.home.exists():
                return
            time.sleep(.25)
        # On a busy computer it ends for a minute and longer: nobody waits for that, a small program takes its folder away.
        subprocess.Popen([sys.executable, "-c", LATER, str(self.home)], cwd=tempfile.gettempdir(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **({"creationflags": 0x08000008} if os.name == "nt" else {"start_new_session": True})).returncode = 0
        self.process.returncode = self.process.returncode or 0
        print(f"The browser still ends, its folder goes away after it: {self.home}", file=sys.stderr)

    def run(self, script, answers, board=ROOT / "board", query="lang=ru", seconds=60):
        """Opens the page of the folder `board`, gives it `answers` as STAND.given and runs `script` in it, the body of an async function. Returns what that returns.

        The page asks STAND instead of the service, see FAKE below: the script says what is answered, and STAND.asked keeps what was asked."""
        safe = lambda what: json.dumps(what, ensure_ascii=False).replace("<", "\\u003c")
        text = (board / "page.html").read_text(encoding="utf-8").replace('"%TEXTS%"', safe(json.loads((board / "texts.json").read_text(encoding="utf-8"))))
        text = text.replace("<script src=", f"<script>{FAKE.replace('%GIVEN%', safe(answers))}</script><script src=", 1).replace("</body>", f"<script>{TELL.replace('%SCRIPT%', script)}</script></body>")
        self.job, self.count = {"page": text.encode(), "board": board}, self.count + 1
        self.given.put(f"/?{query}&nth={self.count}")
        try:
            heard = self.told.get(timeout=seconds)
        except queue.Empty:
            raise TimeoutError("the page has said nothing") from None
        if "failed" in heard:
            raise AssertionError(heard["failed"])
        return heard["said"]


LATER = "import os, shutil, sys, time\nfor _ in range(300):\n    shutil.rmtree(sys.argv[1], ignore_errors=True)\n    if not os.path.exists(sys.argv[1]): break\n    time.sleep(2)"
# The browser waits for the next page.
NEXT = "fetch('/next').then(r=>r.text()).then(to=>location.replace(to))"
# Stands before the scripts of the page. answer is what /api/board gives, a copy each time, as from the network; no: {path: [code, body]}, what is refused; broken: errors of the page.
# With ?app=1 there is a window of the program too, one that only remembers what it is told.
FAKE = """
localStorage.clear();const STAND={given:%GIVEN%,asked:[],no:{},broken:[]};STAND.answer=structuredClone(STAND.given.board);
addEventListener('error',e=>STAND.broken.push(e.message+' '+e.lineno));addEventListener('unhandledrejection',e=>STAND.broken.push(String(e.reason?.stack||e.reason)));
if(location.search.includes('app=1')){const heard=[],told=[];window.chrome??={};Object.defineProperty(window.chrome,'webview',{value:{heard,told,addEventListener:(_,f)=>heard.push(f),postMessage:m=>told.push(m)}})}
STAND.fetch=window.fetch.bind(window);window.fetch=async(to,how)=>{const path=String(to).split('?')[0].replace('/api/',''),post=how?.method=='POST';if(post)STAND.asked.push([path,JSON.parse(how.body||'{}')]);
 const [code,body]=STAND.no[path]||[200,path=='board'?STAND.answer:path=='feed'?{items:[{kind:'say',what:'Made-up words',at:1}],start:0,end:1,older:false}:path=='choices'?[]:path=='projects'?{projects:[],places:[]}:path=='limits'?{ok:true}:{ok:true}];
 await 0;return new Response(JSON.stringify(body),{status:code,headers:{'Content-Type':'application/json'}})};
""".strip()
# The names of the page are seen here: it is one more script of it. Its own clock is stopped first, so nothing is asked but by the script.
TELL = """
addEventListener('load',async()=>{const wait=ms=>new Promise(r=>setTimeout(r,ms));let said;
 try{for(let i=0;i<400&&!D.ready;i++)await wait(25);if(!D.ready)throw Error('no cards: '+STAND.broken.join('; '));for(let i=setInterval(()=>{},1e6);i>0;i--)clearInterval(i);await wait(50);
  said={said:await(async()=>{%SCRIPT%
  })()}}catch(e){said={failed:String(e.stack||e)+' '+STAND.broken.join('; ')}}
 await STAND.fetch('/told',{method:'POST',body:JSON.stringify(said)});location.replace(await(await STAND.fetch('/next')).text())});
"""
