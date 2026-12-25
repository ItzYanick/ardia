import importlib.machinery, importlib.util, os, pathlib, re, subprocess
ROOT = pathlib.Path(__file__).resolve().parents[3]
loader = importlib.machinery.SourceFileLoader("film", str(ROOT / "scripts/agent/film-android"))
film = importlib.util.module_from_spec(importlib.util.spec_from_loader("film", loader)); loader.exec_module(film)
film.OUT.mkdir(parents=True, exist_ok=True)
sdk = pathlib.Path(os.environ["ANDROID_HOME"])
os.environ.update(JAVA_HOME=os.environ["JAVA_HOME_17_X64"], ARDIA_MOBILE_PROFILE="mobile-ci")
film.run(["sudo", "rm", "-rf", "/usr/share/dotnet", "/opt/ghc"])
film.install_sdk(sdk, "35")
film.run([ROOT / "scripts/mobile/build-android-core.sh", "--abi", "x86_64", "--host"], film.OUT / "core.log", cwd=ROOT)
out = pathlib.Path(os.environ["RUNNER_TEMP"]) / "out"
def gradle(*tests):
    ran = subprocess.run(["./gradlew", "--console=plain", "-Pardia.core.abis=x86_64", "-Pardia.core.prebuilt=true", f"-PardiaBuildRoot={out}", "-x", "buildArdiaCore", ":app:testDebugUnitTest", *[w for t in tests for w in ("--tests", t)]], cwd=ROOT / "apps/android", capture_output=True, text=True)
    said = ran.stdout + ran.stderr
    lines = [l for l in said.splitlines() if re.search(r"FAILED|^e: |AssertionError|at SheetNavigation|expected|w: .*|went wrong|BUILD", l)]
    return ran.returncode, "\n".join(lines[:30]), said
code, lines, said = gradle("*LeavesWithItsKeyboardTest", "*Search*Test", "*SuggestWhileOpenTest", "*AdaptiveLayoutTest")
print("== AS IS", code, lines, flush=True)
if code: print(said[-5000:]); raise SystemExit(1)
UI = ROOT / "apps/android/app/src/main/kotlin/com/ardia/android/ui"
for name, file, old, new in (
    ("find bar goes at once", "PageLayer.kt", "    LeavesWithItsKeyboard(finding, Modifier.fillMaxWidth()) { page, leaving -> FindBar(page, leaving, onClose) }", "    finding?.let { FindBar(it, false, onClose) }"),
    ("library field goes at once", "SearchText.kt", "    LeavesWithItsKeyboard(search, modifier) { shown, leaving ->", "    search?.let { shown -> val leaving = false"),
    ("find takes typing while leaving", "PageLayer.kt", "                            if (!leaving) {", "                            if (true) {"),
    ("find goes on while leaving", "PageLayer.kt", "{ if (!leaving) page.findNext() }", "{ page.findNext() }"),
    ("library takes typing while leaving", "SearchText.kt", "{ if (!leaving) onQuery(it) }", "{ onQuery(it) }"),
    ("find keeps the old words", "PageLayer.kt", "        text = page.find.value?.query.orEmpty()\n", ""),
    ("keys reach the hidden field", "LeavesWithItsKeyboard.kt", "leaving && !it.nativeKeyEvent.isSystem", "false"),
    ("archive without it", "Library.kt", "import androidx.compose.material3.AlertDialog\n", "import androidx.compose.material3.AlertDialog\nprivate const val stray = \"BasicTextField(\"\n"),
):
    path = UI / file; kept = path.read_text(); assert kept.count(old) == 1, name
    path.write_text(kept.replace(old, new)); code, lines, said = gradle("*SearchBarsLeaveTest"); path.write_text(kept)
    failed = re.findall(r"(?m)^\S+Test\S* > .* FAILED$", said); broke = re.findall(r"(?m)^e: .*$", said)
    print(f"== {name}: exit {code}", "BROKEN" if broke else "CAUGHT" if failed else "MISSED", failed, broke[:3], flush=True)
