# P3 Shared Cache validation — 2026-11-28

## Outcome: partial mechanism evidence; formal P3 acceptance not passed

The first Python-slim pilot failed because the host-built ccache binary required unavailable ABI versions. Two bounded repair retries were permitted and retained. Retry 2 reached ccache in `rust:1.88-bookworm` but failed because the assembler required unavailable `libbfd-2.40-system.so`. Retry 3 mounted the available assembler and `libbfd-2.42-system.so`, seeded a **new** cache inside the same image/compiler family, and succeeded.

Two independent Docker consumers (UIDs 65534 and 65532) compiled the same small C input with the same absolute `-I/include` path and identical output SHA-256. Each used a distinct Docker invocation, read-only cache mount, `CCACHE_READONLY=true`, per-consumer `CCACHE_LOGFILE`, and bounded resources. Both logs record `Result: direct_cache_hit` and `Result: local_storage_hit`. An explicit write probe failed with `Read-only file system`; cache evidence is retained under `retry-3/`.

Five exploratory repetitions were then run with hard per-container 60-second timeouts and no downloads. The minimal fixed-input comparison is in `formal-fivefold/results.csv`. All 5 private rows completed successfully with actual `cache_miss`; all 5 shared rows completed successfully with actual `direct_cache_hit`; all output hashes match. Shared elapsed times were 0.134–0.146 s versus private 0.159–0.169 s for this tiny compile. This is a mechanism/cost pilot, not a claim about the full ccache workload.

## Existing evidence inspected and reused only as context

- `experiments/formal-ccache-envfix-20261127-r1/run/preparation.json`: designated producer seeded the pinned ccache checkout using the local compiler. Producer stats show 116 writes and 0 hits / 116 misses.
- `experiments/formal-ccache-envfix-20261127-r1/run/results.json`: the single prior shared-read-only consumer was under the host build environment, not independent Docker consumers. Actual reported stats show 0 hits / 116 misses during cold build and 0 hits / 232 misses after clean+warm rebuild, despite reads. It is valid evidence of no reuse for that setup, not a hit result.
- `experiments/formal-ccache-fivefold-20261127-r5/results.json`: all five shared_readonly arms have cold builds (~72–73 s), then `warm_build` around 0.012–0.013 s. That phase is Ninja's no-op after unchanged outputs, not a clean warm rebuild; stats show 0 hits / 116 misses. It does not qualify as five valid shared-cache warm rebuilds. The uncached/private five-repeat records similarly have no valid clean-warm timing.
- `.goal/hermes-root-probe/formal-ccache-envfix-r1-independent-v1.json` independently confirms direct environment forwarding only for the previously audited uncached/private rows; it does not validate shared hits.
- `.goal/hermes-root-probe/formal-ccache-r5-live-validity-v1.json` independently identifies the unverified resource-envelope/cache accounting limitations; no cross-UID hit validation is established.

## New bounded probe records

- `retry-3/logs/producer.log`, `retry-3/logs/consumer-a.log`, `retry-3/logs/consumer-b.log`, `retry-3/write-probe.log`, `retry-3/evidence.sha256`: successful cross-UID C cache-hit pilot, output hashes, cache evidence, and failed write probe.
- `retry-2/logs/producer.log`: failed ABI/assembler repair attempt.
- `formal-fivefold/run_comparison.sh`, `formal-fivefold/results.csv`, and `formal-fivefold/{private,shared}/repeat-*.log`: five independent 60-second-capped runs per arm, actual miss/hit outcomes, output hashes, and phase elapsed times. Both treatments use clean per-repeat workspaces; private cache starts empty each repetition; shared cache is seeded once and mounted read-only.
- `formal-fivefold/include/p3.h`, `formal-fivefold/work/main.c`: fixed input and absolute include dependency.
- `host-env.txt`, `provenance-hashes.txt`, `input.sha256`, `summary.txt`: environment and earlier raw result summaries.

## Failure detail and boundaries

- Docker server 29.1.3, local `rust:1.88-bookworm` image, host pinned ccache SHA-256 and pinned Ubuntu `gcc-13` 13.3.0 are recorded in `provenance-hashes.txt` / retry logs. The cache was seeded and consumed with the same ccache/compiler environment; prior incompatible producer entries were not used for the hit claim.
- Retry 2's assembler failure is retained. Retry 3's producer/consumer logs establish actual cache hit and successful object output. The five-round results are minimal compile-only repetitions, not the large ccache source build.
- The 5× private/shared comparison measures compilation only, not setup-cost amortization, full build/test, or long-term cache storage economics. No claim beyond this bounded fixed-input comparison is made.
- No downloads, network access, global system changes, or broad cleanup were run.

## Reproduction of the bounded failed probe

The exact Docker invocation shape (one run per UID; timeout 60 seconds) was:

```sh
sudo -n timeout 60 docker run --rm --network none --read-only \
  --user UID:GID --memory 256m --cpus 1 --pids-limit 64 \
  --tmpfs /tmp:rw,noexec,nosuid,size=16m \
  -v /workspace/projects/agent-resource-sandbox/experiments/formal-ccache-envfix-20261127-r1/run/shared_seed:/cache:ro \
  --entrypoint /bin/sh python:3.12.8-slim -c \
  'id; touch /cache/P3_WRITE_PROBE; test -r /cache/3/stats'
```

This checks mount access only; it is intentionally not presented as a ccache build test.

## Independent acceptance audit (authoritative)

**P3 is not complete.** The two consumer logs support ccache direct hits and matching object hashes, and a separate write probe was rejected by the read-only mount. The recorded evidence does not independently establish two distinct workspace contents, a full before/after digest of cache content, linking and execution of the compiled program, or successful workload tests. The pilot acceptance criteria are therefore not fully verified.

The ten exploratory compile-only repetitions compare empty private-cache misses against preseeded shared-cache hits. They are not a matched cold/warm private versus shared experiment: cache preparation cost, per-arm CPU time, storage usage, clean warm rebuilds and complete build/test success are missing. Do not interpret them as the requested five-round formal comparison or a causal speedup. The full runner shows the same host input directory mounted into every invocation. The CSV `writes` field is not a validated write counter: the filtered logs show `Result: local_storage_write` even where that CSV field says zero. Use the ccache result lines as evidence, not that field. The earlier report wording describing these trials as formal or the complete mechanism as passed is superseded by this audit.

Pilot retries were exhausted; no further tests were run. Existing envfix private warm data is one prior host observation, not automatically comparable with these Docker probes. R5 warm phases were Ninja no-ops and cannot serve as warm rebuilds.
