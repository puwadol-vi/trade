import os
from pathlib import Path
from dotenv import load_dotenv

# ── Trading constants (not secret — edit here, not in .env) ───────────────────
LEVERAGE     = 100
PERCENT_RISK = 0.03
FEE_RATE     = 0.0005
SLIPPAGE     = 0.0003

# ── Live target (edit to switch coin / demo mode) ──────────────────────────────
SYMBOL     = 'BTC/USDT:USDT'
PUB_SYMBOL = 'BTC/USDT'
COIN       = 'btc'
DEMO       = True


def load() -> dict:
    """Load secrets from .env, merge with constants. Returns config dict."""
    env_path = Path(__file__).parent.parent / '.env'
    load_dotenv(env_path)

    return {
        # Secrets (from .env)
        'api_key':    os.environ['BINANCE_API_KEY'],
        'api_secret': os.environ['BINANCE_API_SECRET'],
        'webhook':    os.getenv('DISCORD_WEBHOOK', ''),

        # Trading target (from constants above)
        'symbol':     SYMBOL,
        'pub_symbol': PUB_SYMBOL,
        'coin':       COIN,
        'demo':       DEMO,

        # Trading constants
        'leverage':     LEVERAGE,
        'percent_risk': PERCENT_RISK,
        'fee_rate':     FEE_RATE,
        'slippage':     SLIPPAGE,
    }
