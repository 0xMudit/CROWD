"""Small, auditable log-price regression, in paise. No model deserialization."""

from math import exp, log

CATEGORIES = ("art", "collectibles", "electronics", "fashion", "home", "music", "sports", "watches")
CONDITIONS = ("new", "like_new", "good", "fair", "collectible")


def features(condition, start):
    return [1.0, log(start / 100000) / 5, *(float(condition == c) for c in CONDITIONS)]


def dot(x, w):
    return sum(a * b for a, b in zip(x, w, strict=True))


def fit(rows):
    """Learn log(final/start) by regularized least squares with batch gradient descent."""
    points = [(features(c, s), log(y / s)) for c, s, y in rows]
    weights = [0.0] * len(points[0][0])
    for _ in range(55):
        gradient = [0.0] * len(weights)
        for x, y in points:
            residual = dot(x, weights) - y
            for i, v in enumerate(x):
                gradient[i] += residual * v
        for i, g in enumerate(gradient):
            weights[i] -= 0.18 * (g / len(points) + 0.01 * weights[i])
    return weights


def estimate(weights, condition, start):
    uplift = max(0, min(4, dot(features(condition, start), weights)))
    return round(start * exp(uplift))
