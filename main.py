#!/usr/bin/env python3
# main.py — PM2 entry point
#
# Owns ALL file I/O. Passes data as parameters to core/* functions.
# core/* functions are pure (data in → data out) and work identically
# for live trading and backtesting.
#
# PM2: pm2 start ecosystem.config.js
# Manual: venv/bin/python3 main.py

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import ccxt
import pandas as pd

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from core import config as cfg_mod
from core import price  as price_mod
from core import calc   as calc_mod
from core import trade  as trade_mod
from core import open   as open_mod
from core import close  as close_mod
from core import fill   as fill_mod
from core import log    as log_mod

RUNTIME_DIR     = ROOT / 'runtime'
SETUP_FILE      = ROOT / 'core' / 'setup.json'
CALC_WARMUP     = 250   # rows loaded from calc.csv for EMA warmup
INITIAL_CAPITAL = 1000.0

RESULT_COLS = [
    'id', 'entry_time', 'capital_when_open', 'side', 'setup', 'atr', 'sl_atr', 'rr_target',
    'entry_price', 'sl', 'tp', 'vol_size', 'margin', 'leverage', 'risk_usd',
    'exit_price', 'exit_time', 'pnl', 'fee', 'pnl_with_fee', 'rr_result',
    'time_used', 'peak_capital',
]


# ── FILE PATHS (per coin) ──────────────────────────────────────────────────────
def paths(coin: str) -> dict:
    return {
        'calc':   RUNTIME_DIR / f'{coin}_calc.csv',
        '1m':     RUNTIME_DIR / f'{coin}_1m.csv',
        'state':  RUNTIME_DIR / f'{coin}_state.json',
        'result': RUNTIME_DIR / f'{coin}_result.csv',
        'next':   RUNTIME_DIR / 'next.txt',
    }


# ── STATE ──────────────────────────────────────────────────────────────────────
def load_state(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text())
    return {
        'initial_capital':  INITIAL_CAPITAL,
        'current_capital':  INITIAL_CAPITAL,
        'peak_capital':     INITIAL_CAPITAL,
        'trade_counter':    0,
        'open_positions':   [],
        'closed_positions': [],
    }


def save_state(state: dict, path: Path):
    state['margin_used'] = round(sum(p['margin'] for p in state['open_positions']), 4)
    path.write_text(json.dumps(state, indent=2, default=str))


# ── CALC CSV ───────────────────────────────────────────────────────────────────
def load_calc_tail(path: Path, n: int) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=['timestamp', 'open', 'high', 'low', 'close', 'volume', 'datetime'])
    return pd.read_csv(path).tail(n).reset_index(drop=True)


def append_calc_row(row: dict, path: Path):
    df_row = pd.DataFrame([row])
    if path.exists():
        existing_ts = set(pd.read_csv(path, usecols=['timestamp'])['timestamp'].astype(int))
        if row['timestamp'] in existing_ts:
            print(f"[main] calc {row['datetime']} already exists — skipping")
            return
        df_row.to_csv(path, mode='a', header=False, index=False)
    else:
        df_row.to_csv(path, index=False)


# ── RESULT CSV ─────────────────────────────────────────────────────────────────
def append_results(closed_list: list, path: Path):
    if not closed_list:
        return
    df = pd.DataFrame(closed_list).reindex(columns=RESULT_COLS)
    if path.exists():
        df.to_csv(path, mode='a', header=False, index=False)
    else:
        df.to_csv(path, index=False)


# ── NEXT.TXT ───────────────────────────────────────────────────────────────────
def read_next(path: Path) -> str:
    return path.read_text().strip()


def advance_next(hour_str: str, path: Path) -> str:
    next_str = (pd.Timestamp(hour_str) + pd.Timedelta(hours=1)).strftime('%Y-%m-%d %H:%M')
    path.write_text(next_str)
    return next_str


# ── SETUPS ─────────────────────────────────────────────────────────────────────
def load_setups(path: Path = SETUP_FILE) -> list:
    return json.loads(path.read_text())


# ── EXCHANGES ──────────────────────────────────────────────────────────────────
def make_pub_exchange():
    return ccxt.binance({'enableRateLimit': True})


def make_auth_exchange(cfg: dict):
    return ccxt.binance({
        'apiKey':  cfg['api_key'],
        'secret':  cfg['api_secret'],
        'options': {'defaultType': 'future', 'demo': cfg['demo']},
    })


# ── SEED CALC (first deploy) ───────────────────────────────────────────────────
def seed_calc_if_needed(calc_path: Path, pub_exchange, pub_symbol: str):
    """Fetch historical 1H candles from Binance to seed calc.csv on first deploy."""
    if calc_path.exists():
        rows = len(pd.read_csv(calc_path))
        if rows >= CALC_WARMUP:
            return
        print(f'[main] calc.csv has only {rows} rows — re-seeding...')
    else:
        print('[main] calc.csv missing — seeding from Binance history...')

    limit = CALC_WARMUP + 50
    ohlcv = pub_exchange.fetch_ohlcv(pub_symbol, '1h', limit=limit)
    df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
    df['datetime'] = (
        pd.to_datetime(df['timestamp'], unit='ms') + pd.Timedelta(hours=fill_mod.TZ_OFFSET)
    ).dt.strftime('%Y-%m-%d %H:%M')

    calc_rows = []
    for i in range(20, len(df)):
        row = calc_mod.compute(df.iloc[:i + 1].copy())
        calc_rows.append(row)

    if calc_rows:
        calc_path.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(calc_rows).to_csv(calc_path, index=False)
        print(f'[main] Seeded calc.csv with {len(calc_rows)} rows')


# ── CANDLE COMPLETE GUARD ──────────────────────────────────────────────────────
def _candle_complete(hour_str: str) -> bool:
    candle_end = pd.Timestamp(hour_str) + pd.Timedelta(hours=1)
    now_local  = (pd.Timestamp.now('UTC').tz_localize(None)
                  + pd.Timedelta(hours=fill_mod.TZ_OFFSET)).floor('h')
    return now_local >= candle_end


# ── ONE HOUR CYCLE ─────────────────────────────────────────────────────────────
def run_cycle(cfg: dict, setups: list, p: dict):
    hour_str     = read_next(p['next'])
    current_time = (pd.Timestamp(hour_str) + pd.Timedelta(hours=1)).strftime('%Y-%m-%d %H:%M')
    print(f'\n[main] ── Candle: {hour_str}  Clock: {current_time} ──')

    if not _candle_complete(hour_str):
        print(f'[main] Candle {hour_str} not yet complete — skipping')
        return

    pub_ex  = make_pub_exchange()
    auth_ex = make_auth_exchange(cfg)
    open_mod.set_leverage(auth_ex, cfg['symbol'], cfg['leverage'])

    state = load_state(p['state'])

    # [1] Wallet balance sync
    wallet_balance = None
    try:
        wallet_balance = close_mod.get_wallet_balance(auth_ex)
        print(f'[main] Wallet: ${wallet_balance:,.2f}')
        if not state['open_positions'] and abs(wallet_balance - state['current_capital']) > 1.0:
            print(f"[main] Capital synced ${state['current_capital']:.2f} → ${wallet_balance:.2f}")
            state['current_capital'] = wallet_balance
    except Exception as e:
        print(f'[main] Balance fetch failed: {e}')

    # [2] Check exchange for closed positions
    closed_list, open_positions = close_mod.sync_positions(
        auth_ex, cfg['symbol'], state['open_positions']
    )
    current_capital = state['current_capital']
    for pos in closed_list:
        pnl_data = trade_mod.calc_pnl(pos, pos['exit_price'], cfg['fee_rate'], cfg['slippage'])
        pos.update(pnl_data)
        current_capital += pos['pnl_with_fee']
        if current_capital > state['peak_capital']:
            state['peak_capital'] = current_capital
        pos['peak_capital'] = round(state['peak_capital'], 4)
        pos['time_used'] = round(
            (pd.Timestamp(pos['exit_time']) - pd.Timestamp(pos['entry_time'])).total_seconds() / 3600, 2
        )
    append_results(closed_list, p['result'])

    # [3] Log closed trades
    log_mod.closed_trades(cfg['webhook'], closed_list)

    # [4] Step 1 — fetch price
    df_1m, row_1h = price_mod.fetch(pub_ex, cfg['pub_symbol'], hour_str)
    df_1m.to_csv(p['1m'], index=False)

    # [5] Step 2 — compute indicators
    df_hist  = load_calc_tail(p['calc'], CALC_WARMUP)
    df_hist  = pd.concat([df_hist, pd.DataFrame([row_1h])], ignore_index=True)
    calc_row = calc_mod.compute(df_hist)
    append_calc_row(calc_row, p['calc'])

    # [6] Log hourly status
    log_mod.hourly(cfg['webhook'], calc_row, current_capital,
                   state['peak_capital'], open_positions, current_time, wallet_balance)

    # [7] Step 3 — check setups, open new positions
    trade_counter = state['trade_counter']
    new_positions = []
    for setup in setups:
        if not trade_mod.check_entry(setup, calc_row):
            continue
        sizing = trade_mod.size_position(
            setup, calc_row, current_capital,
            cfg['leverage'], cfg['percent_risk']
        )
        if not sizing:
            print(f"[main] {setup['name']}: vol_size too small — skipping")
            continue
        try:
            orders = open_mod.place_order(
                auth_ex, cfg['symbol'],
                sizing['side'], sizing['vol_size'], sizing['sl'], sizing['tp']
            )
        except Exception as e:
            print(f"[main] Order failed for {setup['name']}: {e}")
            continue

        trade_counter += 1
        pos = {
            'id':               trade_counter,
            'entry_time':       current_time,
            'capital_when_open': round(current_capital, 4),
            'leverage':         cfg['leverage'],
            **sizing,
            'entry_price':      orders['actual_entry'],
            'sl_order_id':      orders['sl_order_id'],
            'tp_order_id':      orders['tp_order_id'],
        }
        open_positions.append(pos)
        new_positions.append(pos)
        log_mod.opened(cfg['webhook'], pos, current_capital)

    # [8] Save state
    state['current_capital']  = round(current_capital, 4)
    state['trade_counter']    = trade_counter
    state['open_positions']   = open_positions
    state['closed_positions'] = state.get('closed_positions', []) + closed_list
    save_state(state, p['state'])

    next_str = advance_next(hour_str, p['next'])
    print(f'[main] Done  next={next_str}  capital=${current_capital:.2f}  '
          f'open={len(open_positions)}  closed={len(closed_list)}')


# ── FILL GAPS (after downtime) ─────────────────────────────────────────────────
def run_fill(cfg: dict, p: dict):
    if not p['next'].exists():
        return

    gaps = fill_mod.get_gaps(read_next(p['next']))
    if not gaps:
        print(f"[fill] Up to date ({read_next(p['next'])})")
        return

    print(f'[fill] {len(gaps)} missing hours: {gaps[0]} → {gaps[-1]}')
    pub_ex = make_pub_exchange()

    df_1h_new, df_1m_new = fill_mod.fetch_candles_range(pub_ex, cfg['pub_symbol'], gaps)

    # Compute calc row for each missing 1H candle
    if not df_1h_new.empty:
        for _, row in df_1h_new.iterrows():
            row_dict = row.to_dict()
            df_hist  = load_calc_tail(p['calc'], CALC_WARMUP)
            df_hist  = pd.concat([df_hist, pd.DataFrame([row_dict])], ignore_index=True)
            calc_row = calc_mod.compute(df_hist)
            append_calc_row(calc_row, p['calc'])

    if not df_1m_new.empty:
        df_1m_new.to_csv(p['1m'], index=False)

    # Check exchange for closes during downtime
    auth_ex = make_auth_exchange(cfg)
    state   = load_state(p['state'])
    if state.get('open_positions'):
        closed_list, still_open = close_mod.sync_positions(
            auth_ex, cfg['symbol'], state['open_positions']
        )
        if closed_list:
            current_capital = state['current_capital']
            for pos in closed_list:
                pnl_data = trade_mod.calc_pnl(pos, pos['exit_price'], cfg['fee_rate'], cfg['slippage'])
                pos.update(pnl_data)
                current_capital += pos['pnl_with_fee']
                if current_capital > state['peak_capital']:
                    state['peak_capital'] = current_capital
                pos['peak_capital'] = round(state['peak_capital'], 4)
                pos['time_used'] = round(
                    (pd.Timestamp(pos['exit_time']) - pd.Timestamp(pos['entry_time'])).total_seconds() / 3600, 2
                )
            append_results(closed_list, p['result'])
            state['open_positions']   = still_open
            state['closed_positions'] = state.get('closed_positions', []) + closed_list
            state['current_capital']  = round(current_capital, 4)
            save_state(state, p['state'])
            print(f'[fill] {len(closed_list)} position(s) closed during downtime')

    # Advance next.txt to current hour
    now_local = (pd.Timestamp.now('UTC').tz_localize(None)
                 + pd.Timedelta(hours=fill_mod.TZ_OFFSET)).floor('h')
    p['next'].write_text(now_local.strftime('%Y-%m-%d %H:%M'))
    print(f"[fill] next.txt → {now_local.strftime('%Y-%m-%d %H:%M')}")


# ── TIMING ─────────────────────────────────────────────────────────────────────
def _seconds_until_next_run() -> float:
    from datetime import timedelta
    now      = datetime.now(timezone.utc)
    next_run = now.replace(minute=1, second=0, microsecond=0)
    if now.minute >= 1:
        next_run += timedelta(hours=1)
    return max((next_run - now).total_seconds(), 0)


# ── ENTRY ──────────────────────────────────────────────────────────────────────
def main():
    print(f'[main] Started  PID={os.getpid()}')
    RUNTIME_DIR.mkdir(exist_ok=True)

    cfg  = cfg_mod.load()
    coin = cfg['coin']
    p    = paths(coin)

    print(f'[main] symbol={cfg["symbol"]}  demo={cfg["demo"]}  coin={coin}')

    # Seed calc.csv if this is a fresh deploy
    pub_ex = make_pub_exchange()
    seed_calc_if_needed(p['calc'], pub_ex, cfg['pub_symbol'])

    # Initialize next.txt if missing
    if not p['next'].exists():
        now_local = (pd.Timestamp.now('UTC').tz_localize(None)
                     + pd.Timedelta(hours=fill_mod.TZ_OFFSET)).floor('h')
        start = (now_local - pd.Timedelta(hours=1)).strftime('%Y-%m-%d %H:%M')
        p['next'].write_text(start)
        print(f'[main] next.txt initialized → {start}')

    state = load_state(p['state'])
    log_mod.started(cfg['webhook'], state['current_capital'], len(state['open_positions']))

    while True:
        wait = _seconds_until_next_run()
        print(f'[main] Sleeping {wait:.0f}s...')
        time.sleep(wait)

        setups = load_setups()   # reload each cycle — picks up changes without restart
        run_fill(cfg, p)
        run_cycle(cfg, setups, p)


if __name__ == '__main__':
    main()
