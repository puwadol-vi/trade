import requests


def _send(webhook: str, msg: str):
    if not webhook:
        print('[log] No DISCORD_WEBHOOK configured')
        return
    try:
        r = requests.post(webhook, json={'content': msg}, timeout=10)
        if r.status_code not in (200, 204):
            print(f'[log] Discord HTTP {r.status_code}')
    except Exception as e:
        print(f'[log] Discord error: {e}')


def started(webhook: str, capital: float, n_open: int, label: str = 'LIVE'):
    _send(webhook,
          f"🟢 **{label} Bot started** — BTC/USDT\n"
          f"💼 Capital: ${capital:,.2f}  |  Open: {n_open}")


def closed_trades(webhook: str, closed_list: list):
    if not closed_list:
        return
    lines   = ['📊 **TRADES CLOSED**', '─' * 34]
    hour_pnl = 0.0
    for t in closed_list:
        pnl   = float(t['pnl'])
        emoji = '✅' if t['result'] == 'WIN' else '❌'
        sign  = '+' if pnl >= 0 else '-'
        lines.append(
            f"{emoji} #{int(t['id'])} {t['result']}  |  "
            f"${float(t['entry_price']):,.0f} → ${float(t['exit_price']):,.0f}  |  "
            f"PnL: {sign}${abs(pnl):.2f}"
        )
        hour_pnl += pnl
    lines.append('─' * 34)
    sign = '+' if hour_pnl >= 0 else '-'
    lines.append(f"Hour PnL: {sign}${abs(hour_pnl):.2f}")
    _send(webhook, '\n'.join(lines))


def hourly(webhook: str, calc_row: dict, capital: float, peak: float,
           open_positions: list, current_time: str, wallet_balance=None):
    dd_pct       = (peak - capital) / peak * 100 if peak > 0 else 0
    margin_total = sum(float(p['margin']) for p in open_positions)
    open_ids     = ', '.join(f"#{int(p['id'])}" for p in open_positions) or 'None'

    ema200   = '✅' if calc_row.get('above_ema_200') == 1 else '❌'
    vol_val  = calc_row.get('vol_ratio') or 0
    vol      = f"{vol_val:.2f}x" + (' ✅' if vol_val > 1.2 else '')
    bb_state = ('above upper ✅' if calc_row.get('above_bb_upper') == 1
                else 'under lower ✅' if calc_row.get('under_bb_lower') == 1
                else 'neutral')

    lines = [
        '─' * 34,
        '📡 **HOURLY STATUS**',
        f"🕐 Time        : {current_time}",
        f"💲 Price       : ${calc_row['close']:,.0f}",
        f"📊 EMA200={ema200}  Vol={vol}  BB={bb_state}",
        f"💼 Capital     : ${capital:,.2f}",
    ]
    if wallet_balance is not None:
        lines.append(f"🏧 Binance Bal  : ${wallet_balance:,.2f}")
    lines += [
        f"📈 Peak        : ${peak:,.2f}  (−{dd_pct:.2f}%)",
        f"🏦 Margin      : ${margin_total:,.2f}",
        f"🔄 Open        : {open_ids}",
    ]
    _send(webhook, '\n'.join(lines))


def opened(webhook: str, pos: dict, capital: float):
    sl_dist = pos['atr'] * pos['sl_atr']
    tp_dist = abs(pos['tp'] - pos['entry_price'])
    sl_pct  = sl_dist / pos['entry_price'] * 100
    tp_pct  = tp_dist / pos['entry_price'] * 100
    emoji   = '📈' if pos['side'] == 'LONG' else '📉'

    _send(webhook, '\n'.join([
        '*' * 34,
        f"{emoji} **{pos['side']} #{int(pos['id'])}** ({pos['setup']})",
        f"Time   : {pos['entry_time']}",
        f"Entry  : ${pos['entry_price']:,.0f}",
        f"SL     : ${pos['sl']:,.0f}  (−{sl_pct:.2f}%)",
        f"TP     : ${pos['tp']:,.0f}  (+{tp_pct:.2f}%)",
        f"Risk   : ${pos['risk_usd']:.2f}  |  Margin: ${pos['margin']:.2f}",
        f"Capital: ${capital:,.2f}",
    ]))
