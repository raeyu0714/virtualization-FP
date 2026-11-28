# P4 build environment — 2026-11-29

## Scope

Dedicated Docker build environment plus one bounded attempt to seed ccache and build/test the pinned real ccache C/C++ project. This is not a multi-agent experiment. No P0–P3 runs, scheduler changes, kernel/global swap changes, broad cleanup, home/credential mounts, or push were performed.

## Result: environment built; project build/test not validated

- Dedicated image: `agent-resource-sandbox/p4-build-env:20261129`
- Final image config ID: `sha256:70b433f7603daf6bbb2ff899a6af339ef6e8592398fb6f7299c73bddcf017476`
- Base: `rust:1.88-bookworm@sha256:af306cfa71d987911a781c37b59d7d67d934f49684058f96cf72079c3626bfe0`
- Image contains gcc/g++ 12.2, CMake 3.25.1, Ninja 1.11.1, CTest 3.25.1, ccache 4.7.5, doctest 2.4.9, libxxhash-dev and libzstd-dev. This final image ID was used for the seed invocation; no worker invocation followed.
- Source checkout: `tools/third_party/ccache`, expected clean revision `14cda36b68ca5df18f78837e2f0a771009bdbb53`.
- The seed CMake configure succeeded, finding doctest, xxhash and zstd; the build failed at step 14/129. GCC 12 emitted `-Werror=maybe-uninitialized` in bundled `tl::expected` as instantiated by `argprocessing.cpp`. The attempted CMake variable `WARNINGS_AS_ERRORS=OFF` did not disable the target's developer-mode `-Werror` flags. There is no successful seed cache/build/test result and no worker build/test result.
- Failed seed raw log is `seed.log`; runner traceback is the session task output. Earlier failed attempts and repairs remain documented in `failure.txt` (latest attempt status not represented there reliably).

## Isolation/cleanup

The runner used P2 parent-slice creation and cgroup sampling helpers. During seed execution, parent was read back as memory max 1 GiB, swap max 0, CPU quota 50% (for one worker under existing helper semantics), TasksMax 80. The seed container was observed under this parent; direct live child reads were memory max 768 MiB, swap 0, CPU quota 1.5 CPUs, PIDs 64, with sampled memory/cpu/PID figures recorded by the helper when available. Host MemAvailable remained ~23 GiB. After failed seed, the container exited and the experiment-owned parent slice was explicitly stopped/removed. Other containers were untouched.

## Known engineering issue

`docker_resource_policy.py` creates the project-owned parent and exposes proven live cgroup verification helpers. The current one-shot adapter requires further correctness work: record raw live limit/CPU/peak metrics at the right time; ensure `WARNINGS_AS_ERRORS=OFF` actually maps to target warning configuration (or select a matching toolchain); make failures preserve logs/manifest updates and guaranteed cleanup; and avoid sending the entire 3.22 GB project context when building the image. No further run was started after identifying the compiler warning issue; no success is claimed.

## Artifacts

- `tools/p4-build-env/Dockerfile`
- `scripts/p4_build_env_validate.py` (adapter draft; not validated)
- `experiments/p4-build-env-20261129/image-build.log`
- `experiments/p4-build-env-20261129/image-build-retry.log` if present
- `experiments/p4-build-env-20261129/seed.log`
- `experiments/p4-build-env-20261129/failure.txt`

Dedicated Docker image is intentionally retained. No bulky build tree was copied into the artifacts.
