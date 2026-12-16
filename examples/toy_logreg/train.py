"""Training code for the toy project. Agents edit this file and config.json."""

import numpy as np


def sigmoid(z):
    return 0.5 * (1.0 + np.tanh(0.5 * z))


class Model:
    def __init__(self, w, b, mean, std):
        self.w, self.b, self.mean, self.std = w, b, mean, std

    def predict_proba(self, x):
        return sigmoid(((x - self.mean) / self.std) @ self.w + self.b)


def fit(x, y, *, seed, config):
    rng = np.random.default_rng(seed)
    if config["feature_scaling"]:
        mean, std = x.mean(axis=0), x.std(axis=0)
    else:
        mean, std = np.zeros(x.shape[1]), np.ones(x.shape[1])
    z = (x - mean) / std

    w = rng.normal(0.0, 0.01, size=z.shape[1])
    b = 0.0
    lr, batch = config["lr"], config["batch_size"]
    for epoch in range(config["epochs"]):
        order = rng.permutation(len(z))
        for i in range(0, len(z), batch):
            idx = order[i : i + batch]
            g = sigmoid(z[idx] @ w + b) - y[idx]
            w -= lr * (z[idx].T @ g) / len(idx)
            b -= lr * g.mean()
        if (epoch + 1) % config["print_every"] == 0:
            p = np.clip(sigmoid(z @ w + b), 1e-7, 1 - 1e-7)
            loss = -np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))
            print(f"epoch {epoch + 1}: train loss {loss:.4f}")
    return Model(w, b, mean, std)
