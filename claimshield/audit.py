"""Audit log of every AI call and staff action."""

from datetime import datetime, timezone

from claimshield import db


def log_event(
    action: str,
    *,
    actor: str = "system",
    claim_id: int | None = None,
    provider: str | None = None,
    model: str | None = None,
    input_sha256: str | None = None,
    output_json: str | None = None,
    latency_ms: int | None = None,
    fallback_used: bool = False,
    cached: bool = False,
) -> None:
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO audit_log (ts, actor, claim_id, action, provider, model, input_sha256,"
            " output_json, latency_ms, fallback_used, cached) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
                actor, claim_id, action, provider, model, input_sha256, output_json,
                latency_ms, fallback_used, cached,
            ),
        )
