# P4 cache resource impact — 2026-11-29

## Result: stopped fail-closed before any round ran

The requested nine-round comparison did not produce a valid round. The first private-cold round stopped before build execution because live isolation verification found a Docker child `memory.swap.max` of **4294967296** bytes instead of the required zero. The worker was killed and the experiment-owned parent slice was removed. No further rounds were attempted.

This is an intentional fail-closed result, not a performance result. No cache group comparison or direct admission comparison is reported.

## Verified inputs

- Image: `sha256:28c37cb05fcdcde295188ac7ac674bb98ee7c8048b4e9fd0e28045b8edd224ff`
- Source revision: `14cda36b68ca5df18f78837e2f0a771009bdbb53`
- Source tree archive SHA-256: `8482b04c3070a68bf3d44f8411fa2d30e7b745c984701c1d7ac92979838b599b`
- Seed cache was not modified; its pre-run tree hash was recorded as `b2f3d5a4ff68f1ee591a9ce2f88a617d4076729c0d2e5056c36f13c167f6846a`.
- Parent cgroup limits were verified as 4 GiB memory, zero swap, 4 CPUs (`400000 100000`), and parent pids max 528.
- Host `MemAvailable` remained above 8 GiB.

## Failure evidence

The first named container was `p4impact-priva-1-20261129`. The live check observed:

- memory max: 4294967296 bytes, as required
- CPU max: `400000 100000`, as required
- pids max: 512, as required
- **memory swap max: 4294967296 bytes, required 0 — containment failure**

The container was killed before build/test execution. No valid round was counted. The parent slice was removed and no experiment container remains.

## Artifacts

- `manifest.json` — partial run, exact limits and fail-closed reason
- `private-cold-round1-20261129T025333/` — isolated empty cache and fresh work directories; no bulky build tree was produced
- `scripts/p4_cache_resource_impact_20261129.py` — runner used

No image was rebuilt, no seed was rerun, no other groups or experiments were run, and no push occurred.
