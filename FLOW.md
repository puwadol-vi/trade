# Flow & Reference

## Folder Structure

```
quant/
├── main.py                   ← PM2 entry. All file I/O lives here.
├── core/
│   ├── config.py             ← Constants + loads secrets from .env
│   ├── calc.py               ← compute(df) → calc_row dict
│   ├── trade.py              ← check_entry, size_position, simulate_close, calc_pnl
│   ├── price.py              ← fetch(exchange, symbol, hour_str) → (df_1m, row_1h)
│   ├── open.py               ← place_order(exchange, ...) → {actual_entry, sl_order_id, tp_order_id}
│   ├── close.py              ← sync_positions(exchange, ...) → (closed, still_open)
│   ├── fill.py               ← catch up missed hours after downtime
│   ├── log.py                ← Discord notifications
│   └── setup.json            ← Live trade setups (git-tracked, hot-reload every hour)
├── runtime/                  ← GITIGNORED. Auto-created on VPS.
│   ├── btc_calc.csv          ← Indicator history (append-only, 250+ rows for EMA warmup)
│   ├── btc_1m.csv            ← Last hour's 1M candles (overwritten each hour)
│   ├── btc_state.json        ← Capital + open positions
│   ├── btc_result.csv        ← Closed trade log
│   └── next.txt              ← Last processed hour (UTC+7)
├── backtest/                 ← NOT gitignored. Add data files manually (they are large).
│   ├── data/
│   │   ├── btc_1h.csv        ← Historical 1H candles (add manually)
│   │   └── btc_1m.csv        ← Historical 1M candles (add manually, needed for exit sim)
│   ├── setup.json            ← Backtest setups (independent from live)
│   ├── run.py                ← Backtest runner
│   └── results/
│       ├── manifest.json     ← Index of all runs
│       └── result1/
│           ├── btc_result.csv
│           ├── setup.json    ← Copy of setup used for this run
│           └── meta.json     ← Summary stats
├── index.html                ← Backtest viewer (serve with python3 -m http.server)
├── .env                      ← GITIGNORED. 3 secrets only.
├── .env.example
└── ecosystem.config.js       ← PM2 config
```

---

## Hourly Flow (live)

```
main.py — runs at :01 each hour
│
├─ [fill]   catch up missed candles after downtime
│
├─ [1] price.fetch()     fetch 60×1M candles from Binance, resample → 1H
│          writes: runtime/btc_1m.csv
│
├─ [2] calc.compute()    compute indicators on last 250 rows + new candle
│          writes: runtime/btc_calc.csv (append 1 row)
│
├─ [3] close.sync_positions()   check exchange for SL/TP hits
│       trade.calc_pnl()         compute pnl/fee/pnl_with_fee for each
│          writes: runtime/btc_result.csv (append)
│                  runtime/btc_state.json (update)
│
└─ [4] trade.check_entry()      check each setup against calc_row
        trade.size_position()    compute position size
        open.place_order()       send market + SL + TP orders to Binance
           writes: runtime/btc_state.json (update)
```

---

## Config (core/config.py)

Non-secret settings are hardcoded here — **not** in `.env`:

| Constant       | Default         | Notes                       |
| -------------- | --------------- | --------------------------- |
| `LEVERAGE`     | `100`           | Fixed leverage              |
| `PERCENT_RISK` | `0.03`          | 3% of capital per trade     |
| `FEE_RATE`     | `0.0005`        | 0.05% maker/taker           |
| `SLIPPAGE`     | `0.0003`        | Applied on close side only  |
| `SYMBOL`       | `BTC/USDT:USDT` | Futures symbol              |
| `PUB_SYMBOL`   | `BTC/USDT`      | For public price data       |
| `COIN`         | `btc`           | Used for runtime file names |
| `DEMO`         | `True`          | `False` = real trading      |

`.env` holds only: `BINANCE_API_KEY`, `BINANCE_API_SECRET`, `DISCORD_WEBHOOK`

---

## Setup Format

`core/setup.json` (live) and `backtest/setup.json` (backtest) use the same format:

```json
[
  {
    "name": "long_ema_vol",
    "side": "LONG",
    "conditions": [
      ["above_ema_200", "==", 1],
      ["vol_ratio", ">", 1.2],
      ["above_bb_upper", "==", 1]
    ],
    "sl_atr": 2.0,
    "rr_target": 2.0
  }
]
```

- `conditions` reference any column in `calc.csv`
- Operators: `==`, `!=`, `>`, `>=`, `<`, `<=`
- `sl_atr`: SL distance = `sl_atr × atr_14`
- `rr_target`: TP distance = `rr_target × sl_dist` (simple, no fee adjustment in price)
- Edit `core/setup.json` and save — bot picks it up next hour, no restart needed

---

## Position Sizing & PnL

**Entry:** `entry_price` = next candle's open (backtest) or actual fill (live)

**SL/TP:**

```
sl_dist  = sl_atr × atr_14
sl       = entry ± sl_dist
tp       = entry ± rr_target × sl_dist
```

**Vol size:** `floor(capital × percent_risk / (sl_dist/entry) / leverage × 10000) / 10000`

**PnL split:**

- `pnl` = raw price move × vol_size (no fees)
- `fee` = open_fee + close_fee + slippage on close (always negative)
- `pnl_with_fee` = pnl + fee
- `rr_result` = pnl / (vol × sl_dist) → expect exactly `-1.0` (loss) or `+rr_target` (win) in backtest

---

## State File (runtime/btc_state.json)

```json
{
  "initial_capital":  1000.0,
  "current_capital":  985.20,
  "peak_capital":     1008.51,
  "trade_counter":    7,
  "margin_used":      23.43,
  "open_positions":   [{ "id": 3, "sl_order_id": "...", "tp_order_id": "...", ... }],
  "closed_positions": []
}
```

---

## Backtest

**Data files (add manually — not in git):**

```
backtest/data/btc_1h.csv   — columns: timestamp(ms), open, high, low, close, volume, datetime
backtest/data/btc_1m.csv   — same columns (for precise 1M exit simulation)
```

**Run:**

```bash
venv/bin/python3 backtest/run.py
venv/bin/python3 backtest/run.py --coin eth --start 2025-01-01 --end 2026-01-01
venv/bin/python3 backtest/run.py --capital 5000
venv/bin/python3 backtest/run.py --setup backtest/setup.json
```

**Each run:**

1. Finds next available folder (`result1`, `result2`, …)
2. Saves `{coin}_result.csv`, a copy of `setup.json`, and `meta.json`
3. Updates `backtest/results/manifest.json`

**View results:**

```bash
python3 -m http.server   # from repo root → http://localhost:8000
```

`index.html` features:

- **Normal view** — one result: stats, capital chart, full trade table
- **Compare view** — two results side by side, date-aligned rows, days with 0 trades in both hidden
- BTC price shown as background on chart (loads from `backtest/data/{coin}_1h.csv`)

---

## How to Extend

### Add new indicator

1. Edit `core/calc.py` — add computation in `compute(df)`
2. Use the new column name in a `setup.json` condition
3. Done — appears in `btc_calc.csv` automatically

### Switch coin

Edit `core/config.py`:

```python
COIN       = 'eth'
SYMBOL     = 'ETH/USDT:USDT'
PUB_SYMBOL = 'ETH/USDT'
```

Add `backtest/data/eth_1h.csv` and `eth_1m.csv` for backtesting.

### Switch exchange (e.g. OKX)

- `main.py` — replace `ccxt.binance(...)` in `make_pub_exchange` / `make_auth_exchange`
- `core/open.py` — verify order type names match the exchange
- `core/calc.py`, `core/trade.py` — no changes (exchange-agnostic)

---

## VPS Deploy

```bash
git clone <repo> quant && cd quant
python3 -m venv venv
venv/bin/pip install ccxt pandas ta python-dotenv requests
cp .env.example .env && nano .env   # add API keys + webhook
mkdir -p logs
pm2 start ecosystem.config.js
pm2 save && pm2 startup             # run the printed command
```

On first start, `main.py` auto-seeds `runtime/btc_calc.csv` from Binance history (~250 candles). No manual data copy needed.

**Update code:**

```bash
git pull && pm2 restart btc-bot
```

**Update setups only:** edit `core/setup.json` — no restart needed.
