# BirdSpotter

SI 507 Capstone — a nationwide birdwatching recommendation system using eBird observations. The first feature now recommends public hotspots for a target bird, with month/state filters, evidence counts and two equivalent Top-K algorithms.

## Features and scope

| Planned feature | Current status |
|---|---|
| Recommend hotspots for target bird species | Single-target query implemented; multi-target search remains an extension |
| Recommend new birds based on location and previously observed species | Planned |
| Recommend similar birds based on geographic observation distributions | Planned |

The current implementation covers the first feature and its full-sort versus heap comparison. Graph-based recommendations, multi-target queries and recommendation-quality evaluation are not implemented.

## Run the application

Requires Python 3.9+; the application and query algorithms use only the standard library.

The nationwide SQLite database is a separate 1.3 GiB artifact, not a Git-tracked file. If using the previously delivered national application archive, copy its `data/us_birds.sqlite` into this repository's `data/` directory. Otherwise build it from your own authorized eBird source using the commands below.

```sh
python3 app.py --db data/us_birds.sqlite
```

Open http://127.0.0.1:8501 . Search for `Bald Eagle`, select May and `MI`, then request hotspots. The page can switch between full sort and heap while keeping the same scoring and tie-breaking rules. The server binds only to loopback.

Command-line usage:

```sh
python3 birdspotter.py search Eagle --db data/us_birds.sqlite
python3 birdspotter.py recommend "Bald Eagle" --db data/us_birds.sqlite --state MI --month 5 --top 10 --algorithm heap
python3 birdspotter.py recommend "Bald Eagle" --db data/us_birds.sqlite --state MI --month 5 --top 10 --algorithm sort
```

`--state MI` selects Michigan, `--month 5` selects May, `--top 10` returns up to ten hotspots, and `--algorithm` chooses the Top-K implementation. The default minimum is twenty complete checklist groups. Month zero means all months. Names can be common or scientific names.

## Data and completed aggregation

Source: [eBird Basic Dataset](https://ebird.org/data/download), October 2026 release. The upstream filter retains approved species-level US observations from 2023–2025 at eBird hotspots, selecting fourteen columns. The reduced input no longer contains category, country, approval or locality-type fields; those conditions rely on the upstream filter. Retained dates and US state codes are checked during aggregation.

| Statistic | Count |
|---|---:|
| Input records | 248,722,570 |
| Records from complete checklists | 237,872,292 |
| Incomplete-checklist records excluded | 10,850,278 |
| Out-of-scope records under retained-field checks | 0 |
| Species | 1,037 |
| Hotspots | 144,715 |
| Unique complete checklist groups | 10,407,182 |
| Unique bird/checklist-group detections | 183,996,881 |
| Effort aggregate rows | 1,143,451 |
| Bird/hotspot aggregate rows | 41,020,172 |

The full gzip stream passed its CRC/integrity check. The successful aggregation, indexing and validation pipeline took 536 seconds on the local machine; this is one measured run, not a hardware-independent runtime guarantee. Aggregates include monthly buckets plus month zero for all months.

Build statistics are in [reports/national_metadata.json](reports/national_metadata.json), with real query examples in [reports/national_recommendations.json](reports/national_recommendations.json). Raw observations, database binaries and machine-specific paths are excluded from Git. Published report files contain derived counts and example recommendations.

### Deduplication and recommendation scoring

- Use only `ALL SPECIES REPORTED=1` records.
- Deduplicate by hotspot plus shared `GROUP IDENTIFIER`; otherwise use `SAMPLING EVENT IDENTIFIER`. Merge species within a shared group, and count each species once per group. Individual bird counts are not detection frequencies; `X` means presence.
- There were 486 groups with conflicting dates. Assign the earliest observed group date to all detections in that hotspot/group. The conflict count is retained; this deterministic cleaning rule does not establish the true date.
- Numerator: complete checklist groups reporting the target bird. Denominator: all complete checklist groups represented at that hotspot in the selected month.
- Rank by the Wilson 95% lower-bound score, then detection count descending and hotspot ID ascending. This descriptive ranking penalizes low evidence; it is not a calibrated future sighting probability or a rigorous confidence interval for dependent observational data.
- The source omits empty and fully filtered-out checklists, so denominators can be low. Effort duration, observer skill, distance, and changes across years are not controlled. Only hotspots with target-bird detections and sufficient evidence are eligible.

## Algorithm comparison

Both methods consume exactly the same scored candidate stream and return identical ordered Top-K results.

| Method | Selection time | Extra selection memory |
|---|---|---|
| Full sort | O(H log H) | O(H) |
| Heap retaining K candidates | O(H log K + K log K) | O(K) |

H is the filtered candidate-hotspot count, not the raw observation count. A reversed priority comparator keeps the worst retained candidate at the heap root. The heap implementation streams SQLite rows; it does not materialize every candidate in Python.

```sh
python3 benchmark.py --db data/us_birds.sqlite --repeats 7 --output results_national
```

See [the national-index comparison](results_national/ALGORITHM_COMPARISON.md), [raw repeated measurements](results_national/benchmark.json) and [CSV results](results_national/benchmark.csv). Earlier partial-sample measurements remain in `results/`. Synthetic candidates are labelled separately and test scaling, not recommendation quality.

Each timed case gets a warm-up and seven repetitions; tables report median time. Allocation peaks are measured in separate runs with `tracemalloc`, excluding the prebuilt candidate list for Top-K-only cases. They are extra Python allocations, not total process RSS or native SQLite memory. End-to-end cases include SQL, scoring and selection, with warm cache; offline index construction is separate. Timing order is fixed, and tiny differences can be noise. Five real inputs do not represent every possible query.

## Reproduce preprocessing

Obtain authorized access to the US EBD archive from eBird. With the archive available locally:

```sh
mkdir -p data
set -o pipefail
tar -xOf /path/to/ebd_US_relOct-2026.tar ebd_US_relOct-2026.txt.gz | gzip -dc | LC_ALL=C awk -f filter_birds.awk | gzip -1 -c > data/us_birds_2023_2025.tsv.gz.partial
```

Only rename the partial output after the pipeline and integrity check succeed. Observation files are not distributed in this repository.

## Build the national index

The optional fast aggregator requires a C++17 compiler, zlib and SQLite development libraries. On macOS, these are supplied by the command-line developer tools.

```sh
python3 -u build_fast.py --input data/us_birds_2023_2025.tsv.gz --db data/us_birds.sqlite
```

On macOS, prepend `caffeinate -i` to keep the machine awake during processing. The pipeline scans gzip once, writes 64 deterministic hash partitions, sorts/deduplicates each partition, accumulates monthly and annual aggregates, builds SQLite indexes and validates counts before publishing the output. Temporary partitions are removed after processing. It keeps aggregate dictionaries in memory, with guards of 512 MiB per partition and 50 million keys per dictionary; these are not OS RSS limits. It checks for at least 20 GiB free disk before starting.

A slower, standard-library-only builder remains available:

```sh
python3 -u birdspotter.py build --input data/us_birds_2023_2025.tsv.gz --db data/us_birds.sqlite
```

It processes bounded batches and uses SQLite for exact cross-batch deduplication. Both builders refuse to overwrite existing outputs or working files. Full reads validate gzip integrity. Interrupted builds do not publish a ready database and currently cannot resume; inspect the failure before clearing only that build's working files or selecting a new output name.

## Tests and validation

```sh
python3 -m unittest discover -s tests -v
```

Eleven Python tests run without external dependencies; three native-helper tests are skipped unless the helper is selected:

```sh
c++ -std=c++17 -O3 aggregate_native.cpp -lsqlite3 -lz -o /tmp/birdspotter-native
BIRDSPOTTER_NATIVE=/tmp/birdspotter-native python3 -m unittest discover -s tests -v
```

All fourteen tests passed locally. Native/Python outputs also matched exactly on the first 250,000 real input records. National validation checked denominators, monthly-to-annual sums, global totals and SQLite `quick_check`. Real national queries returned identical sort/heap results. Details and practical limitations are in [VALIDATION.md](VALIDATION.md).

Live listening ports were restricted in the execution environment, so HTTP routes were tested with in-memory connections rather than a visual browser launch. The other two planned recommendation features remain future work.
