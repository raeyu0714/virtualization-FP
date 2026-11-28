#!/usr/bin/env bash
set -u
ROOT=/workspace/projects/agent-resource-sandbox
OUT=$ROOT/experiments/p4-docker-cache-verification-20261129
SRC=$ROOT/tools/third_party/ccache
IMAGE=agent-resource-sandbox/p4-build-env:20261129
IMAGE_ID=sha256:70b433f7603daf6bbb2ff899a6af339ef6e8592398fb6f7299c73bddcf017476
mkdir -p "$OUT" "$OUT/seed-cache" "$OUT/seed-work" "$OUT/worker-work"
chmod 777 "$OUT/seed-cache" "$OUT/seed-work" "$OUT/worker-work"
printf '%s\n' "$(date -Is)" > "$OUT/start.txt"
git -C "$SRC" rev-parse HEAD > "$OUT/source-revision.txt"
git -C "$SRC" status --porcelain > "$OUT/source-status.txt"
git -C "$SRC" archive --format=tar HEAD | sha256sum > "$OUT/source-tree-sha256.txt"
printf '%s\n' "$IMAGE_ID" > "$OUT/image-id.txt"
cat > "$OUT/seed-command.txt" <<'EOF'
docker run --rm --name p4-cache-seed-20261129 --pull=never --network=none --cpus=4 --memory=4g --memory-swap=4g --read-only --cap-drop=ALL --security-opt=no-new-privileges --tmpfs /tmp:rw,exec,nosuid,nodev,size=2g --mount type=bind,src=tools/third_party/ccache,dst=/src,readonly --mount type=bind,src=experiments/p4-docker-cache-verification-20261129/seed-work,dst=/work --mount type=bind,src=experiments/p4-docker-cache-verification-20261129/seed-cache,dst=/cache --env CCACHE_DIR=/cache --env CCACHE_BASEDIR=/src --env CCACHE_NODIRECT=1 agent-resource-sandbox/p4-build-env:20261129@sha256:70b433f7603daf6bbb2ff899a6af339ef6e8592398fb6f7299c73bddcf017476 sh -ceu 'ccache --zero-stats; ccache --show-stats; cmake -S /src -B /work/build -G Ninja -DCMAKE_BUILD_TYPE=Release -DENABLE_TESTING=ON -DENABLE_BENCHMARKS=OFF -DDEPS=LOCAL -DCCACHE_DEV_MODE=OFF -DWARNINGS_AS_ERRORS=OFF -DCMAKE_C_COMPILER_LAUNCHER=ccache -DCMAKE_CXX_COMPILER_LAUNCHER=ccache; cmake --build /work/build --parallel 4; ctest --test-dir /work/build --output-on-failure; ccache --show-stats'
EOF
cat > "$OUT/worker-command.txt" <<'EOF'
docker run --rm --name p4-cache-worker-20261129 --pull=never --network=none --cpus=4 --memory=4g --memory-swap=4g --read-only --cap-drop=ALL --security-opt=no-new-privileges --tmpfs /tmp:rw,exec,nosuid,nodev,size=2g --mount type=bind,src=tools/third_party/ccache,dst=/src,readonly --mount type=bind,src=experiments/p4-docker-cache-verification-20261129/worker-work,dst=/work --mount type=bind,src=experiments/p4-docker-cache-verification-20261129/seed-cache,dst=/cache,readonly --env CCACHE_DIR=/cache --env CCACHE_BASEDIR=/src --env CCACHE_NODIRECT=1 --env CCACHE_READONLY=true agent-resource-sandbox/p4-build-env:20261129@sha256:70b433f7603daf6bbb2ff899a6af339ef6e8592398fb6f7299c73bddcf017476 sh -ceu 'if touch /cache/.negative-write-probe 2>/dev/null; then echo NEGATIVE_WRITE_PROBE=FAILED; exit 91; else echo NEGATIVE_WRITE_PROBE=PASSED; fi; ccache --show-stats; cmake -S /src -B /work/build -G Ninja -DCMAKE_BUILD_TYPE=Release -DENABLE_TESTING=ON -DENABLE_BENCHMARKS=OFF -DDEPS=LOCAL -DCCACHE_DEV_MODE=OFF -DWARNINGS_AS_ERRORS=OFF -DCMAKE_C_COMPILER_LAUNCHER=ccache -DCMAKE_CXX_COMPILER_LAUNCHER=ccache; cmake --build /work/build --parallel 4; ctest --test-dir /work/build --output-on-failure; ccache --show-stats'
EOF

docker_cmd() { local name=$1 log=$2; shift 2; local start end rc mem; start=$(date +%s.%N); timeout --signal=TERM --kill-after=10s 300s "$@" >"$log" 2>&1 & local pid=$!; while kill -0 "$pid" 2>/dev/null; do mem=$(awk '/MemAvailable:/ {print $2*1024}' /proc/meminfo); printf '%s %s\n' "$(date -Is)" "$mem" >> "$OUT/meminfo-samples.log"; if [ "$mem" -lt 8589934592 ]; then echo "MEMAVAILABLE_BREACH $mem" >> "$OUT/stop.log"; sudo -n docker kill "$name" >/dev/null 2>&1 || true; break; fi; sleep 1; done; wait "$pid"; rc=$?; end=$(date +%s.%N); printf '{"name":"%s","rc":%d,"elapsed_seconds":%.3f}\n' "$name" "$rc" "$(awk -v a="$start" -v b="$end" 'BEGIN{print b-a}')"; return "$rc"; }

echo SEED_START=$(date -Is)
set +e
docker_cmd p4-cache-seed-20261129 "$OUT/seed.log" sudo -n docker run --rm --name p4-cache-seed-20261129 --pull=never --network=none --cpus=4 --memory=4g --memory-swap=4g --read-only --cap-drop=ALL --security-opt=no-new-privileges --tmpfs /tmp:rw,exec,nosuid,nodev,size=2g --mount type=bind,src="$SRC",dst=/src,readonly --mount type=bind,src="$OUT/seed-work",dst=/work --mount type=bind,src="$OUT/seed-cache",dst=/cache --env CCACHE_DIR=/cache --env CCACHE_BASEDIR=/src --env CCACHE_NODIRECT=1 "$IMAGE_ID" sh -ceu 'ccache --zero-stats; ccache --show-stats; cmake -S /src -B /work/build -G Ninja -DCMAKE_BUILD_TYPE=Release -DENABLE_TESTING=ON -DENABLE_BENCHMARKS=OFF -DDEPS=LOCAL -DCCACHE_DEV_MODE=OFF -DWARNINGS_AS_ERRORS=OFF -DCMAKE_C_COMPILER_LAUNCHER=ccache -DCMAKE_CXX_COMPILER_LAUNCHER=ccache; cmake --build /work/build --parallel 4; ctest --test-dir /work/build --output-on-failure; ccache --show-stats'
seed_rc=$?
echo SEED_RC=$seed_rc
if [ "$seed_rc" -ne 0 ]; then exit "$seed_rc"; fi
sha256sum <(tar -cf - -C "$OUT/seed-cache" .) > "$OUT/cache-before-worker.sha256"
set +e
docker_cmd p4-cache-worker-20261129 "$OUT/worker.log" sudo -n docker run --rm --name p4-cache-worker-20261129 --pull=never --network=none --cpus=4 --memory=4g --memory-swap=4g --read-only --cap-drop=ALL --security-opt=no-new-privileges --tmpfs /tmp:rw,exec,nosuid,nodev,size=2g --mount type=bind,src="$SRC",dst=/src,readonly --mount type=bind,src="$OUT/worker-work",dst=/work --mount type=bind,src="$OUT/seed-cache",dst=/cache,readonly --env CCACHE_DIR=/cache --env CCACHE_BASEDIR=/src --env CCACHE_NODIRECT=1 --env CCACHE_READONLY=true "$IMAGE_ID" sh -ceu 'if touch /cache/.negative-write-probe 2>/dev/null; then echo NEGATIVE_WRITE_PROBE=FAILED; exit 91; else echo NEGATIVE_WRITE_PROBE=PASSED; fi; ccache --show-stats; cmake -S /src -B /work/build -G Ninja -DCMAKE_BUILD_TYPE=Release -DENABLE_TESTING=ON -DENABLE_BENCHMARKS=OFF -DDEPS=LOCAL -DCCACHE_DEV_MODE=OFF -DWARNINGS_AS_ERRORS=OFF -DCMAKE_C_COMPILER_LAUNCHER=ccache -DCMAKE_CXX_COMPILER_LAUNCHER=ccache; cmake --build /work/build --parallel 4; ctest --test-dir /work/build --output-on-failure; ccache --show-stats'
worker_rc=$?
echo WORKER_RC=$worker_rc
sha256sum <(tar -cf - -C "$OUT/seed-cache" .) > "$OUT/cache-after-worker.sha256"
printf '{"seed_rc":%d,"worker_rc":%d,"finished":"%s"}\n' "$seed_rc" "$worker_rc" "$(date -Is)" > "$OUT/result.json"
exit "$worker_rc"
