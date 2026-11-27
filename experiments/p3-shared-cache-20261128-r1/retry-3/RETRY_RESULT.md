# Retry result

Retry 2 (2026-11-28 03:09 +0800) used `rust:1.88-bookworm` and the host ccache binary with host runtime mounts. It reached ccache but failed before compile because the mounted assembler needed `libbfd-2.40-system.so`, unavailable in the image; retained at `retry-2/logs/producer.log`.

Retry 3 (2026-11-28 03:10 +0800) used the same image/compiler family, mounted the available assembler and matching `libbfd-2.42-system.so`, and seeded a new cache from a real C input using `-I/include`. The producer log records a cache miss and successful stored result. Two consumers used distinct UIDs 65534 and 65532, independent Docker invocations, separate writable workspaces, the same absolute include path, `CCACHE_READONLY=1`, and a read-only cache mount. Both logs record `Result: direct_cache_hit`, `Result: local_storage_hit`, and identical output SHA-256 `3980cafb19fcc7afc97b616acd31db5d36948c7d0ddf5321c8fc8fc2b3963d66`. Cache file list and sampled ownership/mode are retained; no consumer write was attempted because ccache read-only mode plus read-only mount is the enforced mechanism. The producer and consumers all used the same pinned host compiler binary (`gcc-13`, Ubuntu 13.3.0) and same ccache binary; no host-built cache was reused.

This proves the mechanism pilot. No formal benchmark has been run yet.
