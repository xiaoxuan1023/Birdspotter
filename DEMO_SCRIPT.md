# BirdSpotter recording guide

Target length: 4 minutes 20 seconds. Record the terminal and browser with the microphone on. Read the lines in quotation blocks or explain them in your own words. The stage directions are for rehearsal.

## Before recording

Use three terminal tabs in the project root. Leave the first command ready to run on camera. The commands below assume the national databases are in `data/national/`. If you followed the README's nationwide build, use `data/us_birds.sqlite` and `data/knowledge.sqlite` instead.

**A · Nationwide app** — run at the start of the recording.

```sh
python3 app.py --db data/national/us_birds.sqlite --knowledge-db data/national/knowledge.sqlite --port 8502
```

**B · Synthetic demo** — prepare before recording. Run the first command once in a clean checkout. If the two demo files already exist, run only the second command.

```sh
python3 demo.py
python3 app.py --db data/demo.sqlite --knowledge-db data/demo_knowledge.sqlite --port 8503
```

**C · Test** — activate the environment with pytest installed. Type the command below and wait until the test segment to press Return.

```sh
pytest tests/test_birdspotter.py -k top_k_ties_and_generator -v
```

Prepare browser tabs for the [national app](http://127.0.0.1:8502/), [synthetic demo](http://127.0.0.1:8503/), [benchmark table](results_complete/ALGORITHM_COMPARISON.md), [specification, section 4](SPEC.md#4-falsification-line), and [test file](tests/test_birdspotter.py). Find `def test_top_k_ties_and_generator` in the test file. Zoom in enough to read the four rows and the assertion. Use an empty tab for the national app until A starts.

## 0:00–0:20 · Start the nationwide app

Press Return in A. Open the local URL ending in 8502. Click the arrow beside the empty bird search, scroll briefly, and type Bald Eagle.

> Hi, I’m Xiaoxuan. BirdSpotter helps birders decide where to go and what to look for next. I downloaded the U.S. eBird Basic Dataset and filtered it to approved species records at public hotspots from 2023 through 2025. This national build covers 1,037 species.

## 0:20–0:55 · Find hotspots

Select **Bald Eagle**, **MI**, **May**. Keep **10** results. Click **Find hotspots**. Point to the first row and the reporting rate.

> Suppose I want to see a bald eagle in Michigan in May. Erie Marsh comes up first. Here, 231 out of 264 complete checklist groups reported a bald eagle. That’s 87.5 percent. I group shared checklists so people on the same outing count once. The ranking uses a Wilson lower bound to account for sample size.

## 0:55–1:25 · Discover birds

Click **Discover birds**. Reset **State** to **All states** and **Month** to **All months**. Select **American Robin** and **Northern Cardinal** one at a time. Click **Discover birds** in the form. Point to Blue Jay and the two shared counts.

> Now I’ve seen an American robin and a northern cardinal. What else might I look for? Blue Jay ranks first. Each bird is a node in a graph. For each pair, I divide the number of checklist groups reporting both birds by the number reporting either bird. I average those scores across the birds I entered.

## 1:25–1:50 · Compare distributions

Click **Compare distributions**, select **Bald Eagle**, and click the form button. Show Mallard and its top overlaps.

> Here I’m comparing where and when birds are reported. Each species has a vector of reporting rates by state and month. Mallard scores about 0.83 in cosine similarity to Bald Eagle. Alaska in April is one of the biggest contributors to that overlap.

## 1:50–2:15 · Show the reproducible demo

Switch to B and show the explicit demo filenames. Switch to 8503. Select **Bald Eagle**, **MI**, **June**, then click **Find hotspots**. Show **Synthetic hotspot LDEMO2**.

> The real data requires eBird access. The README explains how to build the databases from an authorized download. To try the same code immediately, you can run demo dot py. This second window uses synthetic checklists for six species at three fictional hotspots. The results here are only for testing the software.

## 2:15–3:05 · Explain one algorithm trade-off

Show the first two data rows of the benchmark table. Point to the median times and then the peak allocation column.

> For the ten best hotspots, I compared sorting every candidate with keeping a heap of size ten. The weakest of those ten stays at the root. When a better site arrives, it replaces the root. That means the heap only needs space for ten candidates, even when there are thousands of matches.
>
> In the nationwide American Robin query across all months, the median of five runs was 558 milliseconds for sorting and 446 for the heap. Both returned the same ranking. The heap also used much less extra Python memory. For the smaller Michigan query below, both took about 113 milliseconds.

## 3:05–4:00 · Read, show and run the falsification test

Open section 4 of SPEC.md. Read the sentence exactly, pronouncing the identifiers as words.

> If either hotspot selector returns anything other than L4, L1 for the four-candidate fixture at K = 2 in test_top_k_ties_and_generator, the Top-K contract is broken.

Show the four entries in the test file, then the expected list and `expected[:k]`.

> L4 has the highest score. L1 and L2 tie on score and detections, so the smaller ID wins. If both algorithms used the same backwards tie-breaker, they could agree and still be wrong. That’s why I check both against a known answer.

Switch to C, press Return, and wait for **PASSED**.

> Both selectors passed this test, including the tie at the cutoff.

## 4:00–4:20 · Close with one limitation

Return to 8502 and reopen the **Find hotspots** tab. If needed, reselect **MI** and **May**, then run the search again.

> One limitation is that the reporting rate only includes complete checklist groups with at least one retained observation. A visit with no retained species drops out. That can make the historical rate look higher than what a visitor should expect. Thank you.
