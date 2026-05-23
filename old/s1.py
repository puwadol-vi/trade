# python3 s1.py
#
# Strategy: Breakout + Volume Filter
# Timeframe: 1H signal, 1M exit precision
# Assets:    BTC / ETH (Binance Coin-M futures)
#
# --- ENTRY LOGIC ---
# LONG  : prev close > EMA200  AND  prev close > BB_upper  AND  volume > vol_sma * 1.2
# SHORT : prev close < EMA200  AND  prev close < BB_lower  AND  volume > vol_sma * 1.2
#   • EMA200      — trend filter (only trade in the direction of the major trend)
#   • BB upper/lower (20, 2σ) — breakout confirmation (price leaving normal range)
#   • Volume > SMA*1.2 — require above-average volume to confirm the breakout
#   • Entry price = next candle's open (no look-ahead bias)
#
# --- EXIT LOGIC ---
# Stop Loss : 2× ATR(14) from entry price
# Take Profit: fee-adjusted to achieve net RR 2.0 (i.e. reward at least 2× risk after fees)
#   TP formula accounts for both open and close fees so realized RR matches target exactly.
# Exit is resolved at 1-minute bar precision: scan 1M bars from entry timestamp,
#   close the trade on the first bar where SL or TP is touched.
#
# --- POSITION SIZING ---
# risk_usd   = current_capital × 3%          (fixed fractional risk per trade)
# margin_used = risk_usd / loss_pct / leverage  (how much collateral to post)
# vol_size   = floor(margin_used × leverage / entry_price, 4 decimals)
# leverage   = 100× constant (dynamic leverage commented out)
# max 25% of capital per trade (designed for up to 4 simultaneous positions)
#
# --- FEES ---
# fee_rate = 0.05% per side (maker/taker)
# Fees deducted on both open and close; TP distance is inflated to hit target net RR.
#
# --- OUTPUTS ---
# • Console: progress every 2500 candles + final summary (capital, PnL, winrate, RR)
# • CSV    : result/s1/s1_btc.csv or s1_eth.csv  — full trade log

import pandas as pd
import ta
import math
import time
import plotly.graph_objects as go
from plotly.subplots import make_subplots

print("\n[*] Loading 1H data (Breakout + Vol Filter | 1000$ Capital | Percent Risk 3%...")
start_time = time.time()
m = {'BTC': ('1_btc_1h_data.csv', '1_btc_1h_data.csv', 'result/s1/s1_btc.csv'),
     'ETH': ('1_eth_1h_data.csv', '1_eth_1m_data.csv', 'result/s1/s1_eth.csv')}

file1h, fileim, csv_name = m['ETH']

try:
    df_1h = pd.read_csv(file1h)
    df_1m = pd.read_csv(fileim)
except FileNotFoundError:
    print("[!] Data files not found!")
    exit()

df_1m.set_index('timestamp', inplace=True)
df_1m.sort_index(inplace=True)

print("[*] Calculating Indicators...")
# Indicators
df_1h['ema_200'] = ta.trend.ema_indicator(df_1h['close'], window=200)
df_1h['bb_upper'] = ta.volatility.bollinger_hband(df_1h['close'], window=20, window_dev=2.0)
df_1h['bb_lower'] = ta.volatility.bollinger_lband(df_1h['close'], window=20, window_dev=2.0)
df_1h['vol_sma'] = df_1h['volume'].rolling(window=20).mean()
df_1h['atr'] = ta.volatility.average_true_range(df_1h['high'], df_1h['low'], df_1h['close'], window=14)

df_1h.dropna(inplace=True)
df_1h.reset_index(drop=True, inplace=True)

initial_capital = 1000.0
percent_capital_use = 0.25 # can 4 trades in same time, so max 25% capital per trade
leverage_const = 100
percent_risk = 0.03
target_rr = 2.0
vol_multiplier = 1.2
fee_rate = 0.0005

current_capital = initial_capital
trades, wins, losses = 0, 0, 0
gross_profit, gross_loss = 0.0, 0.0
total_fees_paid = 0.0
max_drawdown_usd = 0.0
peak_capital = initial_capital

total_won_amount = 0.0
total_lost_amount = 0.0
total_fee_won = 0.0
total_fee_lost = 0.0

trade_log = []

total_candles = len(df_1h)
for i in range(1, total_candles):
    if i % 2500 == 0:
        progress = (i / total_candles) * 100
        print(f"   -> Scanning {i:,} / {total_candles:,} ({progress:.1f}%) | Trades: {trades}")

    row = df_1h.iloc[i]
    prev_row = df_1h.iloc[i-1]

    timestamp = prev_row['timestamp']
    date = pd.to_datetime(timestamp, unit='ms').strftime('%Y-%m-%d %H:%M')
    c_close = prev_row['close']
    c_vol = prev_row['volume']
    vol_sma = prev_row['vol_sma']
    ema200 = prev_row['ema_200']
    bb_lower = prev_row['bb_lower']
    bb_upper = prev_row['bb_upper']
    atr = prev_row['atr']

    # system logic
    high_volume = c_vol > (vol_sma * vol_multiplier)
    entry_triggered = False
    side = ""

    if c_close > ema200 and c_close > bb_upper and high_volume:
        side = "LONG"
        entry_price = row['open']
        sl_price = entry_price - (2 * atr)
        entry_triggered = True
    elif c_close < ema200 and c_close < bb_lower and high_volume:
        side = "SHORT"
        entry_price = row['open']
        sl_price = entry_price + (2 * atr)
        entry_triggered = True

    if entry_triggered:
        loss_ptc = (2 * atr) / entry_price
        # leverage = math.ceil(percent_risk / loss_ptc * percent_capital_use)
        leverage = leverage_const
        use = current_capital * percent_risk / loss_ptc / leverage
        vol_size = math.floor((use * leverage / entry_price) * 10000) / 10000.0

        current_risk_usd = current_capital * percent_risk
        sl_dist = abs(entry_price - sl_price) if abs(entry_price - sl_price) > 0 else 0.01

        open_fee = vol_size * entry_price * fee_rate
        close_fee_at_sl = vol_size * sl_price * fee_rate

        risk_with_fees = current_risk_usd + open_fee + close_fee_at_sl
        target_net_profit = risk_with_fees * target_rr
        tp_distance_usd = (target_net_profit + 2 * entry_price * vol_size * fee_rate) / (vol_size * (1 - fee_rate))

        if side == "LONG":
            tp_price = entry_price + tp_distance_usd
        else:
            tp_price = entry_price - tp_distance_usd

        try:
            future_1m = df_1m.loc[row['timestamp']:]
            trade_closed = False
            close_order_price = 0.0
            for m_time, m_row in future_1m.iterrows():
                if side == "LONG":
                    if m_row['low'] <= sl_price:
                        trade_closed = True
                        close_order_price = sl_price
                    elif m_row['high'] >= tp_price:
                        trade_closed = True
                        close_order_price = tp_price
                else:
                    if m_row['high'] >= sl_price:
                        trade_closed = True
                        close_order_price = sl_price
                    elif m_row['low'] <= tp_price:
                        trade_closed = True
                        close_order_price = tp_price

                if trade_closed:
                    trades += 1

                    if side == "LONG":
                        if m_row['low'] <= sl_price:
                            actual_fee = open_fee + close_fee_at_sl
                            pnl_with_fee = -risk_with_fees
                            losses += 1; gross_loss += abs(pnl_with_fee)
                            total_lost_amount += pnl_with_fee
                            total_fee_lost += actual_fee
                            result = "LOSS"
                        else:
                            close_fee_at_tp = vol_size * tp_price * fee_rate
                            actual_fee = open_fee + close_fee_at_tp
                            pnl_with_fee = vol_size * tp_distance_usd * (1 - fee_rate) - 2 * open_fee
                            wins += 1; gross_profit += pnl_with_fee
                            total_won_amount += pnl_with_fee
                            total_fee_won += actual_fee
                            result = "WIN"
                    else:
                        if m_row['high'] >= sl_price:
                            actual_fee = open_fee + close_fee_at_sl
                            pnl_with_fee = -risk_with_fees
                            losses += 1; gross_loss += abs(pnl_with_fee)
                            total_lost_amount += pnl_with_fee
                            total_fee_lost += actual_fee
                            result = "LOSS"
                        else:
                            close_fee_at_tp = vol_size * tp_price * fee_rate
                            actual_fee = open_fee + close_fee_at_tp
                            pnl_with_fee = vol_size * tp_distance_usd * (1 - fee_rate) - 2 * open_fee
                            wins += 1; gross_profit += pnl_with_fee
                            total_won_amount += pnl_with_fee
                            total_fee_won += actual_fee
                            result = "WIN"

                    capital_before = current_capital
                    current_capital += pnl_with_fee
                    total_fees_paid += actual_fee

                    if current_capital > peak_capital:
                        peak_capital = current_capital
                    drawdown = peak_capital - current_capital
                    if drawdown > max_drawdown_usd:
                        max_drawdown_usd = drawdown

                    exit_time = pd.to_datetime(m_time, unit='ms').strftime('%Y-%m-%d %H:%M')
                    trade_log.append({
                        # data
                        'timestamp': timestamp,
                        'date': date,
                        'price': row['open'],
                        'current_capital': round(capital_before, 4),
                        # position
                        'side': side,
                        'leverage': leverage,
                        'margin_used': round(use, 4),
                        'entry_price': round(entry_price, 2),
                        'tp': round(tp_price, 2),
                        'sl': round(sl_price, 2),
                        # result
                        'result': result,
                        'exit_price': round(close_order_price, 2),
                        'exit_time': exit_time,
                        'pnl_with_fee': round(pnl_with_fee, 4),
                        'result_capital': round(current_capital, 4),
                        'peak_capital': round(peak_capital, 4),
                    })
                    break
        except KeyError:
            continue

# Save CSV
df_log = pd.DataFrame(trade_log)
df_log.to_csv(csv_name, index=False)
print(f"\n[+] Saved {len(df_log)} trades -> {csv_name}")

# Summary
process_time = time.time() - start_time
winrate = (wins / trades * 100) if trades > 0 else 0
net_profit = current_capital - initial_capital
roi = (net_profit / initial_capital) * 100
avg_win = (gross_profit / wins) if wins > 0 else 0
avg_loss = (gross_loss / losses) if losses > 0 else 0
realized_rr = (avg_win / avg_loss) if avg_loss > 0 else 0

print("\n" + "="*60)
print(f"Initial Capital:  {initial_capital:.2f} $")
print(f"Final Capital:    {current_capital:.2f} $")
print(f"Net PnL:          {net_profit:+.2f} $ ({roi:+.2f}%)")
print(f"Max Drawdown:    -{max_drawdown_usd:.2f} $")
print(f"Total Trades:     {trades}  |  Wins: {wins} ({winrate:.1f}%)  |  Losses: {losses}")
print(f"Realized RR:      1 : {realized_rr:.2f}")
print(f"Completed in {process_time:.2f}s")
print("="*60)
