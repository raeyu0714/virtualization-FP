#!/usr/bin/env bash
set -eu
ROOT=/workspace/projects/agent-resource-sandbox/experiments/p3-shared-cache-20261128-r1/formal-fivefold
IMG=rust:1.88-bookworm
COMMON=(--network none --memory 256m --cpus 1 --pids-limit 64 --tmpfs /tmp:rw,noexec,nosuid,size=32m -v /workspace/projects/agent-resource-sandbox/ccache-build-formal/ccache:/ccache:ro -v /lib/x86_64-linux-gnu:/lib/x86_64-linux-gnu:ro -v /usr/lib/x86_64-linux-gnu:/usr/lib/x86_64-linux-gnu:ro -v /lib64:/lib64:ro -v /usr/bin/gcc-13:/usr/bin/gcc:ro -v /usr/bin/g++-13:/usr/bin/g++:ro -v /usr/bin/x86_64-linux-gnu-as:/usr/bin/as:ro -v /usr/bin/x86_64-linux-gnu-ld:/usr/bin/ld:ro -v /usr/libexec/gcc:/usr/libexec/gcc:ro -v /usr/lib/gcc:/usr/lib/gcc:ro -v /usr/lib/x86_64-linux-gnu/libbfd-2.42-system.so:/usr/lib/x86_64-linux-gnu/libbfd-2.42-system.so:ro -v "$ROOT/include:/include:ro" -v "$ROOT/work:/work:ro")
printf 'mode,repeat,uid,elapsed_seconds,exit,output_sha256,result,reads,writes\n' > "$ROOT/results.csv"
for mode in private shared; do
  for n in 1 2 3 4 5; do
    private_cache="$ROOT/private/cache-$n"; shared_cache=/workspace/projects/agent-resource-sandbox/experiments/p3-shared-cache-20261128-r1/retry-3/cache
    if [[ $mode == private ]]; then cache=$private_cache; mkdir -p "$cache"; mount=(-v "$cache:/cache:rw"); ro=(); else cache=$shared_cache; mount=(-v "$cache:/cache:ro"); ro=(--read-only); fi
    log="$ROOT/$mode/repeat-$n.log"; before=$(date +%s%N)
    set +e
    readonly_env=(); if [[ $mode == shared ]]; then readonly_env=(-e CCACHE_READONLY=true); fi
    sudo -n timeout 60 docker run --rm --user 65534:65534 "${COMMON[@]}" "${ro[@]}" -e CCACHE_DIR=/cache "${readonly_env[@]}" -e CCACHE_LOGFILE=/tmp/ccache.log "${mount[@]}" --entrypoint /bin/sh "$IMG" -c 'cd /work && /ccache gcc -I/include -c main.c -o /tmp/out.o && sha256sum /tmp/out.o; rc=$?; grep -E "Result:|local_storage_.*(hit|miss)" /tmp/ccache.log 2>/dev/null || true; exit $rc' > "$log" 2>&1
    rc=$?; set -e
    end=$(date +%s%N); elapsed=$(python3 -c "print(($end-$before)/1e9)")
    result=$(sed -n 's/.*Result: \([^ ]*\).*/\1/p' "$log" | head -1 || true)
    reads=$(grep -c 'local_storage_read_hit' "$log" || true); writes=$(grep -c 'Stored ' "$log" || true)
    sha=$(sed -n 's/^\([0-9a-f]\{64\}\)  \/tmp\/out.o$/\1/p' "$log" | head -1 || true)
    printf '%s,%s,65534,%s,%s,%s,%s,%s,%s\n' "$mode" "$n" "$elapsed" "$rc" "$sha" "$result" "$reads" "$writes" >> "$ROOT/results.csv"
  done
done
sha256sum "$ROOT/results.csv" > "$ROOT/results.sha256"
