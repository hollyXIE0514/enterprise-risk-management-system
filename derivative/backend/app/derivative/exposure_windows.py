"""Allocate each fixing once, with its original weight, for calculation and display."""
from collections import Counter


def allocations(legs, ends):
    for leg in legs:
        if leg["price_basis"] == "FIXED":
            continue
        dates = leg["dates"]
        counts = Counter(next(end for end in ends if day <= end) for day in dates)
        for end, count in counts.items():
            yield end, leg, leg["sensitivity_tonnes"] * (count / len(dates))
