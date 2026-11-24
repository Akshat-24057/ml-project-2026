"""End-to-end pipeline: report-type discovery, feature extraction, per-type formula fitting, prediction."""
import re, warnings
import numpy as np, pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.cluster import KMeans
warnings.filterwarnings('ignore')

import hosp, agro, realty, corp
from robust import ransac_rel

TYPES = ['hosp', 'agro', 'realty', 'corp']
# keywords used only to put a human-readable name on each learned cluster
NAME_HINTS = {'hosp': ['inpatient', 'admissions', 'hospital'], 'agro': ['quintal', 'acre', 'cooperative'],
              'realty': ['apartments', 'booked', 'launch'], 'corp': ['operating', 'expenses', 'revenue']}

# ---------------------------------------------------------------- report types
class ReportTyper:
    """Unsupervised: TF-IDF on train+test text, K-means with k clusters; clusters named by keyword weight."""
    def __init__(self, k=4, seed=0):
        self.k, self.seed = k, seed
    def fit(self, texts):
        self.vec = TfidfVectorizer(min_df=5, stop_words='english', token_pattern=r'[A-Za-z]{3,}', sublinear_tf=True)
        X = self.vec.fit_transform(texts)
        self.km = KMeans(self.k, n_init=20, random_state=self.seed).fit(X)
        terms = list(self.vec.get_feature_names_out())
        C = self.km.cluster_centers_
        self.names = {}
        scores = {}
        for c in range(self.k):
            for t, kws in NAME_HINTS.items():
                scores[(c, t)] = sum(C[c, terms.index(w)] for w in kws if w in terms)
        # greedy one-to-one assignment
        used = set()
        for (c, t), s in sorted(scores.items(), key=lambda x: -x[1]):
            if c in self.names or t in used: continue
            self.names[c] = t; used.add(t)
        return self
    def predict(self, texts):
        lab = self.km.predict(self.vec.transform(texts))
        return np.array([self.names[c] for c in lab])

# ---------------------------------------------------------------- features per type
def extract_features(text, typ):
    if typ == 'hosp':
        f = hosp.features(text)
        return dict(a=f['ip'], b=f['adm'])
    if typ == 'agro':
        f, _ = agro.features(text)
        return dict(a=f['yield_'], b=f['price'], c=f['cost_acre'])
    if typ == 'realty':
        f, _ = realty.features(text)
        return dict(a=f['T'], b=f['B'], c=f['P'], U=f['U'])
    if typ == 'corp':
        f, _ = corp.features(text)
        p = f.get('partial') or [None, None, None]
        return dict(p1=p[0], p2=p[1], p3=p[2])
    return {}

# ---------------------------------------------------------------- formula designs (linear in theta, or log-linear)
def ok(*v):
    return all(x is not None and np.isfinite(x) for x in v)

FORMULA = {'hosp': 'F7', 'agro': 'F2', 'realty': 'F10', 'corp': 'F4'}

def design_row(typ, f):
    """Return the regressor vector x such that target = x @ theta (F7 uses logs). None if features missing."""
    if typ == 'agro':
        if ok(f.get('a'), f.get('b'), f.get('c')): return np.array([f['a'] * f['b'] / 1e3, -f['c'] / 1e3])
    if typ == 'realty':
        if ok(f.get('a'), f.get('b'), f.get('c')) and f['a'] > 0 and f['c'] > 0: return np.array([f['a'] * f['c'] / 1e7, -f['b'] * f['c'] / 1e7])
    if typ == 'corp':
        if ok(f.get('p1'), f.get('p2'), f.get('p3')): return np.array([f['p1'], f['p2'], f['p3']]) / 1e7
    if typ == 'hosp':
        if ok(f.get('a'), f.get('b')) and f['a'] > 0 and f['b'] > 0: return np.array([1.0, np.log(f['a']), -np.log(f['b'])])
    return None

def apply(typ, x, th):
    if typ == 'hosp':
        return float(np.exp(x @ th) / 1e3)      # F7: theta0 * a^theta1 / (1e3 * b^theta2)
    return float(x @ th)

class FormulaModel:
    """Per report type: fit theta of the chosen formula from training targets."""
    def __init__(self, robust=True, tol=0.02):
        self.robust, self.tol = robust, tol
    def fit(self, types, feats, y):
        self.theta = {}
        for t in TYPES:
            rows = [(design_row(t, f), yy) for tt, f, yy in zip(types, feats, y) if tt == t]
            rows = [(x, yy) for x, yy in rows if x is not None and np.isfinite(yy)]
            if len(rows) < 10: continue
            X = np.array([r[0] for r in rows]); Y = np.array([r[1] for r in rows])
            if t == 'hosp':
                m = Y > 0; X, Y = X[m], np.log(Y[m] * 1e3)
                if self.robust:
                    # log-scale residuals: RANSAC with a tight band, final least squares on all reports within ~5%
                    th, _ = ransac_rel(X, Y, tol=0.004, positive=False, refit_tol=0.05 / 12)
                else:
                    th = np.linalg.lstsq(X, Y, rcond=None)[0]
            else:
                if self.robust:
                    th, _ = ransac_rel(X, Y, tol=self.tol, refit_tol=0.05)
                    if th is None: th = np.linalg.lstsq(X, Y, rcond=None)[0]
                else:
                    th = np.linalg.lstsq(X, Y, rcond=None)[0]
            self.theta[t] = th
        return self
    def predict_one(self, t, f):
        x = design_row(t, f)
        if x is None or t not in self.theta: return None
        return apply(t, x, self.theta[t])

# ---------------------------------------------------------------- metric
def tol_accuracy(y_true, y_pred, tau=0.2):
    y_true, y_pred = np.asarray(y_true, float), np.asarray(y_pred, float)
    return float(np.mean(np.abs(y_pred - y_true) <= np.maximum(0.01 * np.abs(y_true), tau)))

# ---------------------------------------------------------------- fallback for reports whose formula inputs could not all be read
class Fallback:
    """Per report type gradient boosting on whatever extracted values exist (NaN allowed); type median if too few rows."""
    KEYS = {'hosp': ['a', 'b'], 'agro': ['a', 'b', 'c'], 'realty': ['a', 'b', 'c', 'U'], 'corp': ['p1', 'p2', 'p3']}
    def fit(self, types, feats, y):
        import lightgbm as lgb
        self.models, self.medians = {}, {}
        for t in TYPES:
            idx = [i for i, tt in enumerate(types) if tt == t]
            if not idx: continue
            Y = np.array([y[i] for i in idx], float)
            self.medians[t] = float(np.median(Y))
            X = self._X(t, [feats[i] for i in idx])
            if len(idx) >= 40:
                m = lgb.LGBMRegressor(n_estimators=300, learning_rate=0.05, num_leaves=15, min_child_samples=10, random_state=0, verbose=-1)
                m.fit(X, Y); self.models[t] = m
        return self
    def _X(self, t, fl):
        rows = []
        for f in fl:
            r = []
            for k in self.KEYS[t]:
                v = f.get(k)
                r.append(np.sign(v) * np.log1p(abs(v)) if v is not None and np.isfinite(v) else np.nan)
            rows.append(r)
        return np.array(rows, float)
    def predict_one(self, t, f):
        if t in self.models:
            return float(self.models[t].predict(self._X(t, [f]))[0])
        return self.medians.get(t, 0.0)

def safe_features(text, typ):
    try:
        return extract_features(text, typ)
    except Exception:
        return {}

def predict_all(model, fallback, types, feats):
    out = []
    for t, f in zip(types, feats):
        p = None
        try:
            p = model.predict_one(t, f)
        except Exception:
            p = None
        if p is None or not np.isfinite(p):
            p = fallback.predict_one(t, f) if fallback is not None else 0.0
        if p is None or not np.isfinite(p): p = 0.0
        out.append(p)
    return np.array(out, float)
