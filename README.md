# Stock Entry

Scans a list of NSE stocks with daily prices from Yahoo Finance and shows entry signals
(breakout, pullback, first up day), CCI / RSI screens and MRI SPV / PV zones, with a chart per stock.

## Screenshots

Taken on 16 Dec 2026 from the local app (`python run.py`, http://127.0.0.1:8765), prices up to 15 Dec 2026.

**Dashboard**: the scan in numbers, then the sector rotation graph.

![Dashboard](docs/screenshots/dashboard.png)

**Sector rotation**: nine NSE sector indices against the Nifty 50, each in one quadrant (Leading, Weakening,
Lagging, Improving). Time unit (weekly, daily) and formula (ratio to average, z-score) dropdowns, a replay
slider, and a table with the share of each sector's stocks above their 50-day and 200-day average.

![Sector rotation](docs/screenshots/sector-rotation.png)

**Sector stocks**: click a sector in the table and its member stocks get the same graph, against the sector's
own index or the Nifty 50, with a Large / Mid / Small cap filter.

![Stocks of one sector](docs/screenshots/sector-stocks.png)

**A list**: TBC Zone Entry, with its filters and CSV export.

![TBC Zone Entry list](docs/screenshots/zone-entry-list.png)

**Win rate** of that list, replayed without hindsight.

![Zone Entry win rate](docs/screenshots/zone-entry-win-rate.png)

**Near PV / SPV Zone** list.

![Near PV / SPV Zone](docs/screenshots/near-pv-spv-zone.png)

**ML Prediction** list.

![ML Prediction](docs/screenshots/ml-prediction.png)

**Stock detail**: click a stock in any list. Overview, chart and swings tabs.

![Stock detail, overview](docs/screenshots/stock-detail.png)

![Stock detail, chart with swing and SPV / PV labels](docs/screenshots/stock-chart.png)

![Stock detail, daily swings](docs/screenshots/stock-swings.png)

**Dark mode** and the **phone layout**.

![Sector rotation in dark mode](docs/screenshots/sector-rotation-dark.png)

<img src="docs/screenshots/mobile.png" alt="A list on a phone" width="320">

## How it works

It also runs the swing rules of `TradingView.ipynb` on 2-hour candles: TradingView 2-hour bars (latest 500, via
`tvDatafeed`, `stock_entry/tradingview.py`); set `TV_USERNAME` / `TV_PASSWORD` (environment, GitHub Actions secrets,
Streamlit secrets), or in the local app click **TradingView** in the header and sign in there (kept in memory
only, `stock_entry/tv_login.py`; the live Streamlit site refuses page logins because every visitor shares it).
There is no Yahoo fallback: without them, or for a stock TradingView misses, the 2-hour fields
stay empty. Signals: HH / HL / LH / LL labels, LL→LL and LL→HL angles, **3 LL then HH**,
**4 LL then HH** and **LH breakout** (`stock_entry/swings.py`, `stock_entry/intraday.py`). A swing label is
confirmed 5 bars after its pivot, so these lists show signals from the last 20 two-hour bars.

**2-hour bars from the notebook:** when `TBC_all_stocks_bars.csv` (written by the loop cell at the end of
`TradingView.ipynb`) is in the project folder, the scan and the stock detail take their 2-hour bars from it
first (`stock_entry/two_hour_csv.py`); stocks it does not list (the notebook skips financial stocks) still come
from TradingView. To update the live site, re-run the notebook loop and push the CSV: the **Apply 2-hour CSV**
workflow then recomputes the 2-hour fields of the saved scan (`python -m stock_entry.apply_two_hour_csv`, no
downloads) and commits it. `TBC_all_stocks_summary.csv` is the notebook's one-row-per-stock view of the same data.

**Pullback in Uptrend (1D):** strong, liquid stocks in an uptrend that dipped 8-20% under their 20-session closing
high (`stock_entry/pullback.py` has the exact rules). The scan fills the fields; `python -m stock_entry.pullback`
works them out again for the saved scan from `data/daily_bars.csv`, without downloads. In a backtest on the stored
bars these setups beat the average stock by about one point over 20 sessions and fewer than half won: a list to
research, not a buy signal.

**Zone Entry win rate:** `python -m stock_entry.zone_backtest` replays the TBC Zone Entry lists (1D from
`data/daily_bars.csv`, 2h from `TBC_all_stocks_bars.csv`) without hindsight: each HH is checked only on the
bars known on the day it could be listed, with the same rules as the app (3LL-HH / 4LL-HH, 15 sessions /
12 bars, no swings at a new closing high). Each signal is scored as a trade: entry at the next session's
open, win = +5 % before -3 % on daily highs / lows (both in one candle = loss), timeout after 20 sessions.
Trades are kept in `data/zone_entry_trades.csv`; normally only the new bars are replayed and open trades
scored again (seconds). `--full` replays every bar but keeps saved trades; after changing a rule use
`--rebuild` (starts from an empty file, a few minutes). Both workflows run it, and
the Zone Entry lists show the win rate and every trade. Each daily trade keeps the trap rules its HH broke
on the day it entered the list (`trap`: `none`, or the rule numbers); the page counts only the trades the
list would have shown (no trap rule, not hidden by the P/B filter) and gives the win rate before those
filters in one more row.

**ML Prediction accuracy:** `python -m stock_entry.ml.predict_job` (this machine; needs
`requirements-ml.txt`) writes the scores of the ML Prediction list and keeps the stocks the list showed that
day in `data/ml_history.csv`. `python -m stock_entry.ml.live_record` (pandas only; the daily scan runs it)
checks every kept list against the closes that followed and writes `data/ml_live.json`: the share of each
list that closed higher on the next session and after the model's horizon (5 sessions), its average return,
and the same for every stock. The list's Accuracy tab shows it. A list is only good when it beats the
all-stock number, and a few days say little.

**Daily bars on disk:** `data/daily_bars.csv` keeps the latest 500 daily bars (about 2 years) of every
stock (`stock_entry/daily_store.py`). The first scan downloads the full history from Yahoo; after that a scan
asks only for the days it is missing (5 days to a few months, grouped by how far behind each stock is),
replaces days it already had (a bar fetched during market hours is completed later), appends the new ones
and drops the same number of oldest days. When a past close no longer matches (split / bonus issue) that
stock is downloaded again in full. The Daily scan workflow commits the file with the scan.

**TradingView sign-in and the captcha:** TradingView often answers a script's password sign-in with
"Please confirm that you are not a robot" (`recaptcha_required`), and the data then comes without login
(the latest bar of some stocks is missing). Use your browser session instead: sign in on tradingview.com
in the browser, open DevTools -> Application -> Cookies -> `https://www.tradingview.com`, and copy the
values of `sessionid` and `sessionid_sign` into `.env` (gitignored):

    TV_SESSIONID = "..."
    TV_SESSIONID_SIGN = "..."

(also as GitHub Actions secrets / Streamlit secrets for the daily scan and the live site). The session is
used first; `TV_USERNAME` / `TV_PASSWORD` only when it is missing or expired. Never commit these values.

**Day-wise update** (no full 500-bar download): after market close run

    python -m stock_entry.update_two_hour_csv --bars 4     # today's 4 bars; default 12 also fills a missed day

(or the last cell of `TradingView.ipynb`). It fetches the latest bars of every stock in the CSV, replaces
bars with the same time, appends new ones, keeps the latest 500 per stock, recomputes the notebook's signal
columns, rebuilds `TBC_all_stocks_summary.csv` and updates the saved scan. Signs in with `TV_USERNAME` /
`TV_PASSWORD` when set. If fewer than half the stocks come back, the files are left unchanged. Then:

    git add TBC_all_stocks_bars.csv TBC_all_stocks_summary.csv data/scan_latest.json
    git commit -m "chore: 2-hour bars for <date>" && git push

The same swing rules also run on the daily bars of the scan (latest 500, fields prefixed `d1_`): the
**TBC Zone Entry (1D)** list and a "Swings (1-day bars)" table in the stock detail.

## Run on Streamlit Community Cloud

1. Push this repository to GitHub.
2. On https://share.streamlit.io choose **Create app**, pick the repository and branch,
   and set the main file to `streamlit_app.py`.
3. Open the app. It shows the scan saved in `data/`.

### Daily scan

`.github/workflows/daily-scan.yml` runs the scan every weekday at 16:00 IST (after the NSE close)
and commits `data/scan_latest.json` and `data/fundamentals.json`. Streamlit Cloud redeploys on that
commit, so the app always opens with fresh data, even after a restart. Start it by hand from the
repository's **Actions** tab -> **Daily scan** -> **Run workflow**. Locally: `python -m stock_entry.scan_job`.

Pull before you push (`git pull --rebase`): the bot commits to `main` every weekday.

No API keys or secrets are needed.

## Run locally

```
python -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\streamlit run streamlit_app.py      # Streamlit version
.venv\Scripts\python run.py                       # or the Flask version at http://127.0.0.1:8765
```

Tests: `.venv\Scripts\python -m pytest --cov=stock_entry`

## Layout

- `stock_entry/` - signals, indicators, scanner, Flask API (`app.py`) and the Streamlit bridge (`bridge.py`)
- `web/` - the page (plain HTML / CSS / JS); `api.streamlit.js` replaces `api.js` under Streamlit
- `Final_data_greater_1000_debt_0.02.csv` - the stock list (all sectors scanned); `tickers.csv` - fallback list and company names
- `tests/` - pytest suite

Not investment advice.

## Sector rotation

`stock_entry/rrg.py` builds a relative rotation graph from Yahoo prices of nine NSE sector indices (IT, Auto,
FMCG, Pharma, Metal, Realty, Energy, Infrastructure, PSE) against the Nifty 50: RS-Ratio (strength against
the benchmark) and RS-Momentum (whether that strength is rising), on weekly or daily bars, as a ratio to the
14-bar average or as a z-score. `stock_entry/sector_breadth.py` adds the share of each index's member stocks
above their 50-day and 200-day average; the members are in `data/sector_members.csv` (refresh with
`python -m stock_entry.sector_breadth`). `stock_entry/sector_stocks.py` draws the same graph for the stocks of
one sector, against the sector index or the Nifty 50; their market caps (`stock_entry/sector_caps.py`, kept
for a week in `data/sector_caps.json`, not in git) give the Large / Mid / Small filter. The published JdK
formulas are not public, so the values are close to a licensed RRG chart, not identical. A reading aid, not a
recommendation.

## Nifty hourly chart with Volume Profile

`stock_entry/volume_profile.py`, on the dashboard: 1-hour candles of the Nifty near-month future (TradingView's
`NIFTY1!`) with the volume traded at each price beside them, in rows of 20 points, and a line at the POC (the price row
with the most volume). It is the future and not the index because only the future has traded volume; its price
differs from the index by the futures premium, so compare the POC with the future's price. The volume of an hour is
spread evenly over its high-low range. The profile covers the sessions shown (1M / 2M / 3M / 6M), and the POC
changes with that range; "Split at" draws two profiles, before a date and from it on. Needs a TradingView login. The
future is a joined series of contracts, not adjusted at rollover.

## Future Line (1D)

`stock_entry/future_line.py` uses the FLD (Future Line of Demarcation) on the daily bars: the middle of each
candle, (high + low) / 2, drawn 30 sessions to the right. The **Crossed today** tab lists the stocks whose latest
close crossed above the line. The **Future Entry** tab lists the stocks whose very next candle then closed above
the high of that breakout candle, in the last 5 sessions; the entry price is that close. Its target is the rise before the breakout candle (lowest low of the 10 sessions before it to the
high of the candle just before it), added to the close of the breakout candle. Stocks that already reached it,
fell under the start of that rise first, or closed back under the line since are left out. The daily chart
of every stock draws the line, dashed over the coming sessions. Recompute the saved scan without downloads:
`python -m stock_entry.future_line`. Yahoo has no daily candle for the Diwali Muhurat session and TradingView does;
the line counts it from `data/special_sessions.csv`. Run `python -m stock_entry.special_sessions` once after each
Muhurat session to add it.

## Liquidity Sweep (2h)

`stock_entry/sweep/` finds liquidity sweeps on the 2-hour bars and reads them with the daily trend. It uses
only the bars the app already has (`data/daily_bars.csv`, `TBC_all_stocks_bars.csv`): no other timeframe.

The steps, in order (`machine.py`):

1. **Sweep**: a 2-hour candle trades below a confirmed swing low and closes back above it, with a long lower wick.
2. **Structure shift (MSS)**: a later candle *closes* above the latest confirmed minor swing high. A wick does not count.
3. **Fair value gap**: a three-candle gap left by that move, large enough and not filled.
4. **Entry ready**: entry inside the gap, stop under the sweep low, Target 1 at 1R, Target 2 at 2R. Needs a
   bullish (or reversing-up) daily trend, room to the daily resistance, and a quantity of one share or more.
5. **Trade active**, then **Target reached**, **Stop-loss hit** or **Time exit** (5 sessions).

A sweep, a structure shift and a gap are *events*: the page calls them "Setup detected". Only "Entry ready"
is a signal. Bearish setups run through the same code on mirrored prices and stop at the gap: shares cannot
be held short overnight, so they are shown as information, without entry or quantity.

No repainting: a swing counts only once the bars on its right exist, only finished 2-hour bars are read, a
decision at a bar reads nothing after it (a test cuts the history at several bars and requires the same
events), the daily context of a bar uses the days before it, and a swept level signals once. The scan and
the trade history come from the same function (`evaluate`), so there is one set of rules.

`python -m stock_entry.sweep.job` (half a minute, no downloads) writes the `sw_` fields of every stock into
`data/scan_latest.json` and every past trade into `data/sweep_trades.csv`. The daily scan and the 2-hour
update run it.

Parameters, all in `stock_entry/sweep/config.py` (`SweepConfig`):

| Parameter | Default | Meaning |
|---|---|---|
| `swing_left`, `swing_right` | 3, 3 | 2-hour bars on each side of a swing; it is known `swing_right` bars later |
| `daily_swing_left`, `daily_swing_right` | 5, 5 | the same for daily support / resistance |
| `level_max_age` | 120 | a swing level older than this many bars is dropped |
| `min_wick_pct` | 40 | rejection wick, % of the sweep candle's range |
| `volume_window`, `volume_min_samples` | 20, 5 | earlier bars of the same time of day the volume is compared with |
| `volume_ratio_min`, `require_volume` | 1.2, off | volume counts as confirmed from this ratio; required only when switched on |
| `mss_max_bars` | 12 | bars after the sweep to close beyond the minor swing |
| `fvg_min_atr`, `fvg_max_bars` | 0.1, 6 | smallest gap (share of ATR) and bars after the shift it may form in |
| `ema_fast`, `ema_slow`, `ema_slope_bars` | 20, 50, 5 | daily trend |
| `long_trends` | Bullish, Reversing up | daily trends a long entry is allowed in |
| `atr_length` | 14 | 2-hour ATR |
| `entry_retrace_pct`, `entry_valid_bars` | 50, 12 | entry inside the gap (0 top, 100 bottom) and how long it waits |
| `stop_buffer_atr`, `stop_buffer_pct` | 0.25, 0.2 | stop under the sweep low: share of ATR, or % of price without an ATR |
| `target_1_r`, `target_2_r` | 1, 2 | targets in R |
| `min_reward_risk` | 1.5 | room to the nearest daily resistance, in R |
| `trail_after_target_1` | on | a second stop at the entry after Target 1; the first stop is never moved |
| `max_hold_sessions` | 5 | trading days, then exit at the next open |
| `capital`, `risk_pct` | 50,000, 1 | Rs 500 of risk a trade |
| `charges_pct_side`, `slippage_pct_side` | 0.1, 0.05 | costs of each side, % |
| `gap_risk_pct` | 0.25 | % of the entry added to a share's risk: a stop can be jumped overnight |
| `max_bar_jump_pct`, `max_daily_mismatch_pct` | 40, 5 | prices that look unadjusted for a split or bonus: stock skipped |
| `show_closed_bars` | 8 | bars a finished setup stays on the page |
| `session_close` | 15:30 | the latest bar counts as finished from this time of its day |

Limits: about 500 two-hour bars a stock (five months), so the trade history is short; the 15:15 bar is 15
minutes long and its volume is compared with earlier 15:15 bars; 2-hour bars are not corrected for splits;
a stop can be jumped by an overnight gap. A list to research, not a buy signal. Not investment advice.

## MFinal (moon phase)

`stock_entry/moon.py` ports TradingView's "Moon phases" indicator to the daily bars. **MFinal** is `Red` from a new moon to the full moon and `Blue` from the full moon to the next new moon; it changes on the first day that closes after the moon. It is shown as a column of every 1-day swing list and of the Swings 1D table, and as a red / blue background with a circle on the change day in the daily chart. The phase depends on the date only, so every stock has the same MFinal on the same day. `python -m stock_entry.moon` fills the saved scan without downloads.

## Positive Gap-Up Screener

`stock_entry/gap_up.py` screens the daily bars for a four-step momentum swing setup: (1) a gap day in the last 30 sessions whose open and close are both more than 5% above the previous close, on 1.5 times the 20-session average volume or more, closing in the top quarter of the day's range; (2) **Pullback in Progress** until a day's low reaches the 9 or 15 EMA; (3) **Actionable Bounce** on a strong green candle off that EMA (entry = its close, initial stop = the swing low of the pullback), counted only when the all-stock index is above its 50-day average on that day, else **Bounce in Weak Market**; (4) trail with the 9 EMA: the first close under it is the exit alert, with the stop under that candle's low. The page shows the list with an All Setups / Ready to Buy Today toggle and a collapsible Strategy Rules banner (`web/gapup.js`). Backtest on the stored daily bars (Nov 2024 to Dec 2026): 94 trades, 40% won, +3.5% a trade, median trade -1.7%; the close-in-range and market rules were picked on that same history. `python -m stock_entry.gap_up` fills the saved scan without downloads.

## Near PV / SPV Zone

**Flags** (`stock_entry/zone_flags.py`): 0 to 4 warnings for traits more common in past losing trades: market not down, slow stock, no pullback, fresh zone (daily zones only, so weekly zones have 0 to 3). The scan fills them, `python -m stock_entry.zone_flags` fills them again for the saved scan, and `python -m stock_entry.mri_zone_backtest` / `mri_zone_weekly_backtest` save them with every trade; the Win rate tab shows the win rate with and without each flag and per number of flags.

**Fake zones** (`stock_entry/fake_zones.py`): the Future Line calculation downwards. The close crosses under the future line and the next candle closes under the low of that crossover candle; the fall before it (highest high of the 10 sessions before, to the low of the candle just before) is taken off the crossover close to give a target. A daily bullish zone whose low is above that target is marked Fake in the list and FAKE on the chart once a close comes within 1 ATR (14 days) of the zone's low (81% of such past zones broke within 20 sessions, 61% without that limit), until the fall is done or cancelled. `python -m stock_entry.mri_zones` works it out again for the saved scan.

**Broken fake zones:** a zone that was marked Fake when price went through it stays on the daily chart (and in `tradingview/kzf.pine`) in the fake colour, up to the day it broke, also after that fall is over (`mark_past_fakes`). A marked zone that held gets its normal colour back.

**Fake steps** (`stock_entry/fake_plot.py`, `web/fakeplot.js`): while a zone is marked Fake, the daily chart draws how it was calculated: arrow 1 is the fall before the crossover candle, arrow 2 the same fall down from the crossover close to the target, with notes on the crossover, confirmation and marked candles (and the one that broke the zone) and a dashed line 1 ATR above the zone's low. The "Fake steps" button hides it. `tradingview/kzf.pine` draws the same steps and the future line on a daily chart (settings "Draw how a fake zone was calculated" and "Show the future line").

**Column filters** (`web/columnfilter.js`, `web/columnfiltermenu.js`): the funnel in every column header of the Near PV / SPV Zone tables opens a menu with sorting, a tick list of the values with a search box, and From / To for numbers and dates. Filters add up, show as pills above the list, apply to the CSV export, and are kept per list until the page is reloaded.

**News** (`stock_entry/zone_news.py`): The News Flag column is green when a stock has more positive than negative stories, red when more negative, yellow when level or only neutral. The News tab lists the latest stories of the listed stocks, per stock, split into Positive / Negative / Neutral and by topic; a title opens to its points and a link to the full story. Sources: the NSE's RSS feeds (company announcements, board meetings) and Bing News. The feeds carry a short description, not the article, and the sorting goes by words, so some stories are sorted wrong. Stories are kept 30 days in `data/zone_news.json`. The scan fetches them, "Fetch latest news" on the tab does too (at most every 10 minutes), and so does `python -m stock_entry.zone_news`. Every stock's own page has news too (`stock_entry/stock_news.py`): the latest three under Overview and all of them in its News tab, fetched when the stock is opened and kept in memory for 10 minutes. NSE filings of a stock that was not near a zone go back one day only, because the NSE feeds hold one day.

`stock_entry/mri_zones.py` lists stocks whose latest close is inside, or 1.8% or less above, an active bullish SPV or PV zone of the MRI marks (`stock_entry/smc.py`): the range of the SPV / PV candle, active while no later day has traded below its low. Of all active zones of a kind the one nearest to the price is used, and **Move** tells whether the price is Approaching it, Leaving it or Inside it against the close 5 sessions ago. **Noticed on** is the day the stock got near that zone (the list is sorted by it, newest first). Small caps with a P/B under 4 and Mid / Large caps with a P/B under 2 are left out. A **Zone above 200 EMA only** checkbox keeps the stocks whose listed zone lies above the 200-day EMA of the close (zone low above `zone_ema200`). The page shows the list with All / SPV zone / PV zone tabs (`web/mrizones.js`). The **Win rate** tab scores the past days of the list (`stock_entry/mri_zone_backtest.py`): half the money is bought at the high of the zone and half at its middle, from the session after the stock comes into the list (`stock_entry/zone_entries.py`); win when a daily high reaches 3% above the average price paid, loss when a daily low reaches 2% below the low of the zone, timeout after 20 sessions. A signal whose zone high is not reached within 20 sessions is not bought and not in the win rate. The **Daily in Weekly** tab (`web/nestedzones.js`, `stock_entry/nested_zones.py`) lists the stocks with an active daily zone of which 80% or more of the height lies inside an active weekly SPV or PV zone, when the close is inside or 1.8% or less above the daily zone or that weekly zone. Its win rate has trades of its own, replayed without hindsight and saved in the same file with the kinds `DW Any`, `DW SPV` and `DW PV`; the stop is 2% below the daily zone. `python -m stock_entry.mri_zone_backtest --rebuild` (and `mri_zone_weekly_backtest --rebuild`) scores every trade again after a change of these rules. `python -m stock_entry.mri_zones` fills the saved scan without downloads.

## EMA Ribbon Crossover

A list to research, not a buy signal. Not investment advice. Code: `stock_entry/ema_ribbon.py` (signal, scan fields), `stock_entry/ema_ribbon_backtest.py` (trades, win rate), `stock_entry/ema_ribbon_ideas.py` (market reading, ideas measured next to the rule). Page: sidebar "Momentum and zones", two tabs, **Entry** and **Win rate**.

### Rule

- EMAs of the daily close: 10 (white), 20 (green), 50 (yellow), 200 (red). A stock needs more than 200 daily bars.
- **Signal day**: the first day all four are in order, 10 > 20 > 50 > 200.
- **Buy**: the open of the first later session that opens on or above the 10 EMA of the close before and at most 2% above it, while the market is up at the close before. Otherwise wait. The four EMAs must stay in order on every close from the signal day to the buy; once the order breaks the wait ends without a trade.
- **Market up**: the equal-weight average of all stored stocks is above its own 50 EMA. No index is stored.
- **Sell**: the open of the session after the first close where the 10 EMA is under the 20 EMA.
- **Return** = sell / buy - 1, minus 0.64 percentage points for costs. Win = above 0 after costs. Open trades stay out of the win rate. One trade at a time per stock.
- Listed and counted: non-financial stocks (the scan's own rule) with a price-to-book above 2.

**Entry** lists the stocks that are ready on the latest close: signal formed, order never broken since, not bought yet, close in the buy zone, market up. It is empty while the market is down; a line above the list says how many stocks wait and why.

### Result

Prices up to 24 Dec 2026, about 500 daily bars a stock, after costs:

| | Closed | Wins | Open | Win rate | Average | Median | Avg win | Avg loss |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| P/B above 2 | 755 | 231 | 83 | 30.6% | +1.87% | -3.27% | +18.49% | -5.45% |
| Before the P/B filter | 952 | 271 | 88 | 28.5% | +1.04% | -3.71% | +17.88% | -5.67% |

20 sessions after a buy, before costs, P/B above 2: +2.38% against +1.27% for all stocks on the same dates.

How the rule got here, same data, P/B above 2: buy at the next open after the signal 26.5% won (+0.36% a trade); waiting for an open near the 10 EMA 25.0% (+0.32%); adding the market rule 30.6% (+1.87%).

### Reading

- About 7 of 10 trades lose; a few large winners carry the average. The median trade loses.
- The market rule was chosen after it looked best in a test on these same 500 days, so part of its gain is hindsight. Much of the rest is "the market was rising": the edge over the average stock is about 1 point over 20 sessions.
- Only today's P/B is known, not the P/B on each past signal day; this flatters the P/B above 2 row. Stocks dropped from the stock list are missing. 500 days are few for a 200 EMA.
- The Win rate tab also measures a weekly-trend, a slope and a volume condition and two other sell rules next to the rule. None is part of it.

Refresh after a scan: `python -m stock_entry.ema_ribbon_backtest` (replays the stored bars, saves `data/ema_ribbon_trades.csv`, writes the Entry fields into the saved scan; no downloads). The three-line signal (10 > 20 > 50) is still replayed and saved with `rule` = `three`, but not shown.
