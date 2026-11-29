#!/bin/bash
set -u
D=/workspace/projects/agent-resource-sandbox/experiments/p5-security-acceptance-20261130
I=python:3.12.8-slim@sha256:2199a62885a12290dc9c5be3ca0681d367576ab7bf037da120e564723292a2f0
W=/workspace/projects/agent-resource-sandbox/.goal/e4-independent-v1/artifacts/20261126T174707Z-637462/wheels
find "$W" -type f -print0 | sort -z | xargs -0 sha256sum > "$D/cache-before.sha256"
set +e
sudo -n docker run --rm --network=none --read-only --cap-drop ALL --security-opt no-new-privileges --user 21001:21001 --memory 96m --memory-swap 96m --cpus 0.25 --pids-limit 4 --mount type=bind,src="$W",dst=/wheel,readonly --tmpfs /tmp:rw,nosuid,nodev,size=8m "$I" sh -ceu 'test -r /wheel; ! test -w /wheel; python -c "import os; s=open(\"/proc/self/status\").read(); assert \"Uid:\\t21001\" in s; assert int(next(x.split()[1] for x in s.splitlines() if x.startswith(\"CapEff:\")),16)==0; print(\"nonroot,caps-zero,cache-readable\")"; test ! -w /; (python -c "open(\"/wheel/forbidden\",\"w\")" 2>&1 || true); python -c "import socket; socket.create_connection((\"1.1.1.1\",53),1)"' > "$D/isolation-probe.log" 2>&1
printf 'probe_exit=%s\n' "$?" >> "$D/isolation-probe.log"
# parent + child cgroup limits, short-lived CPU and RAM/PID activity, inspect cgroup counters
sudo -n docker run --rm --network=none --read-only --cap-drop ALL --security-opt no-new-privileges --user 21001:21001 --memory 64m --memory-swap 64m --cpus .25 --pids-limit 8 "$I" sh -ceu 'echo parent_cgroup; cat /proc/self/cgroup; (echo child_cgroup; cat /proc/self/cgroup; python -c "import time; end=time.time()+0.4; x=0\nwhile time.time()<end: x+=1" ) & wait; for f in /sys/fs/cgroup/cpu.max /sys/fs/cgroup/memory.max /sys/fs/cgroup/pids.max /sys/fs/cgroup/memory.swap.max; do printf "%s=" "$f"; cat "$f"; done' > "$D/cgroup-probe.log" 2>&1
printf 'cgroup_exit=%s\n' "$?" >> "$D/cgroup-probe.log"
find "$W" -type f -print0 | sort -z | xargs -0 sha256sum > "$D/cache-after.sha256"
cmp "$D/cache-before.sha256" "$D/cache-after.sha256" > "$D/cache-hash-check.log" 2>&1; echo "hash_check_exit=$?" >> "$D/cache-hash-check.log"
