#!/usr/bin/env bash
set -uo pipefail
say() { echo "== $1 at $(date +%T)"; }
show() { grep --line-buffered -aE "FAILED|panicked|^error|^test result|raw_lock|asleep|sleeps|raised|hold one lock" -A4 | cut -c1-260; }
L=crates/ardia-profile/src/raw_lock/lending.rs
say tests; timeout 400 cargo test --locked --no-fail-fast -p ardia-platform -p ardia-profile --lib 2>&1 | show | head -60
say mutants
mutant() { cp $L /tmp/kept.rs; python3 - "$L" "$2" "$3" <<'P' || { echo "MUTANT DOESN'T FIT: $1"; return; }
import sys
p,a,b=sys.argv[1:]; s=open(p,newline="").read(); assert s.count(a)==1, s.count(a); open(p,"w",newline="").write(s.replace(a,b))
P
  echo "-- $1"; timeout 200 cargo test --locked -p ardia-profile --lib raw_lock 2>&1 | grep -aE "^error|^test result|\.\.\. FAILED" | cut -c1-160 | head -8; cp /tmp/kept.rs $L; touch $L; }
mutant "never lends" "seen & LOW != 0 && !is_low(me)" "false && seen & LOW != 0 && !is_low(me)"
mutant "the holder doesn't wait for the lender" "if seen & LENDING != 0 {" "if false && seen & LENDING != 0 {"
mutant "forgets to wake" "wake: seen & AWAITED != 0," "wake: false,"
mutant "lowers after the first of two locks" "let lower = holds == 0 && raised;" "let lower = raised;"
mutant "never lowers" "let lower = holds == 0 && raised;" "let lower = false && holds == 0 && raised;"
mutant "sleeps without saying so" "Take::Await(seen | AWAITED)" "Take::Sleep"
git diff --quiet -- $L || echo "lending.rs differs from the commit only as before"
say clippy; timeout 900 cargo clippy --locked --no-deps -p ardia-platform -p ardia-profile -p ardia-state -p ardia-app --lib --tests -- -D warnings 2>&1 | grep --line-buffered -E "^error|^warning|Finished" -A8 | grep -v f9_busy | head -60
say "under load"; timeout 300 cargo test --locked -p ardia-profile --lib raw_lock --no-run --message-format=json 2>/dev/null > /tmp/build.json
B=$(python3 -c 'import json
for l in open("/tmp/build.json"):
    m=json.loads(l) if l.startswith("{") else {}
    if m.get("executable") and m.get("profile",{}).get("test"): print(m["executable"])' | tail -1); echo "binary $B"
for _ in $(seq 16); do python3 -c "while True: pass" & done
bad=0; from=$SECONDS; n=0; while [ $((SECONDS - from)) -lt 90 ]; do timeout 100 "$B" raw_lock > /tmp/one.txt 2>&1 || { bad=$((bad + 1)); tail -5 /tmp/one.txt; }; n=$((n + 1)); done; echo "row: failed $bad of $n under load"; kill $(jobs -p); wait 2>/dev/null
say measure; timeout 700 cargo test --locked --release -p ardia-profile --test f9_busy -- --ignored --nocapture 2>&1 | grep --line-buffered -E "row:|^error|panicked|test result" -A6
say end
