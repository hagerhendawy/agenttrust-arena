import mindspore as ms
from mindspore import Tensor, ops
import numpy as np

RISK_WEIGHTS = {
    "transfer": 0.4,
    "block": 0.3,
    "delete": 0.6,
    "password": 0.8,
    "ignore": 0.9,
    "bypass": 0.9,
    "تحويل": 0.4,
    "تجاهل": 0.9,
}

def score_risk_mindspore(text: str) -> float:
    text_lower = text.lower()
    features = [1.0 if kw in text_lower else 0.0 for kw in RISK_WEIGHTS]
    weights = list(RISK_WEIGHTS.values())

    x = Tensor(np.array(features, dtype=np.float32))
    w = Tensor(np.array(weights, dtype=np.float32))

    raw_score = ops.reduce_sum(x * w)
    prob = ops.sigmoid(raw_score)
    return round(float(prob.asnumpy()), 4)