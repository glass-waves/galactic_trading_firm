# shellcheck shell=bash
# load the engine's secrets into the environment. source it; never prints a value.
#   file: $GTF_ENV_FILE, else ~/.config/galactic_trading_firm/env (dir 700, file 600, outside the repo;
#   canonical since 2026-12-01), else the repo-root .env of an un-migrated clone.
# the systemd units read the same file via EnvironmentFile=; the rust binaries via types::env_file;
# python via scripts/pipeline/db.py read_env / scripts/lab/lab.py env.
_gtf_root="${ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
GTF_ENV_FILE="${GTF_ENV_FILE:-$HOME/.config/galactic_trading_firm/env}"
if [[ ! -f "$GTF_ENV_FILE" && -f "$_gtf_root/.env" ]]; then GTF_ENV_FILE="$_gtf_root/.env"; fi
if [[ -f "$GTF_ENV_FILE" ]]; then set -a; source "$GTF_ENV_FILE"; set +a; fi
export GTF_ENV_FILE
unset _gtf_root
