#!/usr/bin/env bash
set -uo pipefail
cargo test --locked -p ardia-profile --lib --no-run 2>&1 | tee build.txt | tail -2
B=$(grep -oE 'target[\\/][^)]*\.exe' build.txt | tail -1 | tr '\\' '/'); echo "row: binary $B"; [ -x "$B" ] || exit 1
timeout 100 "$B" raw_lock 2>&1 | grep -E "^test " | cut -c1-140
for _ in $(seq $((2 * $(nproc)))); do python3 -c "while True: pass" & done
bad=0; from=$SECONDS; n=0; while [ $((SECONDS - from)) -lt 120 ] && [ $n -lt 100 ]; do timeout 100 "$B" raw_lock > one.txt 2>&1 || { bad=$((bad + 1)); grep -E "FAILED|panicked" one.txt | head -5; }; n=$((n + 1)); done
echo "row: failed $bad of $n under load in $((SECONDS - from)) s"; kill $(jobs -p); exit $((bad > 0))
