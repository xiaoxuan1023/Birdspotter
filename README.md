# BirdSpotter

SI 507 Capstone — a nationwide birdwatching recommendation system using eBird observations.

## Planned features
- Recommend hotspots for multiple target bird species.
- Recommend new birds based on location and previously observed species.
- Recommend similar birds based on geographic observation distributions.

## Data and current progress
Source: [eBird Basic Dataset](https://ebird.org/data/download), October 2026 release. The preprocessing filter retains approved species-level US observations from 2023–2025 at eBird hotspots, selecting 14 fields. A local streaming run produced approximately 248.7 million records in an 8.6 GiB gzip file; the gzip integrity check passed. These are locally reported results, not an independently reproduced benchmark.

## Reproduce preprocessing
Obtain authorized access to the US EBD archive from eBird. From the repository root, with the archive available locally:
```sh
mkdir -p data
set -o pipefail
tar -xOf /path/to/ebd_US_relOct-2026.tar ebd_US_relOct-2026.txt.gz | gzip -dc | LC_ALL=C awk -f filter_birds.awk | gzip -1 -c > data/us_birds_2023_2025.tsv.gz.partial
```
Only rename the partial file after a successful pipeline and integrity check. Raw and processed observation files are not distributed here.

## Planned algorithms and evaluation
Compare on-demand dictionary/set queries with precomputed weighted graph queries using geographic distribution similarity (Jaccard). Evaluate correctness, preprocessing time, query latency, memory usage and scalability. Recommendations and evaluation are not yet implemented.
