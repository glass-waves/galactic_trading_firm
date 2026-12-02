#!/usr/bin/env bash
# close holes in the four 1m bar caches: every trading session (alpaca /v2/calendar) of the last
# DAYS days (default 30) that has no SPY bar in a cache dir is fetched into that dir with the same
# --fetch-bars calls export_day.sh uses. --fetch-bars merges by timestamp into a sorted map, so a
# refetch never duplicates or reorders bars. today's session is skipped before 16:20 ET = 13:20 PT (incomplete / bars lag 16 min).
# one ntfy info naming the sessions backfilled; silent when nothing is missing.
# usage: scripts/backfill_bars.sh [DAYS]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
source "$ROOT/scripts/lib/env.sh"   # secrets: ~/.config/galactic_trading_firm/env (GTF_ENV_FILE), else .env
DAYS="${1:-30}"
TODAY_ET="$(TZ=America/New_York date +%F)"
START="$(TZ=America/New_York date -d "$DAYS days ago" +%F)"
HM="$(TZ=America/New_York date +%H%M)"
SESSIONS="$(./scripts/alpaca_api.sh "/v2/calendar?start=$START&end=$TODAY_ET" | python3 -c "
import sys, json
for r in json.load(sys.stdin): print(r['date'])")"
[[ -z "$SESSIONS" ]] && { echo "backfill: empty calendar" >&2; exit 1; }
if (( 10#$HM < 1620 )); then   # 16:20 ET = 13:20 PT: close + the free plan's 16 min bar lag
    SESSIONS="$(grep -vx "$TODAY_ET" <<<"$SESSIONS" || true)"
fi
source scripts/lib/bar_tickers.sh   # ALL_SIP / ALL_IEX
missing() {  # dir -> sessions with no SPY bar (ET date) in that dir
    python3 - "$1/SPY.csv" "$SESSIONS" <<'P'
import sys, datetime, zoneinfo
et = zoneinfo.ZoneInfo("America/New_York"); have = set()
try:
    for l in open(sys.argv[1]).readlines()[1:]:
        have.add(datetime.datetime.fromtimestamp(int(l.split(",")[0]), et).date().isoformat())
except FileNotFoundError: pass
print("\n".join(d for d in sys.argv[2].split() if d not in have))
P
}
ALL_MISSING=""
fetch() {  # dir tickers extra-flags...
    local dir="$1" tick="$2"; shift 2
    local m; m="$(missing "$dir")"
    [[ -z "$m" ]] && return 0
    ALL_MISSING+="$m"$'\n'
    # one ranged fetch per dir; days in the range that are already cached merge as no-ops
    ./target/release/backtest --fetch-bars "$dir" --start "$(head -1 <<<"$m")" --end "$(tail -1 <<<"$m")" --tickers "$tick" "$@" 2>&1 | grep -F -e WARNING -e ERROR >&2 || true
}
fetch data/bars        "$ALL_SIP"
fetch data/bars_iex    "$ALL_IEX" --feed iex
fetch data/bars_raw    "$ALL_SIP" --adjustment raw
fetch data/bars_iex_raw "$ALL_IEX" --feed iex --adjustment raw
LIST="$(sort -u <<<"$ALL_MISSING" | grep . | paste -sd' ' - || true)"
if [[ -n "$LIST" ]]; then
    echo "backfill: fetched $LIST"
    ./scripts/notify.sh info "bar cache backfilled: $LIST" >/dev/null || true
fi
