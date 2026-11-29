# P4.2.1 Patch B Shared Read-only — closeout

One replacement Patch B shared-readonly pilot completed build and CTest. The original interrupted B shared record is retained separately. The prior three completed arms were not rerun. See `comparison.csv` and raw logs in this directory, and `../p4-partial-cache-pilots-20261129/` for the other arms.

- Real historical patch: reverse apply of `13224f01c674c737a3e418cf8e1a2b194085dc7d` to baseline `14cda36b68ca5df18f78837e2f0a771009bdbb53`; exact diff and apply check retained.
- Same existing seed and image local ID `sha256:28c37cb05fcdcde295188ac7ac674bb98ee7c8048b4e9fd0e28045b8edd224ff`, source `/src`, build `/work/build`, four CPUs, 4 GiB RAM, zero swap, live limits verified. No image or seed rebuild.
- Build: 92 hits, 24 misses, 116 cacheable calls (79.31%); wall 16.981 s; cgroup CPU 57.835 s; kernel cgroup memory.peak at build end 1,222,975,488 bytes (peak since container start, not a reset phase-specific peak); sampled build memory.current maximum 1,157,918,720 bytes. Complete series and raw cgroup snapshots retained.
- Build stats and `build-pretest-record.json` saved before CTest. CTest exit 0, 53 total, 21 skipped (not equivalent to 53 executed); test log preserved. Readonly negative write probe passed; seed tree SHA-256 before and after `b2f3d5a4ff68f1ee591a9ce2f88a617d4076729c0d2e5056c36f13c167f6846a`.
- Experiment round duration 55.34 s. After successful build and CTest the runner exited 1 because unprivileged cleanup could not remove container-created root-owned `.ninja_deps`. The exact stderr and status remain; this is not presented as runner exit 0. Project-specific work directory then removed via scoped root deletion, verified absent. Exact container `p4pilot-86b80dd3` verified absent; `arsb-p4pilot-eb3197a0.slice` read back inactive and cleanup record reports removed.

## Comparison (one observation per condition)

- A warm: 114/116 hits, 6.363 s wall, 17.686 s CPU, sampled peak 408,940,544 bytes.
- A shared: 114/116 hits, 6.359 s wall, 17.865 s CPU, sampled peak 396,541,952 bytes.
- B warm: 92/116 hits, 16.957 s wall, 58.364 s CPU, sampled peak 1,185,513,472 bytes.
- B shared: 92/116 hits, 16.981 s wall, 57.835 s CPU, sampled peak 1,157,918,720 bytes.

B warm and shared show the same hit counts and similar measured costs in these single pilots; no statistical or general admission-budget conclusion follows. `mounted_cache_unchanged=false` for the writable private cache is expected to describe the copied cache itself, not a claim that the original shared seed was modified.
