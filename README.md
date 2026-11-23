Report Reader: ML Project
Predicts the one number each short report determines (Kaggle in-class competition).
Result (5-fold cross-validation on train, competition metric):
Version	Idea	CV accuracy
V1 baseline	TF-IDF + number statistics → LightGBM	0.005
V2	K-means report types + parsed inputs + per-type formula, least-squares θ	0.173
V3 (final)	same + robust RANSAC θ + fallback model	0.401
Per type (V3): hospital 0.42, farm cooperative 0.59, real estate 0.26, company 0.33.
---
1. Folder layout
```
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
2. Set up on your own computer
You need Python 3.10–3.13.
Get the code. Unzip `report-reader.zip`, or clone your team repository, then open a terminal in the `report-reader` folder.
Create a virtual environment.
Windows (PowerShell): `python -m venv .venv` then `.venv\Scripts\Activate.ps1`
macOS / Linux: `python3 -m venv .venv` then `source .venv/bin/activate`
Install the libraries. All of them are on the competition's allowed list.
```
   pip install -r requirements.txt
   ```
Add the data. Download `train.csv`, `test.csv` and `sample_submission.csv` from the competition's Data tab into `report-reader/data/`.
Run it. Either option produces `submissions/submission_v1.csv`, `submission_v2.csv`, `submission_v3.csv` and `submission.csv` (a copy of V3). It takes about 30 seconds.
Script: `python train_predict.py`, which prints the CV score of each version.
Notebook: `jupyter notebook report_reader.ipynb`, then Kernel → Restart & Run All.
3. GitHub (required by the course)
Do this once, on the group representative's account:
On github.com create a private repo (e.g. `report-reader`). Add the TA under Settings → Collaborators → Add people.
In the project folder:
```
   git init
   git add .
   git commit -m "Initial pipeline: report typing, readers, formulas"
   git branch -M main
   git remote add origin https://github.com/<rep-username>/report-reader.git
   git push -u origin main
   ```
Every teammate clones the repo and commits their own work from their own account. Individual contributions are graded from these commits, and the whole team can be penalised if they are missing. Some natural splits:
one person per report reader (`hosp.py`, `agro.py`, `realty.py`, `corp.py`);
one person on modelling and evaluation (`pipeline.py`, `robust.py`, `baseline.py`) plus the notebook analysis.
Tag every Kaggle submission with a unique version number and the date, then push the tag:
```
   git tag -a sub-03-2026-11-22 -m "V3 robust theta + fallback, CV 0.401"
   git push origin sub-03-2026-11-22
   ```
Fill in the submission log table at the end of the notebook with the same tag.
4. Submit on Kaggle
Deadline: 27 November 2026. Only your last submission before the deadline counts, so make the final one V3.
Option A: upload the CSV (quickest)
Open the competition page and click Submit Prediction.
Upload `submissions/submission_v3.csv`. Add a description such as `V3 robust theta + fallback (tag sub-03-2026-11-22)`.
Click Submit and check the public score.
Option B: submit from a Kaggle notebook
On the competition page go to Code → New Notebook. The competition data is attached automatically under `/kaggle/input/...`.
File → Import Notebook and upload `report_reader.ipynb`. It writes its own `src/` modules and finds the data by itself.
Click Save Version → Save & Run All (Commit).
When it finishes, open the version's Output tab, select `submission.csv` (= V3), and click Submit.
Suggested order (one submission per version gives the "gains across three versions" record):
`submission_v1.csv` → tag `sub-01`, `submission_v2.csv` → tag `sub-02`, `submission_v3.csv` → tag `sub-03` (final).
A note on the leaderboard. The public score uses only 30% of the test set. We chose models by cross-validation on train, not by the public score, so the private-leaderboard result should be close to the CV estimate.
5. How it works (for the viva on 10 December)
Report types (unsupervised). TF-IDF on train + test text, then K-means with 4 clusters. This gives four clean families: hospital, farmer cooperative, real-estate project, company. Using unlabelled test text is allowed by the rules.
Reading the figures. The readers are deterministic code: regular expressions and unit conversion. They:
pick the right figure despite distractors (sister hospitals, neighbouring cooperatives, rival companies, second project phases, forecasts, total vs operating expenses, grants and subsidies);
use the revised figure when a number is restated;
resolve relative years ("a year earlier", "the following year");
rebuild indirect quantities (share %, admissions per day/month, towers × floors × flats, growth %, cost as % of revenue).
Formula per type. We fitted every formula F1–F14 to every assignment of extracted variables and kept the one with the most training hits:
hospital: F7 θ0·revenue^θ1 / (10³·admissions^θ2)
farm: F2 (θ1·yield·price − θ2·cost per acre)/10³
real estate: F10 (θ1·total − θ2·booked)·current price/10⁷
company: F4 Σ θi(revenue_i − opex_i)/10⁷ over the last 3 years
Learning θ. RANSAC on relative error: fit on random minimal subsets, keep the θ that puts the most training reports within 2%, then refit on those. Reports the reader got wrong no longer bias θ. That is the V2 → V3 jump.
Fallback. If some input of a report cannot be read, a small LightGBM per type predicts from whatever was read.
Known limitations. About half of the company reports still miss one yearly profit, because their years are given only relatively. The targets are noisy and printed inputs are rounded, so even a perfect reading sometimes falls just outside the 1% band.
