"""Rejection risk: the sum of the policy weights of failed findings. No AI involved."""

from collections import Counter

from claimshield import db
from claimshield.policy import load_policy
from claimshield.schemas import PolicyResult, RiskResult


def score(result: PolicyResult, policy: dict | None = None) -> RiskResult:
    policy = policy or load_policy()
    reasons, limits = policy["rejection_reasons"], policy["risk_thresholds"]
    failed = result.failed
    total = sum(reasons[f.reason_key]["weight"] for f in failed)
    level = "High" if total >= limits["high"] else "Medium" if total >= limits["medium"] else "Low"
    if failed:
        worst = max(failed, key=lambda f: reasons[f.reason_key]["weight"])
        top_reason = worst.message
    else:
        top_reason = "No problems were found."
    return RiskResult(score=total, level=level, top_reason=top_reason)


def past_rejections(category: str | None) -> tuple[int, int, str | None]:
    """(rejected, total, most common reason label) of past claims in the same category."""
    if category is None:
        return 0, 0, None
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT status, rejection_reason FROM claims WHERE category = ?"
            " AND status IN ('paid', 'rejected', 'appealed')", (category,),
        ).fetchall()
    rejected = Counter(row["rejection_reason"] for row in rows if row["status"] != "paid")
    if not rejected:
        return 0, len(rows), None
    key = rejected.most_common(1)[0][0]
    return rejected.total(), len(rows), load_policy()["rejection_reasons"][key]["label"]
