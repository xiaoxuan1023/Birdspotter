# Validation — 2026-12-07

## National aggregation

- Source: `data/us_birds_2023_2025.tsv.gz`, 9,271,129,175 compressed bytes; source size and modification time unchanged across the successful run.
- Full gzip stream read successfully; CRC/integrity check passed.
- 248,722,570 rows read; 237,872,292 complete-checklist records; 10,850,278 incomplete-checklist records excluded; 0 out-of-scope rows under the fields retained by the reduced input.
- 1,037 species; 144,715 hotspots; 10,407,182 unique complete checklist groups; 183,996,881 unique bird/checklist detections.
- 486 checklist groups had conflicting dates. Deterministic policy: assign the earliest observed group date to every detection in that hotspot/group. This is a cleaning rule, not evidence of the true observation date.
- 1,143,451 effort rows; 41,020,172 sighting aggregate rows, including both monthly and all-month buckets.
- Successful native aggregation and indexes: 381 seconds; complete pipeline including validation: 536 seconds on this machine.
- Every sighting has a matching effort denominator; no sighting count exceeds its denominator; monthly counts sum to annual counts for both effort and sightings; annual totals match unique-checklist and unique-detection counters; SQLite `quick_check` returns `ok`.
- Original observation data was not modified. Category, approved, locality type and country fields were removed upstream, so scope checks rely on the earlier filter for those fields; retained dates and US state codes were checked directly.

## Native/reference equivalence

Same source, first 250,000 rows:

| Table | Rows | Native versus Python |
|---|---:|---|
| birds | 793 | Exact match |
| hotspots | 36,663 | Exact match, including quoted names and coordinates |
| effort | 133,430 | Exact match |
| sightings | 402,689 | Exact match |

All build counters matched: 239,059 complete rows, 10,941 incomplete rows, 205,321 unique complete checklist groups, 238,463 detections, one group with date conflicts.

## Automated checks

All 14 tests passed with the compiled native helper selected through `BIRDSPOTTER_NATIVE`:

- Complete-checklist denominators, shared-group union and cross-batch deduplication.
- Canonical dates across both one batch and multiple batches.
- Month/state filters, evidence thresholds, scope filtering and sample labels.
- Malformed input, truncated gzip and output overwrite protection.
- Deterministic Top-K ties, empty inputs, K exceeding candidate count, random cases, reversed input order, and database-filtered heap/sort equivalence.
- HTTP request parsing and success/error handler responses without a listening socket.
- Native/Python exact equivalence including quoted/Unicode names, native gzip corruption rejection, and sample cutoff on an incomplete row.

## Real national queries and performance

Bald Eagle and American Robin queries for Michigan in May produced identical ordered results under heap and full sort. Example outputs are in `reports/national_recommendations.json`.

`results_national/` contains the national-index benchmark, raw repeated timings and separate Python allocation peaks. `results/` contains the earlier partial-sample benchmark. Synthetic scaling rows are explicitly labelled and are not observation data. These experiments validate efficiency and result equality, not recommendation quality.

## Practical limits

The runtime disallowed binding a local listening socket. Real HTTP parsing/routes were tested with in-memory connections; browser layout and live server launch were not visually verified here. The user can run `python3 app.py` after extraction. No deployed website or GitHub upload is claimed.

The filtered source excludes empty and fully filtered-out checklists, so derived frequency denominators can be low. Uncorrected effort, observer effects, and seasonal/year variation limit interpretation. Only the first of the three planned recommendation functions is implemented.
