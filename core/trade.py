import math
import pandas as pd

OPS = {
    '==': lambda a, b: a == b,
    '!=': lambda a, b: a != b,
    '>':  lambda a, b: a >  b,
    '>=': lambda a, b: a >= b,
    '<':  lambda a, b: a <  b,
    '<=': lambda a, b: a <= b,
}


def check_entry(setup: dict, calc_row: dict) -> bool:
    """Return True if all setup conditions are met by calc_row."""
    for col, op, val in setup['conditions']:
        if col not in calc_row:
            return False
        cell = calc_row[col]
        try:
            if cell != cell:  # NaN check
                return False
        except Exception:
            pass
        if not OPS[op](cell, val):
            return False
    return True


def size_position(setup: dict, calc_row: dict, capital: float,
                  leverage: int, percent_risk: float = 0.03,
                  entry_price: float = None) -> dict | None:
    """
    Compute position sizing. TP = entry ± rr_target × sl_dist (no fee adjustment).
    entry_price: override entry (e.g. next candle open for backtest). Defaults to calc_row close.
    Returns sizing dict, or None if vol_size is too small.
    """
    entry = entry_price if entry_price is not None else float(calc_row['close'])
    atr   = float(calc_row['atr_14'])
    side  = setup['side']

    if not atr or pd.isna(atr) or atr <= 0:
        return None

    sl_dist  = setup['sl_atr'] * atr
    loss_pct = sl_dist / entry

    sl_price = entry - sl_dist if side == 'LONG' else entry + sl_dist
    tp_dist  = setup['rr_target'] * sl_dist
    tp_price = entry + tp_dist  if side == 'LONG' else entry - tp_dist

    use      = capital * percent_risk / loss_pct / leverage
    vol_size = math.floor((use * leverage / entry) * 10000) / 10000.0

    if vol_size <= 0:
        return None

    return {
        'side':        side,
        'setup':       setup['name'],
        'sl_atr':      setup['sl_atr'],
        'rr_target':   setup['rr_target'],
        'entry_price': round(entry,    2),
        'sl':          round(sl_price, 2),
        'tp':          round(tp_price, 2),
        'vol_size':    vol_size,
        'margin':      round(use,      4),
        'risk_usd':    round(capital * percent_risk, 4),
        'atr':         round(atr,      5),
    }


def calc_pnl(pos: dict, exit_price: float,
             fee_rate: float = 0.0005, slippage: float = 0.0003) -> dict:
    """
    Compute PnL components for a closed position.
    Returns dict with pnl (no fee), fee (always negative), pnl_with_fee, rr_result.
    Slippage applied on close side only.
    """
    vol     = pos['vol_size']
    sl_dist = abs(pos['entry_price'] - pos['sl'])

    price_diff = (exit_price - pos['entry_price']) if pos['side'] == 'LONG' \
                 else (pos['entry_price'] - exit_price)

    pnl       = round(price_diff * vol, 4)
    open_fee  = vol * pos['entry_price'] * fee_rate
    close_fee = vol * exit_price * (fee_rate + slippage)
    fee       = -round(open_fee + close_fee, 4)

    pnl_with_fee = round(pnl + fee, 4)
    rr_result    = round(pnl / (vol * sl_dist), 4) if sl_dist > 0 else 0.0

    return {
        'pnl':          pnl,
        'fee':          fee,
        'pnl_with_fee': pnl_with_fee,
        'rr_result':    rr_result,
    }


def simulate_close(positions: list, df_1m: pd.DataFrame,
                   fee_rate: float = 0.0005, slippage: float = 0.0003) -> tuple:
    """
    Scan 1M bars to find precise SL/TP exit for each open position.
    df_1m must be indexed by ms timestamp (int), sorted ascending.
    Each position must have 'entry_timestamp' (ms int) for the 1m lookup.
    Returns (closed_list, still_open).
    """
    closed     = []
    still_open = []

    for pos in positions:
        entry_ts = pos.get('entry_timestamp')
        try:
            future_1m = df_1m.loc[entry_ts:]
        except (KeyError, TypeError):
            still_open.append(pos)
            continue

        trade_closed = False
        for m_time, m_row in future_1m.iterrows():
            exit_price = None
            if pos['side'] == 'LONG':
                if float(m_row['low']) <= pos['sl']:
                    exit_price = pos['sl']
                elif float(m_row['high']) >= pos['tp']:
                    exit_price = pos['tp']
            else:  # SHORT
                if float(m_row['high']) >= pos['sl']:
                    exit_price = pos['sl']
                elif float(m_row['low']) <= pos['tp']:
                    exit_price = pos['tp']

            if exit_price is not None:
                exit_time = pd.to_datetime(m_time, unit='ms').strftime('%Y-%m-%d %H:%M')
                pnl_data  = calc_pnl(pos, exit_price, fee_rate, slippage)
                closed.append({
                    **pos,
                    'exit_price': round(exit_price, 2),
                    'exit_time':  exit_time,
                    **pnl_data,
                })
                trade_closed = True
                break

        if not trade_closed:
            still_open.append(pos)

    return closed, still_open
