# Planned Features

---

## 1. 1M Data — One File Per Year

**Current:** `btc_1m_2024.csv` + `btc_1m.csv` (two files, split at 2025-01-01)

**Convention going forward:** one file per calendar year.

```
backtest/data/
├── btc_1h.csv
├── btc_1m_2022.csv
├── btc_1m_2023.csv
├── btc_1m_2024.csv
└── btc_1m_2025.csv      ← current year (rename to btc_1m_2025.csv at year end)
```

`backtest/run.py` already auto-discovers `{coin}_1m_*.csv` files and combines them — no code change needed, only file naming.

At each year end: rename `btc_1m.csv` → `btc_1m_{year}.csv`, start a new `btc_1m.csv`.

---

## 2. Capital Transactions — Deposit & Withdraw

**Problem:** the bot tracks `current_capital` but has no record of when money was added or removed, making it impossible to calculate true profit relative to actual invested capital.

### Concepts

| Term | Meaning |
|------|---------|
| **Deposit** | Adding money into the bot's capital |
| **Withdraw** | Removing money from the bot's capital |
| **Net Cost** | `total deposited − total withdrawn` — your actual capital at risk |
| **True ROI** | `(current_capital − net_cost) / net_cost × 100%` |

### Transaction log

Deposit and withdraw events are recorded in the same result CSV as trades, as their own rows:

```
type, id, datetime, amount, note, capital_after
```

Trade rows also get a `type` column:

```
type=trade  → existing trade columns
type=deposit   → amount > 0, capital increases
type=withdraw  → amount < 0, capital decreases
```

### State changes

`runtime/btc_state.json` adds:

```json
{
  "total_deposited":  2000.0,
  "total_withdrawn":   500.0,
  "net_cost":         1500.0
}
```

`current_capital` is updated immediately on deposit/withdraw.

### How to trigger

Manual command (or Discord slash command):

```bash
# Deposit $500
python3 main.py --deposit 500 --note "top up"

# Withdraw $200
python3 main.py --withdraw 200 --note "partial profit"
```

### Display in index.html (stats section)

Add to the summary stats panel:

| Stat | Value |
|------|-------|
| Total Deposited | $2,000.00 |
| Total Withdrawn | $500.00 |
| Net Cost | $1,500.00 |
| True ROI | +32.5% |
