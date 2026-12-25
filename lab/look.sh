#!/usr/bin/env bash
app=$1 id=$2 out=$PWD/target/auth; mkdir -p "$out"; scripts/ci/ensure-timeout.sh; export PATH="$RUNNER_TEMP/bin:$PATH"
if [ "$app" = release ]; then curl -sfL -o "$RUNNER_TEMP/a.zip" "https://github.com/ardia-browser/ardia/releases/download/v0.2.53/Ardia-0.2.53.zip"; elif [ "$app" = built ]; then cp "$(find "$AGENT_DOWNLOADS" -name artifact.tgz | head -1)" "$RUNNER_TEMP/a.tgz"; mkdir -p "$RUNNER_TEMP/t"; tar -xzf "$RUNNER_TEMP/a.tgz" -C "$RUNNER_TEMP/t"; mv "$(find "$RUNNER_TEMP/t" -name app.zip | head -1)" "$RUNNER_TEMP/a.zip"; fi
if [ -f "$RUNNER_TEMP/a.zip" ]; then ditto -xk "$RUNNER_TEMP/a.zip" "$RUNNER_TEMP/rel"; ditto "$(find "$RUNNER_TEMP/rel" -maxdepth 2 -name "*.app" | head -1)" /Applications/Ardia.app; app=/Applications/Ardia.app; id=$(/usr/libexec/PlistBuddy -c "Print :CFBundleIdentifier" "$app/Contents/Info.plist"); fi
sudo xattr -dr com.apple.quarantine "$app" 2>/dev/null
echo "APP $app $id $(/usr/libexec/PlistBuddy -c "Print :CFBundleShortVersionString" "$app/Contents/Info.plist")"
sw_vers | tr '\n' ' '; echo
ioreg -n Root -d1 | grep -c CGSSessionScreenIsLocked
mkdir -p "$out/Client.app/Contents/MacOS"; swiftc -O lab/client.swift -o "$out/Client.app/Contents/MacOS/client" 2>&1 | grep error
printf '<?xml version="1.0"?><plist version="1.0"><dict><key>CFBundleIdentifier</key><string>test.lab.client</string><key>CFBundleExecutable</key><string>client</string><key>CFBundlePackageType</key><string>APPL</string></dict></plist>' > "$out/Client.app/Contents/Info.plist"; codesign -s - -f "$out/Client.app" 2>/dev/null
python3 -u lab/server.py > "$out/server.log" & server=$!
D=com.apple.LaunchServices/com.apple.launchservices.secure
for scheme in http https; do defaults write $D LSHandlers -array-add "{LSHandlerURLScheme=$scheme;LSHandlerRoleAll='$id';LSHandlerPreferredVersions={LSHandlerRoleAll='-';};}"; done
defaults write $D LSHandlers -array-add "{LSHandlerContentType='public.html';LSHandlerRoleAll='$id';LSHandlerPreferredVersions={LSHandlerRoleAll='-';};}"
for p in $(pgrep -x -u "$(id -u)" lsd); do kill "$p"; done; sleep 4
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$app"
sleep 2
[ -z "${START:-}" ] || { eval "$START"; sleep 8; }
cat > "$RUNNER_TEMP/d.swift" <<'S'
import AppKit
print(NSWorkspace.shared.urlForApplication(toOpen: URL(string: "https://example.com")!)?.path ?? "none")
if CommandLine.arguments.count > 1 { print(NSWorkspace.shared.urlsForApplications(toOpen: URL(string: "https://example.com")!).map(\.path).joined(separator: " | ")) }
S
swiftc "$RUNNER_TEMP/d.swift" -o "$RUNNER_TEMP/d"; for _ in 1 2 3 4 5 6; do now=$("$RUNNER_TEMP/d"); [ "$now" = "$app" ] && break; sleep 2; done; echo "DEFAULT $now"; "$RUNNER_TEMP/d" all | tail -1; defaults read $D LSHandlers | grep -B3 -A1 'https' | tr -d '\n ' ; echo
[ "$now" = "$app" ] || { echo "error: $app is not the default browser"; exit 1; }
exe=$(/usr/libexec/PlistBuddy -c "Print :CFBundleExecutable" "$app/Contents/Info.plist"); up() { pgrep -f "^$app/Contents/MacOS/$exe" >/dev/null && echo yes || echo no; }
[ -z "${FILM:-}" ] || { screencapture -v -V "${FILM}" "$out/film.mov" >/dev/null 2>&1 & film=$!; sleep 2; }
one() { name=$1 page=$2; shift 2; echo "=== $name"; echo "--- $name" >> "$out/server.log"; "$out/Client.app/Contents/MacOS/client" "http://127.0.0.1:8799/$page?$name" "$@" > "$out/$name.log" 2>&1 & c=$!; sleep 3; timeout 10 screencapture -x "$out/$name.png"; [ "$name" != close ] || { sleep 1; osascript -e 'tell application "System Events" to keystroke "w" using command down' 2>&1; }; wait $c; echo "client exit $?"; grep CLIENT "$out/$name.log"; sleep 1.5; timeout 10 screencapture -x "$out/$name-after.png"; }
pid=$(pgrep -f "^$app/Contents/MacOS/$exe" | head -1); echo "PID $pid"
cat > "$RUNNER_TEMP/look.lldb" <<'L'
expr -l objc -O -- (id)[[(Class)NSClassFromString(@"ASWebAuthenticationSessionWebBrowserSessionManager") sharedManager] sessionHandler]
expr -l objc -O -- (id)NSClassFromString(@"ACAuthSessionHandler")
expr -l objc -- (BOOL)[(id)[NSClassFromString(@"NSApplication") sharedApplication] isRunning]
L
look() { echo "--- look $1"; timeout 60 sudo lldb --batch -p "$pid" -s "$RUNNER_TEMP/look.lldb" 2>&1 | grep -vE '^\(lldb\) (command|process)|^Executable|^Architecture' | tail -12; }
look before; one success ok private; look after
[ -z "${STDERR:-}" ] || tail -40 "$STDERR"
log show --last 3m --style compact --predicate 'process == "ardia" AND (subsystem CONTAINS "AuthenticationServices" OR eventMessage CONTAINS[c] "WebAuthentication")' 2>/dev/null | tail -25 | cut -c1-260
log show --last 3m --style compact --predicate '(process CONTAINS "Authentication" OR process CONTAINS "SafariLaunchAgent") AND (eventMessage CONTAINS[c] "browser" OR eventMessage CONTAINS[c] "session")' 2>/dev/null | tail -25 | cut -c1-260
[ -z "${film:-}" ] || wait $film; echo; cat "$out/server.log"; kill $server; ls -la "$out"; exit 0
