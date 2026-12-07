# Temporal evaluation

Train: 2023–2024. Test: 2025. K=10. Random seed: 507.

Used 1500 of 1500 sampled held-out checklists; 0 had fewer than four eligible species.
Input species and hidden targets are drawn only from birds with at least five training records.
Expose up to ten randomly selected birds, hiding the remaining known species. No 2025 graph edges train the model.

| Recommender | Precision@K | Recall@K | Hit rate | MRR |
|---|---:|---:|---:|---:|
| cooccurrence_graph | 0.3315 | 0.3229 | 0.9080 | 0.6567 |
| global_popularity | 0.2482 | 0.2363 | 0.8233 | 0.4844 |
| random | 0.0121 | 0.0104 | 0.1100 | 0.0318 |

## Distribution stability

Compared 60 species across 874 eligible species shared by both years' profiles.
Mean train/test neighbor overlap@10: 0.6916666666666667.
Random-neighbor overlap@10: 0.011666666666666667.

This is temporal stability, not a claim that the neighbors are biologically interchangeable.

## Limits

- Hidden species from the same checklist are a proxy, not user satisfaction or future discovery.
- The graph uses global co-occurrence; the experiment does not evaluate personalized travel preferences.
- Cold-start species and checklists with too few known species are excluded.
- Distribution overlap measures temporal stability, not biological similarity ground truth.
- Hotspot rankings are historical summaries; future hotspot success was not evaluated here.
