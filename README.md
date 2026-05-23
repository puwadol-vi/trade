# Quant Bot

Automated crypto trading bot for Binance USD-M futures.

**What it does:**

- Runs 24/7 on a VPS, checks the market every hour
- Uses 1H candle signals (EMA, Bollinger Bands, volume) to open LONG/SHORT positions
- Places SL and TP orders automatically on Binance
- Sends trade alerts to Discord
- Supports backtesting with a visual result viewer

---

## VPS Setup (live trading)

> **VPS note:** `backtest/` is in the repo but data files are large — create a VPS-only branch without it, or just don't `git pull` that folder on the server.

**Requirements:** Python 3.10+, PM2, a Binance account (demo or real)

```bash
git clone <your-repo-url> quant && cd quant
python3 -m venv venv
venv/bin/pip install ccxt pandas ta python-dotenv requests
```

```bash
cp .env.example .env
nano .env
```

Fill in `.env`:

```
BINANCE_API_KEY=your_key
BINANCE_API_SECRET=your_secret
DISCORD_WEBHOOK=your_webhook_url   # optional
```

To change coin, leverage, risk %, or switch to demo/live — edit `core/config.py` directly (not `.env`).

```bash
mkdir -p logs
pm2 start ecosystem.config.js
pm2 save && pm2 startup   # run the printed command to survive reboots
```

On first start the bot auto-seeds its indicator history from Binance. No manual data copy needed.

**Useful commands:**

```bash
pm2 logs btc-bot          # live logs
pm2 restart btc-bot       # after config/setup changes
pm2 status
```

**Edit trade setups without restarting:** edit `core/setup.json` and save — bot reloads it every hour.

---

## Backtest (local)

The `backtest/` folder can exist in git and local branches, but keep it out of the VPS branch — data files are large and not needed for live trading.

**Required data files:**

```
backtest/data/
├── btc_1h.csv    ← 1H candles  (columns: timestamp, open, high, low, close, volume, datetime)
└── btc_1m.csv    ← 1M candles  (same columns — needed for precise exit simulation)
```

```bash
venv/bin/python3 backtest/run.py                                         # BTC, full history
venv/bin/python3 backtest/run.py --coin eth --start 2025-01-01 --end 2026-01-01
venv/bin/python3 backtest/run.py --capital 5000
```

Each run saves to a new numbered folder: `backtest/results/result1/`, `result2/`, …

**View results in browser:**

```bash
python3 -m http.server   # from repo root
# open http://localhost:8000
```

`index.html` loads all result folders automatically. Supports:

- Normal view (single result) and Compare view (two results side by side)
- Capital chart with BTC price background
- Full trade log table
