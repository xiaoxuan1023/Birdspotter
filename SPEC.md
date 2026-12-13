# BirdSpotter specification

## 1. What the system does

BirdSpotter helps a U.S. birder choose a place to look for a bird or decide which bird to look for next. The CLI and Streamlit interface offer three queries over historical eBird data.

| Query | Input | Output and ordering |
|---|---|---|
| Find hotspots | 1–20 target species, optional state and month, minimum number of complete checklist groups (default 20) | Up to K hotspots, including the number of checklist groups and per-target reporting frequencies. Rank by target coverage, mean per-target Wilson lower bound (95%, with zero for absent targets), total target detections, then ascending hotspot ID. When requested, retain only hotspots with a record for every target. |
| Discover new birds | 1–20 species already seen, optional state and month, minimum species detections and shared groups (both default 5) | Up to K unseen species. Rank by mean qualifying Jaccard edge weight across input species (missing edges contribute zero), then ascending scientific name. Show qualifying shared-group counts. State and month filter candidate availability. Edge weights use the full geographic scope of the graph. |
| Compare distributions | One species and a minimum detection count (default 5) | Up to K other species. Rank by descending cosine similarity of normalized state × month reporting profiles, then ascending scientific name. Return only positive scores and show up to three state/month bins with the largest contributions. |

Common and scientific names are accepted. Repeated names and aliases for a species count once. Select K from 1 to 100 (default 10), a calendar month or all months, and an available state or all states. Queries with valid inputs and no eligible candidates return an empty list.

The datasets represent historical reporting patterns. Observer skill, effort and access can change. A multi-target hotspot can have records of its targets on different checklists. Distribution similarity compares geographic and seasonal patterns.

## 2. Data contract

**Primary source.** eBird Basic Dataset, United States, October 2026 release, from the Cornell Lab of Ornithology. The source is a tab-separated observation table in a compressed archive. `filter_birds.awk` retains approved species-level U.S. records from public hotspots (`LOCALITY TYPE = H`) between 2023-01-01 and 2025-12-31. Its fixed positions assume the release's EBD column order. The script keeps these 14 fields:

| Fields | Role |
|---|---|
| Common name, scientific name, observation count | Identify species and validate the source count. Each species contributes at most one detection per checklist group regardless of reported individuals. `X` is a presence record. |
| State code, county, county code | State code supports filtering and profile bins. County fields are retained in the reduced file for context. |
| Locality, locality ID, latitude, longitude | Public-hotspot identity and display fields. Locality ID is the hotspot key. |
| Observation date, sampling event identifier, all species reported, group identifier | Date provides month/year. Keep complete checklists for analysis (`ALL SPECIES REPORTED = 1`). At each hotspot, deduplicate by group ID when present and by event ID otherwise. Union species within the group, then use the earliest date if member dates differ. |

The hotspot index stores effort and unique species detections by hotspot and month. Reporting frequency is detections divided by represented complete checklist groups. The knowledge index stores per-species detection counts, unordered pair counts and corresponding Jaccard scores, and reporting frequencies per state/month bin. Divide by the total effort for that bin and L2-normalize each profile before comparing it. For the temporal evaluation, groups crossing the end of 2024 are excluded from both the 2023–2024 training split and the 2025 test split.

A checklist group is represented only if at least one eligible observation remains in the filtered source. Empty and entirely filtered-out checklists are outside the denominator. Filtering uses the raw approval, country, category and locality-type columns before reduction. The builders can validate date, state, and complete-checklist fields from the reduced file. The October release is needed to reproduce the published national counts and timings exactly.

**Regional eBird input.** `build_regional.sh` accepts an authorized regional EBD ZIP with the same column layout and applies the same filter and builders to the dates and region available in the archive. Counts, co-occurrence and distributions are scoped to that archive.

**Optional review data.** The real-data review archive, when separately available, contains selected bird species and hotspot records from the full build in aggregate form. Its graph and distribution profiles retain national aggregates for the selected species, and hotspot rankings are limited to the packaged sites. It contains only the full historical split and omits checklist-level data and held-out cases. Select the nationwide databases for complete coverage and temporal evaluation. An optional synthetic fixture is generated entirely by `demo.py` for offline development and is identified as synthetic in its metadata.

[eBird data access](https://ebird.org/data/download) · [eBird data access terms](https://www.birds.cornell.edu/home/ebird-data-access-terms-of-use/)

## 3. Data-structure and algorithm decisions

The main decision is to stream hotspot candidates through a **bounded heap** and use a full sort as the reference. Both use the same total ordering. The heap root is the worst retained candidate. After each input row, the heap contains the best K candidates seen so far, or all candidates if fewer than K have been seen. This invariant allows the algorithm to discard a candidate as soon as it cannot improve the current top K. Sorting the retained K gives the same ordered result as sorting the entire stream.

| Operation | Chosen approach | Straightforward alternative |
|---|---|---|
| Select top K among H scored hotspots | Bounded heap takes O(H log(K + 1) + K log K) time and O(K) extra space. | Full sort takes O(H log H) time and O(H) extra space. |
| Score N eligible candidates from S seen species | Visit neighbors of each seen species and accumulate scores. O(sum of the S seed degrees) scoring after building the eligibility set. | Look up each candidate against each seen species. O(N × S) scoring after building the same eligibility set. |
| Score similarity for a query with F nonzero profile bins and N eligible profiles | Inverted index visits the per-bin postings lists. O(sum of the F posting-list lengths + F log F) scoring and bin ordering. | Scan eligible profiles with O(N × F + F log F) scoring and bin ordering. |

Hotspot scoring and SQLite candidate selection are shared by both hotspot algorithms. For D matching detection rows and T distinct targets, multi-target grouping and score calculation require O(D + H × T) Python work after SQLite produces its ordered rows. The SQLite join and sort can dominate the total time. Both bird-ranking features also sort C positive-scoring candidates in O(C log C) time and construct evidence for up to K birds. New-bird evidence looks up S edge weights per returned bird and sorts matching evidence. Distribution evidence compares overlapping profile bins and sorts their contributions for each returned bird. Graph and inverted-index construction happen once per loaded model. Building the graph adjacency lists costs O(E) for E edges, and building the inverted index costs O(P) for P nonzero profile entries.

In five timed repetitions of a nationwide American Robin top-10 query, median times were **558 ms for full sort** and **446 ms for the heap**. Extra Python allocations peaked at about **45.6 MiB** and **20 KiB**, respectively. The MI/May Bald Eagle + Osprey query took about **113 ms** under either method, consistent with its shared SQL and scoring work dominating selection. Indexed distribution lookup for Bald Eagle took **31 ms** versus **66 ms** for a scan and used more temporary Python memory. These are end-to-end local query measurements with separate allocation measurements. They exclude model loading and do not measure native SQLite memory. [Reproducible benchmark and raw results](results_complete/ALGORITHM_COMPARISON.md)

## 4. Falsification line

If either hotspot selector returns anything other than `L4, L1` for the four-candidate fixture at K = 2 in `test_top_k_ties_and_generator`, the Top-K contract is broken.

Run `pytest tests/test_birdspotter.py -k top_k_ties_and_generator -v`. The hard-coded expected order catches a shared tie-break bug even if both algorithms make the same mistake.
