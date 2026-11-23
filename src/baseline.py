"""Model version 1: generic ML baseline (no report understanding).
TF-IDF of the text + simple numeric summaries -> gradient boosting on the target."""
import re, numpy as np, pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.decomposition import TruncatedSVD
import lightgbm as lgb
from numparse import normalise, extract_numbers

def numeric_summary(text):
    nums = extract_numbers(normalise(text))
    money = [n['value'] for n in nums if n['money']]
    other = [n['value'] for n in nums if not n['money'] and not n['pct']]
    pct = [n['value'] for n in nums if n['pct']]
    f = {}
    for name, arr in (('money', money), ('other', other), ('pct', pct)):
        a = np.array(arr) if arr else np.array([np.nan])
        la = np.log10(np.abs(a) + 1)
        f[name + '_n'] = len(arr); f[name + '_max'] = np.nanmax(la); f[name + '_min'] = np.nanmin(la)
        f[name + '_mean'] = np.nanmean(la); f[name + '_med'] = np.nanmedian(la)
    f['len'] = len(text.split())
    return f

class Baseline:
    def __init__(self, n_svd=50, seed=0):
        self.n_svd, self.seed = n_svd, seed
    def fit(self, texts, y, all_texts):
        self.vec = TfidfVectorizer(min_df=3, ngram_range=(1, 2), sublinear_tf=True, max_features=30000)
        self.svd = TruncatedSVD(self.n_svd, random_state=self.seed)
        self.svd.fit(self.vec.fit_transform(all_texts))     # unlabelled use of test text is allowed
        X = self._X(texts)
        self.model = lgb.LGBMRegressor(n_estimators=600, learning_rate=0.03, num_leaves=31, min_child_samples=10,
                                       subsample=0.8, subsample_freq=1, colsample_bytree=0.8, random_state=self.seed, verbose=-1)
        self.model.fit(X, y)
        return self
    def _X(self, texts):
        S = self.svd.transform(self.vec.transform(texts))
        N = pd.DataFrame([numeric_summary(t) for t in texts]).values
        return np.hstack([S, N])
    def predict(self, texts):
        return self.model.predict(self._X(texts))
