# Quant Bot — Claude Workspace

Automated crypto trading bot. Binance USD-M futures, 1H signals, live on VPS via PM2.
Also supports local backtesting with a result viewer (`index.html`).

---

## Architecture Rule (read first)

**`main.py` owns all file I/O. `core/*` functions are pure (data in → data out).**

Every `core/` function is called identically from live (`main.py`) and backtest (`backtest/run.py`).
Never add file I/O to `core/`. Pass data as parameters, return data.

---

## Key Files

| File                  | Role                                                            |
| --------------------- | --------------------------------------------------------------- |
| `main.py`             | PM2 entry. All CSV/JSON read/write happens here.                |
| `core/config.py`      | Constants + loads 3 secrets from `.env`                         |
| `core/calc.py`        | `compute(df)` → calc_row dict (indicators on last row)          |
| `core/trade.py`       | `check_entry`, `size_position`, `simulate_close`, `calc_pnl`    |
| `core/setup.json`     | Live trade setups. Reloaded every hour — no PM2 restart needed. |
| `backtest/run.py`     | Backtest runner. Saves to `backtest/results/result{n}/`         |
| `backtest/setup.json` | Backtest setups (independent from live)                         |
| `index.html`          | Result viewer. Serve with `python3 -m http.server`.             |

---

## Config Constants (core/config.py)

Not in `.env` — hardcoded. Edit `core/config.py` to change:

```python
LEVERAGE     = 100
PERCENT_RISK = 0.03
FEE_RATE     = 0.0005
SLIPPAGE     = 0.0003   # applied on close side only
SYMBOL       = 'BTC/USDT:USDT'
PUB_SYMBOL   = 'BTC/USDT'
COIN         = 'btc'
DEMO         = True
```

`.env` has only: `BINANCE_API_KEY`, `BINANCE_API_SECRET`, `DISCORD_WEBHOOK`

---

## trade.py Key Behaviours

- **TP = `entry ± rr_target × sl_atr × atr`** — no fee adjustment in price
- **`calc_pnl()`** returns dict: `{pnl, fee, pnl_with_fee, rr_result}`
  - `pnl` = price move × vol (no fees)
  - `fee` = open_fee + close_fee + slippage on close (always negative)
  - `rr_result` = pnl / (vol × sl_dist) — expect exactly ±1.0 or +rr_target in backtest
- **`simulate_close(positions, df_1m, ...)`** — scans 1M bars from `entry_timestamp` (ms) to find exit

---

## Result Columns

```
id, entry_time, capital_when_open, side, setup, atr, sl_atr, rr_target,
entry_price, sl, tp, vol_size, margin, leverage, risk_usd,
exit_price, exit_time, pnl, fee, pnl_with_fee, rr_result, time_used, peak_capital
```

`capital_when_open` = gross capital when trade opened (not reduced by margins).
`risk_usd` = `percent_risk × capital_when_open`.

---

## Setup Format

```json
{
  "name": "short_ema_vol",
  "side": "SHORT",
  "conditions": [
    ["above_ema_200", "==", 0],
    ["vol_ratio", ">", 1.2],
    ["under_bb_lower", "==", 1]
  ],
  "sl_atr": 2.0,
  "rr_target": 2.0
}
```

Condition columns come from `calc.csv`. Operators: `==`, `!=`, `>`, `>=`, `<`, `<=`.

---

## calc.csv Columns

`timestamp, datetime, open, high, low, close, volume` +
`above_ema_50…above_ema_200` (16 flags, 0/1, step 10) +
`vol_ratio, above_bb_upper, under_bb_lower, atr_14`

---

## Backtest Output Structure

Each run creates a new numbered folder:

```
backtest/results/
  manifest.json          ← index of all runs
  result1/
    btc_result.csv
    setup.json            ← copy of setup used
    meta.json             ← coin, capital, stats summary
```
