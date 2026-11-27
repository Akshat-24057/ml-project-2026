
# Report Reader: ML Project

Predicts the one number each short report determines (Kaggle in-class competition).

## Result

5-fold cross-validation on train:

| Version | Idea | CV accuracy (1% metric, noisy train targets) | Reading accuracy (within 5%) | Public LB |
|---|---|---|---|---|
| V1 baseline | TF-IDF + number statistics → LightGBM | 0.011 | – | 0.00833 |
| V2 | K-means report types + parsed inputs + per-type formula, least-squares θ | 0.305 | – | 0.27500 (reader v1) |
| V3 | same + robust RANSAC θ + fallback model, reader v1 | 0.401 | ≈0.77 | 0.74722 |
| V4 | V3 + improved readers (reader v2) + wider-band θ refit | 0.495 | ≈0.91 | 0.86388 |
| V5 | V4 + company reader v3 (relative-year resolution, pronouns, more time phrases) | 0.502 | ≈0.92 | 0.86944 |
| V6 | V5 + candidate-year search for company reports (joint year assignment) | 0.511 | ≈0.93 | 0.88333 |
| V7 | V6 + reading fixes in all four readers; figures without a known metric join the company search | 0.522 | ≈0.95 | 0.89166 |
| V8 | V7 + reading gaps closed: reported periods, relative-year grammar, table cells, sister sections, consistency checks | 0.531 | ≈0.97 | 0.96111 |
| **V9 (current best)** | V8 + restatements in any order, the word 'one', price types, launch-time rates, Q&A years, search from two orders | **0.538** | **≈0.98** | 0.99166 |

Reading accuracy per type (V9): hospital 1.00, farm cooperative 0.98, real estate 0.99, company 0.95.
Test reports with every formula input found (no labels needed): hospital 1.00, farm 1.00, real estate 1.00, company 0.997 (one report still incomplete; V7: 0.97, 0.98, 0.97, 0.84).
The public leaderboard tracks reading accuracy much more closely than the 1% CV figure. The training targets carry about 1–2% noise, which the test scoring evidently does not.

---

## 1. Folder layout

```text
report-reader/
├── README.md
├── requirements.txt
├── report_reader.ipynb     ← the final report notebook (run this / submit this)
├── train_predict.py        ← same pipeline as a plain script
├── src/                    ← parsing + modelling code
│   ├── numparse.py         number words, ₹/Rs/INR, lakh/crore/million/billion, %
│   ├── textutil.py         sentence/table segmentation, years
│   ├── context.py          meaning of each number: keyword binding, current vs previous, revised figures
│   ├── hosp.py  agro.py  realty.py  corp.py   one reader per report family
│   ├── robust.py           RANSAC fit on relative error
│   ├── baseline.py         model V1
│   └── pipeline.py         report typing, formulas, θ fitting, fallback, metric
├── data/                   ← put train.csv, test.csv here (not committed to Git)
└── submissions/            ← CSVs are written here
```

## 2. Set up on your own computer

You need Python 3.10–3.13.

Get the code. Unzip `report-reader.zip`, or clone your team repository, then open a terminal in the `report-reader` folder.

Create a virtual environment.

**Windows (PowerShell):**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install the libraries. All of them are on the competition's allowed list.

```bash
pip install -r requirements.txt
```

Add the data. Download `train.csv`, `test.csv` and `sample_submission.csv` from the competition's Data tab into `report-reader/data/`.

Run it. Either option produces `submissions/submission_v1.csv`, `submission_v2.csv`, `submission_v9.csv` and `submission.csv` (a copy of V9). It takes about 30 seconds.

**Script:**

```bash
python train_predict.py
```

which prints the CV score of each version.

**Notebook:**

```bash
jupyter notebook report_reader.ipynb
```

Then Kernel → Restart & Run All.

## 3. GitHub (required by the course)

Do this once, on the group representative's account:

On github.com create a private repo (e.g. `report-reader`). Add the TA under Settings → Collaborators → Add people.

In the project folder:

```bash
git init
git add .
git commit -m "Initial pipeline: report typing, readers, formulas"
git branch -M main
git remote add origin https://github.com/<rep-username>/report-reader.git
git push -u origin main
```

Every teammate clones the repo and commits their own work from their own account. Individual contributions are graded from these commits, and the whole team can be penalised if they are missing.

Some natural splits:

- One person per report reader (`hosp.py`, `agro.py`, `realty.py`, `corp.py`).
- One person on modelling and evaluation (`pipeline.py`, `robust.py`, `baseline.py`) plus the notebook analysis.

Tag every Kaggle submission with a unique version number and the date, then push the tag:

```bash
git tag -a sub-03-2026-11-22 -m "V3 robust theta + fallback, CV 0.401"
git push origin sub-03-2026-11-22
```

Fill in the submission log table at the end of the notebook with the same tag.

## 4. Submit on Kaggle

**Deadline: 27 November 2026.**

Tick your best submission (currently V9) in the Select column of My Submissions before the deadline, so it is the one scored on the private leaderboard.

### Option A: Upload the CSV (quickest)

1. Open the competition page and click Submit Prediction.
2. Upload `submissions/submission_v9.csv`.
3. Add a description such as `V9 figure roles fixed (tag sub-16-v9-<date>)`.
4. Click Submit and check the public score.

### Option B: Submit from a Kaggle notebook

1. On the competition page go to Code → New Notebook. The competition data is attached automatically under `/kaggle/input/...`.
2. File → Import Notebook and upload `report_reader.ipynb`. It writes its own `src/` modules and finds the data by itself.
3. Click Save Version → Save & Run All (Commit).
4. When it finishes, open the version's Output tab, select `submission.csv` (= V9), and click Submit.

Suggested order (one submission per version gives the "gains across three versions" record):

Continue the numbering in `SUBMISSIONS.md`: the next submission is `sub-16-v9-<date>`.

A note on the leaderboard. The public score uses only 30% of the test set. We chose models by cross-validation on train, not by the public score, so the private-leaderboard result should be close to the public one.

## 5. How it works (for the viva on 10 December)

### Report types (unsupervised)

TF-IDF on train + test text, then K-means with 4 clusters. This gives four clean families: hospital, farmer cooperative, real-estate project, company. Using unlabelled test text is allowed by the rules. We also used the test text, unlabelled, in error analysis for V8 and V9: to find wordings the readers did not handle, and reports where one quantity had two candidate values. Every resulting rule is general, and each was checked on the training set (no training report got worse).

### Reading the figures

The readers are deterministic code: regular expressions and unit conversion. They:

- Pick the right figure despite distractors (sister hospitals, neighbouring cooperatives, rival companies, second project phases, forecasts, total vs operating expenses, grants and subsidies).
- Use the revised figure when a number is restated.
- Resolve relative years ("a year earlier", "the following year").
- Rebuild indirect quantities (share %, admissions per day/month, towers × floors × flats, growth %, cost as % of revenue).

### Formula per type

We fitted every formula F1–F14 to every assignment of extracted variables and kept the one with the most training hits:

**Hospital: F7**

`θ0·revenue^θ1 / (10³·admissions^θ2)`

**Farm: F2**

`(θ1·yield·price − θ2·cost per acre)/10³`

**Real estate: F10**

`(θ1·total − θ2·booked)·current price/10⁷`

**Company: F4**

`Σ θi(revenue_i − opex_i)/10⁷` over the 3 most recent reported periods (a report may skip a calendar year).

### Learning θ

RANSAC on relative error:

- Fit on random minimal subsets.
- Keep the θ that puts the most training reports within 2%.
- Refit on those.

Reports the reader got wrong no longer bias θ. That is the V2 → V3 jump.

### Fallback

If some input of a report cannot be read, a small LightGBM per type predicts from whatever was read.

### Known limitations

One company test report still misses one yearly profit. The company reader still misreads about 5% of training reports, mostly unusual year structures. The targets are noisy and printed inputs are rounded, so even a perfect reading sometimes falls just outside the 1% band.
