# round 4 — data-feeds desk (2026-12-05)

**What this covers.** This desk prices and ranks three kinds of data: (a) closing-auction imbalance, (b) options
open interest / gamma exposure, and (c) proxies we can get for free. **No backtests were run, so there are 0 ledger
cells and no Šidák count to report.** Two numbers below are descriptive counts from train-window data that ends at
2025-06-30: SPY's last-10-minute move size from `data/bars/SPY.csv`, and the number of negative-GEX days from the
free SqueezeMetrics file. Neither is a strategy result. Costs: house 3 bps + $0.005/sh per side, about 6.2 bps a round
trip on SPY (2x = 12.4). Sizing: 10 % of a 10k book ($1k a trade), so every bp per trade is worth $0.10. Prices were
looked up on 2026-12-05. Unverified figures are flagged.

## (a) closing-auction imbalance (NYSE / Arca 15:50 ET, Nasdaq NOII 15:50 ET, every 1 s from 15:55)

| vendor | price | delivery | history | notes |
|---|---|---|---|---|
| Databento live | Plus **$1,750/mo** (annual) + exchange licence; NYSE imbalance feeds "start at $1,000/mo" | TCP/DBN, official Rust client | — | Live imbalance needs Plus or Unlimited. Standard ($199) does not include it. [pricing](https://databento.com/pricing), [blog](https://databento.com/blog/NYSE-imbalance-feeds) |
| Databento historical | usage-based, billed per GB (estimator only); $125 free credit | batch / REST | XNAS.ITCH (NOII) from **2018-05-01** (third-party metadata note). XNYS/ARCX Pillar start date unconfirmed: check with the free `metadata.get_dataset_range` call | SPY+QQQ alone is likely within the free credit. An aggregate S&P 500 imbalance needs every symbol, which costs more (quote via the estimator). [NOII schema](https://databento.com/docs/venues-and-datasets/xnas-itch) |
| NYSE TAQ Order Imbalances | quote only | files | NYSE 2008-05, Arca 2012-01, American 2008-12 | [nyse.com](https://nyse.com/market-data/historical/taq-order-imbalances) |
| Interactive Brokers | NYSE / Arca / American Order Imbalances **$1/mo** each (non-pro). NOII inside TotalView is unconfirmed | TWS API (a second broker connection) | none | Cheapest live route. Needs an IBKR account. The figure comes from a CN-language IBKR page, so verify it. [IBKR](https://www.interactivebrokers.com/cn/index.php?f=14313) |
| Alpaca / Massive | not offered | — | — | — |

## (b) options open interest / gamma exposure

| vendor | price | delivery | history | notes |
|---|---|---|---|---|
| **Alpaca (our paper keys)** | **free** | REST `/v2/options/contracts` | **none** (current only) | **Verified today:** per-contract `open_interest` and `open_interest_date` for SPY, from the prior session's OPRA OI. Live quotes and greeks need the OPRA feed (Algo Trader Plus, paid). The free indicative feed is delayed and derived. [docs](https://docs.alpaca.markets/docs/options-trading-overview) |
| ThetaData | Value **$40**, Standard $80, Pro $160 /mo | REST (local terminal) | OI history from **2020-01-01** (Value), 2016 (Std), 2012 (Pro). SPX index data from Value up | One month of Value covers the 2022→2025 backfill. [tiers](https://thetadata.net/docs/Articles/Getting-Started/Subscriptions.html), [pricing](https://thetadata.net/pricing) |
| ORATS | delayed API $199/mo; near-EOD files $99/mo + **$599 one-off** 2007→ backfill | REST / files | 2007→ EOD by strike | Strike-level OI confirmed in the 1-min product. Confirm it is in the EOD strikes file. [orats](https://orats.com/near-eod-data) |
| Databento OPRA | usage-based | DBN | 2013→ (subsampled before 2023-03-28) | `statistics` schema carries OI, published about 06:30 ET. [docs](https://databento.com/docs/venues-and-datasets/opra-pillar) |
| Massive (ex-Polygon) | individual tiers ~$29–199/mo (third-party figures); Options Business $1,999/mo | REST / ws | trades 10+ y, quotes from 2022-03 | Chain snapshot includes OI. [massive](https://massive.com/business-options) |
| Cboe DataShop | quote only | files | Optsum (with OI) 2005→2019-09, then EOD Quotes | SPX bid/ask needs a CGI licence (≥$1k/mo). [datashop](https://datashop.cboe.com/end-of-day-options-summary) |
| SqueezeMetrics | **free daily CSV** (date, SPX price, DIX, **GEX**) **2011-05→yesterday**; paid ~$720/mo (third-party figure) | CSV | 2011→ | **Downloaded today**, 3,923 rows. Same construction as Baltussen et al.'s NGE (dealers long calls / short puts, SPX OI). [csv](https://squeezemetrics.com/monitor/static/DIX.csv) |
| SpotGamma / MenthorQ | $99 / **$299** /mo; $129 / $349 /mo | web, no customer API | none sold | Levels only, nothing to backtest. [spotgamma](https://support.spotgamma.com/hc/en-us/articles/1500002666102-What-is-the-cost-of-a-SpotGamma-Subscription) |
| Cboe put/call (free) | free | CSV to 2019-10; daily HTML after | 2006→ | [cboe](https://cboe.com/us/options/market_statistics/historical_data/) |

## strategies

| feed | strategy | evidence | trades/mo | expected net bps (house / 2x) | build cost | annual edge on 10k vs feed cost |
|---|---|---|---|---|---|---|
| imbalance | Enter at 15:50–15:51 with the sign of the aggregate imbalance; exit at the close (MOC, or market at 15:59) | Bogousslavsky & Muravyev 2023 ([RePEc](https://ideas.repec.org/a/eee/finmar/v66y2023ics1386418123000502.html)): imbalance adds to price discovery "but not large"; auction deviations **revert** (half within 20 min after the close, the rest overnight). NY Fed SR917: close imbalances reverse overnight in futures. Measured on **stocks / futures, not ETFs**. Hu & Murphy not located, not relied on | ~15–20 | **−3 (range −5..+2) / −9** | ~2–3 wk: feed client (Databento DBN or IBKR TWS), `closing_imbalance` indicator plus a new MarketState field, MOC order type in `broker.rs`, a 15:50–16:00 session, a per-day side-file loader in backtest/parity (the bar cache has no imbalance column) | At +2 bps optimistic: **$48/yr** (10 % sizing), $480 fully invested. IBKR live ~$12–36/yr plus history ≤ $125 credit, so cost is not the blocker. Databento live ≥ **$33k/yr**, which needs ~$690k a trade, i.e. a ~$7M book |
| imbalance (reversal leg) | Fade the auction deviation after the close, exit at the next open | same papers | ~15 | unknown; ETF deviations are small | Overnight book: persistence, multi-session backtest, gap rules | not costable |
| GEX daily (free) | Last-30-min momentum on days after **GEX < 0** (Baltussen–Da–Lammers–Martens 2021 conditional) | JFE 2021 ([pdf](https://academicweb.nd.edu/~zda/intramom.pdf)): momentum stronger when NGE is negative; **no costs in the paper**; positive net Sharpe only at 1-tick futures costs. Our ungated c08 is dead: −6.8 bps, PF 0.47 on SPY | **~1.1** (33 negative-GEX days from 2023: 23 / 1 / 9 for 2023 / 2024 / 2025h1; 104 in 2022) | +? (needs gross > 6.2 on a subset whose parent has ~0 gross) | ~1 wk: nightly CSV pull → DB scalar → indicator. Backtest side file `date,gex` | **$0 feed.** About 13 trades a year, so the 100-trade floor takes ~7.5 yr. **It cannot be a book**; at most a regime gate on another book |
| GEX daily (free) | Afternoon reversal / range compression on **high-GEX** days (Barbon–Buraschi "Gamma Fragility", [paper](https://abarbon.com/papers/gamma-fragility)) | Positive imbalance gives end-of-day reversal, measured on single stocks; effects revert at the next open | ~15–20 | −2..+3 / −8 (fade family, dead on our names in round 1b) | same ~1 wk | $0 feed. At +3: $72/yr at 10 % |
| strike-level OI | 0DTE "pin" to the max-OI / gamma-flip strike, 10:30–15:00 | practitioner only (SpotGamma); our days-to-OpEx proxy is dead (#19) | ~20 | −3..+2 / −9 | ~3–4 wk: nightly OI pull (Alpaca free) + IV (needs the OPRA feed or ORATS) → GEX by strike; a history side file | ThetaData $480/yr breaks even at +3 bps × 240 trades with **≥ $6.7k a trade** (a 10k book at 67 %). SpotGamma $3.6k/yr needs ~$50k a trade (~$500k book). SqueezeMetrics paid ($8.6k/yr) is irrational at any size we run |

**Engine reality.** None of these needs an overnight book except the reversal leg. Closing-auction trading needs two
things. First, a session that opens at 15:50; the trader runs until 16:10 ET, so the clock fits. Second, an MOC exit
order (Alpaca `time_in_force=cls`). MOC cut-offs are NYSE 15:50 (after that, only orders that offset the imbalance),
Nasdaq 15:55, and Arca 15:59; our exit order offsets the imbalance, so it is allowed. The descriptive numbers set the
size of the problem. On train days from 2023, SPY's median |15:50→16:00| move is **9.0 bps** (mean 12.3), so a
6.2-bps round trip needs a forecast correlation of about 0.5 just to break even. Nothing published comes close for an
index ETF.

## ranking (plausible annual edge on 10k − feed cost)

1. **Free SqueezeMetrics GEX CSV.** Feed cost $0, about 1 week to wire. It is the only feed worth touching now, as a
   **pretest gate** and not a book. It cannot meet the 100-trade floor from 2023 (about 1.1 trades a month).
2. **Closing imbalance.** History ≤ $125 (Databento credit, to verify) and IBKR live at ~$1/mo, so the data is cheap.
   The edge is not: the expected net is −3 bps against a 9-bps median move, which gives roughly −$70/yr. Data cost is
   not the problem; the mechanism is too weak on an ETF at our costs.
3. **Strike-level OI** (ThetaData $40 once for history, Alpaca free live). The evidence is practitioner only and the
   proxy is already dead. The feed only pays for itself if net is ≥ +3 bps on ≥ $6.7k a trade.
4. **Any premium subscription** (Databento Plus + licence ≥ $33k/yr, SqueezeMetrics $8.6k, SpotGamma $3.6k, Massive
   Business $24k). Each costs 10–1,000× what a 10k book could plausibly earn. These become rational only at books of
   roughly $0.5M (SpotGamma) to $7M (Databento imbalance), and only if an edge were first shown on cheap history.

## cheaper proxies we could test now

- **Free GEX CSV as the NGE conditioner.** This is the c08 cell with the paper's actual variable in place of our
  realized-range stand-in, and it splits days by GEX sign / tercile for momentum versus reversal. *Weaknesses.* It is a
  vendor model with an unknown method and unknown revision history, so we cannot confirm it is point-in-time. It
  covers SPX only, assumes dealers are long calls and short puts, and the free file could disappear. From 2023 only 33
  negative days are left. Truncate the file at 2025-06-30.
- **Last-10-minute signed-volume share** (CLV × volume, 15:30–15:50, as a stand-in for 15:50–16:00 imbalance). The
  last 10 minutes carry a median 12 % of SPY's day volume. *Weakness.* Continuous-trading flow is a different
  population from MOC interest that has not yet executed. The bars hold no auction print, and this is the Gao /
  hedging-momentum family, which is already dead (c08, Gao). Expect nothing new.
- **Cboe put/call ratio** (free CSV to 2019-10, then scraping one HTML page per day). *Weakness.* It is a daily
  sentiment signal, so it needs next-day or overnight holds. Since 2022 the ratio is dominated by 0DTE volume, which
  changed its meaning. The published evidence (Pan–Poteshman) uses open-buy volume, which is not public, not the raw
  ratio.
- **Alpaca free OI, collected forward.** A nightly pull of SPY/QQQ OI by strike (verified working today) would build a
  point-in-time archive that cannot be contaminated by look-ahead, at $0. By late 2027 we could test the pin hypothesis
  without buying history. *Weakness.* It has no IV or greeks unless we compute IV from the indicative feed, and it is
  forward-only.
