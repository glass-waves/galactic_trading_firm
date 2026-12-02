"""agent-driven promotion (owner's decision 2026-12-01).

the nightly `advance` promotes a `promotion_proposed` candidate itself when every guardrail holds, and rolls
an auto-promotion back mechanically when the primary turns on it. one automated path with one set of rules —
the eod-review check-in's `update_config.sh` path was retired the same day. a human still promotes or rolls
back by hand any time (`docs/pipeline.md` §6); `pipeline.py withdraw NAME` during the veto window is the veto.

guardrails (all must hold; `decide()` is the pure, unit-tested core):
  switch      PIPELINE_AUTO_PROMOTE=1 in pipeline.service — absent, nothing here promotes.
  lineage     the candidate was built on the row that is promoted now (a candidate built on an older row is a
              human decision: its materialized blob is old-row + patch).
  currency    its backtest baseline is the current live baseline (`live_<promoted row>`); otherwise `advance`
              re-gates it first (no new sweep) and a fail ends it like any shadow fail.
  veto        >= VETO_SESSIONS hosted primary sessions since the proposal (the ntfy at proposal time names the day).
  rate limit  >= RATE_LIMIT_SESSIONS hosted sessions since the last promotion by anyone — the same length as the
              rollback watch window, so a promotion never lands while the previous one is still being watched.
  lockout     >= ROLLBACK_LOCKOUT_SESSIONS hosted sessions since the last rollback.
rollback (mechanical, `watch()`): within the first WATCH_SESSIONS hosted sessions after an auto-promotion the
primary's realised P&L since the promotion below -ROLLBACK_PNL_PCT of capital, or (from PARITY_MIN_SESSIONS
sessions) a live-vs-replay trade-count parity failure, re-inserts the previous blob as a new promoted row
(the watcher only sees higher ids), puts the candidate in `rolled_back` with ROLLBACK_COOLDOWN_DAYS, ntfy critical.

python3 stdlib only. `pipeline` is imported lazily (it imports this module).
"""
from __future__ import annotations

import datetime as dt
import os
from dataclasses import dataclass

SWITCH_ENV = "PIPELINE_AUTO_PROMOTE"
VETO_SESSIONS = 2
RATE_LIMIT_SESSIONS = 10
ROLLBACK_LOCKOUT_SESSIONS = 20
WATCH_SESSIONS = 10
ROLLBACK_PNL_PCT = 0.03
PARITY_MIN_SESSIONS = 5
ROLLBACK_COOLDOWN_DAYS = 90
ROLLBACK_REASON_PREFIX = "rollback:"   # config_versions.mutation_reason of every row a rollback inserted


def enabled() -> bool:
    return os.environ.get(SWITCH_ENV, "") == "1"


@dataclass(frozen=True)
class Decision:
    action: str      # "promote" | "regate" | "wait" | "skip"
    reason: str


def decide(*, switch: bool, built_on_current: bool, baseline_current: bool, sessions_since_proposal: int,
           sessions_since_last_promotion: int | None, sessions_since_rollback: int | None) -> Decision:
    """the guardrail order: switch, lineage, currency (→ regate), lockout, rate limit, veto, promote.
    `None` for a sessions-since value means "never happened"."""
    if not switch:
        return Decision("skip", f"auto-promotion disabled ({SWITCH_ENV} != 1)")
    if not built_on_current:
        return Decision("skip", "built on a row that is no longer promoted — a human decision (withdraw or re-propose on the current row)")
    if not baseline_current:
        return Decision("regate", "backtest baseline is not the current live baseline — re-gating against it first")
    if sessions_since_rollback is not None and sessions_since_rollback < ROLLBACK_LOCKOUT_SESSIONS:
        return Decision("wait", f"rollback lockout: {sessions_since_rollback} of {ROLLBACK_LOCKOUT_SESSIONS} sessions since the last rollback")
    if sessions_since_last_promotion is not None and sessions_since_last_promotion < RATE_LIMIT_SESSIONS:
        return Decision("wait", f"rate limit: {sessions_since_last_promotion} of {RATE_LIMIT_SESSIONS} sessions since the last promotion")
    if sessions_since_proposal < VETO_SESSIONS:
        return Decision("wait", f"veto window: {sessions_since_proposal} of {VETO_SESSIONS} sessions since the proposal")
    return Decision("promote", "every guardrail holds")


def rollback_needed(*, pnl_since: float, capital: float, sessions_since: int, parity: dict | None) -> tuple[bool, str]:
    """the mechanical rollback rule for the first WATCH_SESSIONS sessions after an auto-promotion."""
    if sessions_since < 1:
        return False, "no hosted session since the promotion yet"
    if sessions_since > WATCH_SESSIONS:
        return False, f"watch window over ({sessions_since} > {WATCH_SESSIONS} sessions)"
    floor = -ROLLBACK_PNL_PCT * capital
    if pnl_since < floor:
        return True, f"primary realised {pnl_since:+.0f} since the promotion over {sessions_since} sessions, below {floor:+.0f} ({ROLLBACK_PNL_PCT:.0%} of {capital:.0f})"
    if parity and sessions_since >= PARITY_MIN_SESSIONS and not parity.get("count_ok", True):
        return True, f"primary-vs-replay parity failed over {sessions_since} sessions: {parity.get('count_detail', '')}"
    return False, f"watching: {pnl_since:+.0f} over {sessions_since} of {WATCH_SESSIONS} sessions (floor {floor:+.0f})" + \
        (f"; parity {parity.get('count_detail', '')}" if parity else "")


# ------------------------------------------------------------------ database-backed helpers

def _P():
    import pipeline  # noqa: PLC0415 — lazy: pipeline imports this module
    return pipeline


def sessions_since(ts) -> int | None:
    """hosted primary sessions strictly after the ET date of `ts`; None when ts is None."""
    if ts is None:
        return None
    P = _P()
    t = P.db.parse_ts(ts) if isinstance(ts, str) else ts
    d = t.astimezone(P.ET).date()
    v = P.db.scalar(f"SELECT count(*) FROM book_sessions WHERE book = 'primary' AND session_date > {P.db.lit(d.isoformat())}::date")
    return int(v or 0)


def session_dates_since(ts) -> list[str]:
    P = _P()
    t = P.db.parse_ts(ts) if isinstance(ts, str) else ts
    d = t.astimezone(P.ET).date()
    rows = P.db.query(f"SELECT session_date::text AS d FROM book_sessions WHERE book = 'primary' AND session_date > {P.db.lit(d.isoformat())}::date ORDER BY 1")
    return [r["d"] for r in rows]


def last_promotion_ts():
    return _P().db.scalar("SELECT max(promoted_at) FROM config_versions WHERE status IN ('promoted', 'superseded')")


def last_rollback_ts():
    P = _P()
    return P.db.scalar(f"SELECT max(promoted_at) FROM config_versions WHERE created_by = 'pipeline' AND mutation_reason LIKE {P.db.lit(ROLLBACK_REASON_PREFIX + '%')}")


def last_auto_promotion() -> dict | None:
    rows = _P().db.query("SELECT e.candidate_id, e.ts, e.detail, c.name FROM pipeline_events e JOIN pipeline_candidates c ON c.id = e.candidate_id "
                         "WHERE e.detail->>'event' = 'auto_promoted' ORDER BY e.ts DESC, e.id DESC LIMIT 1")
    return rows[0] if rows else None


def built_on_current(cand: dict, prom: dict) -> bool:
    base = cand.get("base_config_version_id")
    return base is None or int(base) == int(prom["id"])


def baseline_is_current(cand: dict, prom: dict) -> bool:
    P = _P()
    if cand["gate"] not in P.gates.NEEDS_BASELINE:
        return True
    have = ((cand.get("backtest_result") or {}).get("baseline") or {}).get("tag")
    want, _ = P.live_baseline(prom)
    return have == want


def proposal_ts(cand: dict):
    ev = _P().last_event(cand, "promotion_proposed")
    return ev["ts"] if ev else cand.get("updated_at")


# ------------------------------------------------------------------ the nightly steps

def advance(cands: list[dict], actor: str = "pipeline", dry_run: bool = False) -> None:
    """called by `pipeline.py advance` after detect_promotions: rollback watch first, then proposals."""
    P = _P()
    try:
        watch(actor, dry_run)
    except P.STEP_ERRORS as e:
        P.log(f"auto-promotion: rollback watch failed: {e}")
    proposals = [c for c in cands if c["stage"] == "promotion_proposed"]
    if proposals and not enabled():
        P.log(f"auto-promotion disabled ({SWITCH_ENV} != 1): {len(proposals)} proposal(s) wait for a human")
        return
    for c in proposals:
        try:
            consider(c, actor, dry_run)
        except P.STEP_ERRORS as e:
            P.log(f"#{c['id']} {c['name']}: auto-promotion step failed: {e}")
            if not dry_run:
                P.event_only(c, actor, {"event": "error", "why": f"auto-promotion: {str(e)[:450]}"})


def consider(cand: dict, actor: str, dry_run: bool = False, _regated: bool = False) -> str:
    P = _P()
    prom = P.promoted_row()
    proposed = cand.get("proposed_config_version_id")
    if not proposed:
        P.log(f"#{cand['id']} {cand['name']}: promotion_proposed without a proposed row — skipped")
        return "skip"
    d = decide(switch=enabled(), built_on_current=built_on_current(cand, prom), baseline_current=baseline_is_current(cand, prom),
               sessions_since_proposal=sessions_since(proposal_ts(cand)) or 0,
               sessions_since_last_promotion=sessions_since(last_promotion_ts()),
               sessions_since_rollback=sessions_since(last_rollback_ts()))
    P.log(f"#{cand['id']} {cand['name']}: auto-promotion → {d.action}: {d.reason}")
    if d.action == "regate":
        if dry_run or _regated:
            return d.action
        out = P.run_regate(cand, cand["gate"], actor)
        if out != cand["stage"]:
            return out            # the re-gate against the current baseline failed: trial ended, book retired
        return consider(cand, actor, dry_run, _regated=True)
    if d.action != "promote":
        return d.action
    if dry_run:
        P.log(f"[dry-run] #{cand['id']} {cand['name']}: would promote config row {proposed} (superseding {prom['id']})")
        return "dry-run"
    promote(cand, int(proposed), prom, actor, d.reason)
    return "promoted"


def promote(cand: dict, proposed: int, prom: dict, actor: str, why: str) -> None:
    P = _P()
    status = P.config_status(proposed)
    if status not in ("validated",):
        raise P.PipelineError(f"config row {proposed} is '{status}', not validated — not promoting")
    book = P.book_name(cand)
    extra = (f"UPDATE config_versions SET status = 'superseded' WHERE id = {int(prom['id'])} AND status = 'promoted';\n"
             f"UPDATE config_versions SET status = 'promoted', promoted_at = now() WHERE id = {proposed} AND status = 'validated';\n"
             + (P.retire_book_sql(book, f"promoted automatically as config row {proposed}") if cand.get("shadow_book") else ""))
    guard = {"veto_sessions": VETO_SESSIONS, "rate_limit_sessions": RATE_LIMIT_SESSIONS, "watch_sessions": WATCH_SESSIONS, "rollback_pnl_pct": ROLLBACK_PNL_PCT}
    res = dict(cand.get("shadow_result") or {})
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    res["promotion_md"] = (f"### promoted automatically: `{cand['name']}` → config row {proposed} ({stamp})\n\n"
                           f"- superseded row {prom['id']}; {why}; guardrails {guard}\n"
                           f"- the trader loads row {proposed} at its next start (or hot-reloads per ticker when flat)\n"
                           f"- rollback watch: {WATCH_SESSIONS} sessions, floor {-ROLLBACK_PNL_PCT:.0%} of capital; by hand any time: `pipeline.py rollback --reason ...`")
    P.transition(cand, "promoted", actor, {"event": "auto_promoted", "config_version_id": proposed, "from_row": int(prom["id"]), "guardrails": guard, "book": book},
                 sets={"shadow_result": res}, extra_sql=extra)
    if P.config_status(proposed) != "promoted":
        P.notify("critical", f"pipeline: auto-promotion of {cand['name']} did NOT take (row {proposed} is {P.config_status(proposed)}); check config_versions")
        raise P.PipelineError(f"row {proposed} not promoted after the transaction")
    P.notify("critical", f"pipeline AUTO-PROMOTED {cand['name']} → config row {proposed} (was {prom['id']}); live at the next trader start. "
                         f"rollback: pipeline.py rollback --reason ... (automatic if the primary loses {ROLLBACK_PNL_PCT:.0%} within {WATCH_SESSIONS} sessions)")
    P.write_status()


def primary_trades_since(ts) -> list[dict]:
    P = _P()
    rows = P.db.query(f"SELECT pnl_dollars AS pnl, entry_price, position_size AS size FROM trades WHERE book = 'primary' AND source = 'paper' "
                      f"AND exit_fill_at > {P.db.lit(str(ts))}::timestamptz ORDER BY exit_fill_at")
    return [{"pnl": float(r["pnl"] or 0), "entry_price": float(r["entry_price"] or 0), "size": float(r["size"] or 0)} for r in rows]


def watch(actor: str = "pipeline", dry_run: bool = False) -> str:
    """rollback watch for the latest auto-promotion while it is the promoted row and inside WATCH_SESSIONS."""
    P = _P()
    ev = last_auto_promotion()
    if not ev:
        return "none"
    row = int((ev.get("detail") or {}).get("config_version_id") or 0)
    prom = P.promoted_row()
    if int(prom["id"]) != row:
        return "not-live"
    since = sessions_since(prom["promoted_at"]) or 0
    if since < 1 or since > WATCH_SESSIONS:
        return "outside-window"
    trades = primary_trades_since(prom["promoted_at"])
    pnl = sum(t["pnl"] for t in trades)
    parity = None
    if since >= PARITY_MIN_SESSIONS:
        dates = session_dates_since(prom["promoted_at"])
        pseudo = {"id": 0, "name": "primary", "kind": "config", "tickers": None, "patch": None,
                  "base_config_version_id": prom["id"], "materialized_config_id": prom["id"]}
        replay = P.replay_trades_for(pseudo, {"book": "primary", "session_dates": dates, "session_configs": {}}, prom)
        parity = P.shadow.parity(trades, replay)
    needed, why = rollback_needed(pnl_since=pnl, capital=P.book_capital(), sessions_since=since, parity=parity)
    P.log(f"auto-promotion watch (row {row}, {ev['name']}): {'ROLLBACK — ' if needed else ''}{why}")
    if not needed:
        return "watching"
    if dry_run:
        P.log(f"[dry-run] would roll back row {row} to the previous blob: {why}")
        return "dry-run"
    rollback(None, f"auto: {why}", actor)
    return "rolled_back"


def rollback(to_row: int | None, reason: str, actor: str = "pipeline") -> int:
    """insert a copy of `to_row` (default: the row the current one superseded) as a NEW promoted row, supersede
    the current one, mark the current row's candidate rolled_back. returns the new row id."""
    P = _P()
    prom = P.promoted_row()
    if to_row is None:
        to_row = P.db.scalar(f"SELECT id FROM config_versions WHERE status = 'superseded' AND id <> {int(prom['id'])} "
                             f"AND promoted_at IS NOT NULL ORDER BY promoted_at DESC, id DESC LIMIT 1")
        if to_row is None:
            raise P.PipelineError("no previously promoted row to roll back to")
    to_row = int(to_row)
    if to_row == int(prom["id"]):
        raise P.PipelineError(f"row {to_row} is the promoted row itself")
    blob = P.materialize.load_blob(to_row)
    full_reason = f"{ROLLBACK_REASON_PREFIX} row {prom['id']} → copy of row {to_row} ({actor}): {reason}"[:900]
    sql = f"""BEGIN;
UPDATE config_versions SET status = 'superseded' WHERE id = {int(prom['id'])} AND status = 'promoted';
WITH s AS (SELECT nextval('config_versions_id_seq') AS nid)
INSERT INTO config_versions (id, status, promoted_at, created_by, parent_version_id, mutation_reason, config_blob)
SELECT nid, 'promoted', now(), 'pipeline', {to_row}, {P.db.lit(full_reason)}, jsonb_set({P.db.jsonlit(blob)}, '{{config_id}}', to_jsonb(nid)) FROM s RETURNING id;
COMMIT;"""
    out = P.db.execute(sql).strip().split()
    ids = [int(x) for x in out if x.isdigit()]
    if not ids:
        raise P.PipelineError("rollback insert returned no id")
    new_id = ids[-1]
    rows = P.db.query(f"SELECT {P.CAND_COLS} FROM pipeline_candidates WHERE stage = 'promoted' AND "
                      f"(proposed_config_version_id = {int(prom['id'])} OR materialized_config_id = {int(prom['id'])}) ORDER BY id DESC LIMIT 1")
    if rows:
        P.transition(rows[0], "rolled_back", actor, {"event": "rollback", "from_row": int(prom["id"]), "to_row": to_row, "new_row": new_id, "reason": reason},
                     sets={"cooldown_until": P.db.Raw(f"current_date + {ROLLBACK_COOLDOWN_DAYS}")})
    P.log(f"ROLLBACK: row {prom['id']} superseded; row {new_id} = copy of row {to_row} promoted ({reason})")
    P.notify("critical", f"pipeline ROLLBACK: config row {prom['id']} → row {new_id} (copy of row {to_row}); {reason}. the trader picks it up at the next start / when flat")
    P.write_status()
    return new_id
