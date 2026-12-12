import http.server, threading, time, subprocess, sys, os, select, json, io, wave, math
from pathlib import Path
import queue
from urllib.parse import parse_qs, urlsplit

engine = sys.argv[1]
mode = sys.argv[2] if len(sys.argv)>2 else "quick"
assert mode in ("quick","probe","full","privacy","manual","isolation","isolation-shared","isolation-history","isolation-service","isolation-psl","isolation-redirect","isolation-session","isolation-storage","isolation-dns","isolation-tls","isolation-ipc","local")
interfaces = [line.split(":")[0].strip() for line in Path("/proc/net/dev").read_text().splitlines()[2:]]
if interfaces != ["lo"]:
    raise SystemExit("Expected an isolated loopback namespace")
if mode in ("isolation-history", "isolation-service", "isolation-psl", "isolation-redirect", "isolation-session", "isolation-storage", "isolation-dns", "isolation-tls", "isolation-ipc") and engine != "gtk4":
    raise SystemExit(f"Use scripts/lab gtk4 {mode}")
history_events = queue.Queue()
history_marks = {}
service_events = queue.Queue()
service_marks = {}
psl_roles = {
    "b.uwu-alpha.test:8765": "sibling",
    "a.uwu-beta.test:8765": "independent",
    "uwu-e0-a.co.uk:8765": "public-a",
    "uwu-e0-b.co.uk:8765": "public-b",
    "uwu-e0-a.github.io:8765": "private-a",
    "uwu-e0-b.github.io:8765": "private-b",
    "a.uwu-alpha.test:8765": "parent",
}
psl_marks = {}
psl_events = queue.Queue()
redirect_lock = threading.Lock()
redirect_hits = []
redirect_routes = {
    ("127.0.0.1:8765", "/redirect-start"): (302, "http://127.0.0.2:8765/redirect-hop"),
    ("127.0.0.2:8765", "/redirect-hop"): (307, "http://127.0.0.3:8765/redirect-c.html"),
    ("127.0.0.3:8765", "/redirect-block"): (302, "http://127.0.0.4:8765/redirect-forbidden"),
}
redirect_documents = {
    ("127.0.0.1:8765", "/redirect-a.html"): "a",
    ("127.0.0.3:8765", "/redirect-c.html"): "c",
}
session_phases = ("a-seed", "a-read", "b-seed", "b-read", "a-final")
session_events = queue.Queue()
storage_phases = session_phases + ("fresh",)
storage_events = queue.Queue()
dns_phases = ("a-first", "a-repeat", "b-first", "a-final", "b-repeat")
dns_events = queue.Queue()
session_lock = threading.Lock()
session_hits = 0


def cookie_value(header):
    values = [part.strip().partition("=")[2] for part in header.split(";")
              if part.strip().partition("=")[0] == "uwu_session"]
    if not values:
        return "empty"
    return values[0] if len(values) == 1 and values[0] in ("a", "b") else "other"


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
                # Linux stat field 22 is the process start time. Do not merge reused PIDs.
                ticks[f"{d.name}@{fields[19]}"]=int(fields[11])+int(fields[12])
        except OSError: pass
    return ticks

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def session_response(self, body, cache="no-store", mime="text/plain"):
        body = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", cache)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def session_get(self):
        global session_hits
        if self.headers.get("Host") != "127.0.0.1:8765":
            return self.send_error(404)
        parts = urlsplit(self.path)
        query = parse_qs(parts.query, keep_blank_values=True)
        if parts.path == "/session.html" and set(query) == {"phase"}:
            if len(query["phase"]) == 1 and query["phase"][0] in session_phases:
                return self.session_response(files["/session.html"].decode("utf-8"),
                                             mime="text/html; charset=utf-8")
        if parts.path == "/session-cookie" and not query:
            return self.session_response(cookie_value(self.headers.get("Cookie", "")))
        if parts.path == "/session-cache" and not query:
            with session_lock:
                session_hits += 1
                token = session_hits
            return self.session_response(str(token), "private, max-age=600")
        if parts.path == "/session-report":
            keys = {"phase", "cookie", "http_cookie", "storage", "cache_token"}
            if set(query) == keys and all(len(v) == 1 for v in query.values()):
                row = {key: values[0] for key, values in query.items()}
                if (row["phase"] in session_phases and
                        all(row[key] in ("empty", "a", "b", "other")
                            for key in ("cookie", "http_cookie", "storage")) and
                        row["cache_token"].isascii() and row["cache_token"].isdigit() and
                        len(row["cache_token"]) <= 9):
                    row["cache_token"] = int(row["cache_token"])
                    with session_lock:
                        row["network_hits"] = session_hits
                    session_events.put(row)
                    return self.session_response("ok")
        return self.send_error(404)

    def storage_get(self):
        if self.headers.get("Host") != "127.0.0.1:8765":
            return self.send_error(404)
        parts = urlsplit(self.path)
        query = parse_qs(parts.query, keep_blank_values=True)
        if parts.path == "/storage.html" and set(query) == {"phase"}:
            if len(query["phase"]) == 1 and query["phase"][0] in storage_phases:
                return self.session_response(files["/storage.html"].decode("utf-8"),
                                             mime="text/html; charset=utf-8")
        if parts.path == "/storage-report":
            keys = {"phase", "indexed_db", "cache_storage"}
            if set(query) == keys and all(len(v) == 1 for v in query.values()):
                row = {key: values[0] for key, values in query.items()}
                states = {"absent", "empty", "a", "b", "other", "unsupported", "error"}
                if (row["phase"] in storage_phases and
                        all(row[key] in states for key in ("indexed_db", "cache_storage"))):
                    storage_events.put(row)
                    return self.session_response("ok")
        return self.send_error(404)

    def dns_get(self):
        if self.headers.get("Host") != "cache.uwu-dns.test:8765":
            return self.send_error(404)
        parts = urlsplit(self.path)
        query = parse_qs(parts.query, keep_blank_values=True)
        destination = self.connection.getsockname()[0]
        if (parts.path != "/dns.html" or set(query) != {"phase"} or
                len(query["phase"]) != 1 or query["phase"][0] not in dns_phases or
                destination not in ("127.0.0.2", "127.0.0.3")):
            return self.send_error(404)
        dns_events.put((query["phase"][0], destination))
        # HTTP/1.0, explicit close and no-store: no cached HTTP document or keepalive.
        self.close_connection = True
        return self.session_response("<!doctype html><title>DNS fixture</title><p>DNS fixture</p>",
                                     mime="text/html; charset=utf-8")

    def do_GET(self):
        if mode == "isolation-dns":
            return self.dns_get()
        if mode == "isolation-storage":
            return self.storage_get()
        if mode == "isolation-session":
            return self.session_get()
        if local and (self.headers.get("Host")!="127.0.0.1:8765" or self.path not in files):
            return self.send_error(404)
        if mode == "isolation-redirect":
            host = self.headers.get("Host")
            key = (host, self.path)
            forbidden = ("127.0.0.4:8765", "/redirect-forbidden")
            if key in redirect_routes or key in redirect_documents or key == forbidden:
                with redirect_lock:
                    redirect_hits.append(host + self.path)
            if key == forbidden:
                return self.send_error(403)
            if key in redirect_routes:
                code, target = redirect_routes[key]
                self.send_response(code)
                self.send_header("Location", target)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            site = {"127.0.0.1:8765": "a", "127.0.0.3:8765": "c"}.get(host)
            if key not in redirect_documents and (
                    site is None or self.path not in {"/pulse.js",
                    f"/start/redirect-{site}", f"/end/redirect-{site}"}):
                return self.send_error(404)
        if mode == "isolation-psl":
            role = psl_roles.get(self.headers.get("Host"))
            if role is None:
                return self.send_error(404)
            document = "/psl.html" if role == "parent" else "/psl-frame.html"
            if role == "parent" and self.path == "/psl-done":
                if set(psl_marks) != set(psl_roles.values()):
                    return self.send_error(409)
                psl_events.put("done")
                self.path = "/tick"
            elif role == "parent" and self.path == "/psl-error":
                psl_events.put("origin-check-failed")
                self.path = "/tick"
            elif self.path not in {document, "/pulse.js",
                                   f"/start/psl-{role}", f"/end/psl-{role}"}:
                return self.send_error(404)
        if mode == "isolation-service":
            site = {"127.0.0.1:8765": "a", "127.0.0.2:8765": "b"}.get(self.headers.get("Host"))
            if site is None:
                return self.send_error(404)
            roles = (f"service-{site}-page", f"service-{site}-worker")
            markers = {f"/{kind}/{role}" for kind in ("start", "end") for role in roles}
            if self.path == "/service-done":
                if not all(role in service_marks for role in roles):
                    return self.send_error(409)
                service_events.put((site, "done", {role: service_marks.pop(role) for role in roles}))
                self.path = "/tick"
            elif self.path.startswith("/service-error/"):
                reason = self.path.removeprefix("/service-error/")
                if reason not in ("unsupported", "dirty", "scope", "response", "failed"):
                    return self.send_error(404)
                service_events.put((site, reason, {}))
                self.path = "/tick"
            elif self.path == "/service-value":
                service_events.put((site, "network-fallback", {}))
                return self.send_error(404)
            elif self.path not in markers | {"/service.html", "/service-worker.js", "/pulse.js"}:
                return self.send_error(404)
        if mode == "isolation-history":
            site = {"127.0.0.1:8765": "a", "127.0.0.2:8765": "b"}.get(self.headers.get("Host"))
            if site is None:
                return self.send_error(404)
            states = ("fresh", "restored")
            markers = {f"/{kind}/history-{site}-{state}"
                       for kind in ("start", "end") for state in states}
            if self.path.startswith("/history-event/"):
                state = self.path.removeprefix("/history-event/")
                if state not in states:
                    return self.send_error(404)
                ticks = history_marks.pop(f"history-{site}-{state}", None)
                if ticks is None:
                    return self.send_error(409)
                history_events.put((site, state, ticks))
                self.path = "/tick"
            elif self.path not in markers | {"/history.html", "/pulse.js"}:
                return self.send_error(404)
        if self.path.startswith(("/start/","/end/")):
            role=self.path.split("/")[-1]
            ticks=renderer_ticks()
            if self.path.startswith("/start/"):
                starts[role]=ticks
            else:
                start=starts.pop(role,None)
                if start is None:
                    return self.send_error(409)
                changes={k:v-start[k] for k,v in ticks.items() if k in start}
                if mode=="isolation-history":
                    history_marks[role]=changes
                if mode=="isolation-service":
                    service_marks[role]=changes
                if mode=="isolation-psl":
                    psl_marks[role.removeprefix("psl-")]=changes
                print(json.dumps(dict(role=role,ticks=changes,hz=os.sysconf("SC_CLK_TCK"))))
            self.path="/tick"
        if self.path not in files: return self.send_error(404)
        if self.path in hits: hits[self.path].set()
        if self.path=="/confirmed": confirmed.set()
        if self.path=="/shared-error": shared_error.set()
        body=files[self.path]
        self.send_response(200)
        self.send_header("Content-Type",{"/pulse.js":"text/javascript","/worker.js":"text/javascript","/shared-worker.js":"text/javascript","/service-worker.js":"text/javascript","/tone.wav":"audio/wav"}.get(self.path,"text/html; charset=utf-8"))
        if local:
            self.send_header("Content-Security-Policy",
                "default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; "
                + {"/article.html": article_policy + "img-src data:", "/media.html": "media-src 'self'"}.get(self.path,""))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
        # no-store can prevent BFCache on some engine versions.
        cache = "max-age=60" if mode=="isolation-history" and self.path=="/history.html" else "no-store"
        self.send_header("Cache-Control",cache)
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)

if mode == "isolation-dns":
    from dns_fixture import Resolver
    try:
        resolver = Resolver()
    except OSError as error:
        raise SystemExit(f"DNS fixture cannot bind isolated UDP port 53: {error}") from error
    threading.Thread(target=resolver.serve_forever, daemon=True).start()

if mode == "isolation-tls":
    from tls_fixture import certificates, Server, PHASES as tls_phases
    tls_events = queue.Queue()
    tls_root = "/tmp/tls-fixture"
    certificates(tls_root)
    tls_server = Server(tls_root, 8766, tls_events)
    tls_invalid_server = Server(tls_root, 8767, tls_events, invalid=True)
    for tls_endpoint in (tls_server, tls_invalid_server):
        threading.Thread(target=tls_endpoint.serve_forever, daemon=True).start()
else:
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

def expect_history_ready(site, state):
    expected = f"history-ready:{site}:{state}".encode()
    deadline = time.monotonic() + 12
    ready = {f"history-ready:{s}:{v}".encode()
             for s in ("a", "b") for v in ("fresh", "restored")}
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([app.stdout], [], [], remaining)[0]:
            raise TimeoutError(expected)
        result = app.stdout.readline().strip()
        if result == expected:
            return
        # A restored page can report its previous title before pageshow.
        if result not in ready:
            raise RuntimeError((expected, result, app.poll()))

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
    elif mode=="isolation-tls":
        for cmd, phase in zip(b"67890", tls_phases):
            expect(b"loaded", bytes([cmd]))
            try:
                row = tls_events.get(timeout=10)
            except queue.Empty as error:
                raise TimeoutError(f"Trusted TLS observation: {phase}") from error
            if row["phase"] != phase:
                raise RuntimeError(f"Unexpected TLS phase: {row['phase']}")
            print(json.dumps(dict(scenario=mode, **row)))
        expect(b"closed", b"c")
        app.stdin.write(b"t")
        if not select.select([app.stdout], [], [], 25)[0]:
            raise TimeoutError("invalid TLS certificate")
        certificate = app.stdout.readline().strip()
        results = {b"tls-bad-identity": "bad-identity", b"tls-other-error": "other-error",
                   b"loaded": "loaded"}
        if certificate not in results:
            raise RuntimeError(f"Unexpected TLS result: {certificate!r}")
        expect(b"closed", b"c")
        print(json.dumps(dict(scenario=mode, completed=True,
                              certificate_result=results[certificate],
                              invalid_request=tls_invalid_server.invalid_request.is_set())))
    elif mode=="isolation-dns":
        for cmd, phase in zip(b"12345", dns_phases):
            before = resolver.count()
            if phase == "a-repeat":
                resolver.set_address("127.0.0.3")
            expect(b"loaded", bytes([cmd]))
            try:
                actual, destination = dns_events.get(timeout=10)
            except queue.Empty as error:
                raise TimeoutError(f"DNS observation: {phase}") from error
            if actual != phase:
                raise RuntimeError(f"Unexpected DNS phase: {actual}")
            print(json.dumps(dict(scenario=mode, phase=phase, destination=destination,
                                  queries=resolver.count() - before)))
        expect(b"closed", b"c")
        print(json.dumps(dict(scenario=mode, completed=True)))
    elif mode=="isolation-storage":
        for cmd, phase in zip((b"K", b"L", b"M", b"O", b"V", b"Z"), storage_phases):
            if phase == "fresh":
                expect(b"closed", b"c")
            expect(b"loaded", cmd)
            try:
                row = storage_events.get(timeout=20)
            except queue.Empty as error:
                raise TimeoutError(f"storage observation: {phase}") from error
            if row["phase"] != phase:
                raise RuntimeError(f"Unexpected storage phase: {row['phase']}")
            print(json.dumps(dict(scenario=mode, **row)))
        expect(b"closed", b"c")
        print(json.dumps(dict(scenario=mode, completed=True)))
    elif mode=="isolation-session":
        for cmd, phase in zip((b"k", b"l", b"m", b"o", b"v"), session_phases):
            expect(b"loaded", cmd)
            try:
                row = session_events.get(timeout=15)
            except queue.Empty as error:
                raise TimeoutError(f"session observation: {phase}") from error
            if row["phase"] != phase:
                raise RuntimeError(f"Unexpected session phase: {row['phase']}")
            print(json.dumps(dict(scenario=mode, **row)))
        expect(b"closed", b"c")
        print(json.dumps(dict(scenario=mode, completed=True)))
    elif mode=="isolation-redirect":
        expect(b"redirect-blocked", b"j")
        expect(b"closed", b"c")
        with redirect_lock:
            requests = list(redirect_hits)
        print(json.dumps(dict(scenario=mode, completed=True, blocked=True,
                              requests=requests)))
    elif mode=="isolation-psl":
        expect(b"loaded", b"d")
        try:
            state = psl_events.get(timeout=30)
        except queue.Empty as error:
            raise TimeoutError("PSL fixtures") from error
        if state != "done":
            raise RuntimeError(state)
        expect(b"closed", b"c")
        print(json.dumps(dict(scenario=mode, completed=True, dom_isolated=True)))
    elif mode=="isolation-service":
        # A and B share one ephemeral session; A is repeated after destroying it.
        for visit, expected_site in enumerate(("a", "b", "a"), 1):
            if visit == 3:
                expect(b"closed", b"c")
            expect(b"loaded", b"s")
            try:
                site, state, ticks = service_events.get(timeout=20)
            except queue.Empty as error:
                raise TimeoutError(f"Service Worker on site {expected_site}") from error
            if (site, state) != (expected_site, "done"):
                raise RuntimeError(f"Service Worker: {site}/{state}, expected {expected_site}/done")
            print(json.dumps(dict(scenario=mode, visit=visit, site=site, ticks=ticks,
                                  hz=os.sysconf("SC_CLK_TCK"), clean_before=True,
                                  controlled_fetch=True)))
        expect(b"closed", b"c")
        print(json.dumps(dict(scenario=mode, completed=True)))
    elif mode=="isolation-history":
        visits = []
        for cmd, expected_site, initial in ((b"h","a",True), (b"n","b",True),
                                            (b"b","a",False), (b"g","b",False)):
            app.stdin.write(cmd)
            try:
                site, state, ticks = history_events.get(timeout=12)
            except queue.Empty as error:
                raise TimeoutError(f"pageshow for site {expected_site}") from error
            if site != expected_site or (initial and state != "fresh"):
                raise RuntimeError(f"Unexpected history visit: {site}/{state}")
            expect_history_ready(site, state)
            visits.append(state)
            print(json.dumps(dict(scenario=mode, visit=len(visits), site=site, state=state,
                                  ticks=ticks, hz=os.sysconf("SC_CLK_TCK"))))
        print(json.dumps(dict(scenario=mode, completed=True,
                              bfcache_back=visits[2]=="restored",
                              bfcache_forward=visits[3]=="restored")))
        expect(b"closed",b"c")
    elif mode=="isolation-ipc":
        from ipc_evidence import inventory
        # The article has no marker output; enable experimental SiteIsolation.
        expect(b"loaded", b"w")
        print(json.dumps(dict(scenario=mode, phase="active", processes=inventory(app.pid))))
        expect(b"closed", b"c")
        print(json.dumps(dict(scenario=mode, phase="closed", processes=inventory(app.pid))))
        print(json.dumps(dict(scenario=mode, completed=True)))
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
