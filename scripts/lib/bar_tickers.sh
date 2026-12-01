# sourced by export_day.sh and backfill_bars.sh: sets UNION, ALL_SIP, ALL_IEX (the ticker lists the
# four bar caches are kept current with). needs ROOT as cwd and .env sourced.
UNION="$(./scripts/psql.sh -At -c "select string_agg(t, ',' order by t) from (
  select distinct unnest(coalesce(b.tickers,
           (select array(select jsonb_array_elements_text(cv.config_blob->'tickers')) from config_versions cv
             where cv.id = coalesce(b.config_version_id, (select max(id) from config_versions where status='promoted'))))) as t
  from books b where b.enabled
  union select 'SPY') s" </dev/null || true)"
UNION="${UNION:-AAPL,AMZN,NVDA,MSFT,SPY}"
# every symbol already in a cache dir is kept current too (the nightly pretest and the universe
# screens read them; 35 names silently froze on 2026-10-13 when only the live union was fetched)
cached() { ls "$1"/*.csv 2>/dev/null | xargs -n1 basename 2>/dev/null | sed 's/\.csv$//' | paste -sd, -; }
ALL_SIP="$(python3 -c "import sys; print(','.join(sorted(set(sys.argv[1].split(',')) | set(filter(None, sys.argv[2].split(','))))))" "AAPL,AMZN,NVDA,MSFT,SPY" "$(cached data/bars)")"
ALL_IEX="$(python3 -c "import sys; print(','.join(sorted(set(sys.argv[1].split(',')) | set(filter(None, sys.argv[2].split(','))))))" "$UNION" "$(cached data/bars_iex)")"
