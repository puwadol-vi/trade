import pandas as pd
import ta

EMA_PERIODS = list(range(50, 210, 10))  # 50, 60, 70, ... 200


def compute(df: pd.DataFrame) -> dict:
    """
    Compute all indicators on the LAST row of df.
    df must contain OHLCV columns and have 200+ rows for accurate EMA warmup.
    The new candle should already be appended as the last row before calling.

    Returns calc_row dict (OHLCV + all indicators).
    """
    df = df.copy().reset_index(drop=True)

    # EMA ribbon — flags only (above/below)
    for p in EMA_PERIODS:
        ema = ta.trend.ema_indicator(df['close'], window=p)
        df[f'above_ema_{p}'] = (df['close'] > ema).astype(int)

    # Volume ratio vs 20-period SMA
    df['vol_ratio'] = (df['volume'] / df['volume'].rolling(20).mean()).round(5)

    # Bollinger Bands flags
    bb = ta.volatility.BollingerBands(df['close'], window=20, window_dev=2)
    df['above_bb_upper'] = (df['close'] > bb.bollinger_hband()).astype(int)
    df['under_bb_lower'] = (df['close'] < bb.bollinger_lband()).astype(int)

    # ATR
    df['atr_14'] = ta.volatility.average_true_range(
        df['high'], df['low'], df['close'], window=14
    )

    last = df.iloc[-1]

    row = {
        'timestamp': int(last['timestamp']),
        'datetime':  str(last['datetime']),
        'open':      round(float(last['open']),   5),
        'high':      round(float(last['high']),   5),
        'low':       round(float(last['low']),    5),
        'close':     round(float(last['close']),  5),
        'volume':    round(float(last['volume']), 5),
        **{f'above_ema_{p}': int(last[f'above_ema_{p}']) for p in EMA_PERIODS},
        'vol_ratio':      round(float(last['vol_ratio']), 5) if pd.notna(last.get('vol_ratio')) else None,
        'above_bb_upper': int(last['above_bb_upper']),
        'under_bb_lower': int(last['under_bb_lower']),
        'atr_14':         round(float(last['atr_14']), 5),
    }

    bb_state = ('above_upper' if row['above_bb_upper']
                else 'under_lower' if row['under_bb_lower']
                else 'neutral')
    print(f"[calc] {row['datetime']}  ema200={row['above_ema_200']}  "
          f"vol={row['vol_ratio']}  bb={bb_state}  atr={row['atr_14']}")
    return row
