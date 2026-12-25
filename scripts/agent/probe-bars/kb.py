import http.server, importlib.machinery, importlib.util, os, pathlib, re, subprocess, sys, threading, time, urllib.parse
HERE = pathlib.Path(__file__).resolve().parent
loader = importlib.machinery.SourceFileLoader("film", str(HERE / "film-android"))
film = importlib.util.module_from_spec(importlib.util.spec_from_loader("film", loader)); loader.exec_module(film)
film.ROOT = HERE.parents[2]; OUT = film.OUT = film.ROOT / "target/film-android"; OUT.mkdir(parents=True, exist_ok=True)
T0 = time.time(); LOG = open(OUT / "probe.log", "w", buffering=1)
def note(line):
    text = f"{time.time()-T0:7.2f} {line}"; print(text, flush=True); LOG.write(text + "\n")
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path.startswith("/log?"): note("page  " + urllib.parse.unquote(self.path[5:])); data = b""
        else: data = (HERE / "page.html").read_bytes()
        self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", 8000), H).serve_forever, daemon=True).start()
sdk = pathlib.Path(os.environ["ANDROID_HOME"]); os.environ["PATH"] = f"{sdk/'platform-tools'}:{os.environ['PATH']}"
os.environ.update(JAVA_HOME=os.environ["JAVA_HOME_17_X64"], ARDIA_MOBILE_PROFILE="mobile-ci")
film.run(["sudo", "chmod", "666", "/dev/kvm"]); film.run(["sudo", "rm", "-rf", "/usr/share/dotnet", "/opt/ghc", "/usr/local/share/boost"])
d = film.Device(); image = film.install_sdk(sdk, "36"); prepare = film.PREPARE_SOURCE.read_text()
MAIN = os.environ.get("PROBE_BEFORE")
apks = {"after": film.build("after", prepare)}
if MAIN:
    film.run(["git", "fetch", "--depth", "1", "origin", MAIN], cwd=film.ROOT)
    film.run(["git", "restore", "--source=FETCH_HEAD", "--staged", "--worktree", "--", "apps/android/app/src/main"], cwd=film.ROOT)
    gradle = film.ROOT / "apps/android/app/build.gradle.kts"; gradle.write_text(gradle.read_text().replace(film.TEST_RUNNER, ""))
    apks["before"] = film.build("before", prepare)
    subprocess.run(["./gradlew", "--stop"], cwd=film.ROOT / "apps/android", stdout=subprocess.DEVNULL)
emulator = film.boot(sdk, image, d)
d.shell("settings put global hide_error_dialogs 1; settings put secure immersive_mode_confirmations confirmed; settings put system accelerometer_rotation 0; settings put secure show_ime_with_hard_keyboard 1")
film.until(lambda: "launcher" in d.shell("dumpsys window | grep mCurrentFocus", may_fail=True).lower(), 90)
d.adb("reverse", "tcp:8000", "tcp:8000")
note("keyboard " + d.shell("settings get secure default_input_method").strip())
def shot(n): (OUT / f"{n}.png").write_bytes(d.adb("exec-out", "screencap", "-p", binary=True))
def tap(label, tries=4):
    spot = d.find(label, tries); note(f"tap {label} {spot}")
    if spot: d.shell(f"input tap {spot[0]} {spot[1]}")
    return spot
def page(q="a"): d.start(f"-a android.intent.action.VIEW -d 'http://localhost:8000/page.html?{q}' -p {film.PACKAGE}"); time.sleep(3)
def back(): d.shell("input keyevent KEYCODE_BACK"); time.sleep(1)
def up(): d.shell("input swipe 540 1700 540 500 250"); time.sleep(1.5)
def mode(name, night):
    for other in ("gestural", "threebutton"):
        d.shell(f"cmd overlay {'enable-exclusive --category' if other == name else 'disable'} com.android.internal.systemui.navbar.{other}", may_fail=True)
    d.shell(f"cmd uimode night {'yes' if night else 'no'}"); time.sleep(4)
    note(f"mode {name} night={night} " + d.shell("settings get secure navigation_mode").strip())
SPOTS = {}
def spot(label):
    if label not in SPOTS: SPOTS[label] = d.find(label, 5) or ((540, 330) if label == "FIELDHERE" else None)
    return SPOTS[label]
def history(name):
    text = d.shell("dumpsys input_method", may_fail=True); (OUT / f"{name}.ime.txt").write_text(text)
def movie(name, act, scale):
    d.shell(f"settings put global animator_duration_scale {scale}; settings put global transition_animation_scale {scale}; settings put global window_animation_scale {scale}")
    d.shell("rm -f /sdcard/m.mp4; logcat -c")
    rec = subprocess.Popen(["adb", "-s", f"emulator-{film.PORT}", "shell", "screenrecord --bit-rate 16000000 --time-limit 60 /sdcard/m.mp4"]); time.sleep(1.5)
    note(f"movie {name}")
    try: act(scale)
    finally:
        d.shell("pkill -INT screenrecord", may_fail=True); rec.wait(timeout=30); d.adb("pull", "/sdcard/m.mp4", str(OUT / f"{name}.mp4"), limit=120)
        history(name); (OUT / f"{name}.log").write_text(d.shell("logcat -d -v time", 60, may_fail=True))
        d.shell("settings put global animator_duration_scale 1; settings put global transition_animation_scale 1; settings put global window_animation_scale 1")
def restarts(name):
    log = (OUT / f"{name}.log").read_text(); at = lambda l: sum(float(x) * m for x, m in zip(l.split()[1].split(":"), (3600, 60, 1)))
    hid = [at(l) for l in log.splitlines() if "ImeTracker" in l and "onRequestHide" in l]; gone = [at(l) for l in log.splitlines() if "ImeTracker" in l and "onHidden" in l]
    bare = [at(l) for l in log.splitlines() if "onStartInput(" in l and "inputType=0," in l]
    if hid and gone: note(f"RESULT {name}: keyboard leaves for {gone[-1]-hid[0]:.2f}s, loses its field at {[round(b-hid[0],2) for b in bare if b >= hid[0]]}")
    else: note(f"RESULT {name}: incomplete hid={hid} gone={gone} bare={bare}")
def closing(close):
    def act(scale):
        x, y = spot("New Tab"); d.shell(f"input tap {x} {y}"); time.sleep(3 + 0.5 * scale)
        note("closing at " + d.shell("date +%H:%M:%S.%N").strip()[:12]); d.shell(close); time.sleep(1.5 + 0.5 * scale)
    return act
def field(scale):
    x, y = spot("FIELDHERE"); d.shell(f"input tap {x} {y}"); time.sleep(3 + 0.5 * scale)
    note("closing at " + d.shell("date +%H:%M:%S.%N").strip()[:12]); d.shell("input keyevent KEYCODE_BACK"); time.sleep(1.5 + 0.5 * scale)
def press(label, tries=5):
    at = d.find(label, tries); note(f"press {label} {at}")
    if at: d.shell(f"input tap {at[0]} {at[1]}"); time.sleep(1.5)
    return at
def key(name): d.shell(f"input keyevent KEYCODE_{name}")
def library(row):
    press("Page Menu"); d.shell("input swipe 540 1700 540 500 250"); time.sleep(1.5); press(row)
def find(): press("Page Menu"); press("Find")
def history(): library("History"); press("Search")
def archive(): press("Tabs,"); press("More"); press("Archive"); press("Search"); press("Search Archive")
def settings(): library("Settings"); press("Search Settings")
def deck(): press("Tabs,"); press("Search Tabs")
CASES = [("find", find, "Done"), ("library", history, "Close Search"), ("archive", archive, "Close Archive"), ("result", history, "Bars"), ("settings", settings, "Back"), ("deck", deck, "Bars")]
for side in ("before", "after") if MAIN else ("after",):
    note(f"{side} prepare " + str(film.prepare_app(d, side, apks[side], []))); mode("gestural", True); page("first"); time.sleep(5)
    for name, opens, closes in CASES:
        for turn, scale in enumerate((1, 1, 3) if name in ("find", "library", "archive") else (1, 1)):
            shown = f"{side}-{name}-{scale}-{turn}"
            try:
                page(f"{name}{turn}"); opens(); time.sleep(1.5); at = d.find(closes, 5)
                if name in ("find", "library") and scale == 3: d.shell("input text line"); time.sleep(1.5)
                if not at: note(f"error {shown}: no {closes}"); (OUT / f"{shown}.png").write_bytes(d.adb("exec-out", "screencap", "-p", binary=True)); continue
                def act(scale): time.sleep(0.5); d.shell(f"input tap {at[0]} {at[1]}"); time.sleep(1.5 + 0.5 * scale)
                movie(shown, act, scale); restarts(shown)
            except Exception as e: note(f"error {shown}: {e!r}"[:300])
            for _ in range(3): key("BACK"); time.sleep(0.6)
            d.shell(f"am force-stop {film.PACKAGE}")
    note("crash " + str(film.crash_of_app(d.shell("logcat -d -b crash", may_fail=True))))
emulator.kill()
