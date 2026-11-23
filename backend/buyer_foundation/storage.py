"""Additive Stage 1 migration and idempotent event/audit persistence."""

import json
from pathlib import Path

from .events import BuyerWorkflowEvent


SCHEMA = Path(__file__).with_name("schema.sql")


def migrate(connection_factory) -> None:
    with connection_factory() as conn:
        for statement in SCHEMA.read_text(encoding="utf-8").split(";"):
            if statement.strip():
                conn.execute(statement)


def append_event(connection_factory, event: BuyerWorkflowEvent) -> bool:
    with connection_factory() as conn:
        cur = conn.execute(
            """INSERT OR IGNORE INTO buyer_workflow_events
            (event_id,event_type,aggregate_type,aggregate_id,idempotency_key,occurred_at,actor_id,payload,requires_review)
            VALUES(?,?,?,?,?,?,?,?,?)""",
            (event.event_id, event.event_type.value, event.aggregate_type, event.aggregate_id,
             event.idempotency_key, event.occurred_at.isoformat(), event.actor_id,
             json.dumps(event.payload), int(event.requires_review)),
        )
        return cur.rowcount == 1
