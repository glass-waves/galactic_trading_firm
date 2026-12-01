#!/usr/bin/env bash
# is DATE (default: today, ET) an exchange session? prints "HH:MM HH:MM" (open close, ET) and exits 0;
# exits 1 when the exchange is closed (weekend / holiday), 2 when unknown (calendar unreachable).
# source: logs/session_today.json, written by paper_trader at start (used only for today's date),
# otherwise one read-only GET /v2/calendar through scripts/alpaca_api.sh.
# usage: ./scripts/trading_day.sh [--condition] [YYYY-MM-DD]
#   --condition: for systemd `ExecCondition=` — an UNKNOWN answer exits 0 (run the unit rather than skip it
#   silently when the calendar is unreachable); only a confirmed closed day exits 1 (unit skipped).
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
COND=0; if [[ "${1:-}" == "--condition" ]]; then COND=1; shift; fi
D="${1:-$(TZ=America/New_York date +%F)}"
unknown() { (( COND == 1 )) && exit 0; exit 2; }
F="$ROOT/logs/session_today.json"
if [[ -f "$F" ]]; then
    out="$(python3 - "$F" "$D" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
if d.get("date") != sys.argv[2]:
    sys.exit(3)
if d.get("closed"):
    sys.exit(1)
print(d["open"], d["close"])
PY
)"; rc=$?
    if (( rc == 0 )); then echo "$out"; exit 0; fi
    if (( rc == 1 )); then exit 1; fi
fi
J="$("$ROOT/scripts/alpaca_api.sh" "/v2/calendar?start=$D&end=$D" 2>/dev/null)" || unknown
python3 - "$J" "$D" <<'PY'
import json, sys
try:
    days = json.loads(sys.argv[1])
except Exception:
    sys.exit(2)
if not isinstance(days, list):
    sys.exit(2)
for x in days:
    if x.get("date") == sys.argv[2]:
        print(x["open"], x["close"]); sys.exit(0)
sys.exit(1)
PY
rc=$?; (( rc == 2 )) && unknown; exit $rc
