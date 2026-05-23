import time
import pandas as pd

TZ_OFFSET = 7  # datetimes stored as UTC+7


def fetch(exchange, symbol: str, hour_str: str) -> tuple:
    """
    Fetch 60x1M candles for hour_str (UTC+7), resample to 1H.
    Returns (df_1m, row_1h_dict).

    exchange : public ccxt exchange (no auth needed)
    symbol   : e.g. 'BTC/USDT'
    hour_str : e.g. '2026-05-22 14:00'  (UTC+7)
    """
    since_ms = int((pd.Timestamp(hour_str) - pd.Timedelta(hours=TZ_OFFSET)).timestamp() * 1000)

    print(f'[price] Fetching 60x1M for {hour_str}...')
    ohlcv = None
    for attempt in range(3):
        try:
            ohlcv = exchange.fetch_ohlcv(symbol, '1m', since=since_ms, limit=60)
            break
        except Exception as e:
            print(f'[price] Fetch error (attempt {attempt + 1}): {e}')
            time.sleep(5)

    if not ohlcv:
        raise RuntimeError(f'[price] Failed to fetch data for {hour_str}')

    df_1m = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])

    # Resample to 1H
    df_idx = df_1m.set_index(pd.to_datetime(df_1m['timestamp'], unit='ms'))
    candle = df_idx.resample('1h').agg({
        'timestamp': 'first',
        'open':      'first',
        'high':      'max',
        'low':       'min',
        'close':     'last',
        'volume':    'sum',
    }).dropna()

    if candle.empty:
        raise RuntimeError(f'[price] Resample returned empty for {hour_str}')

    r = candle.iloc[0]
    row_1h = {
        'timestamp': int(r['timestamp']),
        'open':      round(float(r['open']),   5),
        'high':      round(float(r['high']),   5),
        'low':       round(float(r['low']),    5),
        'close':     round(float(r['close']),  5),
        'volume':    round(float(r['volume']), 5),
        'datetime':  hour_str,  # keep as UTC+7 string
    }

    print(f'[price] 1H candle: close={row_1h["close"]}')
    return df_1m, row_1h
