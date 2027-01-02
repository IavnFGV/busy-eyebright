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
PREFIX, LEFT = "eyebright-page-", ".not-removed.txt"
KINDS = {".js": "text/javascript", ".css": "text/css", ".ttf": "font/ttf", ".html": "text/html"}


def browser():
    """Edge of Windows, or Chrome or Chromium of a Linux; None when there is none."""
    for root in filter(None, (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"))):
        for name in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
            if (Path(root) / name).is_file():
                return str(Path(root) / name)
    return next(filter(None, map(shutil.which, ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"))), None)


def remove(folder, seconds):
    """Takes a folder away, trying for so long. Returns what does not let it go, None when it is gone."""
    end = time.time() + seconds
    while True:
        try:
            shutil.rmtree(folder)
        except FileNotFoundError:
            pass
        except OSError as error:
            if time.time() >= end:
                return f"{type(error).__name__}: {error}"
        if not Path(folder).exists():
            return None
        time.sleep(.5)


def note_of(folder):
    return Path(f"{folder}{LEFT}")


def left():
    """What the small programs of earlier runs could not take away. A note goes away together with its folder."""
    found = []
    for note in Path(tempfile.gettempdir()).glob(PREFIX + "*" + LEFT):
        if Path(str(note)[:-len(LEFT)]).exists():
            found.append(note.read_text(encoding="utf-8"))
        else:
            note.unlink()
    return found


def hand_over(folder, seconds=600):
    """A program of its own goes on taking the folder away, from the root of the disk: where it stands, nothing can be taken away. Returns the trouble when it has not begun; its own failure is written beside the folder, and the next run tells it."""
    try:
        cleaner = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--remove", str(folder), str(seconds)], cwd=Path(folder).absolute().anchor, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   **({"creationflags": 0x08000000} if os.name == "nt" else {"start_new_session": True}))
    except OSError as error:
        return f"Not taken away, and no program for that: {folder}: {error}"
    with cleaner.stdout:
        said = cleaner.stdout.readline().decode("utf-8", "replace").strip()
    if said != "begun":
        return f"Not taken away, and the program for that has not begun: {folder}: {said}"
    cleaner.returncode = 0              # nobody waits for it
    print(f"The browser still ends, its folder goes away after it: {folder}. If not, {note_of(folder)} tells why.", file=sys.stderr)
    return None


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
        kernel.CloseHandle(job)
        raise OSError("no job for the browser")
    if ctypes.WinDLL("ntdll").NtResumeProcess(null(int(process._handle))):
        kernel.CloseHandle(job)
        raise OSError("the browser does not go on")
    return process, lambda: kernel.CloseHandle(job)


class Window:
    """One browser for many pages, one after another: it begins in two seconds and may end for a minute. `with Window() as w: w.run(...)`"""

    def __enter__(self):
        self.given, self.told, self.home = queue.Queue(), queue.Queue(), Path(tempfile.mkdtemp(prefix=PREFIX))
        self.job, self.count, self.process, self.end, window = None, 0, None, None, self
        for note in left():
            print(note, file=sys.stderr)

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
        try:
            self.process, self.end = started([browser(), "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions", "--disable-sync", "--disable-background-networking", "--disable-component-update", "--disable-backgrounding-occluded-windows",
                                f"--user-data-dir={self.home}", "--window-size=1400,1000", f"http://127.0.0.1:{self.server.server_address[1]}/idle"])
        except BaseException:           # __exit__ is not called then
            trouble = self.close()
            if trouble:
                print(trouble, file=sys.stderr)
            raise
        return self

    def __exit__(self, kind, *_):
        trouble = self.close()
        if trouble and kind is None:
            raise OSError(trouble)
        if trouble:                     # what went wrong before is more important
            print(trouble, file=sys.stderr)

    def close(self):
        """Ends the browser and takes its folder away; says what is wrong when nobody is going to do that."""
        if self.end:
            self.end()
        self.server.shutdown()
        self.server.server_close()
        for _ in range(40):             # a browser leaves its files later than it ends
            if (not self.process or self.process.poll() is not None) and not remove(self.home, 0):
                return None
            time.sleep(.25)
        # On a busy computer it ends for a minute and longer: a small program takes its folder away.
        return hand_over(self.home)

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


if __name__ == "__main__":
    if sys.argv[1:2] != ["--remove"] or not Path(sys.argv[2]).name.startswith(PREFIX):
        sys.exit("only for its own folders")
    print("begun", flush=True)
    trouble = remove(sys.argv[2], float(sys.argv[3]))
    if trouble:
        note_of(sys.argv[2]).write_text(f"Not taken away: {sys.argv[2]}: {trouble}", encoding="utf-8")
        sys.exit(1)
