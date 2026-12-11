# Validation — completed three-feature application

## Nationwide data

The hotspot index processed 248,722,570 input rows from the reduced 2023–2025 U.S. public-hotspot file (9,271,129,175 compressed bytes). It contains 1,037 species, 144,715 hotspots, 10,407,182 unique complete checklist groups and 183,996,881 unique bird/checklist-group detections. Incomplete-checklist rows excluded: 10,850,278. Retained-field scope violations: zero.

The knowledge build independently rescanned the same full source. Gzip CRC passed, source size/modification time remained unchanged, species IDs matched, and all full-data per-species marginal counts matched the national hotspot index. The graph has 215,321 undirected edges and profiles use 612 state/month dimensions. Successful knowledge build including validation: 255 seconds on this machine.

Full historical data use earliest group dates for 486 conflicting-date groups. Four groups cross the 2024/2025 split and are excluded from both train and test to avoid leaking future records. Training has 6,763,465 groups and test has 3,643,713; these plus the four excluded groups equal the full group count.

## Consistency and independent reference

- No graph shared count exceeds either species' marginal. Jaccard weights match integer counts.
- Profile detections do not exceed matching regional effort; profile frequencies match counts/effort; vector squared norms equal one within floating-point tolerance.
- Full/train/test effort totals and full detection totals match counters. SQLite `quick_check` passes.
- Full-data effort denominators for all 612 state/month bins exactly match a separate aggregation of the original hotspot index.
- Independent hotspot-index aggregations for American Robin, Bald Eagle and Snowy Owl exactly match all knowledge-profile detection counts. Maximum normalized-value differences are at most 1.4e-16. See `reports/profile_validation.json`.
- Hand-calculated small fixtures independently verify graph weights, cosine values, shared-group deduplication, multi-target coverage and temporal boundaries. The bounded pure-Python reference matches native birds, marginals, edges, bins and profiles (float tolerance 1e-12).
- The initial hotspot implementation also matched native/Python full tables on 250,000 real rows: 793 species, 36,663 hotspots, 133,430 effort rows and 402,689 sighting rows.

## Automated tests

All **24 tests passed**, including the four optional native tests with the newly compiled helper selected through `BIRDSPOTTER_NATIVE`. Without that variable, twenty standard-library tests run and four native tests skip.

Coverage includes:

- Complete-checklist denominators and shared-group union across batches.
- Date conflicts within/across batches, malformed/truncated gzip, scope checks, sample labels and overwrite protection.
- State/month filters, thresholds, aliases and duplicate targets.
- Exact heap/sort equality, deterministic ties, empty inputs, large K and randomized input orders.
- Multi-target coverage ranking and all-target filtering; per-target frequencies remain bounded.
- Hand-calculated graph/cosine scores, exclusion of seen birds, disjoint vectors, scan/index equality and real work counters.
- Explicit exclusion of 2025-only birds and cross-year conflicting groups from training.
- Hand-calculated evaluation metrics.
- Real HTTP parsing and all feature, static-file, options/info and comparison routes, including error statuses and missing knowledge indexes.

JavaScript passed `node --check web/ui.js`. The offline synthetic demo builds using only Python and keeps synthetic metadata visible.

## Full-data performance

`results_complete/` contains five-repetition current-code experiments for a nationwide single-target query, multi-target Michigan query, three graph inputs and three profile inputs. Every paired algorithm produced identical ordered result dictionaries. Extra Python memory is measured separately from timing; shared indexes, OS RSS and native SQLite memory are excluded. This is not a claim that an index always beats its baseline: multi-target SQL dominates its nearly equal runtimes, and inverted accumulation uses extra memory.

## Held-out quality

Only 2023–2024 edges/profiles train the temporal experiment. A stable hash selected 6,717 eligible 2025 checklist groups; seed 507 selected 1,500 cases. Observed species are a shuffled subset of each checklist; remaining eligible species are hidden. All 1,500 sampled cases had enough warm-start species. No cold-start species occurrences were removed in this particular sample, but the protocol excludes species with fewer than five training records.

Graph Recall@10 is 0.322943, versus 0.236339 for popularity and 0.010384 for random. Graph Precision@10 is 0.331467. Distribution-neighbor stability averages 0.691667 overlap@10 across sixty species, versus 0.011667 random overlap. See `evaluation/` for full protocol and raw report.

These are offline diagnostics, not evidence of real user satisfaction, biological similarity, or future trip success. Future hotspot prediction was not evaluated.

## Browser acceptance limit

The execution environment denied binding local listening sockets. Its browser URL policy separately rejected the local `file://` preview, allowing only HTTP/HTTPS. No workaround was attempted. HTTP parsing/routes were tested with in-memory connections, and HTML/JavaScript/static resources were checked, but a live browser/server visual acceptance test was **not** completed here. The user can run the provided app in their own Terminal. No public hosted deployment or recorded demonstration video is claimed; `DEMO_SCRIPT.md` provides the walkthrough.

## Data interpretation limits

The reduced input cannot recheck approval/category/country/locality-type fields removed upstream. It lacks empty and fully filtered-out checklists. Observer skill, observation duration, travel distance, weather, access changes and within-state geographic detail are not controlled. The co-occurrence graph uses global relationships; state/month filters only restrict candidates. Similarity means state/month distribution shape, not taxonomy or appearance.

## Final submission checks

A local review archive holds real aggregate eBird data and the original data-access terms. In a fresh directory, extraction and the real-data test verified a Michigan-in-May ranking (Erie Marsh, 231/264 complete groups), a Blue Jay discovery result, and a Mallard distribution neighbor. The review database omits individual observation and checklist rows. Nationwide scale and temporal results above use the full builds.

The final suite uses pytest fixtures and assertions. Its contract test checks the exact ordered Top-K results, including a tie at the selection boundary. In a disposable copy I reversed the hotspot-ID tie-break rule. The same test then rejected `L4, L2` at K = 2, where the expected result was `L4, L1`. Both selectors would otherwise agree on the same wrong order.

The Streamlit integration test submits all three queries with the offline demo without a browser. The original HTTP server's local socket restriction described above refers to the earlier app. The GitHub verification workflow installs the declared dependencies, compiles the native helper, runs pytest and checks that the Streamlit server responds.
