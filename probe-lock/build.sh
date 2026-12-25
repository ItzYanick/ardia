#!/usr/bin/env bash
set -euo pipefail
out=$PWD/target/lock-app; mkdir -p "$out"
export CARGO_PROFILE_CI_PACKAGE_DEBUG=line-tables-only CARGO_PROFILE_CI_PACKAGE_STRIP=none
timeout 2400 cargo build --locked --profile ci-package -p ardia-app-host --message-format=short 2>&1 | grep -E "^error|: error|Finished" | tail -40
f=$(find target -name ardia_app_host.dll -path '*ci-package*' -not -path '*/deps/*' | head -1); cp "$f" "$out/app.dll"; cp "$(dirname "$f")/ardia_app_host.pdb" "$out/"; echo "row: app $(sha256sum "$out/app.dll" | cut -c1-12)"
command -v zstd > /dev/null || choco install -y zstandard --no-progress > /dev/null; export PATH="/c/ProgramData/chocolatey/bin:$PATH"
zstd -q -T0 -9 --rm "$out/app.dll" "$out/ardia_app_host.pdb"; ls -la "$out"
