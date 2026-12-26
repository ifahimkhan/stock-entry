# Manual daily update (without Claude)

Daily scan, 2-hour bars and ML prediction, run by hand in PowerShell.
Run after the NSE close (after 16:00 IST), in this order, one line at a time.

## 0. Open the project and get the latest commits

```powershell
cd C:\Users\i_fah\Downloads\higgsfield
git pull --rebase --autostash
```

The GitHub "Daily scan" workflow also commits to `data/`, so always pull first.

## 1. Daily scan (about 5-10 minutes)

```powershell
.venv\Scripts\python -m stock_entry.scan_job
```

Writes `data/scan_latest.json`, `data/daily_bars.csv`, `data/fundamentals.json`.
Exit code 1 = scan failed, the previous scan is kept: run it again.

## 2. 2-hour bars

```powershell
.venv\Scripts\python -m stock_entry.update_two_hour_csv --bars 4
```

- `--bars 4` = today's bars only. Missed a day or more? Drop the flag (default 12 bars, about 3 sessions).
- Writes `TBC_all_stocks_bars.csv`, `TBC_all_stocks_summary.csv` and updates the saved scan.
- Also refreshes the Liquidity Sweep list (`sw_` fields of the scan, `data/sweep_trades.csv`). To do only
  that, without downloads: `.venv\Scripts\python -m stock_entry.sweep.job` (about half a minute).
- Needs the TradingView session in `.env` (`TV_SESSIONID`, `TV_SESSIONID_SIGN`). If the latest bar of
  some stocks is missing, the session expired: copy new cookie values from tradingview.com
  (DevTools -> Application -> Cookies) into `.env` and run again.

## 3. Zone Entry win rate, EMA ribbon win rate and HH/HL entries (about 2-3 minutes)

```powershell
.venv\Scripts\python -m stock_entry.zone_backtest --workers 2
.venv\Scripts\python -m stock_entry.ema_ribbon_backtest
.venv\Scripts\python analysis\hh_hl_entries.py --app-only
```

Writes `data/zone_entry_trades.csv`, `data/ema_ribbon_trades.csv` and `data/hh_hl_entries.json`.
The scan itself fills the EMA Ribbon Crossover list. To fill it again for the saved scan, without downloads:
`.venv\Scripts\python -m stock_entry.ema_ribbon`.
If one fails, carry on: the scan is still good.

## 4. Commit and push the scan

```powershell
$d = (Get-Content data\scan_latest.json -Raw | ConvertFrom-Json).data_date
$files = "data/scan_latest.json", "data/fundamentals.json", "data/daily_bars.csv", "data/zone_entry_trades.csv", "data/ema_ribbon_trades.csv", "data/sweep_trades.csv", "data/hh_hl_entries.json", "data/ml_live.json", "TBC_all_stocks_bars.csv", "TBC_all_stocks_summary.csv"
git commit -m "chore: daily scan and 2-hour bars for $d" -- $files
git pull --rebase --autostash
git push
```

The file names after `--` make git commit only these files, even when something else is staged.

## 5. ML prediction (about 5 minutes)

Run it after step 1, on the same day's scan: the day's list is only kept in the history when the scan
and the scores have the same date.

```powershell
.venv\Scripts\python -m stock_entry.ml.predict_job
```

Writes `data/ml_predictions.json`, `data/ml_history.csv`, `data/ml_live.json`
(it runs `stock_entry.ml.live_record` itself).

## 6. Commit and push the ML scores

```powershell
$d = (Get-Content data\scan_latest.json -Raw | ConvertFrom-Json).data_date
git commit -m "data: ML scores for $d" -- data/ml_predictions.json data/ml_history.csv data/ml_live.json
git pull --rebase --autostash
git push
```

## Check

```powershell
git status --short
git log -3 --oneline
```

`git log` should show the two new commits; `git status` should list none of the files above.

## When something fails

| Problem | Fix |
|---------|-----|
| `git push` rejected | `git pull --rebase --autostash`, then `git push` |
| `No module named sklearn` | `.venv\Scripts\python -m pip install -r requirements-ml.txt` |
| `No module named ...` (other) | `.venv\Scripts\python -m pip install -r requirements.txt` |
| `nothing to commit` | No new trading day (weekend / NSE holiday) or the step before did not run |
| 2-hour bars of some stocks not updated | Renew `TV_SESSIONID` / `TV_SESSIONID_SIGN` in `.env`, run step 2 again |
| Scan was run during market hours | Run steps 1-4 again after the close; half-day bars are replaced |

Never use `git add .` or `git add -A` here: the folder holds files that should not be committed
(`.env`, screenshots, work in progress).
