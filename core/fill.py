import time
import pandas as pd

TZ_OFFSET = 7  # UTC+7


def get_gaps(next_hour: str) -> list:
    """
    Return list of UTC+7 hour strings that need processing.
    next_hour: last candle already in calc.csv, e.g. '2026-05-22 14:00'
    """
    now_local = (pd.Timestamp.now('UTC').tz_localize(None)
                 + pd.Timedelta(hours=TZ_OFFSET)).floor('h')
    next_ts   = pd.Timestamp(next_hour)

    if next_ts >= now_local:
        return []

    gaps = []
    t = next_ts
    while t < now_local:
        gaps.append(t.strftime('%Y-%m-%d %H:%M'))
        t += pd.Timedelta(hours=1)
    return gaps


def fetch_candles_range(exchange, pub_symbol: str, missing_hours: list) -> tuple:
    """
    Fetch all missing 1H candles + 1M candles for the last missing hour.
    missing_hours: UTC+7 hour strings.
    Returns (df_1h, df_1m)  — df_1m covers only the last hour.
    """
    if not missing_hours:
        return pd.DataFrame(), pd.DataFrame()

    # Convert UTC+7 bounds to UTC milliseconds
    since_ms = int((pd.Timestamp(missing_hours[0])  - pd.Timedelta(hours=TZ_OFFSET)).timestamp() * 1000)
    end_ms   = int((pd.Timestamp(missing_hours[-1]) - pd.Timedelta(hours=TZ_OFFSET)).timestamp() * 1000) + 3_600_000

    # ── 1H ────────────────────────────────────────────────────────────────────
    print(f'[fill] Fetching {len(missing_hours)} missing 1H candles...')
    all_1h = []
    since  = since_ms
    while since < end_ms:
        batch = exchange.fetch_ohlcv(pub_symbol, '1h', since=since, limit=1000)
        if not batch:
            break
        all_1h.extend(batch)
        since = batch[-1][0] + 3_600_000
        time.sleep(0.3)

    df_1h = pd.DataFrame()
    if all_1h:
        df_1h = pd.DataFrame(all_1h, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
        df_1h = df_1h[df_1h['timestamp'] < end_ms].copy()
        # Store datetime as UTC+7
        df_1h['datetime'] = (
            pd.to_datetime(df_1h['timestamp'], unit='ms') + pd.Timedelta(hours=TZ_OFFSET)
        ).dt.strftime('%Y-%m-%d %H:%M')
        for c in ['open', 'high', 'low', 'close', 'volume']:
            df_1h[c] = df_1h[c].round(5)

    # ── 1M (last missing hour only — for SL/TP intra-hour check) ──────────────
    last_since_ms = int((pd.Timestamp(missing_hours[-1]) - pd.Timedelta(hours=TZ_OFFSET)).timestamp() * 1000)
    last_end_ms   = last_since_ms + 3_600_000

    print(f'[fill] Fetching 1M for {missing_hours[-1]}...')
    all_1m = []
    since  = last_since_ms
    while since < last_end_ms:
        batch = exchange.fetch_ohlcv(pub_symbol, '1m', since=since, limit=1000)
        if not batch:
            break
        all_1m.extend(batch)
        since = batch[-1][0] + 60_000
        time.sleep(0.1)

    df_1m = pd.DataFrame()
    if all_1m:
        df_1m = pd.DataFrame(all_1m, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
        df_1m = df_1m[df_1m['timestamp'] < last_end_ms].copy()
        for c in ['open', 'high', 'low', 'close', 'volume']:
            df_1m[c] = df_1m[c].round(5)

    return df_1h, df_1m
