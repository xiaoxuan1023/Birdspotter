# Two-minute demonstration script

Use the national dataset when showing real results. If using `python3 demo.py`, explicitly identify it as synthetic rather than reading the national counts aloud.

1. Start `python3 app.py`, open http://127.0.0.1:8501, and point to the nationwide data-status line.
2. Feature 1: click the example, selecting Bald Eagle and Osprey in Michigan in May. Show target coverage and separate per-species frequencies; toggle the all-target requirement. Click the algorithm comparison and explain why equal answers matter.
3. Feature 2: select American Robin and Northern Cardinal as previously seen birds. Show Blue Jay or another returned candidate, read the shared-checklist evidence, and note that already-seen birds are excluded. Click “去哪里看” to connect new-bird discovery to hotspot planning.
4. Feature 3: select Bald Eagle. Explain why Mallard can have a similar geographic/seasonal profile even though the two birds look different. Show the contributing state/month dimensions and compare scan/inverted algorithms.
5. Open `results_complete/ALGORITHM_COMPARISON.md`. Explain the speed/memory tradeoff: the heap retains fewer hotspot candidates, adjacency skips unrelated nodes, and inverted accumulation spends extra memory to skip zero-overlap comparisons.
6. Open `evaluation/TEMPORAL_EVALUATION.md`. Training uses 2023–2024 and test uses 2025. The graph recovered 32.3% of hidden species, compared with 23.6% for popularity and 1.0% random. This is an offline proxy, not a guarantee of future sightings.
7. End with limitations: missing empty/fully filtered-out checklists, observational effort differences and coarse state/month geography. All three functional features are implemented; no public deployment or real-user field study is claimed.

The execution host restricted listening sockets. If a browser cannot connect on the user's machine, check the terminal for server errors, confirm the database paths, and try another port with `--port 8502`.
