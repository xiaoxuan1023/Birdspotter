# Early hotspot benchmark

Full sort and the bounded heap used the same candidates, Wilson scores, and tie-break rules. The ordered top-K results matched for every experiment.

## Synthetic scaling experiment (K = 10)

| Hotspot candidates | Sort median (ms) | Heap median (ms) | Sort extra Python peak (KiB) | Heap extra Python peak (KiB) |
|---:|---:|---:|---:|---:|
| 1,000 | 0.378 | 0.298 | 148.4 | 3.9 |
| 10,000 | 5.796 | 2.940 | 1482.8 | 3.9 |
| 100,000 | 125.471 | 82.773 | 14828.2 | 3.9 |

## End-to-end queries on the real-data sample (K = 10)

| Query | Candidates | Sort (ms) | Heap (ms) |
|---|---:|---:|---:|
| {"bird": "American Robin", "minimum": 1} | 1548 | 7.840 | 7.570 |
| {"bird": "American Crow", "minimum": 1} | 1425 | 7.283 | 6.865 |
| {"bird": "Northern Cardinal", "minimum": 1} | 1329 | 7.007 | 6.575 |
| {"bird": "Bald Eagle", "state": "MI", "minimum": 1} | 26 | 1.566 | 1.607 |
| {"bird": "Bald Eagle", "month": 5, "minimum": 1} | 55 | 0.942 | 0.912 |

## Interpretation

- Full sort uses O(H log H) selection time and O(H) extra memory. The heap uses O(H log K + K log K) selection time and O(K) extra memory. It streams candidates and sorts the retained K at the end.
- Full sort can be faster with few candidates or when K approaches H.
- Timings are medians of seven runs. Peak Python allocations were measured separately and exclude a prebuilt candidate list.
- End-to-end timings include database reads and scoring. Synthetic timings isolate selection. Index construction was measured separately from query time.
- These runs measure efficiency and ranking agreement. See the [final benchmark](../../../results_complete/ALGORITHM_COMPARISON.md) for the current three-mode comparison.

See [benchmark.json](benchmark.json) for raw timings and settings and [benchmark.csv](benchmark.csv) for the table data.
