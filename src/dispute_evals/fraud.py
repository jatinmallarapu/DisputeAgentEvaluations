"""Train a small risk model on separate synthetic transactions with explicit held-out scoring."""

import json
from pathlib import Path

import numpy as np
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import train_test_split
from xgboost import XGBClassifier

from .models import Transaction

FEATURES = [
    "amount",
    "card_present",
    "velocity",
    "device_changed",
    "country_mismatch",
    "merchant_risk",
]


def features(transaction: Transaction) -> list[float]:
    return [float(getattr(transaction, name)) for name in FEATURES]


def train(out: Path = Path("artifacts")) -> dict:
    rng = np.random.default_rng(73)
    size = 5000
    x = np.column_stack(
        [
            rng.lognormal(4, 1.1, size),
            rng.binomial(1, 0.35, size),
            rng.poisson(2, size),
            rng.binomial(1, 0.25, size),
            rng.binomial(1, 0.15, size),
            rng.uniform(0, 1, size),
        ]
    )
    logits = (
        -4
        + 0.001 * x[:, 0]
        - 0.6 * x[:, 1]
        + 0.35 * x[:, 2]
        + 1.7 * x[:, 3]
        + 1.2 * x[:, 4]
        + 1.6 * x[:, 5]
    )
    y = rng.binomial(1, 1 / (1 + np.exp(-logits)))
    train_x, test_x, train_y, test_y = train_test_split(
        x, y, test_size=0.2, random_state=19, stratify=y
    )
    model = XGBClassifier(
        n_estimators=55,
        max_depth=3,
        learning_rate=0.08,
        n_jobs=1,
        random_state=73,
        eval_metric="logloss",
    )
    model.fit(train_x, train_y)
    probability = model.predict_proba(test_x)[:, 1]
    report = {
        "source": "independently generated synthetic transactions",
        "seed": 73,
        "train_rows": len(train_y),
        "test_rows": len(test_y),
        "features": FEATURES,
        "roc_auc": float(roc_auc_score(test_y, probability)),
        "average_precision": float(average_precision_score(test_y, probability)),
        "brier_score": float(brier_score_loss(test_y, probability)),
        "limitation": "Not a calibrated bank fraud model; risk does not establish authorization.",
    }
    out.mkdir(parents=True, exist_ok=True)
    model.save_model(out / "fraud.json")
    (out / "fraud-metrics.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


class RiskModel:
    def __init__(self, path: Path = Path("artifacts/fraud.json")) -> None:
        self.model = XGBClassifier(n_jobs=1)
        self.model.load_model(path)

    def score(self, transaction: Transaction) -> float:
        return float(self.model.predict_proba(np.array([features(transaction)]))[:, 1][0])
