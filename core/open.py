def set_leverage(exchange, symbol: str, leverage: int):
    try:
        exchange.set_leverage(leverage, symbol)
    except Exception as e:
        print(f'[open] set_leverage warning: {e}')


def place_order(exchange, symbol: str, side: str,
                vol_size: float, sl_price: float, tp_price: float) -> dict:
    """
    Place market entry + SL + TP on exchange.

    exchange : authenticated ccxt exchange
    side     : 'LONG' or 'SHORT'
    Returns dict with actual_entry, sl_order_id, tp_order_id.
    """
    order_side = 'buy'  if side == 'LONG' else 'sell'
    close_side = 'sell' if side == 'LONG' else 'buy'

    # 1. Market entry
    entry_order  = exchange.create_order(symbol, 'market', order_side, vol_size)
    actual_entry = float(entry_order.get('average') or entry_order.get('price', 0))
    print(f'[open] Entry {side} {vol_size} @ {actual_entry:.2f}')

    # 2. Stop Loss
    sl_order = exchange.create_order(symbol, 'STOP_MARKET', close_side, vol_size, None, {
        'stopPrice':     round(sl_price, 2),
        'closePosition': True,
        'workingType':   'MARK_PRICE',
    })

    # 3. Take Profit
    tp_order = exchange.create_order(symbol, 'TAKE_PROFIT_MARKET', close_side, vol_size, None, {
        'stopPrice':     round(tp_price, 2),
        'closePosition': True,
        'workingType':   'MARK_PRICE',
    })

    print(f'[open] SL={sl_order["id"]}  TP={tp_order["id"]}')
    return {
        'actual_entry': round(actual_entry, 2),
        'sl_order_id':  sl_order['id'],
        'tp_order_id':  tp_order['id'],
    }
