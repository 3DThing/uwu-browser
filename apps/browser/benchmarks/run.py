import http.server, threading, time, subprocess, sys, os, select, json, io, wave, math
from pathlib import Path

engine = sys.argv[1]
mode = sys.argv[2] if len(sys.argv)>2 else "quick"
assert mode in ("quick","probe","full","privacy","manual","isolation","isolation-shared","local")
interfaces = [line.split(":")[0].strip() for line in Path("/proc/net/dev").read_text().splitlines()[2:]]
if interfaces != ["lo"]:
    raise SystemExit("Expected an isolated loopback namespace")
confirmed = threading.Event()
shared_error = threading.Event()
hits = {path:threading.Event() for path in ("/blocked","/marker","/denied","/granted")}
files = {"/"+p.name:p.read_bytes() for p in Path(".").iterdir()
         if p.suffix in (".html",".js") or p.name=="frame"}
for path in hits: files[path]=b"ok"
files["/tick"]=b"ok"
files["/confirmed"]=b"ok"
if mode == "isolation-shared":
    if engine != "gtk4":
        raise SystemExit("Use scripts/lab gtk4 isolation-shared")
    files["/frame"]=files["/shared-frame.html"]
    files["/shared-error"]=b"error"
audio=io.BytesIO()
with wave.open(audio,"wb") as w:
    w.setparams((1,1,8000,0,"NONE",""))
    w.writeframes(bytes(int(128+30*math.sin(i*math.pi*.11)) for i in range(8000)))
files["/tone.wav"]=audio.getvalue()

local = mode == "local"
if local:
    if engine != "gtk4":
        raise SystemExit("Use scripts/lab gtk4 local")
    import base64, hashlib
    files = {path: files[path] for path in ("/article.html", "/form.html", "/media.html", "/tone.wav")}

    def article_hash(tag):
        data = files["/article.html"].split(b"<"+tag+b">", 1)[1].split(b"</"+tag+b">", 1)[0]
        return "'sha256-" + base64.b64encode(hashlib.sha256(data).digest()).decode("ascii") + "'"

    article_policy = f"script-src {article_hash(b'script')}; style-src {article_hash(b'style')}; "

starts={}
def renderer_ticks():
    ticks={}
    for d in Path("/proc").glob("[0-9]*"):
        try:
            if (d/"comm").read_text().strip()=="WebKitWebProces" or b"--type=renderer" in (d/"cmdline").read_bytes():
                fields=(d/"stat").read_text().rpartition(")")[2].split()
                ticks[d.name]=int(fields[11])+int(fields[12])
        except OSError: pass
    return ticks

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_GET(self):
        if local and (self.headers.get("Host")!="127.0.0.1:8765" or self.path not in files):
            return self.send_error(404)
        if self.path.startswith(("/start/","/end/")):
            role=self.path.split("/")[-1]
            ticks=renderer_ticks()
            if self.path.startswith("/start/"):
                starts[role]=ticks
            else:
                changes={k:v-starts[role][k] for k,v in ticks.items() if k in starts[role]}
                print(json.dumps(dict(role=role,ticks=changes,hz=os.sysconf("SC_CLK_TCK"))))
            self.path="/tick"
        if self.path not in files: return self.send_error(404)
        if self.path in hits: hits[self.path].set()
        if self.path=="/confirmed": confirmed.set()
        if self.path=="/shared-error": shared_error.set()
        body=files[self.path]
        self.send_response(200)
        self.send_header("Content-Type",{"/pulse.js":"text/javascript","/worker.js":"text/javascript","/shared-worker.js":"text/javascript","/tone.wav":"audio/wav"}.get(self.path,"text/html; charset=utf-8"))
        if local:
            self.send_header("Content-Security-Policy",
                "default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; "
                + {"/article.html": article_policy + "img-src data:", "/media.html": "media-src 'self'"}.get(self.path,""))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)

server=http.server.ThreadingHTTPServer(("127.0.0.1" if local else "0.0.0.0",8765),Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()

def snapshot():
    tree={}
    for d in Path("/proc").glob("[0-9]*"):
        try:
            name,_,rest=(d/"stat").read_text().rpartition(")")
            fields=rest.split()
            tree[int(d.name)]=(int(fields[1]),name.split("(",1)[1],int(fields[11])+int(fields[12]))
        except FileNotFoundError: pass
    pids={app.pid}
    while new:={k for k,v in tree.items() if v[0] in pids}-pids: pids.update(new)
    totals={"Pss":0,"SwapPss":0}
    ticks={}
    names=[]
    isolation=[]
    missing=0
    for pid in sorted(pids):
        _,name,t=tree[pid]
        ticks[pid]=t
        d=Path("/proc")/str(pid)
        try:
            if b"--type=renderer" in (d/"cmdline").read_bytes(): name="renderer"
            names.append(name)
            if name in ("renderer","WebKitWebProces","WebKitNetworkPr"):
                status=dict(row.split(":",1) for row in (d/"status").read_text().splitlines() if ":" in row)
                try:
                    same=os.readlink(d/"ns/net")==os.readlink("/proc/self/ns/net")
                except OSError:
                    same=None
                isolation.append(dict(name=name,net_shared=same,seccomp=status["Seccomp"].strip(),nnp=status["NoNewPrivs"].strip()))
            lines=(d/"smaps_rollup").read_text().splitlines()
            for key in totals:
                totals[key]+=next(int(l.split()[1]) for l in lines if l.startswith(key+":"))
        except (OSError,StopIteration): missing+=1
    return time.monotonic(),ticks,dict(**totals,missing=missing,processes=names,isolation=isolation)

def measure(phase):
    full=mode=="full"
    time.sleep(60 if full else 2)
    start,prev,_=snapshot()
    for i in range(60 if full else 2):
        time.sleep(1)
        end,current,data=snapshot()
        cpu=sum(v-prev.get(k,v) for k,v in current.items())/os.sysconf("SC_CLK_TCK")*100/(end-start)
        print(json.dumps(dict(engine=engine,phase=phase,sample=i,cpu=round(cpu,2),**data)))
        start,prev=end,current

def expect(event,cmd=b""):
    if cmd: app.stdin.write(cmd)
    if not select.select([app.stdout],[],[],25)[0]: raise TimeoutError(event)
    result=app.stdout.readline().strip()
    if result!=event: raise RuntimeError((event,result,app.poll()))

chrome=engine=="chromium"
args=["/usr/lib/chromium/chromium" if chrome else "/browser"]
if chrome:
    assert mode=="probe"
    args+=["--ozone-platform=wayland","--user-data-dir=/tmp/user/test","--no-first-run",
           "--disable-background-networking","--site-per-process","http://127.0.0.1:8765/probe.html"]
if local:
    raise SystemExit(subprocess.call(args, stdin=subprocess.DEVNULL,
                                     env={**os.environ,"UWU_LAB_MODE":"local"}))
app=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,bufsize=0)
try:
    if not chrome: expect(b"home")
    if mode=="manual":
        input("Проверьте ввод и IME. Enter в терминале откроет статью. ")
        expect(b"loaded",b"a")
        input("Проверьте масштаб и прокрутку. Enter закроет страницу. ")
        expect(b"closed",b"c")
    elif mode=="privacy":
        assert engine=="gtk4"
        for cmd in (b"u",b"f"):
            for hit in hits.values(): hit.clear()
            expect(b"loaded",cmd)
            assert hits["/marker"].wait(8)
            assert hits["/denied"].wait(8) and not hits["/granted"].is_set()
            assert hits["/blocked"].is_set()==(cmd==b"u")
            print(json.dumps({path:hit.is_set() for path,hit in hits.items()}))
            expect(b"closed",b"c")
    elif mode in ("probe","isolation","isolation-shared"):
        assert mode=="probe" or engine=="gtk4"
        if not chrome: expect(b"loaded",b"i" if mode!="probe" else b"p")
        if not confirmed.wait(12):
            if shared_error.is_set():
                raise RuntimeError("SharedWorker unavailable or failed in cross-site iframe")
            raise TimeoutError("worker")
        if mode=="isolation-shared":
            print(json.dumps(dict(engine=engine, scenario=mode, confirmed=True)))
        else:
            measure("worker-confirmed")
        if not chrome:
            expect(b"terminated",b"x")
            expect(b"closed",b"c")
            expect(b"loaded",b"a")
            expect(b"closed",b"c")
    else:
        measure("home")
        expect(b"loaded",b"a")
        measure("article")
        expect(b"closed",b"c")
        measure("closed")
        for _ in range(5): expect(b"loaded",b"a")
        measure("five")
        expect(b"closed",b"c")
    if not chrome:
        app.stdin.write(b"q")
        assert app.wait(10)==0
finally:
    if app.poll() is None: app.terminate()
