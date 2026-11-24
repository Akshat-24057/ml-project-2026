"""Train on train.csv, cross-validate the three model versions, write one submission CSV per version.
Usage:  python train_predict.py --data data --out submissions"""
import sys, os, argparse, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'src'))
import numpy as np, pandas as pd
from sklearn.model_selection import KFold
from pipeline import ReportTyper, safe_features, FormulaModel, Fallback, predict_all, tol_accuracy, TYPES
from baseline import Baseline

ap = argparse.ArgumentParser()
ap.add_argument('--data', default='data'); ap.add_argument('--out', default='submissions'); ap.add_argument('--folds', type=int, default=5)
args = ap.parse_args()
os.makedirs(args.out, exist_ok=True)
tr = pd.read_csv(os.path.join(args.data, 'train.csv'), dtype={'id': str})
te = pd.read_csv(os.path.join(args.data, 'test.csv'), dtype={'id': str})
y = tr.target.values.astype(float)

typer = ReportTyper().fit(pd.concat([tr.text, te.text]))      # unsupervised, uses text only
tr['type'] = typer.predict(tr.text); te['type'] = typer.predict(te.text)
print('report types (train):', tr.type.value_counts().to_dict())
F_tr = [safe_features(x, t) for x, t in zip(tr.text, tr.type)]
F_te = [safe_features(x, t) for x, t in zip(te.text, te.type)]

def v1_fit_predict(a, b_texts):
    return Baseline().fit(tr.text.values[a], y[a], pd.concat([tr.text, te.text]).values).predict(b_texts)
def v2_fit(a):
    return FormulaModel(robust=False).fit(tr.type.values[a], [F_tr[i] for i in a], y[a]), None
def v4_fit(a):
    return (FormulaModel(robust=True).fit(tr.type.values[a], [F_tr[i] for i in a], y[a]),
            Fallback().fit(tr.type.values[a], [F_tr[i] for i in a], y[a]))

kf = KFold(args.folds, shuffle=True, random_state=0)
cv = {}
for name in ['v1', 'v2', 'v4']:
    pred = np.zeros(len(tr))
    for a, b in kf.split(tr):
        if name == 'v1':
            pred[b] = v1_fit_predict(a, tr.text.values[b])
        else:
            m, fb = (v2_fit if name == 'v2' else v4_fit)(a)
            pred[b] = predict_all(m, fb, tr.type.values[b], [F_tr[i] for i in b])
    cv[name] = pred
    print(f'{name}: CV tolerance accuracy = {tol_accuracy(y, pred):.4f}  ' +
          '  '.join(f'{t}={tol_accuracy(y[tr.type.values == t], pred[tr.type.values == t]):.3f}' for t in TYPES))

# final models on all training data -> test predictions
all_idx = np.arange(len(tr))
sub = {}
sub['v1'] = v1_fit_predict(all_idx, te.text.values)
m2, _ = v2_fit(all_idx); sub['v2'] = predict_all(m2, None, te.type.values, F_te)
m4, fb4 = v4_fit(all_idx); sub['v4'] = predict_all(m4, fb4, te.type.values, F_te)
print('fitted theta (v4):', {k: np.round(v, 4).tolist() for k, v in m4.theta.items()})
# reading accuracy: share of training reports whose prediction (theta fitted on the other folds) is within 5%
p4 = cv['v4']
print('reading accuracy (within 5%, v4): ' + '  '.join(f"{t}={np.mean(np.abs(p4[tr.type.values == t] - y[tr.type.values == t]) <= 0.05 * np.maximum(np.abs(y[tr.type.values == t]), 1)):.3f}" for t in TYPES))
for name, p in sub.items():
    p = np.where(np.isfinite(p), p, 0.0)
    out = pd.DataFrame({'id': te.id.astype(str), 'target': np.round(p, 4)})
    path = os.path.join(args.out, f'submission_{name}.csv')
    out.to_csv(path, index=False)
    print('wrote', path, out.shape)
pd.DataFrame({'id': te.id.astype(str), 'target': np.round(sub['v4'], 4)}).to_csv(os.path.join(args.out, 'submission.csv'), index=False)
