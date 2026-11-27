#!/usr/bin/env bash
set -euo pipefail
BASE=/workspace/projects/agent-resource-sandbox/experiments/p3-shared-cache-20261128-r1
RUN="${1:?run directory}"
IMG=rust:1.88-bookworm
SHARED="$BASE/retry-3/cache"
mkdir -p "$RUN"/{logs,private-cold,private-warm,shared-hit,work}
printf 'mode,repeat,uid,workspace,cache,preparation_seconds,elapsed_seconds,exit_code,program_output,object_sha256,executable_sha256,ccache_result,cache_reads,cache_writes,cache_bytes_before,cache_bytes_after,cpu_time_seconds,cpu_time_status,correctness\n' > "$RUN/results.csv"
COMMON=(--memory 256m --cpus 1 --pids-limit 64 --tmpfs /tmp:rw,nosuid,size=32m -v "$BASE/../../ccache-build-formal/ccache:/ccache:ro" -v /lib/x86_64-linux-gnu:/lib/x86_64-linux-gnu:ro -v /usr/lib/x86_64-linux-gnu:/usr/lib/x86_64-linux-gnu:ro -v /lib64:/lib64:ro -v /usr/bin/gcc-13:/usr/bin/gcc:ro -v /usr/bin/g++-13:/usr/bin/g++:ro -v /usr/bin/x86_64-linux-gnu-as:/usr/bin/as:ro -v /usr/bin/x86_64-linux-gnu-ld:/usr/bin/ld:ro -v /usr/libexec/gcc:/usr/libexec/gcc:ro -v /usr/lib/gcc:/usr/lib/gcc:ro -v /usr/lib/x86_64-linux-gnu/libbfd-2.42-system.so:/usr/lib/x86_64-linux-gnu/libbfd-2.42-system.so:ro -v "$BASE/formal-fivefold/include:/include:ro")
cache_hash() { find "$1" -type f -print0 | sort -z | xargs -0 sha256sum 2>/dev/null; }
cache_bytes() { du -sb "$1" | cut -f1; }
run_op() {
  local mode="$1" n="$2" uid="$3" cache="$4" ro="$5" log="$6" ws="$7" prep="$8"
  mkdir -p "$ws"; chmod 0777 "$ws"; cp "$BASE/formal-fivefold/work/main.c" "$ws/main.c"
  local before after bytes_before bytes_after start end rc result reads writes output obj exe prepval
  before="$RUN/$mode-$n-cache-before.sha256"; after="$RUN/$mode-$n-cache-after.sha256"
  cache_hash "$cache" > "$before"; bytes_before=$(cache_bytes "$cache")
  start=$(date +%s%N)
  set +e
  sudo -n timeout 60 docker run --rm --network none --user "$uid:$uid" "${COMMON[@]}" -v "$ws:/work:rw" -v "$cache:/cache:$ro" -e CCACHE_DIR=/cache -e CCACHE_READONLY=true -e CCACHE_LOGFILE=/tmp/ccache.log --workdir /work --entrypoint /bin/sh "$IMG" -c 'rm -f main.o p3; /ccache gcc -I/include -c main.c -o main.o && gcc main.o -o p3 && output=$(./p3) && printf "PROGRAM_OUTPUT=%s\n" "$output"; sha256sum main.o p3 2>&1; printf "CCACHE_LOG_BEGIN\n"; cat /tmp/ccache.log 2>/dev/null || true; printf "CCACHE_LOG_END\n"' > "$log" 2>&1
  rc=$?; set -e
  end=$(date +%s%N); printf '%s\n' "$(python3 -c "print(($end-$start)/1e9)")" > "$RUN/$mode-$n-elapsed.txt"
  cache_hash "$cache" > "$after"; bytes_after=$(cache_bytes "$cache")
  result=$(sed -n 's/.*Result: \(direct_cache_hit\|cache_miss\).*/\1/p' "$log" | head -1 || true)
  reads=$(grep -c 'Result: local_storage_read_hit' "$log" || true); writes=$(grep -c 'Stored ' "$log" || true)
  output=$(sed -n 's/^PROGRAM_OUTPUT=//p' "$log" | head -1 || true)
  obj=$(sed -n 's/^\([0-9a-f]\{64\}\)  main.o$/\1/p' "$log" | head -1 || true)
  exe=$(sed -n 's/^\([0-9a-f]\{64\}\)  p3$/\1/p' "$log" | head -1 || true)
  prepval=$(cat "$prep")
  local correctness=FAIL
  [[ "$rc" == 0 && "$output" == p3-ok && -n "$obj" && -n "$exe" ]] && correctness=PASS
  if [[ "$mode" == shared-hit && "$result" != direct_cache_hit ]]; then correctness=FAIL; fi
  if [[ "$mode" == private-warm && "$result" != direct_cache_hit ]]; then correctness=FAIL; fi
  printf '%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s\n' "$mode" "$n" "$uid" "$ws" "$cache" "$prepval" "$(cat "$RUN/$mode-$n-elapsed.txt")" "$rc" "$output" "$obj" "$exe" "$result" "$reads" "$writes" "$bytes_before" "$bytes_after" "" unavailable "$correctness" >> "$RUN/results.csv"
}
for n in 1 2 3 4 5; do
  cache="$RUN/private-cold/cache-$n"; mkdir -p "$cache"; chmod 0777 "$cache"; : > "$RUN/prep-zero.txt"; run_op private-cold "$n" 65534 "$cache" rw "$RUN/logs/private-cold-$n.log" "$RUN/work/private-cold-$n" "$RUN/prep-zero.txt"
done
for n in 1 2 3 4 5; do
  cache="$RUN/private-warm/cache-$n"; mkdir -p "$cache"; chmod 0777 "$cache"; ws="$RUN/work/private-warm-$n"; mkdir -p "$ws"; chmod 0777 "$ws"; cp "$BASE/formal-fivefold/work/main.c" "$ws/main.c"; prep_log="$RUN/logs/private-warm-$n-preparation.log"; pstart=$(date +%s%N); set +e; sudo -n timeout 60 docker run --rm --network none --user 65534:65534 "${COMMON[@]}" -v "$ws:/work:rw" -v "$cache:/cache:rw" -e CCACHE_DIR=/cache -e CCACHE_LOGFILE=/tmp/ccache.log --workdir /work --entrypoint /bin/sh "$IMG" -c '/ccache gcc -I/include -c main.c -o main.o; printf "PREPARATION_CCACHE_LOG_BEGIN\n"; cat /tmp/ccache.log 2>/dev/null || true; printf "PREPARATION_CCACHE_LOG_END\n"' > "$prep_log" 2>&1; prc=$?; set -e; pend=$(date +%s%N); prep_seconds=$(python3 -c "print(($pend-$pstart)/1e9)"); printf '%s\n' "$prep_seconds" > "$RUN/prep-private-warm-$n.txt"; rm -f "$ws/main.o"; [[ "$prc" == 0 ]] || exit "$prc"; run_op private-warm "$n" 65534 "$cache" rw "$RUN/logs/private-warm-$n.log" "$ws" "$RUN/prep-private-warm-$n.txt"
done
for n in 1 2 3 4 5; do
  uid=65534; [[ $((n%2)) == 0 ]] && uid=65532
  : > "$RUN/prep-shared-hit-$n.txt"; run_op shared-hit "$n" "$uid" "$SHARED" ro "$RUN/logs/shared-hit-$n.log" "$RUN/work/shared-hit-$n" "$RUN/prep-shared-hit-$n.txt"
done
cache_hash "$SHARED" > "$RUN/shared-cache-after.sha256"
sha256sum "$RUN/results.csv" > "$RUN/results.sha256"
