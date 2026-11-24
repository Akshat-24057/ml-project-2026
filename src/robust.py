"""Robust fitting of linear-in-parameter formulas by RANSAC on relative error, then refit on inliers."""
import numpy as np

def ransac_rel(X, y, tol=0.02, iters=3000, seed=0, positive=True, refit_tol=None):
    """Fit y ~ X @ theta minimising relative error; returns theta, inlier mask."""
    rng = np.random.default_rng(seed)
    n, p = X.shape
    best, best_in = None, -1
    Xs = X / y[:, None]
    for _ in range(iters):
        idx = rng.choice(n, p, replace=False)
        try:
            th = np.linalg.solve(Xs[idx], np.ones(p))
        except np.linalg.LinAlgError:
            continue
        if positive and np.any(th < 0): continue
        e = np.abs(Xs @ th - 1)
        k = (e < tol).sum()
        if k > best_in:
            best_in, best = k, th
    if best is None:
        return None, np.zeros(n, bool)
    rt = refit_tol if refit_tol is not None else tol * 1.5
    for _ in range(10):
        inl = np.abs(Xs @ best - 1) < rt
        if inl.sum() < p: break
        best = np.linalg.lstsq(Xs[inl], np.ones(inl.sum()), rcond=None)[0]
    inl = np.abs(Xs @ best - 1) < tol
    return best, inl
