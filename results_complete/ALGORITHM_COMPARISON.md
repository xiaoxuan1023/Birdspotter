# All-feature algorithm comparison

5 timed repetitions per case after warm-up; memory measured separately.
All paired algorithms returned identical ordered result dictionaries.

| Feature / query | Algorithm | Median ms | Extra Python peak KiB | Work units |
|---|---|---:|---:|---:|
| 1_hotspots: American Robin / nationwide / all months | sort | 557.536 | 46679.3 | — |
| 1_hotspots: American Robin / nationwide / all months | heap | 446.311 | 20.3 | — |
| 1_multi_hotspots: Bald Eagle + Osprey / MI / May | sort | 112.722 | 800.7 | — |
| 1_multi_hotspots: Bald Eagle + Osprey / MI / May | heap | 112.944 | 36.7 | — |
| 2_new_birds: American Robin + Northern Cardinal | scan | 0.898 | 150.0 | 1914 |
| 2_new_birds: American Robin + Northern Cardinal | adjacency | 0.780 | 217.9 | 1692 |
| 2_new_birds: Bald Eagle + Osprey | scan | 0.888 | 144.1 | 1914 |
| 2_new_birds: Bald Eagle + Osprey | adjacency | 0.768 | 213.5 | 1657 |
| 2_new_birds: Snowy Owl | scan | 0.492 | 62.0 | 958 |
| 2_new_birds: Snowy Owl | adjacency | 0.288 | 85.9 | 374 |
| 3_similar_birds: American Robin | scan | 65.803 | 255.1 | 574800 |
| 3_similar_birds: American Robin | inverted | 31.039 | 5178.3 | 157455 |
| 3_similar_birds: Bald Eagle | scan | 66.437 | 254.0 | 574800 |
| 3_similar_birds: Bald Eagle | inverted | 30.969 | 5178.3 | 157455 |
| 3_similar_birds: Snowy Owl | scan | 13.653 | 132.4 | 100590 |
| 3_similar_birds: Snowy Owl | inverted | 5.737 | 907.4 | 22742 |

## Complexity and interpretation

- Hotspots: full sort O(H log H) versus bounded heap O(H log K + K log K), with O(H) versus O(K) extra selection memory. Multi-target SQL also groups/sorts target detections before selection.
- New birds: scan O(N × S) candidate/seed lookups versus adjacency O(sum of seed degrees) edge visits, followed by scoring and final sorting. Both use exactly the same weighted Jaccard graph.
- Similar birds: scan O(N × Fq) feature checks versus inverted O(sum of query-feature posting lengths) visits, followed by exact dot products and sorting. Both use the same normalized profiles.
- Work units are actual lookup/visit counts; memory figures exclude the shared graph/vector/index snapshot.
- An index can be less helpful on dense data. Extra dictionaries/product lists can trade memory for fewer comparisons.
- Timing improvement is not evidence of recommendation quality. The separate temporal report evaluates hidden-species retrieval and distribution stability.

## Reproduce

```sh
python3 benchmark_all.py --sites-db data/us_birds.sqlite --knowledge-db data/knowledge.sqlite --repeats 5
```
