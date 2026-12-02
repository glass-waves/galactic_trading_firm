#!/usr/bin/env bash
# no-LLM end-of-day sentinel: on a trading day, after 21:00 PT, check that the day's unattended
# jobs actually produced output, and send ONE ntfy warning listing the misses (once per day).
#   a) data/live/<today>/ exists and is committed        b) an eod_review memo from today (PT)
#   c) a preopen-check run today (jsonl has no timestamps: file mtime, PT date)
#   d) docs/pipeline/status.md "generated" line is today's (UTC stamp converted to PT)
#   e) no auth-expiry signature in the last line of any check-in jsonl touched today
# <today> = the Eastern/Pacific date (same calendar day by 21:00 PT). called at the end of
# scripts/pretest_nightly.sh. env: DRY_RUN=1 ignores the clock/calendar gate, prints instead of
# sending, writes no state file. exit 0 always.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
source "$ROOT/scripts/lib/env.sh"   # secrets: ~/.config/galactic_trading_firm/env (GTF_ENV_FILE), else .env
DRY_RUN="${DRY_RUN:-0}"
TODAY="$(TZ=America/Los_Angeles date +%F)"
STATE_DIR="$ROOT/logs/sentinel"; mkdir -p "$STATE_DIR"
find "$STATE_DIR" -type f -mtime +30 -delete 2>/dev/null
STATE="$STATE_DIR/$TODAY.sent"
if [[ "$DRY_RUN" != "1" ]]; then
    (( 10#$(TZ=America/Los_Angeles date +%H%M) < 2100 )) && exit 0
    [[ -e "$STATE" ]] && exit 0
    ./scripts/alpaca_api.sh "/v2/calendar?start=$TODAY&end=$TODAY" 2>/dev/null | grep -q "\"date\":\"$TODAY\"" || exit 0
fi

MISS=()
# a) export dir present and committed
if [[ ! -d "data/live/$TODAY" ]]; then MISS+=("no data/live/$TODAY export")
elif [[ -z "$(git log -1 --format=%h -- "data/live/$TODAY" 2>/dev/null)" ]]; then MISS+=("data/live/$TODAY not committed"); fi
# b) eod_review memo today (PT)
N="$(./scripts/psql.sh -tA -c "select count(*) from agent_memos where memo_type='eod_review' and (created_at at time zone 'America/Los_Angeles')::date='$TODAY'" </dev/null 2>/dev/null | tr -d '[:space:]')"
[[ "${N:-}" =~ ^[0-9]+$ ]] || MISS+=("eod_review memo query failed")
[[ "${N:-0}" =~ ^[0-9]+$ && "${N:-0}" == "0" ]] && MISS+=("no eod_review memo today")
# c) preopen-check ran today
mt() { [[ -f "$1" ]] && TZ=America/Los_Angeles date -d "@$(stat -c %Y "$1")" +%F; }
[[ "$(mt logs/checkins/preopen-check.jsonl)" == "$TODAY" ]] || MISS+=("no preopen-check run today")
# d) pipeline status regenerated today
G="$(sed -n 's/^generated \([0-9-]* [0-9:]*\) UTC.*/\1/p' docs/pipeline/status.md 2>/dev/null | head -1)"
GD=""; [[ -n "$G" ]] && GD="$(TZ=America/Los_Angeles date -d "$G UTC" +%F 2>/dev/null)"
[[ "$GD" == "$TODAY" ]] || MISS+=("pipeline status.md generated ${G:-?} UTC, not today")
# e) auth expiry in today's check-in output
for f in logs/checkins/*.jsonl; do
    [[ "$(mt "$f")" == "$TODAY" ]] || continue
    tail -1 "$f" | grep -qE 'login reached its time limit|Failed to authenticate' && MISS+=("check-in auth expired ($(basename "$f" .jsonl))")
done

if (( ${#MISS[@]} == 0 )); then [[ "$DRY_RUN" == "1" ]] && echo "[dry-run] sentinel: all ok for $TODAY"; exit 0; fi
MSG="sentinel $TODAY: $(IFS=';'; echo "${MISS[*]}" | sed 's/;/; /g')"
if [[ "$DRY_RUN" == "1" ]]; then echo "[dry-run] warning: $MSG"
else touch "$STATE"; ./scripts/notify.sh warning "$MSG" >/dev/null; fi
exit 0
