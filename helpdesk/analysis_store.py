"""Persist generated drafts and the latest human-confirmed analysis."""

import json
from datetime import datetime, timezone
from uuid import uuid4


class StaleDraft(ValueError):
    pass


def initialize_analysis(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS ticket_analyses (
            ticket_id INTEGER PRIMARY KEY REFERENCES tickets(id) ON DELETE CASCADE,
            draft_json TEXT,
            confirmed_json TEXT
        )
    """)


def read_analysis(db, ticket_id):
    row = db.execute("""
        SELECT a.draft_json, a.confirmed_json
        FROM tickets AS t
        LEFT JOIN ticket_analyses AS a ON a.ticket_id = t.id
        WHERE t.id = ?
    """, (ticket_id,)).fetchone()
    if row is None:
        raise LookupError("找不到这张工单。")
    draft_json, confirmed_json = row
    return {
        "draft": json.loads(draft_json) if draft_json is not None else None,
        "confirmed": json.loads(confirmed_json) if confirmed_json is not None else None,
    }


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save_draft(db, ticket_id, analysis, analyzer):
    draft = {
        "draft_id": uuid4().hex,
        "analysis": analysis,
        "provider": analyzer.mode,
        "model": analyzer.model,
        "prompt_version": analyzer.prompt_version,
        "generated_at": utc_now(),
    }
    db.execute("""
        INSERT INTO ticket_analyses (ticket_id, draft_json) VALUES (?, ?)
        ON CONFLICT(ticket_id) DO UPDATE SET draft_json = excluded.draft_json
    """, (ticket_id, json.dumps(draft, ensure_ascii=False)))
    return draft


def confirm_draft(db, ticket_id, draft_id, analysis):
    # Serialize review against concurrent confirmation or replacement of the draft.
    db.execute("BEGIN IMMEDIATE")
    state = read_analysis(db, ticket_id)
    confirmed, draft = state["confirmed"], state["draft"]
    if confirmed and confirmed["draft_id"] == draft_id and confirmed["analysis"] == analysis:
        return confirmed  # A retry after an interrupted HTTP response.
    if draft is None or draft["draft_id"] != draft_id:
        raise StaleDraft("草稿已更新或确认，请刷新后重新核对。")
    confirmed = {**draft, "analysis": analysis, "confirmed_at": utc_now()}
    db.execute("""
        UPDATE ticket_analyses SET draft_json = NULL, confirmed_json = ? WHERE ticket_id = ?
    """, (json.dumps(confirmed, ensure_ascii=False), ticket_id))
    return confirmed
