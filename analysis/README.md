# HH / HL uptrend entries: Entry 1 vs Entry 2

Run: `.venv\Scripts\python.exe analysis\hh_hl_entries.py` (about 2 minutes, needs `openpyxl`).

Output in `analysis/output/`: `signals.csv`, `hh_hl_entries.xlsx` (Summary, Comparison, Weekly trend split,
By stock, Current status, Signals, Parameters, Notes) and `run_log.txt` (the printed report).

Past results do not predict future performance.

## Assumptions

Every parameter is in the `CONFIG` block at the top of the script.

**Data**
- Input is `data/daily_bars.csv` (Ticker, Date, Open, High, Low, Close, Volume; about 500 daily bars per stock).
  It has no swing, 3-rule-candle or entry columns, so these are computed with the app's code
  (`stock_entry/swings.py`), as agreed.
- Each stock is handled separately. Only stocks in today's list are included (stocks dropped earlier are missing).

**Swings and stages**
- Swings are the app's labels (pivot 5 bars left, 5 right) after the app's clean-up rules.
- A swing is "confirmed" 5 bars after its pivot. Every signal uses the confirmation bar, never the swing bar.
- No lookahead: each bar is replayed with only the bars up to its close. The clean-up can relabel an old
  swing later; signals are kept as they were seen at the time.
- The sequence starts with an LH, as in the Swings 1D **Final2** column. Stage, from the latest confirmed
  clean labels in a row: `LH, HH` = HH1; `LH, HH, HL` = HL1; `LH, HH, HL, HH` = HH2.
- Any other latest label (LH, LL) means no stage. Long only; downtrends are ignored.

**Entries**
- 3-rule candle (app's rule): high > previous high, low > previous low, close > previous high.
- **Entry 1 is an assumed rule, not confirmed by the user:** the first 3-rule candle while the stage is HL1
  (HL1 confirmed, HH2 not yet confirmed). One per HH1-HL1 pair.
- Entry 2: the first 3-rule candle while the stage is HH2 that also closes below HH2's close (a 3-rule
  candle closing at or above it is skipped). One per HH1-HL1-HH2.
- Entry 2 (a): an Entry 1 fired earlier for the same HH1-HL1. Entry 2 (b): every Entry 2.
- The signal is known at the close of its candle; the entry price is the next candle's open.

**Outcomes (no exits)**
- Forward return at N bars: from the entry open to the close of the N-th bar held (entry bar = bar 1).
  N = 5, 10, 20 daily; 2, 4, 8 weekly; 1, 2, 3 monthly.
- MFE / MAE: highest high / lowest low within those N bars, vs the entry price.
- Cost: 0.2% round trip, subtracted from the return. Win = return after cost > 0.
- Signals without N bars of forward data are skipped for that horizon and counted (`skipped_no_data`).
- Signals overlap (a window can contain the next signal); the count is printed.

**Timeframes**
- 2h: the app's 2-hour bars from `TBC_all_stocks_bars.csv` (about 500 per stock, 4 per session, roughly six
  months). Horizons 4, 8 and 20 bars (1, 2 and 5 sessions). A swing is confirmed 5 two-hour bars after its pivot.
- Weekly bars are weeks ending Friday, monthly bars are calendar months (open = first, high = max, low = min,
  close = last). A period that is still running is dropped. The same swing code runs on the resampled bars.
- Monthly has about 24 bars per stock: too few for swings. Treat it as not usable.
- Weekly trend for a daily signal: taken from the last finished weekly bar on or before the signal day.
  "Up" = the last two confirmed weekly labels are both HH or HL; "unknown" = fewer than two weekly labels yet.

**Statistics**
- Groups with fewer than 30 measured signals are flagged as unreliable.
- Entry 1 vs Entry 2: two-proportion z-test on win rates, Welch z-test on average returns, 5% level.
  Signals overlap and stocks move together, so these p-values are optimistic.

## In the web app

The script also writes `data/hh_hl_entries.json`, which the app's **TBC Zone Entry Sequence** list reads:
the Stocks tab lists stocks by their current stage, the Results tab shows the tables above and every signal.
`--app-only` rewrites only that file (no report, CSV or workbook); the Daily scan workflow runs it that way.

# Direction prediction: random forest vs Kronos

Question: **will the close 5 bars from now be above today's close?** Two models answer it on the same
(stock, day) rows and are scored the same way. Method of the random forest follows the Dataquest video
"Predict The Stock Market With Machine Learning And Python", adapted from one index to many stocks.

Setup (once):

    .venv\Scripts\pip install -r requirements-ml.txt
    git clone https://github.com/shiyu-coder/Kronos vendor/Kronos
    git -C vendor/Kronos checkout 67b630e67f6a18c9e9be918d9b4337c960db1e9a

Run: `.venv\Scripts\python.exe analysis\ml_prediction.py` (options: `--skip-kronos`, `--kronos-stocks N`,
`--kronos-dates N`, `--limit-stocks N`, `--horizon N`, `--no-swings`). Output in `analysis/output/ml/`: `report_h5.txt`,
`forest_scores_h5.csv`, `kronos_scores_h5_Kronos-small_*.csv` and `predictions_latest_h5.csv` (today's score
per stock). Every parameter is in `stock_entry/ml/config.py`.

Past results do not predict future performance. Not investment advice.

## Assumptions

**Data**
- `data/daily_bars.csv` only (about 500 daily bars per stock). Stocks dropped from the list earlier are
  missing, so results are a little too good (survivorship).
- Two years is one market period. A model that works here may not work in another.
- About 10 one-day close moves above 40 % are in the file (demergers / splits Yahoo did not adjust, for
  example HEG 2026-09-07, SKFINDIA 2025-10-15). They are not filtered: a handful of rows out of ~30,000.

**Target and trade**
- Target: close 5 bars later > today's close. A signal is known at the close; the trade return is measured
  from the next bar's open to that later close, minus 0.2 % round-trip cost.
  So "rose" is counted from today's close and the return from the next open: after a gap up a signal can
  count as "rose" and still lose money.

**Random forest**
- One model for all stocks (each stock alone has too few bars).
- Features per stock, from bars up to that day's close: close / average close, share of up days and return
  over 2, 5, 20 and 60 bars; 1-bar return; opening gap; volume / its 20-bar average; ATR %; position in the
  20-bar range; distance from the 60-bar high. Plus the market's 5-bar move (median of all stocks that day)
  and the stock's move relative to it. The video's 250 and 1000-bar windows do not fit in 500 bars.
- Swing features (the app's rules, `stock_entry/swings.py`, replayed on the bars up to each day, so a
  swing counts 5 bars after its pivot and later relabelling is not used): the latest clean label
  (HH / HL / LH / LL), bars since it, up / down trend (last two labels), the Entry 1 zone (LH, HH, HL) and
  Entry 2 zone (LH, HH, HL, HH), LLs since the previous HH, close vs the last swing high and swing low,
  and the 3-rule candle. `--no-swings` leaves them out.
- No sector or fundamentals yet.
- Walk-forward: the first 250 sessions are training only. After that every 5th session is scored (so
  outcomes do not overlap) and the forest is retrained every 20 sessions, only on rows whose outcome was
  already known on the first day of the block.
- Buy signal: probability of "up" at or above 0.6 (the video's threshold).
- Each tree sees 20 % of the training rows (speed).

**Kronos**
- Pretrained model `NeoQuasar/Kronos-small` (MIT licence), used as it is: nothing is trained or tuned here.
- Input: the last 200 daily bars (open, high, low, close, volume) up to the day. Output: 5 forecast bars,
  average of 5 sampled paths. Score = forecast close on bar 5 / last close - 1. Buy signal: score above 0.
- A point with fewer than 200 bars of history is skipped; the comparison uses only rows both models scored.
- Speed: about 0.8 s per stock and day on a small GPU (MX450), 2.5 s on the CPU. All ~29,500 test rows
  take hours, so `--kronos-stocks N` scores a fixed random sample of stocks on every test day.
- Forecasts are sampled, so two runs differ slightly. Saved forecasts are reused, not recomputed.
- Kronos was trained on data from many exchanges up to about mid 2025. The test period starts later, but it
  is not known whether NSE stocks were in its training data.

**Reading the report**
- "Rose anyway" is what buying every stock every day gets. A model is only useful above that.
- "vs average stock that day": the signal's return minus the average return of all scored stocks on the
  same day. This is the stock-picking part; the plain return also contains luck with the market's direction.
- Rank correlation: does a higher score go with a higher return, across the stocks of one day? Averaged
  over days; a t-statistic under about 2 means it cannot be told apart from chance.
- Stocks move together, so the number of independent observations is far below the number of rows.

## In the web app: ML Prediction

    .venv\Scripts\python.exe -m stock_entry.ml.predict_job

Run it on your own machine after a scan (about 5 minutes; needs `requirements-ml.txt`, Kronos is not used).
It trains the random forest on every known 5-session outcome in `data/daily_bars.csv`, scores the latest
day and writes `data/ml_predictions.json`: each stock's score and rank, plus the walk-forward track record.
The page's **ML Prediction** list shows the 30 best-scored stocks and that track record in its hint.
Commit and push the file to show it on the live site; the daily scan on GitHub does not run it, so the
list says so when its scores are older than the scan. `--no-track` skips the track record (faster).

## Win probability of a Zone Entry signal

Question: when a stock enters a Zone Entry list (3LL-HH / 4LL-HH, daily or 2-hour), what is the chance the
trade wins? This is narrower than "will the stock rise": the model only looks at days the app already
gives a signal.

```
.venv\Scripts\python.exe -m stock_entry.zone_backtest          (update data/zone_entry_trades.csv)
.venv\Scripts\python.exe analysis\signal_win_probability.py
```

Output in `analysis/output/ml/`: `signal_report.txt` (the test), `signal_scores.csv` (every tested trade
with the probability it got) and `signal_predictions_latest.csv` (open signals, best probability first,
with the win rate that probability range had in the test).

Assumptions (parameters in `SignalConfig`, `stock_entry/ml/config.py`):

- **Trades**: the app's own replay (`stock_entry/zone_backtest.py`): entry at the next open, win = +5 %
  before -3 %, timeout after 20 sessions. Target = win; a loss or a timeout is "not a win". With a 0.2 %
  cost the break-even win rate is 40 %.
- **Features**, known at the close of the signal day: the price features of the direction study (without
  its swing features, the signal is already a swing pattern), the market's move, and the signal itself:
  2-hour or daily list, 3LL or 4LL, the HH's rise, days since the HH, close vs the HH's close, number of
  signals that day.
- **Test**: walk-forward. The first model is trained once 300 trades have ended; a model scores the
  signals of the next 30 calendar days and is trained only on trades that had ended by the first of those
  days. AUC 0.5 = the probabilities say nothing; the p-value tests it against 0.5.
- **Limits**: about 1,500 trades in 20 months, on today's stock list (dropped stocks are missing), prices
  not adjusted for corporate actions. Trades of the same days are correlated, so the p-value is optimistic.

## Do the app's signals beat the market?

Three scripts score the app's signals again on daily bars (entry at the open of the session after the
signal day, 0.2 % cost) with `stock_entry.zone_backtest.score`. Output in `analysis/output/ml/`.

```
.venv\Scripts\python.exe analysis\zone_target_stop.py     (zone_target_stop.txt / .csv)
.venv\Scripts\python.exe analysis\zone_vs_market.py       (zone_vs_market.txt / .csv)
.venv\Scripts\python.exe analysis\hh_hl_entries.py        (writes analysis/output/signals.csv)
.venv\Scripts\python.exe analysis\entries_vs_market.py    (entries_vs_market.txt / .csv)
```

- **zone_target_stop.py**: the Zone Entry signals of `data/zone_entry_trades.csv` under 64 exit rules
  (targets 3 - 15 %, stops 2 - 8 %, 10 / 20 / 40 sessions, and plain holds of 5 / 10 / 20 / 40 sessions).
  Trying many rules always finds one that looks good by luck, so the best rule is chosen on the signals
  before the median signal day and checked on the later ones.
- **zone_vs_market.py**: for every signal day, 50 other stocks that traded that day are drawn at random
  (seed 7) and traded with the same rule. excess = signal trades minus random trades of the same day; a
  day counts by its number of signals. The t-statistic is over the per-day differences.
- **entries_vs_market.py**: the same test for Entry 1 / Entry 2 (Daily and 2-hour signals of
  `signals.csv`). A 2-hour signal is entered at the next session's open here, later than in
  `hh_hl_entries.py` (next 2-hour bar). Entry 2 has about 50 signals per timeframe: too few to judge.

Limits: today's stock list only (dropped stocks are missing from signals and random picks), prices not
adjusted for corporate actions, and 84 Zone Entry trades share 2025-04-16, the first day the replay can
list anything. Open trades are left out.
