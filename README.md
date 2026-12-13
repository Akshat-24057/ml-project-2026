
# Report Reader: ML Project

Predicts the one number each short report determines (Kaggle in-class competition, Project 1).

| | |
|---|---|
| **Course** | Machine Learning (CSE343), IIIT-Delhi, Monsoon 2026 |
| **Team (Group 33)** | Akshat Gupta (representative), Anand Raj, Palak Maurya, Yashaswi Nagpurkar |
| **Stack** | Python, scikit-learn (TF-IDF, K-means), LightGBM, NumPy, pandas, regex-based information extraction |

## Result

Final Kaggle submission: **V9, public leaderboard 0.99166** (written to `submissions/submission_v9.csv` when you run the pipeline). CV is 5-fold cross-validation on train.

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
| **V9 (final)** | V8 + restatements in any order, the word 'one', price types, launch-time rates, Q&A years, search from two orders | **0.538** | **≈0.98** | **0.99166** |

Reading accuracy per type (V9): hospital 1.00, farm cooperative 0.98, real estate 0.99, company 0.95.
Test reports with every formula input found (no labels needed): hospital 1.00, farm 1.00, real estate 1.00, company 0.997 (one report still incomplete; V7: 0.97, 0.98, 0.97, 0.84).
The public leaderboard tracks reading accuracy much more closely than the 1% CV figure. The training targets carry about 1–2% noise, which the test scoring evidently does not.

---

## 1. Folder layout

```text
ml-project-2026/
├── README.md
├── SUBMISSIONS.md          ← Kaggle submission log (tags, dates, scores)
├── requirements.txt
├── report_reader.ipynb     ← the final report notebook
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

## 2. How to run

Python 3.10–3.13.

```bash
git clone https://github.com/Akshat-24057/ml-project-2026.git
cd ml-project-2026
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Put the competition files `train.csv` and `test.csv` in `data/` (the data is not committed). Then either

```bash
python train_predict.py             # prints the CV score of each version, about 30 seconds
```

or open `report_reader.ipynb` and run all cells (it also runs unchanged on Kaggle, where it finds the data under `/kaggle/input`). Both write `submissions/submission_v1.csv`, `submission_v2.csv`, `submission_v9.csv` and `submission.csv` (= V9). The notebook also saves the fitted V9 model to `submissions/model_v9.pkl` (on Kaggle: `/kaggle/working/`).

The Kaggle submission log, with Git tags, dates, CV and public scores, is in `SUBMISSIONS.md`. Every Kaggle submission has a Git tag `sub-NN-<version>-<date>`.

## 3. How it works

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

## 4. Team and individual contributions

Group 33, Project 1 (Report Reader).


| Member (GitHub) | Main contributions |
|---|---|
| Akshat Gupta ([Akshat-24057](https://github.com/Akshat-24057)), group representative | Repository set-up and requirements. Text segmentation, years and number-meaning binding (`src/textutil.py`, `src/context.py`), including restated figures and negations. Company reader (`src/corp.py`) from v1 to v6: relative years, rivals, tables, candidate-year search. RANSAC refit band and θ refit (`src/robust.py`, `src/pipeline.py`). |
| Anand Raj ([anandraj095](https://github.com/anandraj095)) | Initial project structure. Report typing, formulas, OLS/RANSAC fit and fallback (`src/pipeline.py`). Hospital reader (`src/hosp.py`) and real-estate reader (`src/realty.py`). Report notebook (sections 2.3–2.7) and README. V9 reader fixes. Kaggle submissions, submission log and Git tags. |
| Palak Maurya ([palakmauryaa](https://github.com/palakmauryaa)) | Number parsing (`src/numparse.py`). V1 baseline (`src/baseline.py`). Farm cooperative reader (`src/agro.py`). Training and prediction script (`train_predict.py`). Early experiments (Kaggle submissions 1–7) and their record. |
| Yashaswi Nagpurkar ([yashaswi1109](https://github.com/yashaswi1109)) | README overview and structure. Data handling (competition data kept local, out of the repository). Notebook update for V4 (section 2.2) and the README V4 results table. |

The commit history records each member's work in detail.

## License

MIT, see [LICENSE](LICENSE). The competition data is not included and remains subject to the competition's rules.
