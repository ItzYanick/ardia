import ctypes, http.server, json, os, pathlib, random, shutil, subprocess, sys, tempfile, threading, time
app = pathlib.Path(sys.argv[1]); seconds = int(sys.argv[2]); work = pathlib.Path(tempfile.mkdtemp(prefix="lock-")).resolve()
PAGE = "<!doctype html><title>Page %s</title><body>" + "<p>some text on the page</p>" * 200 + "<script>let n=0;setInterval(()=>{document.title='Page %s '+(++n)},400)</script>"
class Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = (PAGE % (self.path, self.path)).encode(); self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *_): pass
class Quiet(http.server.ThreadingHTTPServer):
    def handle_error(self, *_): pass
site = Quiet(("127.0.0.1", 0), Site); threading.Thread(target=site.serve_forever, daemon=True).start()
page = lambda n: f"http://127.0.0.1:{site.server_port}/{n}"
def pipes_of(data):
    try: text = (data / "ardia.pipes").read_text(errors="replace")
    except OSError: return []
    slots = [l.strip().lower() for l in text.splitlines() if len(l.strip()) == 32]
    names = [n for n in os.listdir(r"\\.\pipe\\") if n.lower().startswith("ardia-control-")]
    found = [n for slot in slots for n in names if n.lower().endswith("-" + slot)]
    return found + [n for n in names if found and n.lower() == found[0][:-33].lower()]
class Control:
    def __init__(self, data):
        self.i = 0; began = time.time(); seen = []
        while True:
            for name in pipes_of(data):
                self.pipe = None
                try:
                    self.pipe = open("\\\\.\\pipe\\" + name, "r+b", buffering=0); said = self.ask("hello", {"protocol": 4})
                    if "result" in said: print(f"row: control after {time.time() - began:.1f} s, earlier answers {seen}", flush=True); return
                    last = json.dumps(said)[:200]
                except (OSError, RuntimeError) as e: last = f"{e!r} winerror {getattr(e, 'winerror', None)}"
                if self.pipe: self.pipe.close()
                if last not in seen: seen.append(last)
            if time.time() - began > 45: raise RuntimeError(f"no control: {seen[:6]}")
            time.sleep(0.25)
    def ask(self, method, params):
        self.i += 1; self.pipe.write((json.dumps({"id": self.i, "method": method, "params": params}) + "\n").encode())
        while True:
            line = b""
            while not line.endswith(b"\n"):
                c = self.pipe.read(65536 if False else 1)
                if not c: raise RuntimeError("the control pipe closed")
                line += c
            said = json.loads(line)
            if said.get("id") == self.i: return said
STALLS = []; SNAPS = []
from ctypes import wintypes as w
K = ctypes.WinDLL("kernel32", use_last_error=True)
for f in ("OpenThread", "OpenProcess", "CreateToolhelp32Snapshot"): getattr(K, f).restype = ctypes.c_void_p
for f in ("GetThreadTimes", "GetThreadPriority", "SuspendThread", "ResumeThread", "GetThreadContext", "CloseHandle", "Thread32First", "Thread32Next", "Module32First", "Module32Next", "GetPriorityClass", "GetThreadPriorityBoost"): getattr(K, f).argtypes = None
class THREAD(ctypes.Structure): _fields_ = [(n, w.DWORD) for n in ("size", "usage", "tid", "pid", "base", "delta", "flags")]
class MODULE(ctypes.Structure): _fields_ = [("size", w.DWORD), ("id", w.DWORD), ("pid", w.DWORD), ("g", w.DWORD), ("p", w.DWORD), ("base", ctypes.c_void_p), ("length", w.DWORD), ("h", ctypes.c_void_p), ("name", ctypes.c_char * 256), ("path", ctypes.c_char * 260)]
P = ctypes.c_void_p
def threads(pid):
    snap = P(K.CreateToolhelp32Snapshot(4, 0)); t = THREAD(size=ctypes.sizeof(THREAD)); found = {}
    more = K.Thread32First(snap, ctypes.byref(t))
    while more:
        if t.pid == pid: found[t.tid] = t.base
        more = K.Thread32Next(snap, ctypes.byref(t))
    K.CloseHandle(snap); return found
def modules(pid):
    snap = P(K.CreateToolhelp32Snapshot(0x18, pid)); m = MODULE(size=ctypes.sizeof(MODULE)); found = []
    more = K.Module32First(snap, ctypes.byref(m))
    while more: found.append((m.base, m.length, m.name.decode())); more = K.Module32Next(snap, ctypes.byref(m))
    K.CloseHandle(snap); return found
def times(h):
    v = [ctypes.c_ulonglong() for _ in range(4)]; K.GetThreadTimes(P(h), *map(ctypes.byref, v)); return v[0].value, (v[2].value + v[3].value) / 1e4
REASON = {0: "Executive", 1: "FreePage", 2: "PageIn", 4: "Sleep", 5: "Suspended", 6: "UserRequest", 7: "Executive", 13: "UserRequest", 15: "Queue", 16: "LpcReceive", 17: "LpcReply", 18: "VirtualMemory", 27: "Resource", 28: "PushLock", 29: "Mutex", 30: "QuantumEnd", 32: "Preempted", 33: "YieldExecution", 34: "FastMutex", 35: "GuardedMutex", 36: "Rundown", 37: "AlertByThreadId", 38: "DeferredPreempt"}
STATE = {0: "init", 1: "READY", 2: "running", 3: "standby", 5: "waiting", 6: "transition", 7: "DEFERRED READY"}
def everyone():
    size = 1 << 22
    while True:
        buf = (ctypes.c_ubyte * size)(); need = ctypes.c_ulong(0); code = ctypes.windll.ntdll.NtQuerySystemInformation(5, buf, size, ctypes.byref(need))
        if code == 0: break
        size *= 2
    raw = bytes(buf); here = ctypes.addressof(buf); at = 0; out = []; u32 = lambda o: int.from_bytes(raw[o:o + 4], "little"); u64 = lambda o: int.from_bytes(raw[o:o + 8], "little")
    while True:
        n = int.from_bytes(raw[at + 0x38:at + 0x3A], "little"); q = u64(at + 0x40) - here; image = raw[q:q + n].decode("utf-16le", "replace") if n else "Idle"
        for k in range(u32(at + 4)):
            o = at + 0x100 + k * 0x50; out.append((image, u64(at + 0x50), u64(o + 0x30), u32(o + 0x38), u32(o + 0x3C), u32(o + 0x40), u32(o + 0x44), u32(o + 0x48)))
        if not u32(at): return out
        at += u32(at)
def states(pid, main, label):
    rows = everyone(); show = []
    for image, p, t, prio, base, sw, st, why in rows:
        ours = p == pid; busy = image.lower().startswith("python") and base >= 6 and st in (1, 2, 3)
        if busy or image == "Idle": continue
        if t == main or st in (1, 7) or (st == 5 and why in (0, 2, 7, 18, 27, 28, 34, 35) and (ours or image == "System" and why in (2, 27, 28) or "mpeng" in image.lower())):
            show.append(f"{'MAIN ' if t == main else ''}{image}:{t} prio {prio}/{base} {STATE.get(st, st)}{' ' + REASON.get(why, str(why)) if st == 5 else ''} switches {sw}")
    print(f"row: STATES {label}: " + " | ".join(show[:45]), flush=True)
class Watch:
    def __init__(self, pid):
        self.pid = pid; self.proc = K.OpenProcess(0x0410, False, pid); self.mods = modules(pid); self.h = {}
        self.refresh(); self.main = min(self.h, key=lambda t: times(self.h[t])[0])
        print(f"row: main thread {self.main}, priority {K.GetThreadPriority(P(self.h[self.main]))}, class {self.klass():#x}", flush=True)
    def klass(self): h = K.OpenProcess(0x1000, False, self.pid); c = K.GetPriorityClass(P(h)); K.CloseHandle(P(h)); return c
    def refresh(self):
        for t in threads(self.pid):
            if t not in self.h:
                h = K.OpenThread(0x004A, False, t)
                if h: self.h[t] = h
    def where(self):
        raw = (ctypes.c_ubyte * 1264)(); at = (ctypes.addressof(raw) + 15) & ~15; ctypes.c_uint32.from_address(at + 0x30).value = 0x100001; h = P(self.h[self.main])
        if K.SuspendThread(h) == -1: return "?"
        ok = K.GetThreadContext(h, P(at)); K.ResumeThread(h); rip = ctypes.c_uint64.from_address(at + 0xF8).value
        return next((f"{n}+{(rip - b) & ~0xFF:#x}" for b, l, n in self.mods if b <= rip < b + l), "elsewhere") if ok else "?"
    def name(self, t):
        out = ctypes.c_wchar_p(); h = K.OpenThread(0x1000, False, t)
        if not h: return "?"
        K.GetThreadDescription(P(h), ctypes.byref(out)); K.CloseHandle(P(h)); return out.value or "unnamed"
    def stack(self, t):
        h = P(self.h[t]); raw = (ctypes.c_ubyte * 1264)(); at = (ctypes.addressof(raw) + 15) & ~15; ctypes.c_uint32.from_address(at + 0x30).value = 0x100001; buf = (ctypes.c_ubyte * 32768)(); got = ctypes.c_size_t(0)
        if K.SuspendThread(h) == -1: return []
        K.GetThreadContext(h, P(at)); rsp = ctypes.c_uint64.from_address(at + 0x98).value; n = 32768
        while n and not K.ReadProcessMemory(P(self.proc), P(rsp), buf, ctypes.c_size_t(n), ctypes.byref(got)): n //= 2
        K.ResumeThread(h); rip = ctypes.c_uint64.from_address(at + 0xF8).value; words = [rip] + list(memoryview(buf)[:n].cast("B").cast("Q")); found = []
        for k, a in enumerate(words):
            m = next(((x, b) for b, l, x in self.mods if b < a < b + l), None)
            if not m: continue
            if k:
                code = (ctypes.c_ubyte * 7)()
                if not K.ReadProcessMemory(P(self.proc), P(a - 7), code, ctypes.c_size_t(7), None): continue
                if not (code[2] == 0xE8 or code[5] == 0xFF or code[4] == 0xFF or code[1] == 0xFF or code[0] == 0xFF or code[3] == 0xFF): continue
            found.append((m[0], a - m[1] - (1 if k else 0)))
            if len(found) > 420: break
        return found
    def snapshot(self, why):
        base = threads(self.pid); out = [("MAIN", self.main, self.stack(self.main))]; idle = ("NtWaitFor", "NtRemoveIo", "NtDelay")
        for t, b in base.items():
            if b < 8 and t in self.h: out.append((f"{self.name(t)} base {b}", t, self.stack(t)))
        SNAPS.append((why, out))
    def stall(self, why, over):
        states(self.pid, self.main, "at 0.7 s"); t0 = time.time()
        if len(SNAPS) < 5: self.snapshot(why); states(self.pid, self.main, f"after a snapshot of {time.time() - t0:.1f} s")
        STALLS.append(why); self.refresh(); began = time.time(); cpu = {t: times(h)[1] for t, h in self.h.items()}; seen, prio, gaps, last, told = {}, {}, [], time.time(), False
        while not over.is_set() and time.time() - began < 6:
            now = time.time(); gaps.append(now - last); last = now
            a = self.where(); seen[a] = seen.get(a, 0) + 1; q = K.GetThreadPriority(P(self.h[self.main])); prio[q] = prio.get(q, 0) + 1; time.sleep(0.04)
            if not told and now - began > 2.5: told = True; states(self.pid, self.main, "at 3.2 s")
        took = time.time() - began; used = {t: times(h)[1] - cpu.get(t, 0) for t, h in self.h.items()}; base = threads(self.pid)
        print(f"row: STALL {why}: watched {took:.2f} s after the first 0.7 s; main used {used[self.main]:.0f} ms CPU, priority {prio}, class {self.klass():#x}, my longest gap {max(gaps or [0]) * 1000:.0f} ms", flush=True)
        print("row:    main at " + ", ".join(f"{a} x{n}" for a, n in sorted(seen.items(), key=lambda x: -x[1])[:8]), flush=True)
        print("row:    CPU of other threads " + ", ".join(f"{t} (base {base.get(t)}) {u:.0f} ms" for t, u in sorted(used.items(), key=lambda x: -x[1])[:7]), flush=True)
def session():
    tabs = [dict(id=f"t{i}", windowId="w1", profileId="default", url=page(i), title=f"Tab {i}", favicon=None, pinned=False, muted=False, zoom=1, customTitle=None, customIcon=None, pinnedUrl=None, openerId=None, createdAt=1, lastActiveAt=1) for i in range(60)]
    window = dict(id="w1", profileId="default", incognito=False, sidebarOpen=True, frame=[80, 80, 1280, 800], createdAt=1, tabIds=[t["id"] for t in tabs], activeTabIds={"default": "t0"})
    return dict(version=2, profiles={"default": dict(id="default", name="Personal", color="blue", icon=None, createdAt=0)}, profileOrder=["default"], windows=[window], windowOrder=["w1"], focusedWindowId="w1", tabs=tabs, groups=[], splits=[], closedTabs=[], closedWindows=[], closedGroups=[], cleanedTabs=[], settings=dict(cliControl=True, restoreSession=True, warnBeforeQuitting=False))
def run(name, busy, lends, seeded=True, seconds=seconds):
    d = pathlib.Path(tempfile.mkdtemp(dir=work)); data = d / "data"; data.mkdir(); trace = d / "trace.txt"
    if seeded: (data / "session.json").write_text(json.dumps(session())); (data / "onboarding.json").write_text('{"version":1,"completedAt":1}')
    (data / "telemetry.json").write_text('{"sharing":false,"installId":null,"decidedAt":1,"askDoneAt":1}')
    env = dict(os.environ, ARDIA_BACKGROUND="1", ARDIA_DATA_DIR=str(data), ARDIA_TEST_INPUT="1", F9_LOCK_TRACE=str(trace), RUST_LOG="info", ARDIA_REMOTE_DEBUGGING_PORT=str(9400 + os.getpid() % 500))
    env.update({"F9_LENDS": "1"} if lends == "lends" else {"F9_TICK": lends or "low"})
    p = subprocess.Popen([str(app), "--no-onboarding"], env=env, stdout=open(d / "out.txt", "w"), stderr=subprocess.STDOUT); load = []; stop = threading.Timer(seconds + 200, p.kill); stop.start()
    ok = False
    try:
        control = Control(data); window = control.ask("windows", {})["result"]; window = window[0]["id"] if isinstance(window, list) else window["windows"][0]["id"]; time.sleep(2)
        tabs = [f"t{i}" for i in range(60)]
        if not seeded:
            made = [control.ask("new_tab", {"window": window, "url": page(i)}) for i in range(60)]; print("row: made a tab:", json.dumps(made[0])[:200], flush=True)
            tabs = [m["result"].get("id") or m["result"].get("tab") for m in made if isinstance(m.get("result"), dict)]
        time.sleep(3)
        if busy: load = [subprocess.Popen([sys.executable, "-c", "while True: pass"], creationflags=0x20) for _ in range(2 * os.cpu_count())]; time.sleep(1)
        watch = Watch(p.pid); mark = trace.stat().st_size; done, failed, slow = 0, {}, []
        def act(method, params):
            nonlocal done
            t = time.time(); over = threading.Event(); late = threading.Timer(0.7, lambda: watch.stall(f"{name} {method}", over)); late.daemon = True; late.start(); said = control.ask(method, params); late.cancel(); over.set(); slow.append(time.time() - t)
            if "error" in said: k = f"{method}: {said['error'].get('message', '')[:70]}"; failed[k] = failed.get(k, 0) + 1
            else: done += 1
        key = lambda k: act("input", {"window": window, "actions": [{"type": "key", "key": k}]})
        began = time.time(); i = 0
        while time.time() - began < seconds:
            act("activate_tab", {"tab": tabs[i * 7 % len(tabs)]}); time.sleep(0.12)
            if i % 3 == 0: act("new_tab", {"window": window, "url": page(f"new{i}")}); time.sleep(0.15); key("ctrl-w")
            if i % 5 == 0: key("ctrl-l"); act("input", {"window": window, "actions": [{"type": "text", "text": "page"}]}); key("escape")
            time.sleep(0.08); i += 1
        for one in load: one.kill()
        time.sleep(2.5)
        lines = trace.read_bytes()[mark:].decode(errors="replace").splitlines()
        names = {l.split(" ", 2)[1]: l.split(" ", 2)[2] for l in trace.read_text(errors="replace").splitlines() if l.startswith("name ")}
        waits = sorted(((int(w[1]), w[2], w[3], names.get(w[4], w[4])) for w in (l.split() for l in lines) if w[0] == "wait"), reverse=True)
        held = sorted(((int(w[1]), w[2], names.get(w[3], w[3])) for w in (l.split() for l in lines) if w[0] == "held"), reverse=True)
        counts = [l for l in lines if l.startswith("count")]; slow.sort()
        over = lambda ms: sum(w[0] > ms * 1000 for w in waits)
        print(f"row: {name:12} actions {done} failed {json.dumps(failed)} answers median {slow[len(slow) // 2] * 1000:.0f} ms longest {slow[-1] * 1000:.0f} ms", flush=True)
        print(f"row: {name:12} MAIN WAITS {len(waits)}, all {sum(w[0] for w in waits) / 1000:.0f} ms, over 8 ms {over(8)}, over 100 ms {over(100)}, over 1 s {over(1000)}, longest {[round(w[0] / 1000, 1) for w in waits[:6]]} ms", flush=True)
        for w in waits[:6]: print(f"row:    waited {w[0] / 1000:.1f} ms at {w[1]} for {w[2]} on {w[3]}", flush=True)
        for h in held[:5]: print(f"row:    held {h[0] / 1000:.1f} ms at {h[1]} on {h[2]}", flush=True)
        by = [l for l in lines if l.startswith("bylow ")]
        for one in sorted((by[-1][6:] if by else "").split(";"), key=lambda o: -int(o.rsplit("|", 1)[-1] or 0))[:25]: print(f"row:    off main: {one}", flush=True)
        ok = done > 0
        print(f"row: {name:12} first {counts[0] if counts else None} | last {counts[-1] if counts else None}", flush=True)
    except Exception as e:
        print(f"row: FAILED {name} {e!r} code {p.poll()} said {(d / 'out.txt').read_text(errors='replace')[-2500:]}", flush=True)
    finally:
        stop.cancel()
        for one in load: one.kill()
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True); p.wait(30)
    return ok
seeded = run("trial seeded", False, False, True, 5)
if not seeded and not run("trial fresh", False, False, False, 5): sys.exit("neither start works")
ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x80)
def names(offsets):
    cdb = r"C:\Program Files (x86)\Windows Kits\10\Debuggers\x64\cdb.exe"; known = {}
    for mod in sorted({m for m, _ in offsets}):
        image = app.parent / mod if (app.parent / mod).exists() else pathlib.Path(r"C:\Windows\System32") / mod
        if not image.exists() or mod.lower() == "chrome.dll": continue
        mine = sorted({o for m, o in offsets if m == mod}); script = work / "names.txt"; short = image.stem.replace("-", "_").replace(".", "_")
        script.write_text("".join(f'.printf "NAME {o:x} %y\\n", {short}+0x{o:x}\n' for o in mine) + "q\n")
        said = subprocess.run([cdb, "-z", str(image), "-y", f"{os.environ['PROBE_PDB']};srv*{work / 'sym'}*https://msdl.microsoft.com/download/symbols", "-cf", str(script)], capture_output=True, text=True, errors="replace", timeout=240).stdout
        for line in said.splitlines():
            if "NAME " in line: _, o, *rest = line[line.index("NAME "):].split(" ", 2); known[mod, int(o, 16)] = (rest or [""])[0]
    return known
def show():
    known = names({f for _, out in SNAPS for _, _, st in out for f in st})
    for why, out in SNAPS:
        print(f"==== {why}", flush=True)
        for name, t, st in out:
            lines = [known.get(f) or f"{f[0]}+{f[1]:#x}" for f in st]
            if name != "MAIN" and lines and any(x in lines[0] for x in ("NtWaitFor", "NtRemoveIo", "NtDelay", "NtUser", "ZwWait")): continue
            print(f"-- {name} thread {t}", flush=True)
            for l in lines[:14] + [x for x in lines[14:] if "ardia_app::" in x or "ardia_engine::" in x][:70]: print("   " + l[:300], flush=True)
for n in range(1, 15):
    how = ("lends", "low", "low", "lends")[(n - 1) % 4]; run(f"{how} {n}", True, how, seeded)
show()
