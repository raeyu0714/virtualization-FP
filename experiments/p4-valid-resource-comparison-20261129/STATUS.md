# P4 valid cache comparison — blocked

This attempt was stopped before running a new one-round-each comparison. The audit of the prior private-warm rounds showed a cacheable ccache hit rate of 1/232 (0.43% overall; 1/116 in the per-phase stats), below the required 95% threshold. No further treatments were launched after that observation.

The requested source, existing image, and seed were not rebuilt. Earlier artifacts under `p4-cache-resource-impact-r2-20261129` and `p4-cache-resource-impact-r3-20261129` are retained as raw, nonqualifying evidence. The incomplete warm round 3 remains marked incomplete. Existing P4.1 logs used `/tmp/work/build` and a separately provisioned ccache binary; this runner's configure/build path and image cannot be assumed equivalent without a controlled protocol correction and authorized follow-up.

No valid three-treatment comparison was completed. Do not infer performance or resource conclusions from these attempts. Hermes should independently inspect raw logs, diagnose why the warm seed produced almost no hits, and decide whether a new protocol is warranted.
