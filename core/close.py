import pandas as pd


def get_wallet_balance(exchange) -> float:
    """Return USDT balance from exchange."""
    balance = exchange.fetch_balance()
    return float(balance['USDT']['total'])


def sync_positions(exchange, symbol: str, positions: list) -> tuple:
    """
    Check exchange for which positions have closed (SL or TP filled).
    Cancels the remaining order for each closed position.

    Returns (closed_list, still_open).
    NOTE: PnL is NOT computed here — call trade.calc_pnl() separately.
    """
    if not positions:
        return [], []

    now_str    = pd.Timestamp.now().strftime('%Y-%m-%d %H:%M')
    closed     = []
    still_open = []

    for pos in positions:
        sl_id = pos.get('sl_order_id')
        tp_id = pos.get('tp_order_id')

        if not sl_id or not tp_id:
            still_open.append(pos)
            continue

        try:
            sl_order = exchange.fetch_order(sl_id, symbol)
            tp_order = exchange.fetch_order(tp_id, symbol)
        except Exception as e:
            print(f"[close] #{pos['id']} fetch error: {e}")
            still_open.append(pos)
            continue

        sl_filled = sl_order['status'] in ('closed', 'filled')
        tp_filled = tp_order['status'] in ('closed', 'filled')

        if not sl_filled and not tp_filled:
            still_open.append(pos)
            continue

        if tp_filled:
            result     = 'WIN'
            exit_price = float(tp_order['average'] or tp_order['price'])
            try:
                exchange.cancel_order(sl_id, symbol)
            except Exception:
                pass
        else:
            result     = 'LOSS'
            exit_price = float(sl_order['average'] or sl_order['price'])
            try:
                exchange.cancel_order(tp_id, symbol)
            except Exception:
                pass

        closed.append({**pos, 'result': result,
                       'exit_price': round(exit_price, 2),
                       'exit_time':  now_str})
        print(f"[close] #{pos['id']} {result}  exit={exit_price:.2f}")

    return closed, still_open
