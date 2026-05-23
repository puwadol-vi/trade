#!/usr/bin/env python3
# backtest/run.py — Backtest runner
#
# Usage:
#   venv/bin/python3 backtest/run.py
#   venv/bin/python3 backtest/run.py --coin eth --start 2025-01-01 --end 2026-01-01
#   venv/bin/python3 backtest/run.py --setup backtest/setup.json --capital 5000
#
# Data files required:
#   backtest/data/{coin}_1h.csv   — columns: timestamp(ms), open, high, low, close, volume, datetime
#   backtest/data/{coin}_1m.csv   — columns: timestamp(ms), open, high, low, close, volume

import argparse
import json
import shutil
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from core import calc   as calc_mod
from core import trade  as trade_mod
from core import config as cfg_mod

RESULT_COLS = [
    'id', 'entry_time', 'capital_when_open', 'side', 'setup', 'atr', 'sl_atr', 'rr_target',
    'entry_price', 'sl', 'tp', 'vol_size', 'margin', 'leverage', 'risk_usd',
    'exit_price', 'exit_time', 'pnl', 'fee', 'pnl_with_fee', 'rr_result',
    'time_used', 'peak_capital',
]

WARMUP = 200   # rows needed for EMA warmup before first signal


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--coin',    default='btc')
    parser.add_argument('--start',   default=None, help='Start date YYYY-MM-DD')
    parser.add_argument('--end',     default=None, help='End date YYYY-MM-DD (exclusive)')
    parser.add_argument('--setup',   default=str(ROOT / 'backtest' / 'setup.json'))
    parser.add_argument('--capital', type=float, default=1000.0)
    args = parser.parse_args()

    data_dir    = ROOT / 'backtest' / 'data'
    results_dir = ROOT / 'backtest' / 'results'
    results_dir.mkdir(exist_ok=True)

    # ── Load data ──────────────────────────────────────────────────────────────
    print(f'[bt] Loading {args.coin.upper()} 1h + 1m data...')
    df_1h = pd.read_csv(data_dir / f'{args.coin}_1h.csv')

    # Load 1m: combine archive files (e.g. btc_1m_2024.csv) + current (btc_1m.csv)
    parts = sorted(data_dir.glob(f'{args.coin}_1m_*.csv')) + [data_dir / f'{args.coin}_1m.csv']
    parts = [p for p in parts if p.exists()]
    df_1m = pd.concat([pd.read_csv(p, low_memory=False) for p in parts], ignore_index=True)
    df_1m = df_1m.set_index('timestamp').sort_index()
    print(f'[bt] 1m rows: {len(df_1m):,} from {len(parts)} file(s)')

    # Optional date filter
    if args.start or args.end:
        df_1h['_dt'] = pd.to_datetime(df_1h['datetime'])
        if args.start:
            df_1h = df_1h[df_1h['_dt'] >= args.start]
        if args.end:
            df_1h = df_1h[df_1h['_dt'] < args.end]
        df_1h = df_1h.drop(columns='_dt').reset_index(drop=True)

    # ── Load setups ────────────────────────────────────────────────────────────
    setups = json.loads(Path(args.setup).read_text())
    print(f'[bt] Setups: {[s["name"] for s in setups]}')

    # ── State ──────────────────────────────────────────────────────────────────
    capital        = args.capital
    peak_capital   = capital
    trade_counter  = 0
    open_positions: list = []
    trade_log:      list = []

    total = len(df_1h)
    print(f'[bt] Scanning {total:,} candles (warmup={WARMUP})...')

    for i in range(WARMUP, total - 1):
        if i % 2500 == 0:
            print(f'   -> {i:,} / {total:,} ({i/total*100:.1f}%) | Trades: {trade_counter}')

        df_window = df_1h.iloc[:i + 1].copy()
        calc_row  = calc_mod.compute(df_window)

        next_row   = df_1h.iloc[i + 1]
        next_open  = float(next_row['open'])
        next_ts_ms = int(next_row['timestamp'])

        # ── Simulate closes (1m precision) ────────────────────────────────────
        closed, open_positions = trade_mod.simulate_close(
            open_positions, df_1m, cfg_mod.FEE_RATE, cfg_mod.SLIPPAGE
        )
        for pos in closed:
            capital += pos['pnl_with_fee']
            if capital > peak_capital:
                peak_capital = capital
            pos['peak_capital'] = round(peak_capital, 4)
            pos['time_used'] = round(
                (pd.Timestamp(pos['exit_time']) - pd.Timestamp(pos['entry_time'])).total_seconds() / 3600, 2
            )
            trade_log.append(pos)

        # ── Check entries ─────────────────────────────────────────────────────
        for setup in setups:
            if not trade_mod.check_entry(setup, calc_row):
                continue

            sizing = trade_mod.size_position(
                setup, calc_row, capital,
                cfg_mod.LEVERAGE, cfg_mod.PERCENT_RISK,
                entry_price=next_open,
            )
            if not sizing:
                continue

            trade_counter += 1
            open_positions.append({
                'id':                trade_counter,
                'entry_time':        next_row['datetime'],
                'entry_timestamp':   next_ts_ms,
                'capital_when_open': round(capital, 4),
                'leverage':          cfg_mod.LEVERAGE,
                **sizing,
            })

    # ── Find next result folder (result1, result2, ...) ───────────────────────
    i = 1
    while (results_dir / f'result{i}').exists():
        i += 1
    result_folder = results_dir / f'result{i}'
    result_folder.mkdir()
    print(f'\n[bt] Saving to {result_folder.name}/')

    if not trade_log:
        print('[bt] No trades closed.')
        result_folder.rmdir()
        return

    # ── Save CSV ───────────────────────────────────────────────────────────────
    df_log = pd.DataFrame(trade_log).reindex(columns=RESULT_COLS)
    result_path = result_folder / f'{args.coin}_result.csv'
    df_log.to_csv(result_path, index=False)

    # ── Copy setup.json ────────────────────────────────────────────────────────
    shutil.copy(args.setup, result_folder / 'setup.json')

    # ── Write meta.json ────────────────────────────────────────────────────────
    wins    = sum(1 for t in trade_log if t['pnl'] > 0)
    losses  = len(trade_log) - wins
    net     = capital - args.capital
    roi     = net / args.capital * 100
    winrate = wins / len(trade_log) * 100
    avg_rr  = sum(t['rr_result'] for t in trade_log) / len(trade_log)

    meta = {
        'folder':          f'result{i}',
        'coin':            args.coin,
        'initial_capital': args.capital,
        'final_capital':   round(capital, 4),
        'peak_capital':    round(peak_capital, 4),
        'total_trades':    len(trade_log),
        'wins':            wins,
        'losses':          losses,
        'winrate':         round(winrate, 2),
        'avg_rr':          round(avg_rr, 4),
        'net_pnl':         round(net, 4),
        'start_date':      df_log['entry_time'].min(),
        'end_date':        df_log['exit_time'].max(),
        'created':         pd.Timestamp.now().strftime('%Y-%m-%d %H:%M'),
    }
    (result_folder / 'meta.json').write_text(json.dumps(meta, indent=2))

    # ── Update manifest ────────────────────────────────────────────────────────
    manifest_path = results_dir / 'manifest.json'
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else []
    manifest.append(meta)
    manifest_path.write_text(json.dumps(manifest, indent=2))

    print(f'[bt] Saved {len(df_log)} trades → {result_path}')

    # ── Summary ────────────────────────────────────────────────────────────────
    print(f'\n{"="*50}')
    print(f'Initial Capital : ${args.capital:,.2f}')
    print(f'Final Capital   : ${capital:,.2f}')
    print(f'Net PnL         : {net:+.2f} $ ({roi:+.2f}%)')
    print(f'Peak Capital    : ${peak_capital:,.2f}')
    print(f'Trades          : {len(trade_log)} | Wins: {wins} ({winrate:.1f}%) | Losses: {losses}')
    print(f'Avg RR Result   : {avg_rr:.3f}')
    print('='*50)


if __name__ == '__main__':
    main()
