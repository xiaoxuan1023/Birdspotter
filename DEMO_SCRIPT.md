# BirdSpotter final video walkthrough

Aim for about four minutes. Open the app, `SPEC.md`, and a terminal in the project folder before recording. Enlarge the browser and terminal text enough to read. Use the nationwide eBird pair or a matching local review pair. The exact query examples below work with both. The synthetic demo provides a rehearsal fallback.

## 0:00–1:40 · Show the three modes

Start Streamlit and show the data label at the top of the app.

```sh
streamlit run streamlit_app.py --server.address 127.0.0.1 -- --sites data/us_birds.sqlite --knowledge data/knowledge.sqlite
```

> BirdSpotter helps me choose which birds to look for and where to look. I built it with complete checklists represented in approved eBird records from U.S. public hotspots in 2023 through 2025.

1. **Find hotspots.** Pick **Bald Eagle**, **US-MI**, and **May**. Open the results. Point out **Erie Marsh Preserve/Gun Club** and the count **231 out of 264**. Explain that the counts come from represented complete checklist groups. The ranking uses a Wilson lower bound so the amount of evidence matters alongside the reporting fraction.
2. **Discover new birds.** Pick **American Robin** and **Northern Cardinal** as already seen. Point out a result such as **Blue Jay** and the shared checklist counts in the explanation. Each graph edge records a history of two species occurring on the same checklist, and the app leaves birds you already entered out of the recommendations.
3. **Compare distributions.** Choose **Bald Eagle**. Point to an example score and one of its contributing state/month bins. Explain that the similarity compares the geographic and seasonal shape of historical reports.

## 1:40–2:35 · Explain the algorithm decision

> For the hotspot top 10, a full sort stores and sorts all H eligible hotspots. The bounded heap stores only the best K so far. The root is the weakest entry in the current top K. If a new hotspot ranks higher, it replaces the root. When K is small compared with H, the heap uses O(K) selection memory and avoids sorting all H entries.
>
> For the nationwide American Robin top-10 query, my five-run medians were about 558 milliseconds for full sort and 446 milliseconds for the heap. Both returned the same ordered results. Across the same comparison, the extra Python allocation peak was about 46 MiB for the sort and 20 KiB for the heap. In my two-target Michigan query both took about 113 milliseconds. The filtering and grouping work in SQLite can matter more than top-K selection.

## 2:35–3:30 · Read the falsification line and run the test

Open `SPEC.md` and read its falsification line. In `tests/test_birdspotter.py`, show the four candidate rows and the list of expected hotspot IDs. `L1` and `L2` have the same score and detections, so the ID breaks the tie. A selector that keeps `L2` instead fails the test even if the other selector makes the same mistake.

```sh
pytest tests/test_birdspotter.py -k top_k_ties_and_generator -v
```

## 3:30–4:00 · Explain one limitation

> The denominator is the complete checklist groups represented in our filtered source. A checklist with zero retained observations is missing from that denominator. The numbers describe historical reports in this dataset. A new visit can differ because effort, weather, and access change.
