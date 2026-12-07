# BirdSpotter

SI 507 Capstone — three nationwide birdwatching recommendation tools using approved, species-level U.S. public-hotspot eBird records from 2023–2025.

**[中文使用与原理说明](HOW_IT_WORKS.zh-CN.md)** · [Current algorithm experiments](results_complete/ALGORITHM_COMPARISON.md) · [Held-out 2025 evaluation](evaluation/TEMPORAL_EVALUATION.md)

## What works

| Feature | Input | Output | Algorithms compared |
|---|---|---|---|
| 1. Find hotspots | One or multiple target species; optional state/month | Ranked hotspots, target coverage, per-bird frequencies, evidence counts | Full sort vs bounded heap |
| 2. Find new birds | Previously seen species; optional state/month | Unseen birds with co-occurrence explanations | All-candidate scan vs adjacency accumulation |
| 3. Find distribution neighbors | One target species | Birds with similar state/month observation profiles | All-bird cosine scan vs exact inverted index |

All three are available in the local web app and CLI. New/similar-bird cards link back to hotspot recommendations. These are historical-data recommendations, not forecasts of trip success.

## Quick start: offline synthetic demo

Python 3.9+ and its standard library are sufficient. No API key, network, compiler or downloaded observations are needed for this demo.

```sh
python3 demo.py
python3 app.py --db data/demo.sqlite --knowledge-db data/demo_knowledge.sqlite
```

Open http://127.0.0.1:8501 . The page explicitly labels these data as synthetic; the fictional hotspots do not link to real eBird locations. The demo builder refuses to overwrite existing demo files. Use `--directory` with a new directory to create another copy.

## Run the nationwide version

Place the two separately packaged databases under `data/`:

- `us_birds.sqlite`: approximately 1.3 GiB, indexed hotspot frequencies.
- `knowledge.sqlite`: approximately 43 MiB, full/train/test co-occurrence and distribution indexes plus held-out checklist cases.

```sh
python3 app.py
```

Or supply their locations explicitly:

```sh
python3 app.py --db /path/to/us_birds.sqlite --knowledge-db /path/to/knowledge.sqlite
```

The server binds only to loopback. Database binaries and observation files are excluded from Git. The separate data archive extracts to `data/` and includes a checksum manifest; code and documentation are maintained here. The repository remains runnable using its synthetic demo.

## Command-line examples

```sh
# One target, Michigan in May, up to ten hotspots
python3 birdspotter.py recommend "Bald Eagle" --db data/us_birds.sqlite --state MI --month 5 --top 10 --algorithm heap

# Multiple targets; only hotspots with historical records of both birds
python3 birdspotter.py recommend "Bald Eagle" "Osprey" --db data/us_birds.sqlite --state MI --month 5 --require-all --algorithm heap

# Exclude the birds already seen and recommend new targets
python3 recommendations.py new --db data/knowledge.sqlite --seen "American Robin" "Northern Cardinal" --state MI --month 5 --algorithm adjacency

# Compare state/month distribution patterns
python3 recommendations.py similar "Bald Eagle" --db data/knowledge.sqlite --algorithm inverted
```

Common names and scientific names are accepted. Duplicate aliases resolve to one species. Up to twenty target/seen species and one hundred returned results are supported. Month zero means all months. Hotspot queries default to at least twenty complete checklist groups; bird recommendations default to five records, with at least five shared groups for graph edges used in scoring.

## Data and finished builds

Source: [eBird Basic Dataset](https://ebird.org/data/download), October 2026 release. The upstream filter retains approved species-level U.S. hotspot observations from 2023–2025 and selects fourteen columns. Category, country, approval and locality-type fields were removed upstream, so those conditions cannot be rechecked from the reduced file. Retained dates, state codes and complete-checklist flags are checked during aggregation.

| Statistic | Count |
|---|---:|
| Input records | 248,722,570 |
| Records from complete checklists | 237,872,292 |
| Incomplete-checklist records excluded | 10,850,278 |
| Species | 1,037 |
| Public hotspots | 144,715 |
| Unique complete checklist groups | 10,407,182 |
| Unique bird/checklist-group detections | 183,996,881 |
| Undirected co-occurrence graph edges | 215,321 |
| State × month profile dimensions | 612 |
| Training checklist groups, 2023–2024 | 6,763,465 |
| Test checklist groups, 2025 | 3,643,713 |
| Date-conflict groups crossing the temporal split | 4 |

Shared checklists are deduplicated by hotspot/group, otherwise by sampling-event ID. Species are unioned within each group. There are 486 date-conflict groups; full-data statistics use the earliest group date. The four groups crossing the 2024/2025 boundary are excluded from both train and test to avoid leakage, while remaining in the full historical model.

Full gzip reads passed CRC checks. Graph marginals and species IDs matched the existing national hotspot index. Profiles and graph weights passed count, normalization and SQLite consistency checks. Reports: [hotspot metadata](reports/national_metadata.json), [knowledge metadata](reports/knowledge_metadata.json), [real examples](reports/complete_examples.json), [independent profile validation](reports/profile_validation.json).

## Scoring and interpretation

**Hotspots.** Frequency is the proportion of represented complete checklist groups reporting a target bird. Rank single targets by the Wilson lower-bound score, then detection count and hotspot ID. For multiple targets, rank first by number of target species with records, then average per-target Wilson score, treating absent targets as zero. Display per-target frequencies separately. Records of every target at a hotspot do not imply that all birds were present on the same checklist or will be seen together.

**New birds.** Build an undirected graph: a bird is a node and a shared checklist creates an edge. Its weight is Jaccard, `shared / (count_A + count_B - shared)`. Average qualifying edge weights to the user's seen birds; exclude seen species. State/month filters only restrict candidates to birds with enough local records; graph scores use global co-occurrence.

**Distribution neighbors.** Each vector contains `state × month` encounter frequencies, normalized by local checklist effort and then L2-normalized. Cosine similarity compares profile shape. It does not measure physical appearance, taxonomy or the probability of seeing the two birds together. The inverted algorithm computes exact similarities, not approximate nearest neighbors.

The source omits empty and fully filtered-out checklists, so frequency denominators can be low. Observer skill, duration, distance, access changes and weather are not controlled. These limitations apply even when algorithms agree perfectly.

## Algorithms and measured performance

| Feature | Baseline | Indexed method | Selection/scoring work |
|---|---|---|---|
| Hotspots | Sort H candidates | Keep a heap of K | O(H log H) vs O(H log K + K log K) |
| New birds | N candidates × S seen birds | Visit seen birds' adjacency lists | O(N × S) vs O(sum of seed degrees) |
| Similar birds | Check query features against every bird | Visit postings for overlapping features | O(N × Fq) vs O(sum of posting lengths) |

Graph/profile scoring is followed by final result sorting. Multi-target SQL also groups/sorts detections before Top-K selection. Inverted accumulation uses extra dictionaries/product lists, trading memory for fewer comparisons. An index need not win on dense inputs; multi-target hotspot queries can be dominated by SQL rather than Top-K selection.

All paired experiments returned identical ordered result dictionaries. Current measured examples (five repetitions, median): American Robin hotspot sort/heap 558/446 ms; new-bird scan/adjacency for Robin + Cardinal 0.90/0.78 ms; Bald Eagle distribution scan/inverted 66.4/31.0 ms. These are local measurements, not latency guarantees. Fixed index/model loading is separate, Python allocation peaks exclude the shared model and native SQLite memory, and small timing differences can be noise.

```sh
python3 benchmark_all.py --sites-db data/us_birds.sqlite --knowledge-db data/knowledge.sqlite --repeats 5
```

Current results are in `results_complete/`; `results/` and `results_national/` retain earlier first-feature experiments for reference.

## Recommendation-quality diagnostics

Train graphs/profiles use 2023–2024 only. Test records are from 2025. A stable hash sampled 6,717 eligible 2025 groups; seed 507 selected 1,500 cases. For each, expose up to ten known birds (at most half) and hide the remaining known species. Species need at least five training records; this is a warm-start test, not a cold-start evaluation.

| New-bird recommender | Precision@10 | Recall@10 | At least one hit |
|---|---:|---:|---:|
| Co-occurrence graph | 33.1% | 32.3% | 90.8% |
| Global popularity | 24.8% | 23.6% | 82.3% |
| Seeded random birds | 1.2% | 1.0% | 11.0% |

For sixty species with adequate records in both periods, train/test distribution neighbors overlap by 69.2% on average at K=10, versus 1.2% for random neighbors. This measures temporal stability, not biological similarity ground truth. Hidden birds from the same checklist are a proxy for interest/discovery, not user satisfaction. Future hotspot success was not evaluated.

```sh
python3 evaluate.py --db data/knowledge.sqlite --cases 1500 --top 10
```

See `evaluation/TEMPORAL_EVALUATION.md` and its JSON for protocol, metrics, examples and limitations.

## Rebuild from authorized source data

Preprocessing retains the original streaming approach:

```sh
mkdir -p data
set -o pipefail
tar -xOf /path/to/ebd_US_relOct-2026.tar ebd_US_relOct-2026.txt.gz | gzip -dc | LC_ALL=C awk -f filter_birds.awk | gzip -1 -c > data/us_birds_2023_2025.tsv.gz.partial
```

Only rename the partial output after a successful pipeline and integrity check. Obtain authorized data access from eBird; observation files are not redistributed in Git.

The fast builders require a C++17 compiler, SQLite and zlib development libraries. App/query/demo code requires only Python's standard library.

```sh
python3 -u build_fast.py --input data/us_birds_2023_2025.tsv.gz --db data/us_birds.sqlite
python3 -u build_knowledge.py --input data/us_birds_2023_2025.tsv.gz --db data/knowledge.sqlite --national-db data/us_birds.sqlite
```

On macOS, prepend `caffeinate -i` to keep the machine awake. Both builders hash-partition observations on disk, sort/deduplicate each partition, validate before publication, and refuse to overwrite existing files. They require at least 20 GiB free disk; each partition has a 512 MiB guard. The hotspot builder bounds aggregate dictionaries at fifty million keys. Knowledge mode bounds its species matrix at five thousand species. These are algorithm guards, not OS RSS limits. Interrupted builds do not publish ready outputs and cannot resume.

`birdspotter.py build` remains a slower standard-library SQLite alternative for hotspots. `reference_knowledge.py` is an independent small-input reference capped at 10,000 rows, used by tests and the offline demo; it must not be used for national data.

## Validation

```sh
python3 -m unittest discover -s tests -v
```

Twenty tests run without a compiler; four native tests are skipped unless selected:

```sh
c++ -std=c++17 -O3 aggregate_native.cpp -lsqlite3 -lz -o /tmp/birdspotter-native
BIRDSPOTTER_NATIVE=/tmp/birdspotter-native python3 -m unittest discover -s tests -v
```

All twenty-four passed locally. Tests include hand-calculated graph/cosine results, independent native/reference equivalence, shared-group deduplication, temporal leakage boundaries, multi-target coverage, filters, aliases, algorithm equality, metrics, and every HTTP API route. JavaScript passed syntax checking.

The execution environment restricts local listening sockets. Live browser/server launch could not be accepted here; the browser also rejected `file://` previews under its HTTP/HTTPS-only policy. Real HTTP parsing and routes were exercised through in-memory connections. No public hosted website is claimed. See `VALIDATION.md` and `DEMO_SCRIPT.md`.
