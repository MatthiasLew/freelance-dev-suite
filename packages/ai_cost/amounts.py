"""Validation and provenance for reported AI costs."""

from __future__ import annotations

import math
from typing import Literal

CostSource = Literal["measured", "estimated", "unknown"]


def cost_amount(value: object) -> float | None:
    """Read a finite non-negative amount, including legacy numeric strings."""
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        amount = float(value)
    except (ValueError, OverflowError):
        return None
    return amount if math.isfinite(amount) and amount >= 0 else None


def currency_costs(value: object) -> dict[str, float] | None:
    """Read a complete USD/PLN breakdown, allowing an explicitly empty one."""
    if not isinstance(value, dict):
        return None
    costs: dict[str, float] = {}
    for currency, raw_amount in value.items():
        amount = cost_amount(raw_amount) if isinstance(raw_amount, int | float) else None
        if currency not in {"PLN", "USD"} or amount is None:
            return None
        costs[currency] = amount
    return costs
