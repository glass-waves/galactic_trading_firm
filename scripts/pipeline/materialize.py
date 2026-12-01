#!/usr/bin/env python3
"""materialize a config candidate: base config blob + patch -> a new config_versions row.

the patch format is exactly the backtest CLI's `--patch-json` (crates/backtest/src/main.rs), applied
in the same order so that `backtest --config-id <materialized>` and `backtest --config-id <base>
--patch-json <patch>` produce identical trades:

  disable    [instance_id, ...]   -> enabled=false on matching *action* instance ids
  indicators [IndicatorConfig...] -> appended
  actions    [ActionConfig...]    -> appended
  session    {...}                -> shallow-merged into `session`; `force_exit_by` is ALSO written
                                     into every session_close action's params
  tickers    [A, B]               -> replaces the ticker list

usage (library): apply_patch(blob, patch), merge_patches(p1, p2, ...), materialize(candidate_row)
usage (cli):     materialize.py --base ROW --patch FILE [--patch FILE...] [--dry-run]
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import db  # noqa: E402

PATCH_KEYS = ("disable", "indicators", "actions", "session", "tickers")
# meta keys: carried on the candidate's patch dict but never applied to the config blob (the
# backtest CLI's --patch-json and this module's apply_patch() both only read PATCH_KEYS, so a meta
# key is silently inert there; pipeline.py reads it separately to extend the sweep command).
# _sweep_args: str - extra argv tokens appended AFTER the gate sweep's standard args (so a later
#   occurrence of a flag such as --max-position-pct wins; see backtest/src/main.rs get_arg(), which
#   resolves a repeated flag to its LAST occurrence) - lets a candidate's sweep run at a cap the
#   standard --max-position-pct 0.36 would otherwise clamp. documented in docs/pipeline.md.
# _provenance: dict - where the candidate came from when it is the best cell of a research grid:
#   {"cells_scanned": int, "study": "research/<dir>/<report>.md", "loyo": "stable"|"unstable"|"n/a"}.
#   purely descriptive (pipeline.py's `show`/`report` print it next to the backtest numbers as a
#   selection-discount note); never applied to the config blob. documented in docs/pipeline.md.
META_KEYS = ("_sweep_args", "_provenance")


class PatchError(ValueError):
    pass


def validate_patch(patch: dict, base: dict | None = None) -> list[str]:
    """return a list of problems (empty = ok). unknown keys are errors: the CLI would ignore them silently.
    with `base` (the blob the patch applies to) also: a `disable` id that matches no action (it would be
    a silent no-op; `disable` never touches indicators), and an indicator/action whose instance_id exists
    in the base with a different indicator_type/action_type (an in-place replace that changes the tool)."""
    problems = []
    if not isinstance(patch, dict):
        return ["patch must be a json object"]
    if isinstance(base, dict):
        actions = {a.get("instance_id") for a in base.get("actions") or []}
        indicators = {i.get("instance_id") for i in base.get("indicators") or []}
        for d in patch.get("disable") or []:
            if d not in actions:
                why = " (it is an indicator: re-declare it with \"enabled\": false)" if d in indicators else ""
                problems.append(f"'disable' id '{d}' matches no action in the base{why}")
        for key, tkey in (("indicators", "indicator_type"), ("actions", "action_type")):
            have = {x.get("instance_id"): x.get(tkey) for x in base.get(key) or []}
            for x in patch.get(key) or []:
                if not isinstance(x, dict):
                    continue
                iid = x.get("instance_id")
                if iid in have and x.get(tkey) != have[iid]:
                    problems.append(f"'{key}' instance_id '{iid}' is a {have[iid]} in the base, the patch makes it a {x.get(tkey)}")
    for k in patch:
        if k not in PATCH_KEYS and k not in META_KEYS:
            problems.append(f"unknown patch key '{k}' (allowed: {', '.join(PATCH_KEYS)}, {', '.join(META_KEYS)})")
    if "disable" in patch and not (isinstance(patch["disable"], list) and all(isinstance(x, str) for x in patch["disable"])):
        problems.append("'disable' must be a list of instance ids")
    for k in ("indicators", "actions"):
        if k in patch:
            if not isinstance(patch[k], list) or not all(isinstance(x, dict) for x in patch[k]):
                problems.append(f"'{k}' must be a list of objects")
            else:
                need = ("indicator_type", "instance_id", "timescale") if k == "indicators" else ("action_type", "instance_id", "phase")
                for i, x in enumerate(patch[k]):
                    for f in need:
                        if f not in x:
                            problems.append(f"'{k}[{i}]' lacks '{f}'")
    if "session" in patch and not isinstance(patch["session"], dict):
        problems.append("'session' must be an object")
    if "tickers" in patch and not (isinstance(patch["tickers"], list) and all(isinstance(x, str) for x in patch["tickers"])):
        problems.append("'tickers' must be a list of strings")
    if "_sweep_args" in patch and not isinstance(patch["_sweep_args"], str):
        problems.append("'_sweep_args' must be a string")
    if "_provenance" in patch and not isinstance(patch["_provenance"], dict):
        problems.append("'_provenance' must be an object")
    return problems


# ------------------------------------------------------------------ inert-config lint
# python mirror of crates/types/src/config.rs `validate()`: same rule ids, same logic. keep in step.
SIZING_FRACTION_READERS = ("fixed_fractional", "volatility_scaled")
LIVE_CLOCK_NET_GRACE_MIN = 2


def _hm(s) -> int | None:
    if not isinstance(s, str):
        return None
    parts = s.split(":")
    if len(parts) != 2:
        return None
    try:
        h, m = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if h < 0 or m < 0:
        return None
    return h * 60 + m


def _fmt(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def validate_blob(blob: dict) -> list[dict]:
    """lint a config blob for knobs the engine does not act on. returns [{"rule", "message"}, ...]
    in the same order and with the same rule ids as the rust `types::config::validate`."""
    out: list[dict] = []

    def warn(rule, message):
        out.append({"rule": rule, "message": message})

    actions = [a for a in blob.get("actions") or [] if isinstance(a, dict)]
    on = [a for a in actions if a.get("enabled")]

    def enabled(t):
        return any(a.get("action_type") == t for a in on)

    session = blob.get("session") or {}
    mcd = session.get("max_capital_deployed_pct")
    if isinstance(mcd, (int, float)) and abs(mcd - 1.0) > 1e-9:
        warn("inert_max_capital_deployed_pct",
             f"session.max_capital_deployed_pct = {mcd} does nothing: the engine reads it only when "
             "MarketState.total_deployed_capital is set, and nothing sets it")

    # stable sort by priority == rust sort_by_key; the last one sizes every position
    sizing = sorted([a for a in on if a.get("phase") == "Sizing"], key=lambda a: a.get("priority", 0))
    winner = sizing[-1] if sizing else None
    if len(sizing) > 1:
        order = ", ".join(f"{a.get('instance_id')}({a.get('action_type')})" for a in sizing)
        warn("stacked_sizing",
             f"{len(sizing)} enabled sizing actions [{order}]: the engine evaluates them in priority order "
             f"(ties: config order) and each overwrites the previous fraction, so only the last "
             f"({winner.get('instance_id')}) sizes positions")

    tickers = blob.get("tickers") or []
    indicator_ids = {i.get("instance_id") for i in blob.get("indicators") or [] if isinstance(i, dict)}
    overrides = blob.get("ticker_overrides") or {}
    for t in sorted(overrides):
        ov = overrides[t] or {}
        if t not in tickers:
            warn("inert_ticker_override", f"ticker_overrides.{t}: {t} is not in the config's tickers, so the override is never applied")
        if ov.get("sizing_fraction") is not None:
            if not (winner and winner.get("action_type") in SIZING_FRACTION_READERS):
                who = f"{winner.get('instance_id')} ({winner.get('action_type')})" if winner else "none"
                warn("inert_sizing_fraction_override",
                     f"ticker_overrides.{t}.sizing_fraction = {ov['sizing_fraction']} does nothing: only fixed_fractional / "
                     f"volatility_scaled read it, and the sizing action that sizes positions is {who}")
        if ov.get("entry_threshold") is not None and not enabled("score_threshold_entry"):
            warn("inert_entry_threshold_override",
                 f"ticker_overrides.{t}.entry_threshold = {ov['entry_threshold']} does nothing: it reaches only "
                 "score_threshold_entry (none enabled); scoring.entry_threshold is read by nothing in the engine "
                 "and entry_window conditions carry their own thresholds")
        for field, target in (("max_hold_ms", "max_hold_timeout"), ("stop_loss_pct", "fixed_pct_stop"),
                              ("atr_multiplier", "atr_trailing_stop")):
            if ov.get(field) is not None and not enabled(target):
                warn("inert_ticker_override",
                     f"ticker_overrides.{t}.{field} does nothing: it only rewrites {target} params and no {target} is enabled")
        for iid in sorted((ov.get("indicator_weights") or {})):
            if iid not in indicator_ids:
                warn("inert_ticker_override", f"ticker_overrides.{t}.indicator_weights.{iid} matches no indicator")

    s_force = _hm(session.get("force_exit_by"))
    closes = []
    for a in on:
        if a.get("action_type") == "session_close":
            m = _hm((a.get("params") or {}).get("force_exit_by", "15:55"))
            if m is not None:
                closes.append((a.get("instance_id"), m))
    if s_force is not None:
        for cid, m in closes:
            if m > s_force:
                warn("unreachable_session_close",
                     f"session_close {cid} at {_fmt(m)} is later than session.force_exit_by {session.get('force_exit_by')}: "
                     "the engine's safety net closes at force_exit_by first (live, the trader's clock flattens every "
                     f"book at force_exit_by + {LIVE_CLOCK_NET_GRACE_MIN} min)")
    for a in on:
        if a.get("action_type") != "entry_window":
            continue
        ovr = (a.get("params") or {}).get("exit_overrides")
        w = _hm(ovr.get("force_exit_by")) if isinstance(ovr, dict) else None
        if w is None:
            continue
        earlier = [c for c in closes if c[1] < w]
        if earlier:
            cid, c = min(earlier, key=lambda c: c[1])
            warn("unreachable_window_force_exit",
                 f"entry_window {a.get('instance_id')} exit_overrides.force_exit_by {_fmt(w)} is later than "
                 f"session_close {cid} at {_fmt(c)}, which closes the position first")
        elif s_force is not None and w > s_force + LIVE_CLOCK_NET_GRACE_MIN:
            warn("unreachable_window_force_exit",
                 f"entry_window {a.get('instance_id')} exit_overrides.force_exit_by {_fmt(w)} is past "
                 f"session.force_exit_by {session.get('force_exit_by')} + {LIVE_CLOCK_NET_GRACE_MIN} min: the backtest "
                 "honours it but the live trader's clock flattens every book then, so live and replay diverge")
    return out


def merge_patches(*patches: dict) -> dict:
    """sequential application of several patch files == one merged patch (lists concatenate,
    session keys shallow-merge in order, the last `tickers` / `_sweep_args` / `_provenance` wins)."""
    out: dict = {}
    for p in patches:
        if p.get("disable"):
            out.setdefault("disable", []).extend(p["disable"])
        if p.get("indicators"):
            out.setdefault("indicators", []).extend(copy.deepcopy(p["indicators"]))
        if p.get("actions"):
            out.setdefault("actions", []).extend(copy.deepcopy(p["actions"]))
        if isinstance(p.get("session"), dict):
            out.setdefault("session", {}).update(copy.deepcopy(p["session"]))
        if isinstance(p.get("tickers"), list):
            out["tickers"] = list(p["tickers"])
        if isinstance(p.get("_sweep_args"), str):
            out["_sweep_args"] = p["_sweep_args"]
        if isinstance(p.get("_provenance"), dict):
            out["_provenance"] = dict(p["_provenance"])
    return out


def apply_patch(blob: dict, patch: dict) -> dict:
    """pure: returns a new config blob. mirrors backtest/src/main.rs `--patch-json` exactly."""
    problems = validate_patch(patch)
    if problems:
        raise PatchError("; ".join(problems))
    out = copy.deepcopy(blob)
    out.setdefault("indicators", [])
    out.setdefault("actions", [])
    disable = set(patch.get("disable") or [])
    if disable:
        for a in out["actions"]:
            if a.get("instance_id") in disable:
                a["enabled"] = False
    # an entry whose instance_id already exists replaces that instance in place (a patch can
    # re-parameterise an indicator or action); new ids are appended in order. the backtest's
    # --patch-json (crates/backtest/src/main.rs) applies the same rule — keep them in step.
    for key in ("indicators", "actions"):
        for item in patch.get(key) or []:
            item = copy.deepcopy(item)
            slot = next((i for i, cur in enumerate(out[key]) if cur.get("instance_id") == item.get("instance_id")), None)
            if slot is None:
                out[key].append(item)
            else:
                out[key][slot] = item
    sess = patch.get("session")
    if isinstance(sess, dict):
        out.setdefault("session", {})
        for k, v in sess.items():
            out["session"][k] = copy.deepcopy(v)
        fe = sess.get("force_exit_by")
        if isinstance(fe, str):
            for a in out["actions"]:
                if a.get("action_type") == "session_close":
                    a.setdefault("params", {})["force_exit_by"] = fe
    if isinstance(patch.get("tickers"), list):
        out["tickers"] = [t for t in patch["tickers"] if isinstance(t, str)]
    return out


def stamp_blob(blob: dict, base_blob: dict, candidate_name: str) -> dict:
    """provenance fields inside the blob (config_id is set to the new row id at insert time)."""
    out = dict(blob)
    out["parent_config_id"] = base_blob.get("config_id")
    out["created_by"] = "pipeline"
    out["created_at"] = dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")
    return out


def load_blob(config_version_id: int) -> dict:
    row = db.query_one(f"SELECT config_blob FROM config_versions WHERE id = {int(config_version_id)}")
    if not row:
        raise PatchError(f"config_versions row {config_version_id} not found")
    return row["config_blob"]


def materialize(candidate: dict, actor: str = "pipeline") -> int:
    """insert the materialized row for a config candidate and link it, atomically.
    idempotent: returns the existing materialized_config_id when set."""
    if candidate.get("materialized_config_id"):
        return int(candidate["materialized_config_id"])
    if candidate["kind"] != "config":
        raise PatchError("only config candidates are materialized")
    base_id = candidate.get("base_config_version_id")
    if not base_id:
        raise PatchError("candidate has no base_config_version_id")
    base_blob = load_blob(base_id)
    patch = candidate.get("patch") or {}
    if candidate.get("tickers") and "tickers" not in patch:
        patch = dict(patch, tickers=list(candidate["tickers"]))
    blob = stamp_blob(apply_patch(base_blob, patch), base_blob, candidate["name"])
    reason = f"pipeline candidate '{candidate['name']}' (#{candidate['id']}): base row {base_id} + patch"
    sql = f"""
WITH s AS (SELECT nextval('config_versions_id_seq') AS nid),
ins AS (
  INSERT INTO config_versions (id, status, created_by, parent_version_id, mutation_reason, config_blob)
  SELECT nid, 'backtesting', 'pipeline', {int(base_id)}, {db.lit(reason)},
         jsonb_set({db.jsonlit(blob)}, '{{config_id}}', to_jsonb(nid))
  FROM s RETURNING id
),
upd AS (
  UPDATE pipeline_candidates p SET materialized_config_id = ins.id, updated_at = now()
  FROM ins WHERE p.id = {int(candidate['id'])} AND p.materialized_config_id IS NULL
  RETURNING p.id AS cand_id, p.stage, ins.id AS cfg_id
)
INSERT INTO pipeline_events (candidate_id, from_stage, to_stage, actor, detail)
SELECT cand_id, stage, stage, {db.lit(actor)},
       jsonb_build_object('event', 'materialized', 'config_version_id', cfg_id, 'base_config_version_id', {int(base_id)})
FROM upd RETURNING (detail->>'config_version_id')::bigint;
"""
    out = db.execute(sql).strip().splitlines()
    ids = [l for l in out if l.strip().isdigit()]
    if not ids:
        # a concurrent run linked it first; read back
        row = db.query_one(f"SELECT materialized_config_id FROM pipeline_candidates WHERE id = {int(candidate['id'])}")
        if row and row.get("materialized_config_id"):
            return int(row["materialized_config_id"])
        raise db.DbError("materialize: insert returned no id")
    return int(ids[-1])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", type=int, required=True, help="config_versions row id to build on")
    ap.add_argument("--patch", action="append", required=True, help="patch json file (repeatable, applied in order)")
    ap.add_argument("--dry-run", action="store_true", help="print the resulting blob instead of inserting")
    a = ap.parse_args(argv)
    patches = [json.load(open(p)) for p in a.patch]
    merged = merge_patches(*patches)
    base = load_blob(a.base)
    blob = stamp_blob(apply_patch(base, merged), base, "cli")
    if a.dry_run:
        print(json.dumps(blob, indent=1))
        return 0
    print("materialize.py inserts only through pipeline.py backtest (a candidate row is required); use --dry-run", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
