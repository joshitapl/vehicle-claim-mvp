"""
Estimates repair cost by looking up each damaged part+severity in the
predefined `pricing` table. Simplest possible implementation: a DB lookup,
no cost-prediction model needed.
"""
from models.db import execute

# Fallback used only if a part name from the AI doesn't exactly match our
# pricing table (e.g. Gemini says "Bumper (Front)"). Keeps the MVP resilient
# without requiring perfect AI output formatting.
DEFAULT_COST_RANGE = {"minor": (50, 150), "moderate": (150, 400), "severe": (400, 900)}


def get_price_range(part_name: str, severity: str):
    row = execute(
        "SELECT min_cost, max_cost FROM pricing WHERE part_name = %s AND severity = %s",
        (part_name, severity),
        fetch="one",
    )
    if row:
        return float(row["min_cost"]), float(row["max_cost"])
    return DEFAULT_COST_RANGE.get(severity, (100, 300))


def estimate_part_cost(part_name: str, severity: str) -> float:
    """Returns the midpoint of the price range as the point estimate shown to the user."""
    low, high = get_price_range(part_name, severity)
    return round((low + high) / 2, 2)


def estimate_total(damaged_parts: list) -> tuple:
    """
    damaged_parts: list of dicts with 'part_name' and 'severity'.
    Returns (enriched_parts_with_cost, total_cost)
    """
    enriched = []
    total = 0.0
    for part in damaged_parts:
        cost = estimate_part_cost(part["part_name"], part["severity"])
        enriched.append({**part, "estimated_cost": cost})
        total += cost
    return enriched, round(total, 2)
