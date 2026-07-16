"""
Combines AI confidence, fraud score, and claim severity into a single
recommendation. Deliberately simple rule-based logic (no ML classifier needed)
so the reasoning stays transparent and auditable for an insurance use case.
"""

HIGH_CONFIDENCE = 75
LOW_CONFIDENCE = 40
FRAUD_REJECT_THRESHOLD = 60
FRAUD_REVIEW_THRESHOLD = 30
HIGH_COST_REVIEW_THRESHOLD = 1000


def recommend_decision(confidence_score: float, fraud_score: float, total_cost: float, vehicle_visible: bool) -> str:
    if not vehicle_visible:
        return "REJECT"
    if fraud_score >= FRAUD_REJECT_THRESHOLD:
        return "REJECT"
    if fraud_score >= FRAUD_REVIEW_THRESHOLD:
        return "REVIEW"
    if confidence_score < LOW_CONFIDENCE:
        return "REVIEW"
    if total_cost >= HIGH_COST_REVIEW_THRESHOLD:
        return "REVIEW"
    if confidence_score >= HIGH_CONFIDENCE:
        return "APPROVE"
    return "REVIEW"
