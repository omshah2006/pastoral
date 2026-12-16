"""Evaluation harness for the toy project. Agents cannot edit .autoresearch/.

The engine calls:
    python .autoresearch/harness.py --seed N --splits val[,test] --out metrics.jsonl

The harness builds a fixed dataset, hands only the training split to
train.fit(), and scores the returned model on the requested splits. Test is
scored only when asked. train.py runs in this process, so it is trusted not to
reach for the held-out splits; that isn't enforced yet.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def dataset():
    rng = np.random.default_rng(20261215)
    n, d = 4000, 8
    scales = np.array([0.1, 0.5, 1.0, 3.0, 10.0, 30.0, 0.3, 5.0])
    offsets = rng.normal(0.0, 2.0, size=d) * scales
    z = rng.normal(size=(n, d))
    w = rng.normal(size=d)
    p = 1.0 / (1.0 + np.exp(-(z @ w)))
    y = (rng.random(n) < p).astype(float)
    x = z * scales + offsets
    return {
        "train": (x[:2400], y[:2400]),
        "val": (x[2400:3200], y[2400:3200]),
        "test": (x[3200:], y[3200:]),
    }


def score(model, x, y):
    p = np.clip(model.predict_proba(x), 1e-7, 1 - 1e-7)
    loss = -np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))
    accuracy = np.mean((p > 0.5) == (y > 0.5))
    return {"loss": float(loss), "accuracy": float(accuracy)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--splits", default="val")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    splits = [s for s in args.splits.split(",") if s]
    unknown = set(splits) - {"val", "test"}
    if unknown:
        sys.exit(f"unknown split(s): {sorted(unknown)}")

    import train

    data = dataset()
    config = json.loads((ROOT / "config.json").read_text())
    model = train.fit(*data["train"], seed=args.seed, config=config)
    with open(args.out, "w") as fh:
        for split in splits:
            for metric, value in score(model, *data[split]).items():
                fh.write(json.dumps({"split": split, "metric": metric, "value": value}) + "\n")


if __name__ == "__main__":
    main()
