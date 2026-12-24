"""Compares grid search, random search and Bayesian optimisation."""
import json
from pathlib import Path
import optuna
from search import score, get_index

SIZES, TRIALS = [80, 150, 220, 300], 24
START = {"size": 220, "k": 5, "w": 1.0}                 # before tuning: vector search only
GRID = {"size": SIZES, "k": [3, 6, 10], "w": [0.3, 0.7]}
PENALTY = 0.1                                           # cost of 4000 context tokens

def value(m): return m["recall"] - PENALTY * m["tokens"] / 4000

def main():
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    qs = json.loads(Path("data/split.json").read_text(encoding="utf-8"))
    print("Building indexes (slowest step)")
    for s in SIZES: get_index(s)
    score(qs["tune"][:1], 220, 5, .5)                   # warm up the model before timing
    def objective(t):
        p = {"size": t.suggest_categorical("size", SIZES), "k": t.suggest_int("k", 3, 10), "w": t.suggest_float("w", 0, 1)}
        m = score(qs["tune"], **p); t.set_user_attr("m", m); return value(m)
    samplers = {"Grid search": optuna.samplers.GridSampler(GRID, seed=1), "Random search": optuna.samplers.RandomSampler(seed=1),
                "Bayesian optimisation": optuna.samplers.TPESampler(seed=1)}
    out = {}
    print(f"\nTUNING on {len(qs['tune'])} questions, {TRIALS} trials each")
    print(f"{'Method':<23}{'Recall@k':>10}{'Time(ms)':>10}{'Tokens':>8}{'Score':>8}{'Trial':>7}  Settings")
    for name, sm in samplers.items():
        st = optuna.create_study(direction="maximize", sampler=sm); st.optimize(objective, n_trials=TRIALS)
        b = st.best_trial; m = b.user_attrs["m"]
        out[name] = {"params": b.params, "metrics": m, "score": b.value, "best_trial": b.number + 1}
        print(f"{name:<23}{m['hits']:>6}/{m['n']:<3}{m['time']*1000:>10.1f}{m['tokens']:>8.0f}{b.value:>8.3f}{b.number+1:>7}  {b.params}")
    best = max(out, key=lambda n: out[n]["score"])
    Path("results").mkdir(exist_ok=True)
    Path("results/tuning.json").write_text(json.dumps({"best_method": best, "start": START, "methods": out}, indent=1))
    print("Best method:", best)

if __name__ == "__main__": main()
