#!/bin/bash
set -eu
cmake -S /src -B /tmp/build -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DENABLE_TESTING=ON -DENABLE_BENCHMARKS=OFF -DDEPS=LOCAL \
    -DCCACHE_DEV_MODE=OFF -DWARNINGS_AS_ERRORS=OFF \
    -DCMAKE_C_COMPILER_LAUNCHER=ccache -DCMAKE_CXX_COMPILER_LAUNCHER=ccache
cmake --build /tmp/build --parallel 4
ccache --show-log-stats
ctest --test-dir /tmp/build --output-on-failure --no-tests=error
