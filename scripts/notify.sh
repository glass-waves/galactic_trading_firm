#!/usr/bin/env bash
# notify a human. usage: ./scripts/notify.sh <level: trade|info|warning|critical> "<message>"
# always appends to logs/notifications.log and prints. pushes to ntfy.sh (NOTIFY_TOPIC in the env
# file; install the ntfy app, subscribe to the topic) ONLY for the levels in NOTIFY_PUSH_LEVELS —
# default "trade,critical" (owner 2026-12-04: a push only when something is actually bought or
# sold, plus the critical safety alerts). `trade` = a primary fill. NOTIFY_DRY_RUN=1 prints the
# push decision instead of calling ntfy.
set -uo pipefail
LEVEL="${1:-info}"; shift || true
MSG="${*:-}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
source "$ROOT/scripts/lib/env.sh"   # secrets: ~/.config/galactic_trading_firm/env (GTF_ENV_FILE), else .env
mkdir -p "$ROOT/logs"
STAMP="$(date -Is)"
echo "$STAMP [$LEVEL] $MSG" | tee -a "$ROOT/logs/notifications.log"
PUSH_LEVELS=",${NOTIFY_PUSH_LEVELS:-trade,critical},"
if [[ "$PUSH_LEVELS" != *",$LEVEL,"* ]]; then
    [[ "${NOTIFY_DRY_RUN:-0}" == "1" ]] && echo "[dry-run] not pushed: level $LEVEL not in NOTIFY_PUSH_LEVELS=${NOTIFY_PUSH_LEVELS:-trade,critical}"
    exit 0
fi
if [[ "${NOTIFY_DRY_RUN:-0}" == "1" ]]; then echo "[dry-run] would push [$LEVEL] to ntfy"; exit 0; fi
if [[ -n "${NOTIFY_TOPIC:-}" ]]; then
    PRIO=3; [[ "$LEVEL" == "trade" ]] && PRIO=4; [[ "$LEVEL" == "warning" ]] && PRIO=4; [[ "$LEVEL" == "critical" ]] && PRIO=5
    curl -s -o /dev/null -H "Title: paper trader [$LEVEL]" -H "Priority: $PRIO" \
        -d "$MSG" "https://ntfy.sh/$NOTIFY_TOPIC" || echo "ntfy send failed" >&2
fi
