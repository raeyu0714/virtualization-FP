#!/bin/sh
set -eu
for i in $(seq 1 10); do
    find /workspace -type f -printf '%p\n' | sort | sha256sum >/dev/null
    sleep 2
done
