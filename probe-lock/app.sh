#!/usr/bin/env bash
set -euo pipefail
T=$(cygpath -u "$RUNNER_TEMP"); D=$(cygpath -u "$AGENT_DOWNLOADS"); py=$(command -v python3 || command -v python); v=0.2.53
u=https://github.com/ardia-browser/ardia/releases/download; mkdir -p "$T/e"
command -v zstd > /dev/null || choco install -y zstandard --no-progress > /dev/null; export PATH="/c/ProgramData/chocolatey/bin:$PATH"
(curl -fsSL --retry 3 -o "$T/setup.exe" "$u/v$v/Ardia-$v-windows-x64-setup.exe"; MSYS_NO_PATHCONV=1 "$T/setup.exe" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /NOICONS "/DIR=$(cygpath -w "$T/ardia")") & a=$!
(curl -fsSL --retry 3 -o "$T/e.zip" "$u/windows-engine-5ebe22ced4b1/ardia-chromium-win-x64.zip"; echo "e49518b7796cfb0f2b01cd49d5a8eaa5e6f099422c5a554be01e85950e669218  $T/e.zip" | sha256sum -c --quiet; cd "$T/e"; 7z x -y "$(cygpath -w "$T/e.zip")" > /dev/null) & b=$!
apps=$(find "$D" -name "artifact.tgz" | head -1); [ -z "$apps" ] || tar -xzf "$apps" -C "$T"
zstd -q -d "$(find "$D" "$T" -name "app.dll.zst" | head -1)" -o "$T/app.dll"
mkdir -p "$T/pdb"; zstd -q -d "$(find "$D" "$T" -name "ardia_app_host.pdb.zst" | head -1)" -o "$T/pdb/ardia_app_host.pdb"
find "/c/Program Files (x86)/Windows Kits/10/Debuggers" -name cdb.exe 2>/dev/null | sed "s/^/row: debugger /" || true
wait $a; wait $b; e=$(dirname "$(find "$T/e" -name chrome.dll | head -1)")
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/windows/assemble-gpui.ps1 -Engine "$(cygpath -w "$e")" -AppDll "$(cygpath -w "$T/app.dll")" -Out "$(cygpath -w "$T/app")" -NoUboSeed -TestBuild -LauncherName Ardia.exe > "$T/assemble.txt" 2>&1 || { tail -20 "$T/assemble.txt"; exit 1; }
mkdir -p "$T/app/Resources"; rm -rf "${T:?}/app/Resources/Extensions"; cp -R "$T/ardia/Resources/Extensions" "$T/app/Resources/Extensions"; : > "$T/app/Ardia.test-build"
PROBE_PDB="$(cygpath -w "$T/pdb")" timeout 2500 "$py" probe-lock/app.py "$(cygpath -w "$T/app/Ardia.exe")" "${1:-50}"
