"""A scripted research run on the toy logistic-regression project.

The script plays the agent's part so the engine can be exercised end to end
without a model. What it shows:

* H1 (feature scaling alone) is refuted: loss gets worse at this learning
  rate. Its analysis notices accuracy rose anyway, and reports a surprise.
* The surprise becomes a new hypothesis (scaling + a 10x learning rate).
* "More epochs" is noisy at first, so the engine adds seeds, then has to
  replicate on whatever main looks like by the time it reaches the queue.
* "Logging frequency" is an explanation that comes out refuted (no effect).
* A duplicate of H1 is merged into H1 and never staffed.
* A supported finding's follow-up question recurses into another hypothesis.
"""

from __future__ import annotations

from pathlib import Path

from .agents import ScriptedAgent, ScriptedHypothesis, ScriptedQuestion, chain, replace_in
from .contract import Contract, Guardrail, ML_PRESETS, Metric

EXAMPLE = Path(__file__).resolve().parents[3] / "examples" / "toy_logreg"

QUESTION = "What changes reduce validation loss of the logistic-regression baseline?"

CONTRACT = Contract(
    metrics=(Metric("loss", "min", 0.01, "Cross-entropy loss"), ML_PRESETS["accuracy"]),
    guardrails=(Guardrail("accuracy", "max", 0.02),),
    discovery_seeds=5,
    max_seeds=20,
)


def script() -> ScriptedAgent:
    lr_up_again = ScriptedHypothesis(
        "Raising the learning rate another 10x (0.005 to 0.05) reduces validation loss",
        replace_in("config.json", '"lr": 0.005', '"lr": 0.05'),
        relevance=0.7, decisiveness=0.6, est_cost=0.01,
    )
    scale_and_lr = ScriptedHypothesis(
        "Standardizing features and raising the learning rate 10x reduces validation loss",
        chain(
            replace_in("config.json", '"feature_scaling": false', '"feature_scaling": true'),
            replace_in("config.json", '"lr": 0.0005', '"lr": 0.005'),
        ),
        relevance=0.9, decisiveness=0.8, est_cost=0.01,
        followups=[ScriptedQuestion(
            "With standardized features, is the learning rate still too conservative?", [lr_up_again],
        )],
    )
    return ScriptedAgent([
        ScriptedQuestion(QUESTION, [
            ScriptedHypothesis(
                "Standardizing input features reduces validation loss",
                replace_in("config.json", '"feature_scaling": false', '"feature_scaling": true'),
                relevance=0.9, decisiveness=0.9, est_cost=0.01,
                prediction="Loss drops: features span four orders of magnitude.",
                surprise=(
                    "accuracy rose sharply even though loss got worse; the model looks underfit at this learning rate",
                    scale_and_lr,
                ),
            ),
            ScriptedHypothesis(
                "Training for 3x more epochs reduces validation loss",
                replace_in("config.json", '"epochs": 20', '"epochs": 60'),
                relevance=0.6, decisiveness=0.5, est_cost=0.03,
                seeds=20,  # a small effect needs more runs; the sequential test stops early if it can
            ),
            ScriptedHypothesis(
                "Logging every epoch instead of every 5 changes validation loss",
                replace_in("config.json", '"print_every": 5', '"print_every": 1'),
                type="explanation", relevance=0.3, decisiveness=0.9, est_cost=0.01,
            ),
            ScriptedHypothesis(
                "standardizing input features reduces validation loss.",
                replace_in("config.json", '"feature_scaling": false', '"feature_scaling": true'),
            ),
        ])
    ])
