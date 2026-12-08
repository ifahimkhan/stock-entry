# tvDatafeed 2.1.0 (kept in this repo)

TradingView historical data downloader by StreamAlpha, as extended in the `rongardF/tvdatafeed` fork
(commit `e6f6aaa7de439ac6e454d9b26d2760ded8dc4923`). MIT licence, see `LICENSE`.

The files are an unchanged copy of the installed package. They live here because the GitHub repository
the app installed it from was removed, which broke `pip install -r requirements.txt` (and the Streamlit
deploy). `stock_entry/tradingview.py` is the only code that uses it. It needs `websocket-client`,
`requests`, `pandas` and `python-dateutil` (all in `requirements.txt` or pulled in by pandas).
