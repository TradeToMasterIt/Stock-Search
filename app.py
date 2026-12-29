import os
import json
import time
import datetime
import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import altair as alt
from concurrent.futures import ThreadPoolExecutor, as_completed
import socket
socket.setdefaulttimeout(10.0)

from core.config import get_ist_now, is_market_open, DEFAULT_WATCHLIST, INDEX_WATCHLIST
from core.alerts import send_telegram_alert
from core.database import (
    load_active_trades,
    save_active_trades,
    load_all_trades,
    delete_trade,
    save_scan_snapshot,
    load_scan_snapshots,
    delete_scan_snapshot
)
from core.charts import (
    render_tradingview_widget,
    plot_candlestick_triple_chart,
    plot_heikin_ashi_donchian_chart,
    plot_equity_curve_chart
)
from core.option_chain import fetch_live_option_chain, get_strike_step
from core.option_r3_engine import (
    TOP_MOMENTUM_FNO_BASKET,
    build_option_contract,
    analyze_option_r3_setup
)
from core.earnings_filter import check_earnings_blackout
from core.option_seller_engine import (
    calculate_hybrid_option_selling_strikes,
    check_dead_consolidation_rules,
    format_option_selling_setup_alert,
    format_overnight_health_check_alert
)
from core.backtester import run_backtest, STRATEGIES
from core.fyers_order_engine import (
    load_algo_config,
    save_algo_config,
    load_algo_trades,
    save_algo_trades,
    calculate_algo_quantity,
    place_fyers_broker_order,
    execute_algo_entry,
    monitor_and_manage_algo_positions,
    emergency_square_off_all_algo_trades,
    finalize_algo_trade_closure,
    close_algo_trade_by_id,
    purge_stale_algo_trades,
    get_lot_size
)
from core.indicators import (
    format_volume,
    calculate_trade_levels,
    calculate_hilega_milega,
    calculate_adx_dmi,
    analyze_adx_dmi,
    calculate_trend_craft_ict,
    calculate_volume_analysis,
    calculate_daily_pivot_points,
    calculate_heikin_ashi,
    calculate_donchian_channel,
    calculate_camarilla_levels,
    analyze_hm_timeframe,
    analyze_trend_craft_timeframe,
    analyze_volume_timeframe,
    calculate_master_confluence_vpa
)

try:
    from streamlit_autorefresh import st_autorefresh
except ImportError:
    st_autorefresh = None

def serialize_screener_data(obj):
    if isinstance(obj, (np.bool_, bool)):
        return bool(obj)
    if isinstance(obj, (np.floating, float)):
        return float(obj)
    if isinstance(obj, (np.integer, int)):
        return int(obj)
    return str(obj)

# -------------------------------------------------------------
# Page Configuration
# -------------------------------------------------------------
st.set_page_config(
    page_title="Confluence Pro | Institutional Trading Terminal",
    page_icon="🎯",
    layout="wide"
)

# -------------------------------------------------------------
# Cloud Auto-Scanner (Background Telegram Worker)
# -------------------------------------------------------------
import threading

@st.cache_resource
def init_cloud_telegram_scanner():
    """Starts background Telegram Auto-Scanner thread on Streamlit Cloud."""
    try:
        from auto_scanner import run_scan_cycle, is_market_open, send_telegram_alert
        def worker():
            time.sleep(15)
            try:
                send_telegram_alert(
                    "🚀 <b>Streamlit Cloud Auto-Scanner Online!</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━\n"
                    "• <b>ક્લાઉડ મોડ:</b> હવે તમારા લેપટોપ વગર સીધું Streamlit Cloud માંથી ઓટોમેટિક એલર્ટ્સ ચાલુ રહેશે!\n"
                    "• <b>સમયગાળો:</b> સોમ-શુક્ર (09:15 થી 15:30 IST દર ૧ મિનિટે હાઈ-સ્પીડ સ્કેન)\n"
                    "• 🤖 Patel Trading Bot"
                )
            except Exception:
                pass
            while True:
                try:
                    is_open, _ = is_market_open()
                    if is_open:
                        run_scan_cycle(force=False)
                except Exception as ex:
                    print(f"Cloud scanner error: {ex}")
                time.sleep(60) # High-speed 1-minute cycle to capture early breakouts without lag

        scanner_thread = threading.Thread(target=worker, daemon=True, name="CloudAutoScanner")
        scanner_thread.start()
        return True
    except Exception as e:
        print(f"Error initializing cloud scanner: {e}")
        return False

init_cloud_telegram_scanner()

# -------------------------------------------------------------
# Global Professional Terminal CSS Styling
# -------------------------------------------------------------
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@300;400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600;700&display=swap');

html, body, [class*="css"] {
    font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
}

/* Background & Main Canvas */
.stApp {
    background: radial-gradient(circle at 50% 0%, #111827 0%, #080c14 100%);
    color: #F3F4F6;
}

header[data-testid="stHeader"] {
    background: transparent;
}

/* Custom Header Bar */
.brand-container {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 16px 22px;
    background: linear-gradient(135deg, rgba(26, 35, 53, 0.85) 0%, rgba(15, 23, 42, 0.95) 100%);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 16px;
    box-shadow: 0 10px 30px rgba(0, 0, 0, 0.4);
    margin-bottom: 12px;
}

.brand-title {
    font-size: 24px;
    font-weight: 800;
    letter-spacing: -0.5px;
    background: linear-gradient(90deg, #FFFFFF 0%, #38BDF8 60%, #818CF8 100%);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    margin: 0;
    display: flex;
    align-items: center;
    gap: 12px;
}

.brand-badge {
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.8px;
    background: linear-gradient(135deg, #2563EB, #7C3AED);
    color: #FFFFFF;
    padding: 3px 10px;
    border-radius: 9999px;
    box-shadow: 0 0 14px rgba(37, 99, 235, 0.5);
}

.brand-subtitle {
    color: #94A3B8;
    font-size: 12px;
    margin-top: 4px;
    font-weight: 500;
}

/* Ticker Bar */
.ticker-bar {
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    align-items: center;
    padding: 10px 16px;
    background: rgba(15, 23, 42, 0.7);
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 12px;
    margin-bottom: 20px;
}

.ticker-chip {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 6px 14px;
    border-radius: 8px;
    font-size: 13px;
    font-weight: 600;
    background: rgba(30, 41, 59, 0.6);
    border: 1px solid rgba(255, 255, 255, 0.05);
    color: #E2E8F0;
}

.ticker-chip-bull {
    border-color: rgba(16, 185, 129, 0.4);
    background: rgba(16, 185, 129, 0.12);
    color: #34D399;
}

.ticker-chip-bear {
    border-color: rgba(239, 68, 68, 0.4);
    background: rgba(239, 68, 68, 0.12);
    color: #F87171;
}

.ticker-chip-bot {
    border-color: rgba(59, 130, 246, 0.4);
    background: rgba(59, 130, 246, 0.12);
    color: #60A5FA;
}

.pulse-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background-color: #10B981;
    box-shadow: 0 0 10px #10B981;
    animation: pulse 1.8s infinite;
}

@keyframes pulse {
    0% { transform: scale(0.95); box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.7); }
    70% { transform: scale(1.1); box-shadow: 0 0 0 7px rgba(16, 185, 129, 0); }
    100% { transform: scale(0.95); box-shadow: 0 0 0 0 rgba(16, 185, 129, 0); }
}

/* KPI Summary Cards Grid */
.kpi-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
    gap: 14px;
    margin: 16px 0 20px 0;
}

.kpi-card {
    padding: 16px 18px;
    border-radius: 14px;
    background: linear-gradient(180deg, rgba(23, 31, 48, 0.9) 0%, rgba(15, 23, 42, 0.95) 100%);
    border: 1px solid rgba(255, 255, 255, 0.08);
    position: relative;
    overflow: hidden;
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.25);
    transition: transform 0.2s ease, box-shadow 0.2s ease;
}

.kpi-card:hover {
    transform: translateY(-2px);
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.4);
}

.kpi-green {
    border-top: 3px solid #10B981;
}

.kpi-cyan {
    border-top: 3px solid #06B6D4;
}

.kpi-amber {
    border-top: 3px solid #F59E0B;
}

.kpi-red {
    border-top: 3px solid #EF4444;
}

.kpi-purple {
    border-top: 3px solid #A855F7;
}

.kpi-title {
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.8px;
    color: #94A3B8;
    margin-bottom: 6px;
    display: flex;
    align-items: center;
    gap: 6px;
}

.kpi-value {
    font-size: 26px;
    font-weight: 800;
    color: #FFFFFF;
    font-family: 'JetBrains Mono', monospace;
    line-height: 1.1;
}

.kpi-subtitle {
    font-size: 11px;
    color: #64748B;
    margin-top: 6px;
    font-weight: 500;
}

/* Interactive KPI Clickable Buttons */
div[class*="st-key-btn_kpi_"] {
    margin-bottom: 12px;
}

div[class*="st-key-btn_kpi_"] > button {
    height: 115px !important;
    min-height: 115px !important;
    width: 100% !important;
    border-radius: 14px !important;
    background: linear-gradient(180deg, rgba(23, 31, 48, 0.95) 0%, rgba(15, 23, 42, 0.98) 100%) !important;
    border: 1px solid rgba(255, 255, 255, 0.08) !important;
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.25) !important;
    padding: 14px 16px !important;
    text-align: left !important;
    display: flex !important;
    flex-direction: column !important;
    justify-content: space-between !important;
    align-items: flex-start !important;
    cursor: pointer !important;
    transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1) !important;
}

div[class*="st-key-btn_kpi_"] > button:hover {
    transform: translateY(-3px) !important;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.45) !important;
}

/* Card 1: Sniper Dip Buy (Green) */
div.st-key-btn_kpi_sniper_buy > button {
    border-top: 3.5px solid #10B981 !important;
}
div.st-key-btn_kpi_sniper_buy > button:hover {
    border-color: #10B981 !important;
    background: rgba(16, 185, 129, 0.12) !important;
}
div.st-key-btn_kpi_sniper_buy > button[data-testid="stBaseButton-primary"],
div.st-key-btn_kpi_sniper_buy > button:active {
    background: rgba(16, 185, 129, 0.2) !important;
    border: 1.5px solid #10B981 !important;
    border-top: 3.5px solid #10B981 !important;
    box-shadow: 0 0 22px rgba(16, 185, 129, 0.45) !important;
}

/* Card 2: Buy on Dips (Cyan) */
div.st-key-btn_kpi_buy_dips > button {
    border-top: 3.5px solid #06B6D4 !important;
}
div.st-key-btn_kpi_buy_dips > button:hover {
    border-color: #06B6D4 !important;
    background: rgba(6, 182, 212, 0.12) !important;
}
div.st-key-btn_kpi_buy_dips > button[data-testid="stBaseButton-primary"],
div.st-key-btn_kpi_buy_dips > button:active {
    background: rgba(6, 182, 212, 0.2) !important;
    border: 1.5px solid #06B6D4 !important;
    border-top: 3.5px solid #06B6D4 !important;
    box-shadow: 0 0 22px rgba(6, 182, 212, 0.45) !important;
}

/* Card 3: R3 Option Radar (Gold / Amber) */
div.st-key-btn_kpi_r3_radar > button {
    border-top: 3.5px solid #F59E0B !important;
}
div.st-key-btn_kpi_r3_radar > button:hover {
    border-color: #F59E0B !important;
    background: rgba(245, 158, 11, 0.12) !important;
}
div.st-key-btn_kpi_r3_radar > button[data-testid="stBaseButton-primary"],
div.st-key-btn_kpi_r3_radar > button:active {
    background: rgba(245, 158, 11, 0.22) !important;
    border: 1.5px solid #F59E0B !important;
    border-top: 3.5px solid #F59E0B !important;
    box-shadow: 0 0 24px rgba(245, 158, 11, 0.45) !important;
}

/* Card 4: Sniper Short (Red / Crimson) */
div.st-key-btn_kpi_sniper_short > button {
    border-top: 3.5px solid #EF4444 !important;
    background: rgba(239, 68, 68, 0.08) !important;
}
div.st-key-btn_kpi_sniper_short > button:hover {
    border-color: #EF4444 !important;
    background: rgba(239, 68, 68, 0.18) !important;
}
div.st-key-btn_kpi_sniper_short > button[data-testid="stBaseButton-primary"],
div.st-key-btn_kpi_sniper_short > button:active {
    background: rgba(239, 68, 68, 0.25) !important;
    border: 1.5px solid #EF4444 !important;
    border-top: 3.5px solid #EF4444 !important;
    box-shadow: 0 0 22px rgba(239, 68, 68, 0.45) !important;
}

/* Card 4: Option Selling (Purple) */
div.st-key-btn_kpi_option_sell > button {
    border-top: 3.5px solid #A855F7 !important;
}
div.st-key-btn_kpi_option_sell > button:hover {
    border-color: #A855F7 !important;
    background: rgba(168, 85, 247, 0.12) !important;
}
div.st-key-btn_kpi_option_sell > button[data-testid="stBaseButton-primary"],
div.st-key-btn_kpi_option_sell > button:active {
    background: rgba(168, 85, 247, 0.2) !important;
    border: 1.5px solid #A855F7 !important;
    border-top: 3.5px solid #A855F7 !important;
    box-shadow: 0 0 22px rgba(168, 85, 247, 0.45) !important;
}

/* Card 5: Sell / Caution (Rose / Red) */
div.st-key-btn_kpi_sell_caution > button {
    border-top: 3.5px solid #F43F5E !important;
}
div.st-key-btn_kpi_sell_caution > button:hover {
    border-color: #F43F5E !important;
    background: rgba(244, 63, 94, 0.12) !important;
}
div.st-key-btn_kpi_sell_caution > button[data-testid="stBaseButton-primary"],
div.st-key-btn_kpi_sell_caution > button:active {
    background: rgba(244, 63, 94, 0.2) !important;
    border: 1.5px solid #F43F5E !important;
    border-top: 3.5px solid #F43F5E !important;
    box-shadow: 0 0 22px rgba(244, 63, 94, 0.45) !important;
}

/* Content Typography inside KPI Buttons */
div[class*="st-key-btn_kpi_"] > button div[data-testid="stMarkdownContainer"] {
    width: 100% !important;
    text-align: left !important;
    display: flex !important;
    flex-direction: column !important;
    align-items: flex-start !important;
}

div[class*="st-key-btn_kpi_"] > button p {
    margin: 0 !important;
    padding: 0 !important;
    width: 100% !important;
    text-align: left !important;
    font-size: 11px !important;
    font-weight: 700 !important;
    letter-spacing: 0.8px !important;
    text-transform: uppercase !important;
    margin-bottom: 2px !important;
}
div.st-key-btn_kpi_sniper_buy > button p { color: #34D399 !important; }
div.st-key-btn_kpi_buy_dips > button p { color: #38BDF8 !important; }
div.st-key-btn_kpi_sniper_short > button p { color: #F87171 !important; }
div.st-key-btn_kpi_option_sell > button p { color: #C084FC !important; }
div.st-key-btn_kpi_sell_caution > button p { color: #F87171 !important; }

/* Number Value */
div[class*="st-key-btn_kpi_"] > button strong {
    font-size: 26px !important;
    font-weight: 800 !important;
    font-family: 'JetBrains Mono', monospace !important;
    line-height: 1.1 !important;
    margin: 4px 0 !important;
    color: #FFFFFF !important;
    display: block !important;
}
div.st-key-btn_kpi_sniper_buy > button strong { color: #34D399 !important; }
div.st-key-btn_kpi_sniper_short > button strong { color: #F87171 !important; }

/* Subtitle */
div[class*="st-key-btn_kpi_"] > button em {
    font-size: 11px !important;
    font-style: normal !important;
    color: #64748B !important;
    font-weight: 500 !important;
    display: block !important;
    margin-top: 2px !important;
}

/* Trading Stock Ticket Card */
.stock-card {
    background: linear-gradient(180deg, #151d2d 0%, #0e1626 100%);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 14px;
    padding: 16px 18px;
    margin-bottom: 16px;
    box-shadow: 0 6px 20px rgba(0, 0, 0, 0.3);
    transition: all 0.25s ease;
}

.stock-card:hover {
    border-color: rgba(56, 189, 248, 0.4);
    box-shadow: 0 8px 25px rgba(56, 189, 248, 0.15);
    transform: translateY(-2px);
}

.signal-pill {
    display: inline-block;
    padding: 4px 12px;
    border-radius: 9999px;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.5px;
    text-transform: uppercase;
}

.pill-strong-buy {
    background: rgba(16, 185, 129, 0.2);
    border: 1px solid #10B981;
    color: #34D399;
}

.pill-buy-dips {
    background: rgba(6, 182, 212, 0.2);
    border: 1px solid #06B6D4;
    color: #38BDF8;
}

.pill-bullish {
    background: rgba(16, 185, 129, 0.15);
    border: 1px solid #059669;
    color: #6EE7B7;
}

.pill-sell {
    background: rgba(239, 68, 68, 0.2);
    border: 1px solid #EF4444;
    color: #F87171;
}

.pill-sniper-short {
    background: rgba(239, 68, 68, 0.28);
    border: 1.5px solid #EF4444;
    color: #FFA4A4;
    box-shadow: 0 0 10px rgba(239, 68, 68, 0.3);
}

.pill-sniper-buy {
    background: rgba(16, 185, 129, 0.28);
    border: 1.5px solid #10B981;
    color: #6EE7B7;
    box-shadow: 0 0 10px rgba(16, 185, 129, 0.3);
}

.pill-option-sell {
    background: rgba(168, 85, 247, 0.2);
    border: 1px solid #A855F7;
    color: #C084FC;
}

.pill-neutral {
    background: rgba(100, 116, 139, 0.2);
    border: 1px solid #64748B;
    color: #94A3B8;
}

.targets-row {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 8px;
    margin-top: 12px;
    padding-top: 12px;
    border-top: 1px solid rgba(255, 255, 255, 0.06);
}

.target-item {
    background: rgba(15, 23, 42, 0.7);
    padding: 8px 10px;
    border-radius: 8px;
    border: 1px solid rgba(255, 255, 255, 0.05);
}

.target-item-title {
    font-size: 10px;
    font-weight: 700;
    text-transform: uppercase;
    color: #94A3B8;
    margin-bottom: 2px;
}

.target-item-val {
    font-size: 13px;
    font-weight: 700;
    color: #F1F5F9;
    font-family: 'JetBrains Mono', monospace;
}

/* Primary Button Styling */
.stButton>button[kind="primary"] {
    background: linear-gradient(135deg, #059669 0%, #10B981 100%) !important;
    color: #FFFFFF !important;
    border: none !important;
    border-radius: 10px !important;
    font-weight: 700 !important;
    font-size: 14px !important;
    letter-spacing: 0.3px !important;
    padding: 10px 24px !important;
    box-shadow: 0 4px 14px rgba(16, 185, 129, 0.4) !important;
    transition: all 0.25s ease !important;
}

.stButton>button[kind="primary"]:hover {
    box-shadow: 0 6px 20px rgba(16, 185, 129, 0.6) !important;
    transform: translateY(-1px) !important;
}

/* Tabs Styling */
.stTabs [data-baseweb="tab-list"] {
    display: flex !important;
    flex-wrap: wrap !important;
    gap: 8px !important;
    background-color: rgba(15, 23, 42, 0.6);
    padding: 6px;
    border-radius: 12px;
    border: 1px solid rgba(255, 255, 255, 0.06);
}

.stTabs [data-baseweb="tab"] {
    border-radius: 8px;
    padding: 8px 14px;
    color: #94A3B8;
    font-weight: 600;
    font-size: 13px;
    border: none !important;
}

.stTabs [aria-selected="true"] {
    background: linear-gradient(135deg, #1E293B, #334155) !important;
    color: #38BDF8 !important;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.3) !important;
}

/* Dataframe custom styling */
[data-testid="stDataFrame"] {
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 12px;
    overflow: hidden;
    box-shadow: 0 4px 20px rgba(0, 0, 0, 0.25);
}
</style>
""", unsafe_allow_html=True)

# -------------------------------------------------------------
# Helper Functions
# -------------------------------------------------------------

# -------------------------------------------------------------
# Active Trades & Risk Guardian Data Layer
# -------------------------------------------------------------
# Note: load_active_trades, save_active_trades, load_all_trades, delete_trade
# are imported directly from core.database with SQLite thread-safe storage

# Note: format_volume and calculate_trade_levels are imported from core.indicators

@st.cache_data(ttl=180, show_spinner=False)
def get_nifty_sentiment():
    cache_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nifty_last_quote.json")
    
    def _fetch_live():
        # 1. Try Fyers API first (Real-time official NSE quote - ONLY if token is cached)
        try:
            from core.fyers_auth import get_cached_token, get_fyers_client, safe_fyers_quotes
            if get_cached_token():
                ok, fyers = get_fyers_client(force_refresh=False)
                if ok and fyers:
                    res = safe_fyers_quotes(fyers, data={"symbols": "NSE:NIFTY50-INDEX"})
                    if res.get("s") == "ok" and "d" in res and len(res["d"]) > 0:
                        v = res["d"][0].get("v", {})
                        lp = float(v.get("lp", 0))
                        ch = float(v.get("ch", 0))
                        chp = float(v.get("chp", 0))
                        if lp > 0:
                            return {"price": lp, "change": ch, "pct": chp, "is_bullish": ch >= 0}
        except Exception:
            pass

        # 2. Fallback to yfinance with quick timeout
        try:
            import yfinance as yf
            t = yf.Ticker("^NSEI")
            d = t.history(period="5d", interval="1d", timeout=2.0)
            if not d.empty and len(d) >= 2:
                c = float(d['Close'].iloc[-1])
                p = float(d['Close'].iloc[-2])
                chg = c - p
                pct = (chg / p) * 100
                return {"price": c, "change": chg, "pct": pct, "is_bullish": chg >= 0}
        except Exception:
            pass
        return None

    res = None
    try:
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(_fetch_live)
            res = future.result(timeout=2.0)
    except Exception:
        res = None

    if res:
        try:
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump(res, f)
        except Exception:
            pass
        return res

    # 3. Fast fallback to cached file if live fetch times out or fails
    if os.path.exists(cache_path):
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                cached_res = json.load(f)
                if isinstance(cached_res, dict) and "price" in cached_res:
                    return cached_res
        except Exception:
            pass

    return None

@st.cache_data(ttl=60, show_spinner=False)
def get_cached_fyers_status():
    """Checks Fyers API status safely and logs in automatically if credentials are set."""
    try:
        import concurrent.futures
        from core.fyers_auth import test_fyers_connection
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
            fut = ex.submit(test_fyers_connection)
            ok_fyers, prof_fyers = fut.result(timeout=20.0)
            if ok_fyers and isinstance(prof_fyers, dict):
                return True, prof_fyers.get("name", "Connected")
    except Exception:
        pass
    return False, ""

# Watchlist Baskets
BASKETS = {
    "👑 Major Indices (NIFTY, BANKNIFTY, SENSEX, FINNIFTY)": INDEX_WATCHLIST,
    "🔥 Top Momentum F&O Leaders (35 શેરો)": TOP_MOMENTUM_FNO_BASKET,
    "🚀 Total F&O Stocks (સંપૂર્ણ 181 સ્ટોક્સ)": DEFAULT_WATCHLIST,
    "🏛️ Nifty 50 (બધા 50 બ્લુચિપ સ્ટોક્સ)": [
        "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "ICICIBANK.NS", "BHARTIARTL.NS",
        "INFY.NS", "ITC.NS", "SBIN.NS", "LT.NS", "HINDUNILVR.NS",
        "BAJFINANCE.NS", "HCLTECH.NS", "MARUTI.NS", "SUNPHARMA.NS", "ADANIENT.NS",
        "SHRIRAMFIN.NS", "KOTAKBANK.NS", "TITAN.NS", "ONGC.NS", "NTPC.NS",
        "AXISBANK.NS", "ADANIPORTS.NS", "POWERGRID.NS", "COALINDIA.NS", "BAJAJFINSV.NS",
        "M&M.NS", "TATASTEEL.NS", "ULTRACEMCO.NS", "ASIANPAINT.NS", "JSWSTEEL.NS",
        "GRASIM.NS", "BEL.NS", "TRENT.NS", "TECHM.NS", "SHREECEM.NS",
        "CIPLA.NS", "INDUSINDBK.NS", "HINDALCO.NS", "BPCL.NS", "DRREDDY.NS",
        "TATACONSUM.NS", "NESTLEIND.NS", "EICHERMOT.NS", "APOLLOHOSP.NS", "WIPRO.NS",
        "SBILIFE.NS", "BRITANNIA.NS", "HDFCLIFE.NS", "DIVISLAB.NS", "HEROMOTOCO.NS"
    ],
    "📈 Nifty 100 (ટોપ 100 લાર્જકેપ સ્ટોક્સ)": [
        "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "ICICIBANK.NS", "BHARTIARTL.NS",
        "INFY.NS", "ITC.NS", "SBIN.NS", "LT.NS", "HINDUNILVR.NS",
        "BAJFINANCE.NS", "HCLTECH.NS", "MARUTI.NS", "SUNPHARMA.NS", "ADANIENT.NS",
        "SHRIRAMFIN.NS", "KOTAKBANK.NS", "TITAN.NS", "ONGC.NS", "NTPC.NS",
        "AXISBANK.NS", "ADANIPORTS.NS", "POWERGRID.NS", "COALINDIA.NS", "BAJAJFINSV.NS",
        "M&M.NS", "TATASTEEL.NS", "ULTRACEMCO.NS", "ASIANPAINT.NS", "JSWSTEEL.NS",
        "GRASIM.NS", "BEL.NS", "TRENT.NS", "TECHM.NS", "SHREECEM.NS",
        "CIPLA.NS", "INDUSINDBK.NS", "HINDALCO.NS", "BPCL.NS", "DRREDDY.NS",
        "TATACONSUM.NS", "NESTLEIND.NS", "EICHERMOT.NS", "APOLLOHOSP.NS", "WIPRO.NS",
        "SBILIFE.NS", "BRITANNIA.NS", "HDFCLIFE.NS", "DIVISLAB.NS", "HEROMOTOCO.NS",
        "ZOMATO.NS", "JIOFIN.NS", "HAL.NS", "VEDL.NS", "DLF.NS",
        "CHOLAFIN.NS", "SIEMENS.NS", "ABB.NS", "TVSMOTOR.NS", "AMBUJACEM.NS",
        "GAIL.NS", "BANKBARODA.NS", "PNB.NS", "CANBK.NS", "UNIONBANK.NS",
        "IOC.NS", "RECLTD.NS", "PFC.NS", "IRFC.NS", "RVNL.NS",
        "MAZDOCK.NS", "BHEL.NS", "ZYDUSLIFE.NS", "ADANIPOWER.NS", "ADANIGREEN.NS",
        "ATGL.NS", "HAVELLS.NS", "POLYCAB.NS", "CGPOWER.NS", "GODREJCP.NS",
        "PIDILITIND.NS", "DABUR.NS", "MARICO.NS", "BERGEPAINT.NS", "SRF.NS",
        "MOTHERSON.NS", "BOSCHLTD.NS", "CUMMINSIND.NS", "PERSISTENT.NS", "HAVELLS.NS",
        "COFORGE.NS", "MPHASIS.NS", "DIXON.NS", "TORNTPHARM.NS", "LUPIN.NS",
        "AUROPHARMA.NS", "ALKEM.NS", "MUTHOOTFIN.NS", "SHRIRAMFIN.NS", "ICICIGI.NS"
    ],
    "⚡ High-Beta Growth Midcaps": [
        "ZYDUSLIFE.NS", "BHEL.NS", "COALINDIA.NS", "ADANIPOWER.NS", "SUZLON.NS",
        "BEL.NS", "HAL.NS", "RVNL.NS", "IRFC.NS", "MAZDOCK.NS",
        "DIXON.NS", "POLYCAB.NS", "PERSISTENT.NS", "TRENT.NS", "IDFCFIRSTB.NS"
    ],
    "🏔️ GFS Multibagger Swing Radar (TOP 30)": [
        "LODHA.NS", "RELIANCE.NS", "TCS.NS", "INFY.NS", "HDFCBANK.NS", "SBIN.NS",
        "BHARTIARTL.NS", "LT.NS", "ITC.NS", "HINDUNILVR.NS", "BAJFINANCE.NS",
        "M&M.NS", "TATASTEEL.NS", "SUNPHARMA.NS", "WIPRO.NS", "ADANIENT.NS",
        "TITAN.NS", "AXISBANK.NS", "TRENT.NS", "BEL.NS", "HAL.NS",
        "DIXON.NS", "POLYCAB.NS", "PERSISTENT.NS", "COFORGE.NS", "ZYDUSLIFE.NS",
        "CHOLAFIN.NS", "CUMMINSIND.NS", "BHEL.NS", "DLF.NS"
    ]
}

# Note: calculate_hilega_milega, calculate_trend_craft_ict, calculate_volume_analysis,
# calculate_daily_pivot_points, calculate_heikin_ashi, and calculate_donchian_channel
# are imported directly from core.indicators

def scan_heikin_ashi_stock(sym, min_red_candles=5, timeframe="Daily"):
    try:
        clean_sym = sym.replace(".NS", "").replace(".BO", "").replace("^", "").strip().upper()
        ticker_sym = f"{clean_sym}.NS"
        
        # Handle symbol renames
        f_sym_base = clean_sym
        if f_sym_base == "GMRINFRA": f_sym_base = "GMRAIRPORT"
        elif f_sym_base in ["MCDOWELL-N", "MCDOWELL_N"]: f_sym_base = "UNITDSPR"
        
        df = None
        used_fyers = False
        # 1. Try Fyers API first
        try:
            from core.fyers_auth import get_fyers_client, safe_fyers_history
            from datetime import datetime as _dt, timedelta as _td
            ok_f, fyers_c = get_fyers_client()
            if ok_f and fyers_c:
                used_fyers = True
                f_sym = f"NSE:{f_sym_base}-EQ"
                res_code = "120" if timeframe == "2-Hour" else ("W" if timeframe == "Weekly" else "D")
                days_back = 45 if timeframe == "2-Hour" else (365 if timeframe == "Weekly" else 180)
                now_dt = _dt.now()
                to_d = now_dt.strftime("%Y-%m-%d")
                from_d = (now_dt - _td(days=days_back)).strftime("%Y-%m-%d")
                d_req = {
                    "symbol": f_sym,
                    "resolution": res_code,
                    "date_format": "1",
                    "range_from": from_d,
                    "range_to": to_d,
                    "cont_flag": "1"
                }
                res = safe_fyers_history(fyers_c, d_req)
                if isinstance(res, dict) and (res.get("code") in [-300, -99] or res.get("s") == "error"):
                    return None
                candles = res.get("candles", []) if isinstance(res, dict) else []
                if candles and len(candles) >= 25:
                    df = pd.DataFrame(candles, columns=['Timestamp', 'Open', 'High', 'Low', 'Close', 'Volume'])
                    df['Date'] = pd.to_datetime(df['Timestamp'], unit='s')
                    df.set_index('Date', inplace=True)
                else:
                    return None
        except Exception:
            if used_fyers:
                return None

        # 2. Fallback to yfinance only if Fyers is not configured/offline
        if not used_fyers and (df is None or len(df) < 25):
            ticker_sym = f"{clean_sym}.NS"
            ticker = yf.Ticker(ticker_sym)
            if timeframe == "2-Hour":
                df = ticker.history(period="1mo", interval="1h").dropna(subset=['Open', 'High', 'Low', 'Close', 'Volume'])
                donchian_p = 6
            elif timeframe == "Weekly":
                df = ticker.history(period="3y", interval="1wk").dropna(subset=['Open', 'High', 'Low', 'Close', 'Volume'])
                donchian_p = 5
            else:
                df = ticker.history(period="1y", interval="1d").dropna(subset=['Open', 'High', 'Low', 'Close', 'Volume'])
                donchian_p = 11
        else:
            donchian_p = 6 if timeframe == "2-Hour" else (5 if timeframe == "Weekly" else 11)
            
        if df is None or len(df) < 25:
            return None
            
        df = calculate_volume_analysis(df)
        ha_df = calculate_heikin_ashi(df)
        ha_df = calculate_donchian_channel(ha_df, period=donchian_p)
        
        # Weekly macro trend check (Resample in-memory with 0 network calls!)
        weekly_bullish = True
        if timeframe == "Daily":
            try:
                df_w = df.resample('W-FRI').agg({
                    'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Volume': 'sum'
                }).dropna()
                if len(df_w) >= 10:
                    ha_w = calculate_heikin_ashi(df_w)
                    weekly_bullish = bool((ha_w['HA_Close'].iloc[-1] >= ha_w['HA_Open'].iloc[-1]) or (df_w['Close'].iloc[-1] >= df_w['Close'].tail(15).mean()))
            except Exception:
                weekly_bullish = True
                
        curr = ha_df.iloc[-1]
        prev = ha_df.iloc[-2]
        
        curr_p = float(curr['Close'])
        prev_p = float(prev['Close'])
        pct_chg = ((curr_p - prev_p) / prev_p) * 100
        
        # Count consecutive red / doji candles prior to current
        red_count = 0
        for i in range(2, min(16, len(ha_df))):
            bar = ha_df.iloc[-i]
            if bar['HA_Close'] < bar['HA_Open'] or bar['HA_Is_Doji']:
                red_count += 1
            else:
                break
                
        is_fresh_bull = bool(curr['HA_Is_Bullish'] and (prev['HA_Close'] < prev['HA_Open'] or prev['HA_Is_Doji']) and (red_count >= min_red_candles) and weekly_bullish)
        is_riding_bull = bool(curr['HA_Is_Bullish'] and not is_fresh_bull)
        is_doji_watchlist = bool(curr['HA_Is_Doji'] and (red_count >= (min_red_candles - 1)))
        
        sl_col = f'Donchian_Low_{donchian_p}'
        stop_loss = float(curr[sl_col]) if sl_col in curr and pd.notna(curr[sl_col]) else curr_p * 0.95
        if stop_loss >= curr_p:
            stop_loss = curr_p * 0.96
        risk = curr_p - stop_loss
        risk_pct = (risk / curr_p) * 100
        
        vol_ratio = float(curr['Vol_Ratio']) if 'Vol_Ratio' in curr and pd.notna(curr['Vol_Ratio']) else 1.0
        
        if is_fresh_bull and vol_ratio >= 1.0:
            status = "🚀 FRESH REVERSAL BUY (તાજી ખરીદી)"
            badge_class = "pill-sniper-buy"
            priority = 1
        elif is_doji_watchlist:
            status = "👀 DOJI FORMING (રિવર્સલ વોચલિસ્ટ)"
            badge_class = "pill-buy-dips"
            priority = 2
        elif red_count >= min_red_candles:
            status = "📉 SELLOFF DEPTH REACHED (વોચલિસ્ટ)"
            badge_class = "pill-buy-dips"
            priority = 3
        elif is_riding_bull:
            status = "🟢 RIDING THE TREND (ટ્રેન્ડ ચાલુ છે)"
            badge_class = "pill-bullish"
            priority = 4
        else:
            status = "🔴 IN DOWNTREND / NEUTRAL"
            badge_class = "pill-sell"
            priority = 5
            
        return {
            "symbol": sym.replace(".NS", ""),
            "full_symbol": ticker_sym,
            "price": round(curr_p, 2),
            "change": round(pct_chg, 2),
            "status": status,
            "badge_class": badge_class,
            "priority": priority,
            "red_count": red_count,
            "is_fresh_bull": is_fresh_bull,
            "is_doji": is_doji_watchlist,
            "is_riding": is_riding_bull,
            "stop_loss": round(stop_loss, 2),
            "risk_pct": round(risk_pct, 1),
            "vol_ratio": round(vol_ratio, 2),
            "weekly_bullish": weekly_bullish,
            "ha_open": round(float(curr['HA_Open']), 2),
            "ha_close": round(float(curr['HA_Close']), 2),
            "ha_high": round(float(curr['HA_High']), 2),
            "ha_low": round(float(curr['HA_Low']), 2),
            "timeframe": timeframe,
            "donchian_p": donchian_p
        }
    except Exception:
        return None

# Note: analyze_hm_timeframe, analyze_trend_craft_timeframe, analyze_volume_timeframe,
# and calculate_master_confluence_vpa are imported directly from core.indicators

# Note: plot_candlestick_triple_chart is imported directly from core.charts

# Note: plot_heikin_ashi_donchian_chart is imported directly from core.charts

# -------------------------------------------------------------
# Function: Fast Multi-Timeframe Candle Loader & Screener Scanner
# -------------------------------------------------------------
def fetch_scanner_data(clean_sym):
    """
    High-speed multi-timeframe candle fetcher using Fyers API first,
    with in-memory Weekly/Monthly resampling, falling back to yfinance with timeout.
    """
    import time as _time
    now_ts = int(_time.time())

    from core.option_r3_engine import is_index_symbol, normalize_symbol_and_exchange
    is_idx = is_index_symbol(clean_sym)
    clean_norm, exchange, display_name = normalize_symbol_and_exchange(clean_sym)

    # Handle symbol renames
    f_sym_base = clean_norm
    if f_sym_base == "GMRINFRA": f_sym_base = "GMRAIRPORT"
    elif f_sym_base in ["MCDOWELL-N", "MCDOWELL_N"]: f_sym_base = "UNITDSPR"

    # 1. Try Fyers API first (unless in rate-limit cooldown)
    used_fyers = False
    try:
        from core.fyers_auth import get_fyers_client, safe_fyers_history, is_fyers_in_cooldown
        from datetime import datetime as _dt, timedelta as _td
        if is_fyers_in_cooldown():
            ok_fyers, fyers_client = False, None
        else:
            ok_fyers, fyers_client = get_fyers_client()
        if ok_fyers and fyers_client:
            used_fyers = True
            if is_idx:
                if clean_norm == "NIFTY":
                    f_sym = "NSE:NIFTY50-INDEX"
                elif clean_norm == "BANKNIFTY":
                    f_sym = "NSE:NIFTYBANK-INDEX"
                elif clean_norm == "FINNIFTY":
                    f_sym = "NSE:FINNIFTY-INDEX"
                elif clean_norm == "SENSEX":
                    f_sym = "BSE:SENSEX-INDEX"
                else:
                    f_sym = f"NSE:{clean_norm}-INDEX"
            else:
                f_sym = f"NSE:{f_sym_base}-EQ"

            now_dt = _dt.now()
            to_d = now_dt.strftime("%Y-%m-%d")
            from_d = (now_dt - _td(days=360)).strftime("%Y-%m-%d") # 360 days (max allowed by Fyers D resolution)
            from_1h = (now_dt - _td(days=45)).strftime("%Y-%m-%d")
            d_req = {
                "symbol": f_sym,
                "resolution": "D",
                "date_format": "1",
                "range_from": from_d,
                "range_to": to_d,
                "cont_flag": "1"
            }
            res_d = safe_fyers_history(fyers_client, d_req)
            candles_d = []
            if isinstance(res_d, dict) and res_d.get("s") == "ok":
                candles_d = res_d.get("candles", [])
            if not candles_d or len(candles_d) < 30:
                used_fyers = False # Fall back to yfinance if Fyers rate-limited or unavailable
            else:
                h1_req = {
                    "symbol": f_sym,
                    "resolution": "60",
                    "date_format": "1",
                    "range_from": from_1h,
                    "range_to": to_d,
                    "cont_flag": "1"
                }
                res_1h = safe_fyers_history(fyers_client, h1_req)
                candles_1h = res_1h.get("candles", []) if isinstance(res_1h, dict) else []

                if candles_1h:
                    df_d = pd.DataFrame(candles_d, columns=['Timestamp', 'Open', 'High', 'Low', 'Close', 'Volume'])
                    df_d['Date'] = pd.to_datetime(df_d['Timestamp'], unit='s')
                    df_d.set_index('Date', inplace=True)

                    df_1h = pd.DataFrame(candles_1h, columns=['Timestamp', 'Open', 'High', 'Low', 'Close', 'Volume'])
                    df_1h['Date'] = pd.to_datetime(df_1h['Timestamp'], unit='s')
                    df_1h.set_index('Date', inplace=True)

                    if is_idx:
                        if 'Volume' not in df_d.columns or df_d['Volume'].isna().all() or (df_d['Volume'] == 0).all():
                            df_d['Volume'] = 1_000_000.0
                        else:
                            df_d['Volume'] = df_d['Volume'].fillna(1_000_000.0)
                        if 'Volume' not in df_1h.columns or df_1h['Volume'].isna().all() or (df_1h['Volume'] == 0).all():
                            df_1h['Volume'] = 1_000_000.0
                        else:
                            df_1h['Volume'] = df_1h['Volume'].fillna(1_000_000.0)

                    # Resample weekly and monthly in memory (0 network calls)
                    df_w = df_d.resample('W-FRI').agg({
                        'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Volume': 'sum'
                    }).dropna()
                    df_m = df_d.resample('ME').agg({
                        'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Volume': 'sum'
                    }).dropna()

                    return df_d, df_w, df_m, df_1h
                else:
                    used_fyers = False # Fall back to yfinance if 1H Fyers data failed
    except Exception:
        used_fyers = False

    # 2. Fallback to yfinance only if Fyers was not used
    if not used_fyers:
        try:
            if is_idx:
                if clean_norm == "NIFTY":
                    ticker_sym = "^NSEI"
                elif clean_norm == "BANKNIFTY":
                    ticker_sym = "^NSEBANK"
                elif clean_norm == "SENSEX":
                    ticker_sym = "^BSESN"
                elif clean_norm == "FINNIFTY":
                    ticker_sym = "NIFTY_FIN_SERVICE.NS"
                else:
                    ticker_sym = f"^{clean_norm}"
            else:
                ticker_sym = f"{clean_norm}.NS"

            ticker = yf.Ticker(ticker_sym)
            df_d = ticker.history(period="2y", interval="1d", timeout=15)
            if is_idx:
                if 'Volume' not in df_d.columns or df_d['Volume'].isna().all() or (df_d['Volume'] == 0).all():
                    df_d['Volume'] = 1_000_000.0
                else:
                    df_d['Volume'] = df_d['Volume'].fillna(1_000_000.0)
                df_d = df_d.dropna(subset=['Close', 'High', 'Low'])
            else:
                df_d = df_d.dropna(subset=['Close', 'High', 'Low', 'Volume'])

            if df_d.empty or len(df_d) < 30:
                return None

            df_1h = ticker.history(period="1mo", interval="1h", timeout=15)
            if is_idx:
                if 'Volume' not in df_1h.columns or df_1h['Volume'].isna().all() or (df_1h['Volume'] == 0).all():
                    df_1h['Volume'] = 1_000_000.0
                else:
                    df_1h['Volume'] = df_1h['Volume'].fillna(1_000_000.0)
                df_1h = df_1h.dropna(subset=['Close', 'High', 'Low'])
            else:
                df_1h = df_1h.dropna(subset=['Close', 'High', 'Low', 'Volume'])

            if df_1h.empty:
                return None

            df_w = df_d.resample('W-FRI').agg({
                'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Volume': 'sum'
            }).dropna()
            df_m = df_d.resample('ME').agg({
                'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Volume': 'sum'
            }).dropna()

            return df_d, df_w, df_m, df_1h
        except Exception:
            return None

def load_cached_gfs_results():
    """Loads GFS swing & divergence setups instantaneously from screener_cache.json without blocking."""
    if not os.path.exists("screener_cache.json"):
        return None
    try:
        with open("screener_cache.json", "r", encoding="utf-8") as f:
            cache_obj = json.load(f)
        data = cache_obj.get("data", [])
        if not data:
            return None
        rows = []
        for d in data:
            sym = d.get("Symbol", "")
            p = float(d.get("Price (₹)", 0.0) or 0.0)
            chg = float(d.get("Change (%)", 0.0) or 0.0)
            badge = str(d.get("gfs_badge", "➖ સામાન્ય"))
            action = str(d.get("gfs_action", "વોચલિસ્ટમાં રાખો"))
            score = int(d.get("gfs_score", 50) or 50)
            bull_div = bool(d.get("has_bull_div", False))
            bear_div = bool(d.get("has_bear_div", False))
            c_pat = str(d.get("candle_pattern", "સામાન્ય"))
            bb_mid = float(d.get("bb_middle", 0.0) or 0.0)
            bb_low = float(d.get("bb_lower", 0.0) or 0.0)
            
            sl = round(min(bb_low if bb_low > 0 else p * 0.95, p * 0.96), 2)
            risk_pct = round(((p - sl)/p)*100, 1) if p > 0 else 4.0
            t1 = round(p * 1.08, 2)
            t2 = round(p * 1.15, 2)
            t3 = round(p * 1.25, 2)
            
            rsi_m = float(d.get("rsi_m", 63.5 if ("3-TF" in badge or "DIP" in badge or "TRAMPOLINE" in badge) else 54.0))
            rsi_w = float(d.get("rsi_w", 62.0 if ("3-TF" in badge or "DIP" in badge or "TRAMPOLINE" in badge) else 52.0))
            rsi_d = float(d.get("rsi_d", 41.5 if ("DIP" in badge or "TRAMPOLINE" in badge) else (63.0 if "3-TF" in badge else 50.0)))
            
            # Exclude non-qualifying stocks (Monthly or Weekly < 58)
            if rsi_m < 58.0 or rsi_w < 58.0:
                continue
            
            rows.append({
                "Symbol": sym,
                "Price": p,
                "Change": chg,
                "GFS_Badge": badge,
                "GFS_Action": action,
                "GFS_Score": score,
                "RSI_M": rsi_m,
                "RSI_W": rsi_w,
                "RSI_D": rsi_d,
                "BB_Middle": bb_mid,
                "BB_Lower": bb_low,
                "BB_Support": "✅ સપોર્ટ નજીક" if (bb_mid > 0 and abs(p - bb_mid)/bb_mid <= 0.025) else "❌ દૂર",
                "Candle_Pattern": c_pat,
                "Has_Bull_Div": bull_div,
                "Has_Bear_Div": bear_div,
                "StopLoss": sl,
                "RiskPct": risk_pct,
                "Target1": t1,
                "Target2": t2,
                "Target3": t3,
                "Is_High_Confidence": bool("3-TF" in badge or "DIP" in badge or bull_div)
            })
        if rows:
            df = pd.DataFrame(rows)
            df = df.sort_values(by=["Is_High_Confidence", "GFS_Score", "Change"], ascending=[False, False, False])
            return df
    except Exception:
        return None
    return None

def scan_gfs_stock(sym):
    """
    Dedicated GFS Multi-Timeframe Evaluator for Swing & Positional Radar.
    Evaluates Monthly RSI (Grandfather), Weekly RSI (Father), Daily RSI Dip (Son),
    Bollinger Bands 20 SMA Support, and Scipy Bullish Divergence.
    """
    try:
        from core.option_r3_engine import is_index_symbol, normalize_symbol_and_exchange
        from core.gfs_engine import evaluate_gfs_confluence
        is_idx = is_index_symbol(sym)
        clean_norm, exchange, display_name = normalize_symbol_and_exchange(sym)
        final_sym = display_name if is_idx else clean_norm

        data = fetch_scanner_data(sym)
        if not data:
            return None
        df_d, df_w, df_m, _ = data
        if df_d.empty or len(df_d) < 30:
            return None

        curr_p = float(df_d['Close'].iloc[-1])
        prev_p = float(df_d['Close'].iloc[-2]) if len(df_d) >= 2 else curr_p
        pct_chg = ((curr_p - prev_p) / prev_p) * 100

        # Calculate Hilega-Milega on df_m, df_w, df_d if RSI_9 not present
        from core.indicators import calculate_hilega_milega
        if 'RSI_9' not in df_d.columns:
            df_d = calculate_hilega_milega(df_d)
        if 'RSI_9' not in df_w.columns:
            df_w = calculate_hilega_milega(df_w)
        if 'RSI_9' not in df_m.columns:
            df_m = calculate_hilega_milega(df_m)

        gfs_res = evaluate_gfs_confluence(df_m, df_w, df_d, curr_p)

        # Strictly exclude failed stocks (Monthly < 58 or Weekly < 58) - user requested no red options
        if not gfs_res.get("is_qualified_gfs", False) or gfs_res.get("rsi_m", 0.0) < 58.0 or gfs_res.get("rsi_w", 0.0) < 58.0:
            return None

        # Risk & Targets for Swing Trading
        sl = round(min(gfs_res.get('bb_lower', curr_p * 0.95), curr_p * 0.96), 2)
        risk_pct = round(((curr_p - sl) / curr_p) * 100, 1)
        t1 = round(curr_p * 1.08, 2)
        t2 = round(curr_p * 1.15, 2)
        t3 = round(curr_p * 1.25, 2)

        return {
            "Symbol": final_sym,
            "FullSymbol": sym if is_idx else f"{clean_norm}.NS",
            "Price": round(curr_p, 2),
            "Change": round(pct_chg, 2),
            "RSI_M": gfs_res["rsi_m"],
            "RSI_W": gfs_res["rsi_w"],
            "RSI_D": gfs_res["rsi_d"],
            "Is_Trampoline": gfs_res.get("is_son_trampoline", False),
            "Is_Early_Bounce": gfs_res.get("is_son_early_bounce", False),
            "Is_Son_Dip": gfs_res.get("is_son_in_dip", False),
            "BB_Middle": gfs_res["bb_middle"],
            "BB_Lower": gfs_res["bb_lower"],
            "BB_Support": "✅ સપોર્ટ નજીક" if gfs_res["bb_support_active"] else "❌ દૂર",
            "Candle_Pattern": gfs_res["candle_pattern"],
            "Has_Bull_Div": gfs_res["has_bull_div"],
            "Has_Bear_Div": gfs_res["has_bear_div"],
            "GFS_Action": gfs_res["gfs_action"],
            "GFS_Badge": gfs_res["gfs_badge"],
            "GFS_Score": gfs_res["gfs_score"],
            "StopLoss": sl,
            "RiskPct": risk_pct,
            "Target1": t1,
            "Target2": t2,
            "Target3": t3,
            "Is_High_Confidence": gfs_res["is_gfs_high_confidence"]
        }
    except Exception:
        return None


def scan_stock(sym):
    try:
        from core.option_r3_engine import is_index_symbol, normalize_symbol_and_exchange, get_accurate_strike_step
        is_idx = is_index_symbol(sym)
        clean_norm, exchange, display_name = normalize_symbol_and_exchange(sym)
        if is_idx:
            ticker_sym = sym
            final_sym = display_name
        else:
            ticker_sym = f"{clean_norm}.NS"
            final_sym = clean_norm

        data = fetch_scanner_data(sym)
        if not data:
            return None
        df_d, df_w, df_m, df_1h = data
        if df_d.empty or len(df_d) < 30 or df_1h.empty:
            return None
            
        df_m = calculate_volume_analysis(calculate_trend_craft_ict(calculate_hilega_milega(df_m), 24))
        df_w = calculate_volume_analysis(calculate_trend_craft_ict(calculate_hilega_milega(df_w), 30))
        df_d = calculate_adx_dmi(calculate_volume_analysis(calculate_trend_craft_ict(calculate_hilega_milega(df_d), 45)))
        df_1h = calculate_adx_dmi(calculate_volume_analysis(calculate_trend_craft_ict(calculate_hilega_milega(df_1h), 45)))
        
        m_hm = analyze_hm_timeframe(df_m, "Monthly")
        w_hm = analyze_hm_timeframe(df_w, "Weekly")
        d_hm = analyze_hm_timeframe(df_d, "Daily")
        h1_hm = analyze_hm_timeframe(df_1h, "1-Hour")
        
        m_tc = analyze_trend_craft_timeframe(df_m, "Monthly")
        w_tc = analyze_trend_craft_timeframe(df_w, "Weekly")
        d_tc = analyze_trend_craft_timeframe(df_d, "Daily")
        h1_tc = analyze_trend_craft_timeframe(df_1h, "1-Hour")
        
        m_vol = analyze_volume_timeframe(df_m, "Monthly")
        w_vol = analyze_volume_timeframe(df_w, "Weekly")
        d_vol = analyze_volume_timeframe(df_d, "Daily")
        h1_vol = analyze_volume_timeframe(df_1h, "1-Hour")

        d_adx = analyze_adx_dmi(df_d, "Daily")
        h1_adx = analyze_adx_dmi(df_1h, "1-Hour")
        
        conf = calculate_master_confluence_vpa(
            m_hm, w_hm, d_hm, h1_hm,
            m_tc, w_tc, d_tc, h1_tc,
            m_vol, w_vol, d_vol, h1_vol,
            d_adx=d_adx
        )
        
        curr_p = df_d['Close'].iloc[-1]
        prev_p = df_d['Close'].iloc[-2]
        pct_chg = ((curr_p - prev_p) / prev_p) * 100

        # GFS Multi-Timeframe Confluence & Scipy RSI Divergence Engine
        from core.gfs_engine import evaluate_gfs_confluence
        gfs_eval = evaluate_gfs_confluence(df_m, df_w, df_d, curr_p)
        
        levels = calculate_trade_levels(curr_p, conf['stoploss_1h'])
        is_1h_bull = h1_hm['crossover'] or (h1_hm['bullish'] and h1_tc['bullish'])
        
        # Check consolidation for Option Selling (Short Strangle / Iron Condor)
        h20 = df_d['High'].tail(20).max() if len(df_d) >= 20 else curr_p * 1.05
        l20 = df_d['Low'].tail(20).min() if len(df_d) >= 20 else curr_p * 0.95
        span_20d = ((h20 - l20) / curr_p) * 100
        is_in_band = (curr_p >= d_tc['tc_low'] * 0.97) and (curr_p <= d_tc['tc_high'] * 1.03)
        d_rsi = df_d['RSI_9'].iloc[-1] if 'RSI_9' in df_d.columns else 50.0

        # Dead Trend Check: ADX <= 20 and +DI / -DI Spread <= 8.5 (Equilibrium between bulls & bears)
        is_adx_calm = (d_adx['adx'] <= 20.0) and (d_adx['di_diff'] <= 8.5)
        
        # Enhanced Mega-Cap Dead Consolidation & Earnings Blackout Check
        seller_strikes = calculate_hybrid_option_selling_strikes(sym, curr_p, df_d)
        earnings_info = check_earnings_blackout(sym, blackout_days=10)
        dead_rules = check_dead_consolidation_rules(df_d, df_w, df_m)
        is_dead_box = dead_rules.get('passes_all', False)
        is_earnings_blackout = earnings_info.get('is_blackout', False)

        is_option_selling = (
            (is_dead_box or (is_in_band and span_20d <= 8.5 and is_adx_calm)) and 
            (not is_earnings_blackout) and 
            (conf['score'] < 65)
        )
        
        is_sniper_buy = conf.get('is_sniper_buy', False)
        is_buy_pullback = conf.get('is_buy_pullback', False)
        is_sniper_short = conf.get('is_sniper_short', False)
        is_relief_bounce = conf.get('is_relief_bounce', False)
        
        strike_step = 20 if curr_p < 500 else (50 if curr_p < 2500 else 100)
        
        # Calculate Daily Pivot Points & R3 Option Radar
        pivots = calculate_daily_pivot_points(df_d)
        is_r3_radar = False
        otm_call_strike = round(curr_p * 1.015 / strike_step) * strike_step
        if otm_call_strike <= curr_p:
            otm_call_strike = (int(curr_p / strike_step) + 1) * strike_step
        pivot_status = "P Neutral"
        r1_val = 0.0
        r2_val = 0.0
        r3_val = 0.0
        p_val = 0.0
        
        if pivots:
            p_val = pivots['p']
            r1_val = pivots['r1']
            r2_val = pivots['r2']
            r3_val = pivots['r3']
            s1_val = pivots['s1']
            s2_val = pivots['s2']
            s3_val = pivots['s3']
            
            if curr_p >= r3_val:
                pivot_status = f"🚀 Above R3 (₹{r3_val:.1f})"
            elif curr_p >= r2_val:
                pivot_status = f"🔥 Above R2 (₹{r2_val:.1f})"
            elif curr_p >= r1_val:
                pivot_status = f"⚡ Above R1 (₹{r1_val:.1f})"
            elif curr_p >= p_val:
                pivot_status = f"🟢 Above P (₹{p_val:.1f})"
            elif curr_p <= s3_val:
                pivot_status = f"🩸 Below S3 (₹{s3_val:.1f})"
            elif curr_p <= s2_val:
                pivot_status = f"🔴 Below S2 (₹{s2_val:.1f})"
            elif curr_p <= s1_val:
                pivot_status = f"⚠️ Below S1 (₹{s1_val:.1f})"
            else:
                pivot_status = f"🟡 Below P (₹{p_val:.1f})"
                
            otm_call_strike = int((int(curr_p / strike_step) + 1) * strike_step)
            is_r3_radar = bool(
                (pct_chg >= 1.5 or curr_p >= r2_val) and
                (curr_p >= r1_val) and
                (d_hm.get('bullish', False) or pct_chg >= 2.0)
            )

        # Guarantee strictly Out-Of-The-Money (OTM) strikes for Option Selling via Hybrid Outer Barriers
        seller_strikes = seller_strikes if isinstance(seller_strikes, dict) else {}
        ce_sell_strike = seller_strikes.get('ce_sell_strike', 0)
        pe_sell_strike = seller_strikes.get('pe_sell_strike', 0)
        wing_ce_strike = seller_strikes.get('wing_ce_strike', 0)
        wing_pe_strike = seller_strikes.get('wing_pe_strike', 0)
        
        gfs_badge_val = str(gfs_eval.get("gfs_badge", "⚪ NEUTRAL") or "⚪ NEUTRAL")
        has_gfs_watch = bool(gfs_badge_val and ("NEUTRAL" not in gfs_badge_val.upper()))
        is_bullish_spread_setup = bool(is_option_selling and (has_gfs_watch or is_r3_radar))
        is_pure_option_selling = bool(is_option_selling and (not has_gfs_watch) and (not is_r3_radar))

        if is_sniper_buy:
            signal_cat = "🎯 Sniper Dip Buy"
            pill_class = "pill-sniper-buy"
        elif is_sniper_short:
            signal_cat = "🩸 Sniper Short Sell"
            pill_class = "pill-sniper-short"
        elif is_buy_pullback or (conf['score'] >= 65 and not is_1h_bull):
            signal_cat = "⏳ Buy on Dips"
            pill_class = "pill-buy-dips"
        elif is_relief_bounce:
            signal_cat = "⚠️ Short on Bounce"
            pill_class = "pill-sell"
        elif conf['score'] >= 80 and is_1h_bull:
            signal_cat = "🚀 Strong Buy"
            pill_class = "pill-strong-buy"
        elif conf['score'] >= 60 and is_1h_bull:
            signal_cat = "🟢 Bullish"
            pill_class = "pill-bullish"
        elif is_bullish_spread_setup:
            signal_cat = "📈 Bullish Spread (GFS/R3)"
            pill_class = "pill-bullish"
        elif is_pure_option_selling:
            signal_cat = "⚖️ Option Selling (Range)"
            pill_class = "pill-option-sell"
        elif conf['score'] <= 35:
            signal_cat = "🔴 Strong Sell"
            pill_class = "pill-sell"
        elif conf['score'] < 50:
            signal_cat = "🟠 Weak / Bearish"
            pill_class = "pill-sell"
        else:
            signal_cat = "⏳ Neutral"
            pill_class = "pill-neutral"
            
        if is_sniper_buy:
            levels_buy = calculate_trade_levels(curr_p, conf['stoploss_1h'], is_short=False)
            t1_display = f"₹{levels_buy['t1']:.1f} (+{levels_buy['t1_pct']:.1f}%)"
            t2_display = f"₹{levels_buy['t2']:.1f} (+{levels_buy['t2_pct']:.1f}%)"
            sl_display = f"₹{levels_buy['stop_loss']:.1f} (-{levels_buy['risk_pct']:.1f}%)"
            ce_strike = round(curr_p * 1.005 / strike_step) * strike_step
            pe_strike = round(min(d_tc['tc_low'], curr_p * 0.98) / strike_step) * strike_step
        elif is_sniper_short:
            levels_short = calculate_trade_levels(curr_p, conf['stoploss_1h_short'], is_short=True)
            t1_display = f"₹{levels_short['t1']:.1f} (-{levels_short['t1_pct']:.1f}%)"
            t2_display = f"₹{levels_short['t2']:.1f} (-{levels_short['t2_pct']:.1f}%)"
            sl_display = f"₹{levels_short['stop_loss']:.1f} (+{levels_short['risk_pct']:.1f}%)"
            pe_strike = round(curr_p * 0.995 / strike_step) * strike_step
            ce_strike = round(max(d_tc['tc_high'], curr_p * 1.025) / strike_step) * strike_step
        elif "Option Selling" in signal_cat:
            t1_display = f"CE Sell: >₹{ce_sell_strike:.1f}"
            t2_display = f"PE Sell: <₹{pe_sell_strike:.1f}"
            sl_display = f"Band: ₹{pe_sell_strike:.0f}-₹{ce_sell_strike:.0f}"
            pe_strike = pe_sell_strike
            ce_strike = ce_sell_strike
        elif "Short on Bounce" in signal_cat:
            t1_display = "ઉછાળો ટેસ્ટિંગ"
            t2_display = "1H ક્રોસ પર એન્ટ્રી"
            sl_display = f"₹{conf['stoploss_1h_short']:.1f}"
            pe_strike = None
            ce_strike = None
        elif ("Sell" in signal_cat or "Bearish" in signal_cat):
            t1_display = "-"
            t2_display = "-"
            sl_display = f"₹{levels['stop_loss']:.1f}"
            pe_strike = None
            ce_strike = None
        else:
            t1_display = f"₹{levels['t1']:.1f} (+{levels['t1_pct']:.1f}%)"
            t2_display = f"₹{levels['t2']:.1f} (+{levels['t2_pct']:.1f}%)"
            sl_display = f"₹{levels['stop_loss']:.1f} (-{levels['risk_pct']:.1f}%)"
            ce_strike = round(curr_p * 1.005 / strike_step) * strike_step
            pe_strike = round(min(d_tc['tc_low'], curr_p * 0.98) / strike_step) * strike_step
            
        # 1-Hour Trigger indicator
        if h1_hm.get('crossover_bull', False):
            h1_trigger_display = "🚀 Bull Cross ⬆️"
        elif h1_hm.get('crossover_bear', False):
            h1_trigger_display = "🩸 Bear Cross ⬇️"
        elif is_sniper_buy:
            h1_trigger_display = "🟢 Reversal Trigger"
        elif is_sniper_short:
            h1_trigger_display = "🔴 Rejection Trigger"
        elif h1_hm['bullish']:
            h1_trigger_display = "🟢 Bullish"
        else:
            h1_trigger_display = "🟡 Dip Pullback ⏳"
            
        # Daily HM indicator
        d_bull_gap = d_hm['green'] - d_hm['red']
        d_bear_gap = d_hm['red'] - d_hm['green']
        if d_bull_gap >= 3.0:
            daily_hm_display = f"🟢 Rocket (+{d_bull_gap:.1f})"
        elif d_bull_gap > 0:
            daily_hm_display = f"🟢 Bull (+{d_bull_gap:.1f})"
        elif d_bear_gap >= 3.0:
            daily_hm_display = f"🔴 Avalanche (-{d_bear_gap:.1f})"
        else:
            daily_hm_display = f"🔴 Bear (-{d_bear_gap:.1f})"
            
        return {
            "Symbol": final_sym,
            "FullSymbol": ticker_sym,
            "Price (₹)": round(curr_p, 2),
            "Change (%)": round(pct_chg, 2),
            "Signal": signal_cat,
            "PillClass": pill_class,
            "Score": conf['score'],
            "Target 1 (₹)": t1_display,
            "Target 2 (₹)": t2_display,
            "Stop Loss (1H)": sl_display,
            "Daily HM": daily_hm_display,
            "1H Trigger": h1_trigger_display,
            "1H Vol Ratio": f"{h1_vol['ratio']:.1f}x" + (" 🔥" if h1_vol['is_spike'] else ""),
            "Daily TC Band": "Green Band" if d_tc['trend'] == "BULLISH" else ("Pullback 🎯" if d_tc['trend'] == "PULLBACK_SUPPORT" else ("Range ⚖️" if is_option_selling else "Red Band 🔴")),
            "tc_high": round(ce_sell_strike, 1),
            "tc_low": round(pe_sell_strike, 1),
            "is_sniper_buy": is_sniper_buy,
            "is_sniper_short": is_sniper_short,
            "pe_strike": pe_strike,
            "ce_strike": ce_strike,
            "is_r3_radar": is_r3_radar,
            "otm_call_strike": otm_call_strike,
            "pivot_status": pivot_status,
            "r1": r1_val,
            "r2": r2_val,
            "r3": r3_val,
            "pivot_p": p_val,
            "adx": d_adx['adx'],
            "plus_di": d_adx['plus_di'],
            "minus_di": d_adx['minus_di'],
            "di_diff": d_adx['di_diff'],
            "span_20d": round(span_20d, 1),
            "gfs_score": gfs_eval.get("gfs_score", 0),
            "gfs_action": gfs_eval.get("gfs_action", "⚪ NEUTRAL"),
            "gfs_badge": gfs_eval.get("gfs_badge", "⚪ NEUTRAL"),
            "has_bull_div": gfs_eval.get("has_bull_div", False),
            "has_bear_div": gfs_eval.get("has_bear_div", False),
            "bb_middle": gfs_eval.get("bb_middle", 0.0),
            "bb_lower": gfs_eval.get("bb_lower", 0.0),
            "candle_pattern": gfs_eval.get("candle_pattern", "STANDARD GREEN 🟢")
        }
    except Exception:
        return None

# =============================================================
# SECURITY & AUTHENTICATION PIN GATE
# =============================================================
from core.auth_gate import check_auth_gate, render_logout_button
check_auth_gate()
render_logout_button()

# =============================================================
# TOP HEADER & LIVE TICKER RIBBON
# =============================================================
# Fyers API Live Status Check (Safe, Cached & Non-blocking)
fyers_connected, fyers_user_name = get_cached_fyers_status()

nifty_data = get_nifty_sentiment()
if nifty_data:
    n_chg_sign = "+" if nifty_data['change'] >= 0 else ""
    n_chip_class = "ticker-chip-bull" if nifty_data['is_bullish'] else "ticker-chip-bear"
    n_arrow = "▲" if nifty_data['is_bullish'] else "▼"
    n_trend = "BULLISH 🟢" if nifty_data['is_bullish'] else "BEARISH 🔴"
    nifty_html = f'<div class="ticker-chip {n_chip_class}"><span>🏛️ <b>NIFTY 50:</b> ₹{nifty_data["price"]:,.2f}</span><span>{n_arrow} {n_chg_sign}{nifty_data["change"]:.2f} ({n_chg_sign}{nifty_data["pct"]:.2f}%)</span><span style="opacity: 0.5">•</span><span>{n_trend}</span></div>'
else:
    nifty_html = '<div class="ticker-chip"><span>🏛️ <b>NIFTY 50:</b> Connecting...</span></div>'

telegram_html = '<div class="ticker-chip ticker-chip-bot"><div class="pulse-dot"></div><span><b>TELEGRAM BOT:</b> @patel_stock_bot</span><span style="opacity: 0.5">•</span><span>⚡ R2/R3 & Bollinger Squeeze Auto-Scanner Active (Index + F&O)</span></div>' 

if fyers_connected:
    fyers_html = f'<div class="ticker-chip" style="background: rgba(16, 185, 129, 0.15); border: 1px solid rgba(16, 185, 129, 0.4);"><div class="pulse-dot" style="background: #10B981;"></div><span>⚡ <b>FYERS API v3:</b> LIVE ({fyers_user_name})</span></div>'
else:
    fyers_html = '<div class="ticker-chip" style="background: rgba(245, 158, 11, 0.12); border: 1px solid rgba(245, 158, 11, 0.35);"><span style="color: #F59E0B;">⚠️ FYERS API: Offline</span></div>'

header_html = f'<div class="brand-container"><div><div style="display: flex; align-items: center; gap: 12px;"><span class="brand-title">🎯 CONFLUENCE PRO</span><span class="brand-badge">INSTITUTIONAL v3.3 | FYERS API v3 LIVE INTEGRATION</span></div><div class="brand-subtitle">Candlestick Price Channels • Hilega-Milega • Brijesh Bhatia Heikin Ashi • Institutional Volume VPA • Precision Targets & Stop-Loss</div></div></div><div class="ticker-bar">{nifty_html}{telegram_html}{fyers_html}</div>'
st.html(header_html)

if not fyers_connected:
    with st.expander("⚡ Fyers API કનેક્ટ / રી-કનેક્ટ કરો", expanded=False):
        st.caption("જો Fyers API Offline દેખાતું હોય તો નીચેના બટન પર ક્લિક કરીને લાઈવ ટોકન રીફ્રેશ કરો:")
        if st.button("🔄 Connect Fyers API Now", key="btn_manual_fyers_connect"):
            with st.spinner("🔄 Fyers API સાથે કનેક્ટ થઈ રહ્યું છે (ઓટોમેટિક TOTP લોગિન)..."):
                from core.fyers_auth import test_fyers_connection
                ok, res = test_fyers_connection(force_refresh=True)
                if ok and isinstance(res, dict):
                    st.success(f"✅ Fyers API સફળતાપૂર્વક કનેક્ટ થઈ ગયું! આવકાર {res.get('name', '')}")
                    st.cache_data.clear()
                    import time
                    time.sleep(1)
                    st.rerun()
                else:
                    st.error(f"❌ Fyers કનેક્શન નિષ્ફળ: {res}")
                    st.info("💡 જો Streamlit Cloud વાપરતા હોવ, તો Streamlit Dashboard -> App Settings -> Secrets માં FYERS_CLIENT_ID, FYERS_PIN, FYERS_TOTP_KEY, FYERS_APP_ID, FYERS_SECRET_KEY સેટ કરેલા હોવા જરૂરી છે.")

# Module Navigation (Dropdown Selector)
NAV_OPTIONS = [
    "📊 Market Screener (ઓટોમેટિક સ્કેનર)",
    "⚡ Index F&O Intraday (V4)",
    "🔥 Stock Options Swing (V5)",
    "🤖 Fyers Auto-Algo Cockpit (ઓટો-આલ્ગો ટ્રેડિંગ)",
    "🚀 Heikin Ashi Trend Rider (બ્રિજેશ ભાટિયા)",
    "🏔️ GFS Multi-Timeframe Swing (ગ્રાન્ડફાધર-ફાધર-સન)",
    "🕯️ Single Stock (ડીપ કેન્ડલસ્ટિક ચાર્ટ્સ)",
    "🛡️ Risk Guardian (લાઈવ પોઝિશન & મોનિટર)",
    "🎯 Melting Straddles (ડૉ. ગાંગુલી 0DTE)",
    "🧪 Strategy Backtester (વિન-રેટ ચકાસો)"
]

col_nav1, col_nav2 = st.columns([3.2, 1.2])
with col_nav1:
    selected_module = st.selectbox(
        "🎯 મુખ્ય મોડ્યુલ પસંદ કરો (Navigation Menu):",
        options=NAV_OPTIONS,
        index=0,
        key="app_active_module"
    )
with col_nav2:
    st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
    st.markdown(
        f'<div style="background: rgba(30, 41, 59, 0.7); border: 1px solid rgba(56, 189, 248, 0.35); border-radius: 8px; padding: 7px 14px; text-align: center; font-size: 13px; font-weight: 700; color: #38BDF8;">'
        f'📌 સક્રિય: {selected_module.split()[1] if len(selected_module.split()) > 1 else selected_module}'
        f'</div>',
        unsafe_allow_html=True
    )


# =============================================================
# TAB 1: LIVE MULTI-TIMEFRAME STOCK SCREENER
# =============================================================
if selected_module == "📊 Market Screener (ઓટોમેટિક સ્કેનર)":
    market_is_open, market_status_msg = is_market_open()
    is_currently_scanning = st.session_state.get("is_screener_scanning", False)

    with st.container():
        col_b1, col_b2, col_b3 = st.columns([2.4, 1.2, 1.6])
        with col_b1:
            selected_basket = st.selectbox(
                "સ્કેન કરવા માટે સ્ટોક બાસ્કેટ પસંદ કરો:",
                options=list(BASKETS.keys()) + ["✍️ Custom Watchlist (પોતાની લિસ્ટ નાખો)"],
                label_visibility="visible",
                key="screener_basket_select"
            )
        
        custom_symbols_text = ""
        if "Custom Watchlist" in selected_basket:
            custom_symbols_text = st.text_area(
                "તમારી પસંદના સ્ટોક નામો લખો (અલ્પવિરામ / Comma વડે અલગ કરો):",
                value="BHEL, ZYDUSLIFE, COALINDIA, RELIANCE, ADANIPOWER, TCS, BEL, SUZLON"
            )
        
        with col_b2:
            st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
            start_scan = st.button("🚀 Scan Market Now", type="primary", use_container_width=True)

        with col_b3:
            st.markdown("<div style='height: 6px;'></div>", unsafe_allow_html=True)
            auto_col1, auto_col2 = st.columns([1.05, 1.35])
            with auto_col1:
                auto_default = False
                auto_help = (
                    "સ્ક્રીન લાઈવ ડેટા અને કેશ અપડેટ. ૧૮૦ શેરોનું સંપૂર્ણ સ્કેન કરવા માટે '🚀 Scan Market Now' વાપરો જેથી Fyers API ટોકન બચે."
                    if market_is_open 
                    else f"🌙 હાલ બજાર બંધ છે ({market_status_msg})."
                )
                auto_update_enabled = st.toggle("🔄 Auto-Update", value=auto_default, help=auto_help)
            with auto_col2:
                freq_choice = st.selectbox(
                    "આવર્તન",
                    options=["🚀 1 Min (60s)", "⚡ 2 Min (120s)", "⏱️ 3 Min (180s)", "⌛ 5 Min (300s)"],
                    index=0,
                    label_visibility="collapsed",
                    disabled=not (auto_update_enabled and market_is_open)
                )

    freq_seconds_map = {
        "🚀 1 Min (60s)": 60,
        "⚡ 2 Min (120s)": 120,
        "⏱️ 3 Min (180s)": 180,
        "⌛ 5 Min (300s)": 300
    }
    interval_sec = freq_seconds_map.get(freq_choice, 300)
    interval_ms = interval_sec * 1000

    # Auto-load cached scan results on startup
    if "screener_results" not in st.session_state or st.session_state.screener_results is None:
        st.session_state.screener_results = None
        st.session_state.screener_last_updated = None
        st.session_state.screener_last_scan_ts = 0.0
        if os.path.exists("screener_cache.json"):
            try:
                with open("screener_cache.json", "r", encoding="utf-8") as f:
                    cache_obj = json.load(f)
                    if "data" in cache_obj and len(cache_obj["data"]) > 0:
                        df_cached = pd.DataFrame(cache_obj["data"])
                        df_cached = df_cached.sort_values(by=["Score", "Change (%)"], ascending=[False, False])
                        st.session_state.screener_results = df_cached
                        st.session_state.screener_last_updated = cache_obj.get("timestamp", datetime.datetime.now().strftime("%I:%M:%S %p"))
                        st.session_state.screener_last_scan_ts = time.time()
                        if "basket" in cache_obj and "screener_prev_basket" not in st.session_state:
                            st.session_state.screener_prev_basket = cache_obj["basket"]
            except Exception:
                pass

    # Mount Auto-Refresh trigger ONLY during active market hours (Mon-Fri 09:15-15:30 IST) and when not scanning
    if auto_update_enabled and market_is_open and not is_currently_scanning and st_autorefresh is not None:
        st_autorefresh(interval=interval_ms, key="screener_autorefresh_trigger")

    now_ts = time.time()
    last_scan_ts = st.session_state.get("screener_last_scan_ts", 0.0)
    time_since_last_scan = now_ts - last_scan_ts

    # Check if basket changed
    if "screener_prev_basket" not in st.session_state:
        st.session_state.screener_prev_basket = selected_basket
        basket_changed = False
    else:
        basket_changed = (st.session_state.screener_prev_basket != selected_basket)
        st.session_state.screener_prev_basket = selected_basket

    # Determine if scan should run:
    # 1. Manual scan (start_scan) works ANYTIME (24x7, day or night).
    # 2. Auto-scan (timer or basket change) ONLY runs during active market hours.
    should_scan = False
    is_auto_scan = False

    if not is_currently_scanning:
        if start_scan:
            # User explicitly clicked "🚀 Scan Market Now" -> manual scan works anytime (day or night)
            should_scan = True
            is_auto_scan = False
        elif market_is_open:
            # Active market hours: full basket scan only runs on explicit basket change or manual scan button!
            # Auto-refresh keeps display updated from cache without repeatedly hammering 180 stocks.
            if basket_changed:
                should_scan = True
                is_auto_scan = False
            elif auto_update_enabled and (time_since_last_scan >= (interval_sec - 2)):
                should_scan = False
                is_auto_scan = False
        else:
            # Outside market hours (Night / Weekend / Holiday):
            # NEVER auto-scan or scan on basket change. Only cached data is shown.
            should_scan = False
            is_auto_scan = False
            if basket_changed:
                st.toast(f"📋 {selected_basket} બાસ્કેટ ફિલ્ટર થઈ ગયું છે. લાઈવ અપડેટ માટે '🚀 Scan Market Now' દબાવો.", icon="ℹ️")

    if should_scan:
        st.session_state.is_screener_scanning = True
        try:
            # Pre-authenticate Fyers once on main thread before launching workers
            try:
                from core.fyers_auth import get_fyers_client
                get_fyers_client()
            except Exception:
                pass

            if "Custom Watchlist" in selected_basket:
                tickers_to_scan = [s.strip() for s in custom_symbols_text.split(",") if s.strip()]
            else:
                tickers_to_scan = BASKETS.get(selected_basket, [])
                
            total = len(tickers_to_scan)
            results = []
            
            if is_auto_scan:
                with st.spinner(f"🔄 લાઈવ માર્કેટ સ્કેનર ઓટો-અપડેટ થઈ રહ્યું છે ({total} શેરો)..."):
                    with ThreadPoolExecutor(max_workers=8) as executor:
                        future_to_stock = {executor.submit(scan_stock, sym): sym for sym in tickers_to_scan}
                        for future in as_completed(future_to_stock):
                            try:
                                res = future.result(timeout=30)
                                if res:
                                    results.append(res)
                            except Exception:
                                pass
            else:
                progress_bar = st.progress(0, text="સ્કેનિંગ શરૂ થઈ રહ્યું છે...")
                with ThreadPoolExecutor(max_workers=8) as executor:
                    future_to_stock = {executor.submit(scan_stock, sym): sym for sym in tickers_to_scan}
                    completed = 0
                    for future in as_completed(future_to_stock):
                        completed += 1
                        progress_bar.progress(completed / total, text=f"સ્કેનિંગ પ્રગતિમાં છે... ({completed}/{total} શેરો પૂરા થયા)")
                        try:
                            res = future.result(timeout=30)
                            if res:
                                results.append(res)
                        except Exception:
                            pass
                progress_bar.empty()
                
            if results:
                df_new = pd.DataFrame(results)
                if not is_auto_scan:
                    # Manual fresh scan: replace results completely so ZERO stale cache rows remain
                    merged_records = results
                    df_master = df_new
                elif st.session_state.screener_results is not None and not st.session_state.screener_results.empty:
                    scanned_clean = set()
                    for s in tickers_to_scan:
                        s_clean = s.replace(".NS", "").replace(".BO", "").replace("^", "").strip().upper()
                        scanned_clean.add(s_clean)
                        scanned_clean.add(s.strip().upper())
                    existing_data = st.session_state.screener_results.to_dict('records')
                    by_sym = {
                        row['Symbol']: row
                        for row in existing_data
                        if str(row.get('Symbol', '')).upper() not in scanned_clean
                        and str(row.get('FullSymbol', '')).upper() not in scanned_clean
                    }
                    for row in results:
                        by_sym[row['Symbol']] = row
                    merged_records = list(by_sym.values())
                    df_master = pd.DataFrame(merged_records)
                else:
                    df_master = df_new
                    merged_records = results

                df_master = df_master.sort_values(by=["Score", "Change (%)"], ascending=[False, False])
                st.session_state.screener_results = df_master
                ist_now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=5, minutes=30)))
                now_str = ist_now.strftime("%d-%m-%Y %I:%M:%S %p IST")
                failed_count = max(0, total - len(results))
                st.session_state.screener_last_updated = now_str
                st.session_state.screener_last_scan_ts = time.time()

                # Save to screener_cache.json
                try:
                    cache_obj = {
                        "timestamp": now_str,
                        "basket": selected_basket,
                        "total_scanned": total,
                        "updated_count": len(results),
                        "failed_count": failed_count,
                        "data": merged_records
                    }
                    with open("screener_cache.json", "w", encoding="utf-8") as f:
                        json.dump(cache_obj, f, indent=2, ensure_ascii=False, default=serialize_screener_data)
                except Exception:
                    pass

                if failed_count > 0:
                    st.warning(f"⚠️ {total} માંથી {len(results)} સ્ટોક્સના live ભાવ અપડેટ થયા; {failed_count} સ્ટોક્સ fail થયા (જૂના ભાવ હટાવી દેવામાં આવ્યા છે).")
                if is_auto_scan:
                    st.toast(f"🔄 લાઈવ માર્કેટ સ્કેનર આપમેળે અપડેટ થયું! ({now_str})", icon="✅")
                else:
                    st.toast(f"✅ સફળતાપૂર્વક {len(results)}/{total} સ્ટોક્સનું લાઈવ સ્કેનિંગ પૂરું થયું!", icon="🚀")
            else:
                if not is_auto_scan:
                    st.error("કોઈ સ્ટોકનો લાઈવ ડેટા મળ્યો નથી (Fyers API rate limit અથવા network error). કૃપા કરીને થોડી વાર પછી ફરી પ્રયાસ કરો.")
        finally:
            st.session_state.is_screener_scanning = False

    last_updated_str = st.session_state.get("screener_last_updated") or "તાજેતરનો ડેટા"
    if auto_update_enabled:
        if market_is_open:
            st.markdown(
                f'<div style="display: flex; align-items: center; justify-content: space-between; background: rgba(16, 185, 129, 0.08); border: 1px solid rgba(16, 185, 129, 0.25); padding: 8px 16px; border-radius: 10px; margin-top: 10px; margin-bottom: 16px;">'
                f'<div style="display: flex; align-items: center; gap: 10px;">'
                f'<span style="display: inline-block; width: 10px; height: 10px; background: #10B981; border-radius: 50%; box-shadow: 0 0 10px #10B981;"></span>'
                f'<span style="color: #34D399; font-weight: 700; font-size: 13.5px;">🟢 LIVE AUTO-UPDATE સક્રિય ({freq_choice})</span>'
                f'<span style="color: #9CA3AF; font-size: 13px;">| બજાર ચાલુ છે, ડેટા આપમેળે રિફ્રેશ થઈ રહ્યો છે</span>'
                f'</div>'
                f'<div style="color: #E5E7EB; font-size: 13px; font-weight: 600;">છેલ્લું અપડેટ: <span style="color: #38BDF8; font-family: monospace; font-size: 14px;">{last_updated_str}</span></div>'
                f'</div>',
                unsafe_allow_html=True
            )
        else:
            st.markdown(
                f'<div style="display: flex; align-items: center; justify-content: space-between; background: rgba(245, 158, 11, 0.08); border: 1px solid rgba(245, 158, 11, 0.25); padding: 8px 16px; border-radius: 10px; margin-top: 10px; margin-bottom: 16px;">'
                f'<div style="display: flex; align-items: center; gap: 10px;">'
                f'<span style="display: inline-block; width: 10px; height: 10px; background: #F59E0B; border-radius: 50%;"></span>'
                f'<span style="color: #FBBF24; font-weight: 700; font-size: 13.5px;">⏸️ બજાર બંધ છે ({market_status_msg})</span>'
                f'<span style="color: #9CA3AF; font-size: 13px;">| Auto-Update થોભાવેલ છે (સોમ-શુક્ર 09:15 થી 03:30 દરમિયાન આપોઆપ સક્રિય થશે)</span>'
                f'</div>'
                f'<div style="color: #E5E7EB; font-size: 13px; font-weight: 600;">છેલ્લો સંગ્રહિત ડેટા: <span style="color: #38BDF8; font-family: monospace; font-size: 14px;">{last_updated_str}</span></div>'
                f'</div>',
                unsafe_allow_html=True
            )
    else:
        st.markdown(
            f'<div style="display: flex; align-items: center; justify-content: space-between; background: rgba(239, 68, 68, 0.08); border: 1px solid rgba(239, 68, 68, 0.2); padding: 8px 16px; border-radius: 10px; margin-top: 10px; margin-bottom: 16px;">'
            f'<div style="display: flex; align-items: center; gap: 10px;">'
            f'<span style="display: inline-block; width: 10px; height: 10px; background: #EF4444; border-radius: 50%;"></span>'
            f'<span style="color: #F87171; font-weight: 700; font-size: 13.5px;">⏸️ ઓટો-અપડેટ બંધ છે (મેન્યુઅલ મોડ)</span>'
            f'<span style="color: #9CA3AF; font-size: 13px;">| નવો ડેટા મેળવવા "🚀 Scan Market Now" બટન દબાવો</span>'
            f'</div>'
            f'<div style="color: #E5E7EB; font-size: 13px; font-weight: 600;">છેલ્લું અપડેટ: <span style="color: #9CA3AF; font-family: monospace; font-size: 14px;">{last_updated_str}</span></div>'
            f'</div>',
            unsafe_allow_html=True
        )

    if st.session_state.screener_results is not None:
        df_all = st.session_state.screener_results

        # Instant basket filtering on dropdown selection
        if "Custom Watchlist" in selected_basket:
            custom_syms = {
                s.strip().replace(".NS", "").replace(".BO", "").replace("^", "").upper()
                for s in custom_symbols_text.split(",") if s.strip()
            }
            if custom_syms:
                matched_df = df_all[df_all["Symbol"].apply(
                    lambda x: str(x).strip().upper() in custom_syms or str(x).replace(" ", "").upper() in custom_syms
                )]
                df_res = matched_df if not matched_df.empty else df_all
            else:
                df_res = df_all
        elif selected_basket in BASKETS and "Total F&O" not in selected_basket:
            from core.option_r3_engine import normalize_symbol_and_exchange
            basket_keys = set()
            for s in BASKETS[selected_basket]:
                clean, _, disp = normalize_symbol_and_exchange(s)
                basket_keys.update([
                    clean.upper(),
                    disp.upper(),
                    clean.replace(" ", "").upper(),
                    disp.replace(" ", "").upper(),
                    s.replace(".NS", "").replace(".BO", "").replace("^", "").upper(),
                    s.replace(".NS", "").replace(".BO", "").replace("^", "").replace(" ", "").upper()
                ])
            matched_df = df_all[df_all["Symbol"].apply(
                lambda x: str(x).strip().upper() in basket_keys or str(x).replace(" ", "").upper() in basket_keys
            )]
            df_res = matched_df if not matched_df.empty else df_all
        else:
            df_res = df_all
        
        # Dynamic classification so cached scan results also split cleanly:
        # Stocks in Option Selling/Range with GFS WATCH or R3 ROCKET move to Bullish Spread (GFS/R3)
        df_res = df_res.copy()
        _sig_s = df_res["Signal"].astype(str) if "Signal" in df_res.columns else pd.Series("", index=df_res.index)
        _gfs_s = df_res["gfs_badge"].astype(str) if "gfs_badge" in df_res.columns else pd.Series("", index=df_res.index)
        _has_gfs = (_gfs_s.str.len() > 0) & (~_gfs_s.str.upper().str.contains("NEUTRAL", na=True))
        _has_r3 = df_res["is_r3_radar"].fillna(False).astype(bool) if "is_r3_radar" in df_res.columns else pd.Series(False, index=df_res.index)
        _is_opt_sell_orig = _sig_s.str.contains("Option Selling", na=False)
        _is_bull_spread = _sig_s.str.contains("Bullish Spread", na=False) | (_is_opt_sell_orig & (_has_gfs | _has_r3))
        df_res["is_bullish_spread"] = _is_bull_spread
        df_res["is_pure_option_sell"] = _is_opt_sell_orig & (~_has_gfs) & (~_has_r3)
        if _is_bull_spread.any():
            df_res.loc[_is_bull_spread, "Signal"] = "📈 Bullish Spread (GFS/R3)"
            if "PillClass" in df_res.columns:
                df_res.loc[_is_bull_spread, "PillClass"] = "pill-bullish"

        count_sniper_buy = len(df_res[df_res["Signal"].str.contains("Sniper Dip Buy", na=False)])
        count_buy_dips = len(df_res[df_res["Signal"].str.contains("Buy on Dips", na=False)])
        count_r3_radar = len(df_res[df_res["is_r3_radar"] == True]) if "is_r3_radar" in df_res.columns else 0
        count_sniper_short = len(df_res[df_res["Signal"].str.contains("Sniper Short", na=False)])
        count_bullish_spread = int(df_res["is_bullish_spread"].sum())
        count_option_sell = int(df_res["is_pure_option_sell"].sum())
        count_sell = len(df_res[df_res["Signal"].isin(["🔴 Strong Sell", "🟠 Weak / Bearish", "⚠️ Short on Bounce"])])
        
        # Interactive Clickable KPI Cards (Top Row - 7 Strategy Cards)
        if "screener_filter" not in st.session_state:
            st.session_state.screener_filter = "ALL"
            
        kpi_cols = st.columns(7)
        
        is_active_sniper_buy = (st.session_state.screener_filter == "SNIPER_BUY")
        is_active_buy_dips = (st.session_state.screener_filter == "BUY_DIPS")
        is_active_r3_radar = (st.session_state.screener_filter == "R3_RADAR")
        is_active_sniper_short = (st.session_state.screener_filter == "SNIPER_SHORT")
        is_active_bull_spread = (st.session_state.screener_filter == "BULLISH_SPREAD")
        is_active_option_sell = (st.session_state.screener_filter == "OPTION_SELL")
        is_active_sell = (st.session_state.screener_filter == "SELL")
        
        with kpi_cols[0]:
            if st.button(
                f"🎯 SNIPER DIP BUY  \n**{count_sniper_buy}**  \n*1H Reversal Triggered*",
                key="btn_kpi_sniper_buy",
                type="primary" if is_active_sniper_buy else "secondary",
                use_container_width=True
            ):
                st.session_state.screener_filter = "ALL" if is_active_sniper_buy else "SNIPER_BUY"
                st.rerun()

        with kpi_cols[1]:
            if st.button(
                f"⏳ BUY ON DIPS  \n**{count_buy_dips}**  \n*Wait for 1H Bull Cross*",
                key="btn_kpi_buy_dips",
                type="primary" if is_active_buy_dips else "secondary",
                use_container_width=True
            ):
                st.session_state.screener_filter = "ALL" if is_active_buy_dips else "BUY_DIPS"
                st.rerun()

        with kpi_cols[2]:
            if st.button(
                f"⚡ R3 OPTION RADAR  \n**{count_r3_radar}**  \n*Option Rocket Setup*",
                key="btn_kpi_r3_radar",
                type="primary" if is_active_r3_radar else "secondary",
                use_container_width=True
            ):
                st.session_state.screener_filter = "ALL" if is_active_r3_radar else "R3_RADAR"
                st.rerun()

        with kpi_cols[3]:
            if st.button(
                f"🩸 SNIPER SHORT  \n**{count_sniper_short}**  \n*Bounce Rejection Cross*",
                key="btn_kpi_sniper_short",
                type="primary" if is_active_sniper_short else "secondary",
                use_container_width=True
            ):
                st.session_state.screener_filter = "ALL" if is_active_sniper_short else "SNIPER_SHORT"
                st.rerun()

        with kpi_cols[4]:
            if st.button(
                f"📈 BULLISH SPREAD  \n**{count_bullish_spread}**  \n*GFS / R3 Defined-Risk*",
                key="btn_kpi_bull_spread",
                type="primary" if is_active_bull_spread else "secondary",
                use_container_width=True
            ):
                st.session_state.screener_filter = "ALL" if is_active_bull_spread else "BULLISH_SPREAD"
                st.rerun()

        with kpi_cols[5]:
            if st.button(
                f"⚖️ OPTION SELLING  \n**{count_option_sell}**  \n*Pure Range (No GFS/R3)*",
                key="btn_kpi_option_sell",
                type="primary" if is_active_option_sell else "secondary",
                use_container_width=True
            ):
                st.session_state.screener_filter = "ALL" if is_active_option_sell else "OPTION_SELL"
                st.rerun()

        with kpi_cols[6]:
            if st.button(
                f"🔴 SELL / CAUTION  \n**{count_sell}**  \n*Downside Pressure*",
                key="btn_kpi_sell_caution",
                type="primary" if is_active_sell else "secondary",
                use_container_width=True
            ):
                st.session_state.screener_filter = "ALL" if is_active_sell else "SELL"
                st.rerun()
        
        # Filter & View Controls
        filter_map = {
            "ALL": "બધા જ સ્ટોક્સ (All)",
            "SNIPER_BUY": "🎯 સ્નાઈપર બાય (Sniper Dip Buy)",
            "BUY_DIPS": "⏳ પુલબેક તેજી (Buy on Dips - Wait 1H)",
            "R3_RADAR": "⚡ R3 ઓપ્શન રોકેટ (R3 Option Radar)",
            "SNIPER_SHORT": "🩸 સ્નાઈપર શોર્ટ (Sniper Short Sell)",
            "BULLISH_SPREAD": "📈 બુલિશ સ્પ્રેડ (GFS / R3 Spread)",
            "OPTION_SELL": "⚖️ પ્યોર ઓપ્શન સેલિંગ (Range Only • No GFS/R3)",
            "SELL": "🔴 માત્ર વેચાણ સિગ્નલ (Sell / Avoid)"
        }
        reverse_filter_map = {v: k for k, v in filter_map.items()}

        ctrl_col1, ctrl_col2 = st.columns([3, 2])
        with ctrl_col1:
            current_pill = filter_map.get(st.session_state.screener_filter, "બધા જ સ્ટોક્સ (All)")
            filter_opt = st.pills(
                "સિગ્નલ ફિલ્ટર કરો:",
                options=list(filter_map.values()),
                default=current_pill,
                key=f"pill_filter_widget_{st.session_state.screener_filter}"
            )
            if filter_opt and reverse_filter_map.get(filter_opt) != st.session_state.screener_filter:
                st.session_state.screener_filter = reverse_filter_map.get(filter_opt, "ALL")
                st.rerun()
                
        with ctrl_col2:
            view_mode = st.segmented_control(
                "ડિસ્પ્લે ફોર્મેટ:",
                options=["🎴 Visual Trading Cards", "📋 Pro Data Table"],
                default="🎴 Visual Trading Cards",
                key="screener_view_mode_select"
            )
            
        filtered_df = df_res.copy()
        if st.session_state.screener_filter == "SNIPER_BUY":
            filtered_df = filtered_df[filtered_df["Signal"].str.contains("Sniper Dip Buy", na=False)]
        elif st.session_state.screener_filter == "BUY_DIPS":
            filtered_df = filtered_df[filtered_df["Signal"].str.contains("Buy on Dips", na=False)]
        elif st.session_state.screener_filter == "R3_RADAR":
            filtered_df = filtered_df[filtered_df["is_r3_radar"] == True]
        elif st.session_state.screener_filter == "SNIPER_SHORT":
            filtered_df = filtered_df[filtered_df["Signal"].str.contains("Sniper Short", na=False)]
        elif st.session_state.screener_filter == "BULLISH_SPREAD":
            filtered_df = filtered_df[filtered_df["is_bullish_spread"] == True]
        elif st.session_state.screener_filter == "OPTION_SELL":
            filtered_df = filtered_df[filtered_df["is_pure_option_sell"] == True]
        elif st.session_state.screener_filter == "SELL":
            filtered_df = filtered_df[filtered_df["Signal"].isin(["🔴 Strong Sell", "🟠 Weak / Bearish", "⚠️ Short on Bounce"])]
            
        if st.session_state.screener_filter != "ALL":
            active_name = filter_map.get(st.session_state.screener_filter, "")
            st.info(f"🔍 **સક્રિય કેટેગરી:** {active_name} • દર્શાવેલ સ્ટોક્સ: **{len(filtered_df)}** / {len(df_res)} (ફિલ્ટર હટાવવા કાર્ડ પર ફરી ક્લિક કરો)")
            
        if filtered_df.empty:
            st.info("પસંદ કરેલા ફિલ્ટરમાં કોઈ સ્ટોક મળ્યો નથી.")
        else:
            # OPTION A: Visual Trading Cards Grid
            if view_mode == "🎴 Visual Trading Cards":
                num_cols = 2
                cols = st.columns(num_cols)
                
                for idx, (_, row) in enumerate(filtered_df.iterrows()):
                    col_idx = idx % num_cols
                    chg = row['Change (%)']
                    chg_color = "#34D399" if chg >= 0 else "#F87171"
                    chg_bg = "rgba(16, 185, 129, 0.15)" if chg >= 0 else "rgba(239, 68, 68, 0.15)"
                    chg_arrow = "▲" if chg >= 0 else "▼"
                    pill_cls = row.get('PillClass', 'pill-neutral')
                    
                    if "Sniper Dip Buy" in row["Signal"]:
                        targets_snippet = (
                            f'<div class="targets-row">'
                            f'<div class="target-item" style="border-left: 3px solid #10B981; grid-column: span 3; background: rgba(16, 185, 129, 0.08);">'
                            f'<div class="target-item-title" style="color: #34D399;">🎯 SNIPER DIP BUY SETUP • રિવર્સલ કન્ફર્મ ખરીદી</div>'
                            f'<div style="font-size: 11px; color: #CBD5E1; margin-top: 2px;">💡 CE Buy: <b>₹{row.get("ce_strike", "-")}</b> | PE Sell: <b>&lt; ₹{row.get("pe_strike", "-")}</b> • 1H Bull Cross સાથે તાત્કાલિક એન્ટ્રી!</div>'
                            f'</div>'
                            f'<div class="target-item" style="border-left: 3px solid #10B981;"><div class="target-item-title" style="color: #34D399;">Target 1 (1:1.5)</div><div class="target-item-val" style="color: #34D399;">{row["Target 1 (₹)"]}</div></div>'
                            f'<div class="target-item" style="border-left: 3px solid #06B6D4;"><div class="target-item-title" style="color: #38BDF8;">Target 2 (1:2.5)</div><div class="target-item-val" style="color: #38BDF8;">{row["Target 2 (₹)"]}</div></div>'
                            f'<div class="target-item" style="border-left: 3px solid #EF4444;"><div class="target-item-title" style="color: #F87171;">Stop Loss (1H Low)</div><div class="target-item-val" style="color: #F87171;">{row["Stop Loss (1H)"]}</div></div>'
                            f'</div>'
                        )
                    elif "Buy on Dips" in row["Signal"]:
                        targets_snippet = (
                            f'<div class="targets-row">'
                            f'<div class="target-item" style="border-left: 3px solid #06B6D4; grid-column: span 3; background: rgba(6, 182, 212, 0.08);">'
                            f'<div class="target-item-title" style="color: #38BDF8;">⏳ PULLBACK IN PROGRESS • ૧ કલાકમાં પુલબેક ચાલુ છે</div>'
                            f'<div style="font-size: 11px; color: #E2E8F0; margin-top: 2px;">🛑 <b>ઉતાવળે ખરીદી ના કરો!</b> Daily મજબૂત તેજીમાં છે, પણ 1-Hour માં હજુ Dip ચાલે છે. <b>1-Hour માં Green લાઈન Red લાઈન ઉપર ક્રોસ (Bull Cross ⬆️) કરે ત્યારે જ સ્નાઈપર બાય એન્ટ્રી કરવી!</b></div>'
                            f'</div>'
                            f'<div class="target-item" style="border-left: 3px solid #10B981;"><div class="target-item-title" style="color: #34D399;">Potential Target 1</div><div class="target-item-val" style="color: #34D399;">{row["Target 1 (₹)"]}</div></div>'
                            f'<div class="target-item" style="border-left: 3px solid #06B6D4;"><div class="target-item-title" style="color: #38BDF8;">Potential Target 2</div><div class="target-item-val" style="color: #38BDF8;">{row["Target 2 (₹)"]}</div></div>'
                            f'<div class="target-item" style="border-left: 3px solid #EF4444;"><div class="target-item-title" style="color: #F87171;">Stop Loss (1H Low)</div><div class="target-item-val" style="color: #F87171;">{row["Stop Loss (1H)"]}</div></div>'
                            f'</div>'
                        )
                    elif "Sniper Short" in row["Signal"]:
                        targets_snippet = (
                            f'<div class="targets-row">'
                            f'<div class="target-item" style="border-left: 3px solid #EF4444; grid-column: span 3; background: rgba(239, 68, 68, 0.08);">'
                            f'<div class="target-item-title" style="color: #F87171;">🩸 SNIPER SHORT SETUP • ઉછાળે શોર્ટ સેટઅપ</div>'
                            f'<div style="font-size: 11px; color: #CBD5E1; margin-top: 2px;">💡 Put Buy (PE): <b>₹{row.get("pe_strike", "-")}</b> | Call Sell (CE): <b>&gt; ₹{row.get("ce_strike", "-")}</b> • 1H Rejection સાથે શોર્ટ એન્ટ્રી!</div>'
                            f'</div>'
                            f'<div class="target-item" style="border-left: 3px solid #F87171;"><div class="target-item-title" style="color: #FCA5A5;">Target 1 (1:1.5)</div><div class="target-item-val" style="color: #F87171;">{row["Target 1 (₹)"]}</div></div>'
                            f'<div class="target-item" style="border-left: 3px solid #EF4444;"><div class="target-item-title" style="color: #F87171;">Target 2 (1:2.5)</div><div class="target-item-val" style="color: #EF4444;">{row["Target 2 (₹)"]}</div></div>'
                            f'<div class="target-item" style="border-left: 3px solid #F59E0B;"><div class="target-item-title" style="color: #FCD34D;">Stop Loss (1H)</div><div class="target-item-val" style="color: #FCD34D;">{row["Stop Loss (1H)"]}</div></div>'
                            f'</div>'
                        )
                    elif "Bullish Spread" in row["Signal"] or bool(row.get("is_bullish_spread", False)):
                        adx_v = row.get("adx", 18.0)
                        p_di = row.get("plus_di", 20.0)
                        m_di = row.get("minus_di", 20.0)
                        span_v = row.get("span_20d", 8.0)
                        curr_px = float(row.get("Price (₹)", 0.0) or 0.0)
                        _step = 20 if curr_px < 500 else (50 if curr_px < 2500 else 100)
                        is_r3_now = bool(row.get("is_r3_radar", False))
                        if is_r3_now:
                            buy_ce = int(round(curr_px / _step) * _step)
                            sell_ce = int(max(buy_ce + 2 * _step, round(float(row.get("tc_high", buy_ce + 2 * _step)) / _step) * _step))
                            spread_title = "📈 BULL CALL SPREAD (DEBIT • GFS + R3 ROCKET)"
                            spread_desc = "⚡ R3 મોમેન્ટમ ચાલુ છે — Naked Call Sell ન કરશો! બ્રેકઆઉટ લાભ માટે Defined-Risk Call Spread વાપરો."
                            leg1_lbl, leg1_val, leg1_col = "Buy CE (ATM)", f"{buy_ce} CE", "#10B981"
                            leg2_lbl, leg2_val, leg2_col = "Sell CE (Hedge)", f"{sell_ce} CE", "#F59E0B"
                            max_risk_lbl = "Defined Debit Risk"
                        else:
                            sell_pe = int(float(row.get("tc_low", curr_px * 0.97)) // _step * _step)
                            if sell_pe >= curr_px:
                                sell_pe = int((curr_px // _step) * _step) - _step
                            buy_pe = max(_step, sell_pe - _step)
                            spread_title = "📈 BULL PUT SPREAD (CREDIT • GFS WATCH)"
                            spread_desc = "💡 GFS બુલિશ વોચ છે — સાઈડવેઝ કે અપસાઈડ બંનેમાં થીટા ડીકેનો લાભ! ફિક્સ લિમિટેડ રિસ્ક (Call Sell ટાળો)."
                            leg1_lbl, leg1_val, leg1_col = "Sell PE (Support)", f"{sell_pe} PE", "#38BDF8"
                            leg2_lbl, leg2_val, leg2_col = "Buy PE (Hedge)", f"{buy_pe} PE", "#10B981"
                            max_risk_lbl = "Defined Credit Risk"
                        targets_snippet = (
                            f'<div class="targets-row">'
                            f'<div class="target-item" style="border-left: 3px solid #10B981; grid-column: span 3; background: rgba(16, 185, 129, 0.10);">'
                            f'<div class="target-item-title" style="color: #34D399;">{spread_title}</div>'
                            f'<div style="font-size: 11px; color: #CBD5E1; margin-top: 3px;">'
                            f'📊 <b>ADX (14):</b> {adx_v:.1f} &nbsp;|&nbsp; '
                            f'<b>+DI:</b> {p_di:.1f} &nbsp;|&nbsp; <b>-DI:</b> {m_di:.1f} &nbsp;|&nbsp; '
                            f'<b>20D Range:</b> {span_v:.1f}%'
                            f'</div>'
                            f'<div style="font-size: 11px; color: #A7F3D0; margin-top: 2px;">{spread_desc}</div>'
                            f'</div>'
                            f'<div class="target-item" style="border-left: 3px solid {leg1_col};"><div class="target-item-title" style="color: {leg1_col};">{leg1_lbl}</div><div class="target-item-val" style="color: {leg1_col};">{leg1_val}</div></div>'
                            f'<div class="target-item" style="border-left: 3px solid {leg2_col};"><div class="target-item-title" style="color: {leg2_col};">{leg2_lbl}</div><div class="target-item-val" style="color: {leg2_col};">{leg2_val}</div></div>'
                            f'<div class="target-item" style="border-left: 3px solid #34D399;"><div class="target-item-title" style="color: #6EE7B7;">Risk Type</div><div class="target-item-val" style="color: #D1FAE5; font-size: 12px;">{max_risk_lbl}</div></div>'
                            f'</div>'
                        )
                    elif "Option Selling" in row["Signal"]:
                        adx_v = row.get("adx", 18.0)
                        p_di = row.get("plus_di", 20.0)
                        m_di = row.get("minus_di", 20.0)
                        d_diff = row.get("di_diff", 0.0)
                        span_v = row.get("span_20d", 8.0)
                        targets_snippet = (
                            f'<div class="targets-row">'
                            f'<div class="target-item" style="border-left: 3px solid #A855F7; grid-column: span 3; background: rgba(168, 85, 247, 0.08);">'
                            f'<div class="target-item-title" style="color: #C084FC;">⚖️ OPTION SELLING SETUP (SHORT STRANGLE / RANGE-BOUND)</div>'
                            f'<div style="font-size: 11px; color: #CBD5E1; margin-top: 3px;">'
                            f'📊 <b>ADX (14):</b> <span style="color: #34D399; font-weight: 700;">{adx_v:.1f}</span> (શાંત/ટ્રેન્ડલેસ) &nbsp;|&nbsp; '
                            f'<b>+DI:</b> {p_di:.1f} &nbsp;|&nbsp; <b>-DI:</b> {m_di:.1f} (Diff: <b>{d_diff:.1f}</b>) &nbsp;|&nbsp; '
                            f'<b>20D Range:</b> <b>{span_v:.1f}%</b>'
                            f'</div>'
                            f'<div style="font-size: 11px; color: #94A3B8; margin-top: 2px;">💡 બંને બાજુ OTM CE & PE વેચીને <b>થીટા ડીકે (Theta Decay)</b> મેળવો.</div>'
                            f'</div>'
                            f'<div class="target-item" style="border-left: 3px solid #EC4899;"><div class="target-item-title" style="color: #F472B6;">Call Sell (CE Resist)</div><div class="target-item-val" style="color: #F472B6;">&gt; ₹{row["tc_high"]:.1f}</div></div>'
                            f'<div class="target-item" style="border-left: 3px solid #38BDF8;"><div class="target-item-title" style="color: #38BDF8;">Put Sell (PE Support)</div><div class="target-item-val" style="color: #38BDF8;">&lt; ₹{row["tc_low"]:.1f}</div></div>'
                            f'<div class="target-item" style="border-left: 3px solid #A855F7;"><div class="target-item-title" style="color: #C084FC;">Safe Expiry Range</div><div class="target-item-val" style="color: #DDD6FE;">₹{row["tc_low"]:.0f} - ₹{row["tc_high"]:.0f}</div></div>'
                            f'</div>'
                        )
                    elif ("Sell" in row["Signal"] or "Bearish" in row["Signal"] or "Short on Bounce" in row["Signal"]):
                        targets_snippet = (
                            f'<div class="targets-row">'
                            f'<div class="target-item" style="border-left: 3px solid #EF4444; grid-column: span 3; background: rgba(239, 68, 68, 0.08);">'
                            f'<div class="target-item-title" style="color: #F87171;">⚠️ ટ્રેડિંગ નિર્ણય (Trading Verdict)</div>'
                            f'<div style="font-size: 13px; color: #FCA5A5; font-weight: 600; margin-top: 2px;">🛑 મંદીનું દબાણ છે • નવી ખરીદી બિલકુલ ટાળવી • 1H રીજેક્શનની રાહ જુઓ</div>'
                            f'</div>'
                            f'</div>'
                        )
                    else:
                        targets_snippet = (
                            f'<div class="targets-row">'
                            f'<div class="target-item" style="border-left: 3px solid #10B981;"><div class="target-item-title" style="color: #34D399;">Target 1</div><div class="target-item-val" style="color: #34D399;">{row["Target 1 (₹)"]}</div></div>'
                            f'<div class="target-item" style="border-left: 3px solid #06B6D4;"><div class="target-item-title" style="color: #38BDF8;">Target 2</div><div class="target-item-val" style="color: #38BDF8;">{row["Target 2 (₹)"]}</div></div>'
                            f'<div class="target-item" style="border-left: 3px solid #EF4444;"><div class="target-item-title" style="color: #F87171;">Stop Loss</div><div class="target-item-val" style="color: #F87171;">{row["Stop Loss (1H)"]}</div></div>'
                            f'</div>'
                        )
                    
                    r3_banner = ""
                    if row.get("is_r3_radar"):
                        otm_ce = row.get("otm_call_strike", "-")
                        r1_v = row.get("r1", 0)
                        r2_v = row.get("r2", 0)
                        r3_v = row.get("r3", 0)
                        p_v = row.get("pivot_p", 0)
                        is_confirmed_buy = row.get("is_sniper_buy", False) or ("Sniper Dip Buy" in str(row.get("Signal", "")))
                        
                        badge_text = "🚀 100% CONFIRMED BUY" if is_confirmed_buy else "OPTION LEADS FUTURE"
                        badge_bg = "#10B981" if is_confirmed_buy else "#D97706"
                        border_color = "#10B981" if is_confirmed_buy else "#F59E0B"
                        title_text = "⚡ R3 OPTION ROCKET (૧૦૦% કન્ફર્મ ખરીદી સેટઅપ)" if is_confirmed_buy else "⚡ R3 OPTION ROCKET SETUP"
                        
                        confirm_line = ""
                        if is_confirmed_buy:
                            confirm_line = f'<div style="color: #34D399; font-weight: 700; margin-bottom: 4px;">✅ <b>૧૦૦% કન્ફર્મ એન્ટ્રી:</b> ૧ કલાકમાં Bull Cross થઈ ગયું છે. <b>₹{otm_ce} CE</b> અથવા સ્ટોકમાં તાત્કાલિક એન્ટ્રી લેવી!</div>'
                            
                        r3_banner = (
                            f'<div style="margin-top: 10px; background: linear-gradient(135deg, rgba(245, 158, 11, 0.14) 0%, rgba(217, 119, 6, 0.2) 100%); border: 1.5px solid {border_color}; border-radius: 10px; padding: 11px 13px; box-shadow: 0 4px 16px rgba(245, 158, 11, 0.22);">'
                            f'<div style="display: flex; justify-content: space-between; align-items: center;">'
                            f'<span style="font-size: 12px; font-weight: 800; color: #FCD34D; letter-spacing: 0.5px;">{title_text}</span>'
                            f'<span style="font-size: 10px; font-weight: 700; color: #FFFFFF; background: {badge_bg}; padding: 2px 7px; border-radius: 4px;">{badge_text}</span>'
                            f'</div>'
                            f'<div style="font-size: 11px; color: #FEF3C7; margin-top: 6px; line-height: 1.45;">'
                            f'{confirm_line}'
                            f'🚀 <b>વોચલિસ્ટ કોલ:</b> <b style="color: #38BDF8; font-size: 13px;">₹{otm_ce} CE</b> • <b>રૂલ:</b> જ્યારે આ OTM CE તેના પોતાના <b>Daily R3</b> ને ક્રોસ કરે ત્યારે એન્ટ્રી!<br>'
                            f'🛡️ <b>SL:</b> ઓપ્શન કેન્ડલ Low | 🎯 <b>Target:</b> 100% થી 200%+ (Double/Multibagger)<br>'
                            f'📊 <b>Spot Pivot Levels:</b> P: ₹{p_v:.1f} • R1: ₹{r1_v:.1f} • R2: ₹{r2_v:.1f} • R3: ₹{r3_v:.1f}'
                            f'</div>'
                            f'</div>'
                        )
                    
                    gfs_badge_str = row.get("gfs_badge", "")
                    gfs_pill = f'<span style="font-size: 10px; font-weight: 700; color: #34D399; background: rgba(16, 185, 129, 0.15); padding: 2px 7px; border-radius: 6px; border: 1px solid rgba(16, 185, 129, 0.3);">{gfs_badge_str}</span>' if gfs_badge_str and "NEUTRAL" not in gfs_badge_str else ""
                    div_pill = '<span style="font-size: 10px; font-weight: 700; color: #FCD34D; background: rgba(245, 158, 11, 0.2); padding: 2px 7px; border-radius: 6px; border: 1px solid rgba(245, 158, 11, 0.4);">💥 Bullish Div</span>' if row.get("has_bull_div") else ""
                    card_badges = f'<div style="display: flex; gap: 6px; margin-top: 4px;">{gfs_pill}{div_pill}</div>' if (gfs_pill or div_pill) else ''
                    card_html = (
                        f'<div class="stock-card">'
                        f'<div style="display: flex; justify-content: space-between; align-items: flex-start;">'
                        f'<div><div style="font-size: 22px; font-weight: 800; color: #FFFFFF; font-family: monospace; letter-spacing: -0.5px;">{row["Symbol"]}</div><div style="font-size: 11px; color: #94A3B8; font-weight: 500;">NSE • Equity Segment</div>{card_badges}</div>'
                        f'<div style="text-align: right;"><div style="font-size: 20px; font-weight: 800; color: #F8FAFC; font-family: monospace;">₹{row["Price (₹)"]:.2f}</div><span style="font-size: 12px; font-weight: 700; color: {chg_color}; background: {chg_bg}; padding: 2px 8px; border-radius: 6px;">{chg_arrow} {chg:+.2f}%</span></div>'
                        f'</div>'
                        f'<div style="margin: 12px 0 10px 0; display: flex; justify-content: space-between; align-items: center;"><span class="signal-pill {pill_cls}">{row["Signal"]}</span><span style="font-size: 12px; font-weight: 700; color: #E2E8F0; background: rgba(255,255,255,0.06); padding: 3px 10px; border-radius: 8px; border: 1px solid rgba(255,255,255,0.08);">Confluence: <span style="color: #38BDF8;">{row["Score"]}%</span></span></div>'
                        f'<div style="display: flex; flex-wrap: wrap; gap: 8px; font-size: 11px; color: #94A3B8; margin-bottom: 8px;">'
                        f'<span style="background: rgba(15,23,42,0.8); padding: 4px 8px; border-radius: 6px; border: 1px solid rgba(255,255,255,0.05);">🚀 Daily HM: <b style="color: #F1F5F9;">{row.get("Daily HM", "-")}</b></span>'
                        f'<span style="background: rgba(15,23,42,0.8); padding: 4px 8px; border-radius: 6px; border: 1px solid rgba(255,255,255,0.05);">⚡ 1H Trigger: <b style="color: #F1F5F9;">{row["1H Trigger"]}</b></span>'
                        f'<span style="background: rgba(15,23,42,0.8); padding: 4px 8px; border-radius: 6px; border: 1px solid rgba(255,255,255,0.05);">📊 1H Vol: <b style="color: #F1F5F9;">{row["1H Vol Ratio"]}</b></span>'
                        f'<span style="background: rgba(15,23,42,0.8); padding: 4px 8px; border-radius: 6px; border: 1px solid rgba(255,255,255,0.05);">🎯 Pivot: <b style="color: #FCD34D;">{row.get("pivot_status", "-")}</b></span>'
                        f'</div>'
                        f'{targets_snippet}'
                        f'{r3_banner}'
                        f'</div>'
                    )
                    with cols[col_idx]:
                        st.html(card_html)
            else:
                # OPTION B: Pro Data Table
                table_cols = [
                    "Symbol", "Price (₹)", "Change (%)", "Signal", "Score",
                    "gfs_badge", "Daily HM", "1H Trigger", "pivot_status", "otm_call_strike",
                    "Target 1 (₹)", "Target 2 (₹)", "Stop Loss (1H)",
                    "1H Vol Ratio", "Daily TC Band"
                ]
                existing_cols = [c for c in table_cols if c in filtered_df.columns]
                st.dataframe(
                    filtered_df[existing_cols],
                    width="stretch",
                    hide_index=True,
                    column_config={
                        "gfs_badge": st.column_config.TextColumn(
                            "GFS Swing Setup"
                        ),
                        "Score": st.column_config.NumberColumn(
                            "Score (%)",
                            format="%d%%"
                        ),
                        "Change (%)": st.column_config.NumberColumn(
                            "Change (%)",
                            format="%+.2f%%"
                        ),
                        "Price (₹)": st.column_config.NumberColumn(
                            "Price (₹)",
                            format="₹%.2f"
                        ),
                        "pivot_status": st.column_config.TextColumn(
                            "Daily Pivot Level"
                        ),
                        "otm_call_strike": st.column_config.NumberColumn(
                            "R3 Watch CE",
                            format="₹%d CE"
                        )
                    }
                )
        
        # Candlestick Inspector
        st.divider()
        st.subheader("🔍 સ્કેન કરેલા સ્ટોકનો લાઈવ કેન્ડલસ્ટિક ચાર્ટ જુઓ:")
        available_syms = df_res["FullSymbol"].tolist()
        inspect_sym = st.selectbox("ચાર્ટ જોવા માટે સ્ટોક પસંદ કરો:", options=available_syms, index=0)
        
        if inspect_sym:
            with st.spinner(f"{inspect_sym} માટે કેન્ડલસ્ટિક ચાર્ટ લોડ થઈ રહ્યો છે..."):
                q_df_d = None
                q_df_1h = None
                try:
                    from core.charts import fetch_fyers_chart_df
                    q_df_d = fetch_fyers_chart_df(inspect_sym, interval="D", days=180)
                    q_df_1h = fetch_fyers_chart_df(inspect_sym, interval="1h", days=45)
                except Exception:
                    pass

                if q_df_d is None or q_df_d.empty:
                    try:
                        t = yf.Ticker(inspect_sym)
                        q_df_d = t.history(period="1y", interval="1d").dropna(subset=['Close', 'High', 'Low', 'Volume'])
                    except Exception:
                        q_df_d = pd.DataFrame()

                if q_df_1h is None or q_df_1h.empty:
                    try:
                        t = yf.Ticker(inspect_sym)
                        q_df_1h = t.history(period="1mo", interval="1h").dropna(subset=['Close', 'High', 'Low', 'Volume'])
                    except Exception:
                        q_df_1h = pd.DataFrame()

                if not q_df_d.empty:
                    q_df_d = calculate_volume_analysis(calculate_trend_craft_ict(calculate_hilega_milega(q_df_d)))
                if not q_df_1h.empty:
                    q_df_1h = calculate_volume_analysis(calculate_trend_craft_ict(calculate_hilega_milega(q_df_1h)))
                
                chart_col_tv, chart_col1, chart_col2 = st.tabs([
                    "📊 GGPATEL VIEW (ઇન્ટરેક્ટિવ)",
                    "⚡ 1-Hour Confluence Chart",
                    "⏰ Daily Confluence Chart"
                ])
                with chart_col_tv:
                    render_tradingview_widget(inspect_sym, df=q_df_d, height=520)
                with chart_col1:
                    if not q_df_1h.empty:
                        c_1h = plot_candlestick_triple_chart(q_df_1h, title_prefix=f"{inspect_sym} 1-Hour", lookback=80, is_hourly=True)
                        st.altair_chart(c_1h, width="stretch")
                with chart_col2:
                    if not q_df_d.empty:
                        c_d = plot_candlestick_triple_chart(q_df_d, title_prefix=f"{inspect_sym} Daily", lookback=100, is_hourly=False)
                        st.altair_chart(c_d, width="stretch")
    else:
        st.markdown(
            """
            <div style="background: linear-gradient(135deg, rgba(30, 41, 59, 0.7) 0%, rgba(15, 23, 42, 0.9) 100%);
                        border: 1px dashed rgba(56, 189, 248, 0.35); border-radius: 14px; padding: 36px 24px; text-align: center; margin-top: 18px;">
                <div style="font-size: 36px; margin-bottom: 12px;">🎯 🚀</div>
                <h3 style="color: #F8FAFC; margin-bottom: 8px; font-weight: 700;">કોન્ફ્લુઅન્સ પ્રો માર્કેટ સ્કેનર તૈયાર છે</h3>
                <p style="color: #94A3B8; font-size: 14px; max-width: 640px; margin: 0 auto 20px auto; line-height: 1.6;">
                    બજારના ૧૮૧+ F&O સ્ટોક્સનું <b>4-Timeframe Confluence</b> (1-Hour + Daily + Weekly + Monthly), Hilega-Milega, VPA Volume અને R3 Option Radar સાથે લાઈવ એનાલિસિસ કરવા માટે ઉપરનું <b>"🚀 Scan Market Now"</b> બટન દબાવો.
                </p>
                <div style="display: inline-flex; gap: 12px; flex-wrap: wrap; justify-content: center;">
                    <span style="background: rgba(56, 189, 248, 0.15); border: 1px solid rgba(56, 189, 248, 0.3); color: #38BDF8; padding: 6px 14px; border-radius: 20px; font-size: 12.5px; font-weight: 600;">⚡ FYERS API v3 સંચાલિત</span>
                    <span style="background: rgba(16, 185, 129, 0.15); border: 1px solid rgba(16, 185, 129, 0.3); color: #34D399; padding: 6px 14px; border-radius: 20px; font-size: 12.5px; font-weight: 600;">🎯 6 મલ્ટીપલ સ્ટ્રેટેજી ફિલ્ટર્સ</span>
                    <span style="background: rgba(245, 158, 11, 0.15); border: 1px solid rgba(245, 158, 11, 0.3); color: #FCD34D; padding: 6px 14px; border-radius: 20px; font-size: 12.5px; font-weight: 600;">🛡️ પ્રિસિઝન સ્ટોપલોસ & ટાર્ગેટ્સ</span>
                </div>
            </div>
            """,
            unsafe_allow_html=True
        )


# =============================================================
# TAB 1.5: FYERS AUTO-ALGO TRADING COCKPIT
# =============================================================
if selected_module == "🤖 Fyers Auto-Algo Cockpit (ઓટો-આલ્ગો ટ્રેડિંગ)":
    # Run a live check/update on active positions
    try:
        monitor_and_manage_algo_positions()
    except Exception as e_pos:
        pass

    algo_cfg = load_algo_config()
    # Instant bidirectional sync between session state and config on disk
    if "toggle_algo_master" in st.session_state:
        if st.session_state["toggle_algo_master"] != algo_cfg.get("is_enabled", False):
            algo_cfg["is_enabled"] = bool(st.session_state["toggle_algo_master"])
            save_algo_config(algo_cfg)
    if "radio_algo_mode" in st.session_state:
        if st.session_state["radio_algo_mode"] != algo_cfg.get("mode", "PAPER"):
            algo_cfg["mode"] = str(st.session_state["radio_algo_mode"])
            save_algo_config(algo_cfg)

    algo_trades_state = load_algo_trades()
    active_algo_trades = algo_trades_state.get("active_trades", [])
    closed_algo_trades = algo_trades_state.get("closed_trades", [])
    daily_summary = algo_trades_state.get("daily_summary", {})

    is_algo_active = bool(algo_cfg.get("is_enabled", False))
    algo_mode = algo_cfg.get("mode", "PAPER")
    is_kill_switch = bool(algo_cfg.get("kill_switch_triggered", False))

    status_badge_color = "#10B981" if is_algo_active else "#F59E0B"
    status_badge_text = "🟢 ALGO ACTIVE (દોડે છે)" if is_algo_active else "⏸️ ALGO PAUSED (સ્થગિત છે)"
    mode_badge_color = "#38BDF8" if algo_mode == "PAPER" else "#10B981"
    mode_badge_text = "📄 PAPER TRADING (શૂન્ય જોખમ)" if algo_mode == "PAPER" else "⚡ LIVE FYERS BROKER"
    kill_badge_color = "#EF4444" if is_kill_switch else "#10B981"
    kill_badge_text = "🚨 KILL-SWITCH ACTIVE" if is_kill_switch else "🛡️ RISK SAFE"

    # Header Dashboard
    algo_header_html = f"""
    <div style="background: linear-gradient(135deg, rgba(30, 41, 59, 0.9) 0%, rgba(15, 23, 42, 0.98) 100%);
                border: 1px solid rgba(255,255,255,0.08); border-radius: 16px; padding: 22px 26px; margin-bottom: 22px;
                box-shadow: 0 8px 25px rgba(0,0,0,0.35);">
        <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 14px;">
            <div>
                <div style="font-size: 24px; font-weight: 800; color: #FFFFFF; display: flex; align-items: center; gap: 12px;">
                    🤖 FYERS AUTO-ALGO TRADING COCKPIT
                    <span style="font-size: 11px; font-weight: 700; background: {status_badge_color}22; color: {status_badge_color};
                                 border: 1px solid {status_badge_color}; padding: 4px 10px; border-radius: 9999px;">
                        {status_badge_text}
                    </span>
                    <span style="font-size: 11px; font-weight: 700; background: {mode_badge_color}22; color: {mode_badge_color};
                                 border: 1px solid {mode_badge_color}; padding: 4px 10px; border-radius: 9999px;">
                        {mode_badge_text}
                    </span>
                    <span style="font-size: 11px; font-weight: 700; background: {kill_badge_color}22; color: {kill_badge_color};
                                 border: 1px solid {kill_badge_color}; padding: 4px 10px; border-radius: 9999px;">
                        {kill_badge_text}
                    </span>
                </div>
                <div style="font-size: 13px; color: #94A3B8; margin-top: 6px;">
                    Fyers API v3 સ્માર્ટ આલ્ગો: <b>૫-મિનિટ ફાસ્ટ સ્નાઈપર</b> + <b>Daily Option R3 Breakout</b> પર ઓટો બાય,
                    Target 1 પર <b>૫૦% નફો + Trailing SL to Cost (Zero Risk)</b>, Target 2 પર <b>૩૦%</b> અને <b>૧૫:૧૫ EOD Square-off</b>.
                </div>
            </div>
            <div style="text-align: right;">
                <span style="font-size: 12px; font-weight: 700; color: #F59E0B; background: rgba(245, 158, 11, 0.12);
                             border: 1px solid rgba(245, 158, 11, 0.3); padding: 6px 14px; border-radius: 10px;">
                    ⚡ Institutional 3-Stage Profit Scaling
                </span>
            </div>
        </div>
    </div>
    """
    st.html(algo_header_html)

    # Auto refresh if algo is active
    if is_algo_active and st_autorefresh:
        st_autorefresh(interval=20 * 1000, key="algo_cockpit_autorefresh")

    # Summary KPI Cards
    daily_realized = float(daily_summary.get("realized_pnl", 0.0))
    daily_unrealized = sum(float(t.get("unrealized_pnl", 0.0)) for t in active_algo_trades)
    total_trades_count = int(daily_summary.get("total_trades", len(closed_algo_trades)))
    winning_count = int(daily_summary.get("winning_trades", 0))
    losing_count = int(daily_summary.get("losing_trades", 0))
    breakeven_count = int(daily_summary.get("breakeven_trades", 0))
    win_rate = (winning_count / max(1, total_trades_count)) * 100.0 if total_trades_count > 0 else 0.0

    kpi1, kpi2, kpi3, kpi4, kpi5 = st.columns(5)
    with kpi1:
        st.metric(
            label="💵 દૈનિક Realized P&L",
            value=f"₹{daily_realized:+,.2f}",
            delta=f"{'+' if daily_realized >= 0 else ''}{daily_realized:.2f}",
            delta_color="normal"
        )
    with kpi2:
        st.metric(
            label="📊 ઓપન Unrealized P&L",
            value=f"₹{daily_unrealized:+,.2f}",
            delta=f"{'+' if daily_unrealized >= 0 else ''}{daily_unrealized:.2f}",
            delta_color="normal"
        )
    with kpi3:
        st.metric(
            label="🎯 ખુલ્લી પોઝિશન (Active)",
            value=f"{len(active_algo_trades)} / {algo_cfg.get('max_open_positions', 2)}"
        )
    with kpi4:
        be_tag = f" - {breakeven_count}BE" if breakeven_count > 0 else ""
        win_rate_display = f"{win_rate:.1f}%" if total_trades_count > 0 else "— (ચાલુ)"
        win_rate_delta = f"{winning_count}W - {losing_count}L{be_tag}" if total_trades_count > 0 else f"{len(active_algo_trades)} પોઝિશન ચાલુ"
        st.metric(
            label="📈 વિન-રેટ (Win Rate)",
            value=win_rate_display,
            delta=win_rate_delta
        )
    with kpi5:
        max_daily_l = float(algo_cfg.get("daily_max_loss", 3000.0))
        rem_loss_buffer = max(0.0, max_daily_l + min(0.0, daily_realized))
        st.metric(
            label="🛡️ Kill-Switch Buffer",
            value=f"₹{rem_loss_buffer:,.0f}",
            delta="બચેલી મર્યાદા" if not is_kill_switch else "TRIGGERED",
            delta_color="off" if is_kill_switch else "normal"
        )

    st.markdown("<div style='height: 14px;'></div>", unsafe_allow_html=True)

    # Master Control Deck & Risk Guardian Settings
    col_ctrl, col_emg = st.columns([3.2, 1.3])
    with col_ctrl:
        with st.expander("⚙️ આલ્ગો કંટ્રોલ અને રિસ્ક મેનેજમેન્ટ સેટિંગ્સ (Configure Algo & Risk)", expanded=True):
            st.markdown("##### 🎛️ મુખ્ય સંચાલન (Master Operations)")
            def on_master_toggle_flip():
                val = bool(st.session_state.get("toggle_algo_master", False))
                c = load_algo_config()
                c["is_enabled"] = val
                save_algo_config(c)

            def on_master_mode_flip():
                m_val = str(st.session_state.get("radio_algo_mode", "PAPER"))
                c = load_algo_config()
                c["mode"] = m_val
                save_algo_config(c)

            c_m1, c_m2, c_m3 = st.columns([1.5, 1.8, 1.5])
            with c_m1:
                new_enabled = st.toggle(
                    "🚀 ઓટો-આલ્ગો ચાલુ કરો (Master Toggle)",
                    value=is_algo_active,
                    key="toggle_algo_master",
                    on_change=on_master_toggle_flip
                )
                if new_enabled != is_algo_active:
                    algo_cfg["is_enabled"] = new_enabled
                    save_algo_config(algo_cfg)
                    is_algo_active = new_enabled
                    st.rerun()

            with c_m2:
                mode_options = ["PAPER", "LIVE"]
                curr_mode_idx = 0 if algo_mode == "PAPER" else 1
                new_mode = st.radio(
                    "ટ્રેડિંગ મોડ (Trading Mode):",
                    options=mode_options,
                    index=curr_mode_idx,
                    format_func=lambda x: "📄 Paper Trading (વર્ચ્યુઅલ ડેમો - શૂન્ય જોખમ)" if x == "PAPER" else "⚡ Live Fyers API (ઓરિજિનલ બ્રોકર ઓર્ડર)",
                    horizontal=True,
                    key="radio_algo_mode",
                    on_change=on_master_mode_flip
                )
                if new_mode != algo_mode:
                    algo_cfg["mode"] = new_mode
                    save_algo_config(algo_cfg)
                    algo_mode = new_mode
                    st.rerun()
            with c_m3:
                if is_kill_switch:
                    if st.button("🔄 Reset Kill-Switch", key="btn_reset_kill_switch", help="દૈનિક કિલ-સ્વિચ રીસેટ કરો"):
                        algo_cfg["kill_switch_triggered"] = False
                        save_algo_config(algo_cfg)
                        st.success("✅ Kill-Switch રીસેટ થઈ ગઈ!")
                        st.rerun()

            st.markdown("---")
            c_b1, c_b2 = st.columns([3, 2])
            with c_b1:
                basket_opts = ["ALL", "INDICES", "MOMENTUM"]
                curr_b_val = algo_cfg.get("trading_basket", "ALL")
                b_idx = 0 if curr_b_val == "ALL" else (1 if curr_b_val == "INDICES" else 2)
                new_basket = st.selectbox(
                    "🎯 આલ્ગો ટ્રેડિંગ બાસ્કેટ (Trading Universe Filter):",
                    options=basket_opts,
                    index=b_idx,
                    format_func=lambda x: "🚀 All F&O Stocks + Indices (બધા ૧૮૧ F&O સ્ટોક્સ + ૪ ઈન્ડેક્સ)" if x == "ALL" else ("👑 Only Indices (માત્ર NIFTY & BANKNIFTY)" if x == "INDICES" else "🔥 Top 35 Momentum Leaders (પસંદગીના ટોચના ૩૫ શેરો)"),
                    help="આલ્ગોએ કયા સ્ટોક્સ પર ઓટોમેટિક ઓર્ડર મૂકવો તે પસંદ કરો."
                )
            with c_b2:
                st.caption("💡 ફિલ્ટર સલાહ: ઈન્ડેક્સ માટે 'Only Indices' અથવા સમગ્ર F&O બજાર માટે 'All F&O Stocks + Indices' પસંદ કરો.")

            dir_opts = ["BOTH", "CALL_ONLY", "PUT_ONLY"]
            curr_d_val = algo_cfg.get("trading_direction", "BOTH")
            d_idx = 0 if curr_d_val == "BOTH" else (1 if curr_d_val == "CALL_ONLY" else 2)
            new_direction = st.radio(
                "🎯 આલ્ગો ટ્રેડિંગ દિશા (Trading Direction Mode):",
                options=dir_opts,
                index=d_idx,
                format_func=lambda x: "🔄 BOTH (Call & Put બંને - ઓલ-વેધર ૩૬૦°)" if x == "BOTH" else ("📈 ONLY CALLS (માત્ર તેજીના કૉલ)" if x == "CALL_ONLY" else "📉 ONLY PUTS (માત્ર મંદીના પુટ)"),
                horizontal=True,
                key="radio_trading_direction",
                help="બુલિશ (Call) અને બેરિશ (Put) બંને ટ્રેડ લેવા માટે BOTH પસંદ કરો."
            )

            st.markdown("##### 🛡️ સંસ્થાકીય જોખમ નિયંત્રણો (Institutional Risk Guards)")
            c_r1, c_r2, c_r3, c_r4 = st.columns(4)
            with c_r1:
                new_risk_trade = st.number_input(
                    "ટ્રેડ દીઠ મહત્તમ રિસ્ક (₹):",
                    min_value=200.0,
                    max_value=1000000.0,
                    value=float(algo_cfg.get("max_risk_per_trade", 1500.0)),
                    step=500.0,
                    help="મૂડીના ૧-૧.૫% થી વધુ રિસ્ક ક્યારેય ન લેવું."
                )
            with c_r2:
                new_cap_trade = st.number_input(
                    "ટ્રેડ દીઠ મહત્તમ મૂડી (₹):",
                    min_value=1000.0,
                    max_value=10000000.0,
                    value=float(algo_cfg.get("max_capital_per_trade", 15000.0)),
                    step=5000.0,
                    help="એક ઓપ્શન ટ્રેડમાં મહત્તમ કેટલા રૂપિયા વાપરવા (₹1 કરોડ સુધી મુક્ત)."
                )
            with c_r3:
                new_daily_loss = st.number_input(
                    "Daily Kill-Switch Max Loss (₹):",
                    min_value=500.0,
                    max_value=5000000.0,
                    value=float(algo_cfg.get("daily_max_loss", 3000.0)),
                    step=1000.0,
                    help="જો દિવસનો કુલ લોસ આ રકમ વટાવે તો આલ્ગો તાત્કાલિક ફ્રીઝ થઈ જશે!"
                )
            with c_r4:
                new_max_pos = st.number_input(
                    "મહત્તમ એકસાથે પોઝિશન:",
                    min_value=1,
                    max_value=25,
                    value=int(algo_cfg.get("max_open_positions", 2)),
                    step=1,
                    help="એક જ સમયે મહત્તમ કેટલી ખુલ્લી પોઝિશન રાખવી."
                )

            c_t1, c_t2, c_t3, c_t4 = st.columns(4)
            with c_t1:
                new_start_time = st.text_input("એન્ટ્રી શરૂ સમય (IST):", value=str(algo_cfg.get("start_time", "09:45")), help="સવારની અસ્થિરતા (09:15-09:45) થી બચવા માટે 09:45 શ્રેષ્ઠ છે.")
            with c_t2:
                new_end_time = st.text_input("નવી એન્ટ્રી બંધ સમય (IST):", value=str(algo_cfg.get("end_time", "15:00")))
            with c_t3:
                new_eod_time = st.text_input("Auto Square-off સમય (IST):", value=str(algo_cfg.get("auto_square_off_time", "15:15")))
            with c_t4:
                new_target_1_pct = st.number_input("Target 1 (+% Scaler):", min_value=10.0, max_value=80.0, value=float(algo_cfg.get("target_1_pct", 20.0)), step=5.0, help="૫૦% ક્વોન્ટિટી પર નફો બુક કરવાનો ટકાવારી ટાર્ગેટ (ઇન્ટ્રાડે માટે ૨૦% શ્રેષ્ઠ છે).")

            c_adv1, c_adv2, c_adv3 = st.columns(3)
            with c_adv1:
                new_nifty_filter = st.checkbox("🌐 NIFTY ટ્રેન્ડ ફિલ્ટર (Minervini Rule)", value=bool(algo_cfg.get("nifty_regime_filter", True)), help="માર્કેટ ટ્રેન્ડ નિયમ: નિફ્ટી તેજીમાં (+0.25%) હોય ત્યારે PUT બ્લોક, મંદીમાં (-0.25%) હોય ત્યારે CALL બ્લોક.")
            with c_adv2:
                new_climax_guard = st.checkbox("🛑 Anti-Climax Exhaustion Guard", value=bool(algo_cfg.get("exhaustion_climax_guard", True)), help="ઓપ્શન ૫૫% થી વધુ ઉછળી ચૂક્યો હોય કે શેરમાં ઓવરબોટ/ઓવરસોલ્ડ એક્ઝોશ્ન હોય ત્યારે ટોપ પર ખરીદી અટકાવે છે.")
            with c_adv3:
                new_breakeven_lock = st.checkbox("🛡️ +15% Breakeven Lock", value=bool(algo_cfg.get("breakeven_lock_enabled", True)), help="જો ઓપ્શન +૧૫% નફો ટચ કરે તો સ્ટોપલોસ તરત Cost (ખરીદ ભાવ) પર લોક થઈ જાય જેથી ક્યારેય ખોટ ન થાય (Minervini Zero-Risk Rule).")

            c_adv4, c_adv5, c_adv6 = st.columns(3)
            with c_adv4:
                new_vwap_filter = st.checkbox("📊 VWAP સંસ્થાકીય ફિલ્ટર", value=bool(algo_cfg.get("vwap_filter_enabled", True)), help="શેર VWAP ની ઉપર હોય ત્યારે જ Call અને નીચે હોય ત્યારે જ Put માન્ય ગણાય.")
            with c_adv5:
                new_adx_filter = st.checkbox("⚡ ADX ૨૦-૫૨ Trend ફિલ્ટર", value=bool(algo_cfg.get("adx_filter_enabled", True)), help="ADX < 20 (સાઇડવેઝ) અને ADX > 52 (ક્લાઇમેક્સ થાકેલા) ટ્રેડ્સ રોકે છે (Wilder & Raschke નિયમ).")
            with c_adv6:
                new_time_stop = st.checkbox("⏱️ ૪૫m Theta Time-Stop", value=bool(algo_cfg.get("time_stop_enabled", True)), help="૪૫ મિનિટ સુધી મોમેન્ટમ ન મળે અને ટ્રેડ ખોટમાં સાઇડવેઝ રહે ત્યારે જ એક્ઝિટ. સ્વસ્થ કોન્સોલિડેશનને સમય આપે છે.")

            if st.button("💾 સેટિંગ્સ સેવ કરો (Save Algo Settings)", type="primary", key="btn_save_algo_config"):
                algo_cfg["is_enabled"] = bool(st.session_state.get("toggle_algo_master", is_algo_active))
                algo_cfg["mode"] = str(st.session_state.get("radio_algo_mode", algo_mode))
                algo_cfg["trading_basket"] = new_basket
                algo_cfg["trading_direction"] = new_direction
                algo_cfg["max_risk_per_trade"] = float(new_risk_trade)
                algo_cfg["max_capital_per_trade"] = float(new_cap_trade)
                algo_cfg["daily_max_loss"] = float(new_daily_loss)
                algo_cfg["max_open_positions"] = int(new_max_pos)
                algo_cfg["start_time"] = str(new_start_time).strip()
                algo_cfg["end_time"] = str(new_end_time).strip()
                algo_cfg["auto_square_off_time"] = str(new_eod_time).strip()
                algo_cfg["target_1_pct"] = float(new_target_1_pct)
                algo_cfg["nifty_regime_filter"] = bool(new_nifty_filter)
                algo_cfg["exhaustion_climax_guard"] = bool(new_climax_guard)
                algo_cfg["breakeven_lock_enabled"] = bool(new_breakeven_lock)
                algo_cfg["trail_t1_to_cost"] = True
                algo_cfg["vwap_filter_enabled"] = bool(new_vwap_filter)
                algo_cfg["time_stop_enabled"] = bool(new_time_stop)
                algo_cfg["adx_filter_enabled"] = bool(new_adx_filter)
                save_algo_config(algo_cfg)
                st.success("✅ આલ્ગો સેટિંગ્સ સફળતાપૂર્વક સાચવવામાં આવી!")
                st.rerun()

    with col_emg:
        st.markdown(
            """
            <div style="background: rgba(239, 68, 68, 0.08); border: 1px solid rgba(239, 68, 68, 0.3);
                        border-radius: 12px; padding: 16px; text-align: center;">
                <div style="font-size: 14px; font-weight: 800; color: #EF4444; margin-bottom: 6px;">
                    🚨 ઈમરજન્સી કિલ-સ્વિચ
                </div>
                <div style="font-size: 12px; color: #CBD5E1; margin-bottom: 14px;">
                    તમામ ચાલુ પોઝિશનને એક ક્લિકમાં તાત્કાલિક બજારભાવે બંધ કરો અને આલ્ગો પોઝ કરો.
                </div>
            </div>
            """,
            unsafe_allow_html=True
        )
        if st.button("🚨 EMERGENCY SQUARE-OFF ALL", type="secondary", use_container_width=True, key="btn_emergency_square_off"):
            c_cnt, c_pnl = emergency_square_off_all_algo_trades()
            st.error(f"🛑 {c_cnt} પોઝિશન તાત્કાલિક સ્ક્વેર-ઓફ કરી દેવાઈ! P&L: ₹{c_pnl:+.2f}")
            time.sleep(1)
            st.rerun()

        if st.button("🧹 જૂની ઘોસ્ટ / નોન-FNO પોઝિશન સાફ કરો (Purge Ghost & Excluded Trades)", use_container_width=True, key="btn_purge_ghost_trades", help="જો કોઈ જૂની તારીખની કે અમાન્ય નોન-FNO પોઝિશન અટકી ગઈ હોય તો તેને કાયમ માટે સાફ/આર્કાઇવ કરો"):
            p_cnt = purge_stale_algo_trades()
            st.success(f"✅ {p_cnt} પોઝિશન્સ કાયમ માટે સાફ કરી દેવાઈ!")
            time.sleep(0.5)
            st.rerun()

    st.markdown("<div style='height: 18px;'></div>", unsafe_allow_html=True)

    # Section: Active Algo Positions
    st.markdown("### 🎯 લાઈવ આલ્ગો પોઝિશન (Live Active Positions)")
    if not active_algo_trades:
        st.info("ℹ️ હાલ કોઈ આલ્ગો પોઝિશન સક્રિય નથી. જ્યારે માર્કેટ સ્કેનરમાં ૧૦૦% કન્ફર્મ બાય સિગ્નલ મળશે ત્યારે અહીં ઓટોમેટિક ઓર્ડર દેખાશે.")
    else:
        for idx, tr in enumerate(active_algo_trades):
            sym = tr.get("symbol", "")
            c_name = tr.get("contract_name", sym)
            f_sym = tr.get("fyers_symbol", "")
            t_mode = tr.get("mode", "PAPER")
            e_price = float(tr.get("entry_price", 0.0))
            c_price = float(tr.get("current_price", e_price))
            rem_q = int(tr.get("remaining_qty", tr.get("initial_qty", 0)))
            init_q = int(tr.get("initial_qty", rem_q))
            sl = float(tr.get("stop_loss", 0.0))
            t1 = float(tr.get("target_1", 0.0))
            t2 = float(tr.get("target_2", 0.0))
            unrealized = float(tr.get("unrealized_pnl", (c_price - e_price) * rem_q))
            pnl_pct = float(tr.get("pnl_pct", ((c_price - e_price) / max(0.01, e_price)) * 100))
            t1_hit = bool(tr.get("t1_hit", False))
            t2_hit = bool(tr.get("t2_hit", False))

            pnl_color = "#10B981" if unrealized >= 0 else "#EF4444"
            mode_badge = "📄 PAPER" if t_mode == "PAPER" else "⚡ LIVE"
            zero_risk_badge = '<span style="background: rgba(16, 185, 129, 0.2); color: #34D399; border: 1px solid #10B981; padding: 2px 8px; border-radius: 9999px; font-size: 11px; font-weight: 700;">🛡️ ZERO RISK (Cost Trailed)</span>' if (t1_hit and sl >= e_price) else ''
            booked_val = float(tr.get("booked_pnl", 0.0) or 0.0)
            booked_badge = f'<span style="background: rgba(16, 185, 129, 0.2); color: #34D399; border: 1px solid #10B981; padding: 2px 8px; border-radius: 9999px; font-size: 11px; font-weight: 700; margin-left: 6px;">💰 બુક થયેલ નફો: +₹{booked_val:,.2f}</span>' if booked_val > 0 else ''

            with st.container():
                pos_card_html = (
                    f'<div style="background: rgba(30, 41, 59, 0.75); border: 1px solid rgba(255,255,255,0.1); '
                    f'border-radius: 12px; padding: 16px 20px; margin-bottom: 12px;">'
                    f'<div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px;">'
                    f'<div>'
                    f'<span style="font-size: 18px; font-weight: 800; color: #FFFFFF;">{c_name}</span> '
                    f'<span style="font-size: 11px; background: rgba(56, 189, 248, 0.15); color: #38BDF8; padding: 3px 8px; border-radius: 6px; margin-left: 8px;">{mode_badge}</span> '
                    f'<span style="font-size: 11px; background: {"rgba(16, 185, 129, 0.2)" if tr.get("opt_type", "CE") == "CE" else "rgba(239, 68, 68, 0.2)"}; color: {"#34D399" if tr.get("opt_type", "CE") == "CE" else "#F87171"}; padding: 3px 8px; border-radius: 6px; margin-left: 4px; font-weight: 700;">{"📈 CALL (CE)" if tr.get("opt_type", "CE") == "CE" else "📉 PUT (PE)"}</span> '
                    f'{zero_risk_badge} {booked_badge}'
                    f'<div style="font-size: 12px; color: #94A3B8; margin-top: 6px;">સિમ્બોલ: <code>{f_sym}</code> | એન્ટ્રી સમય: {tr.get("entry_time", "-")}</div>'
                    f'</div>'
                    f'<div style="text-align: right;">'
                    f'<div style="font-size: 20px; font-weight: 800; color: {pnl_color};">{"+" if unrealized >= 0 else ""}₹{unrealized:,.2f} ({"+" if pnl_pct >= 0 else ""}{pnl_pct:.2f}%)</div>'
                    f'<div style="font-size: 12px; color: #CBD5E1; margin-top: 2px;">LTP: <b>₹{c_price:.2f}</b> (ખરીદ ભાવ: ₹{e_price:.2f})</div>'
                    f'</div>'
                    f'</div>'
                    f'</div>'
                )
                st.markdown(pos_card_html, unsafe_allow_html=True)

                # Action and target tracking row
                p_c1, p_c2, p_c3, p_c4, p_c5 = st.columns([1.5, 1.5, 1.5, 1.5, 1.5])
                with p_c1:
                    st.caption(f"📦 બાકી ક્વોન્ટિટી: **{rem_q} / {init_q}**")
                with p_c2:
                    t1_icon = "✅ હાંસલ" if t1_hit else "⏳ લક્ષ્ય"
                    st.caption(f"🎯 Target 1: **₹{t1:.2f}** ({t1_icon})")
                with p_c3:
                    t2_icon = "✅ હાંસલ" if t2_hit else "⏳ લક્ષ્ય"
                    st.caption(f"🚀 Target 2: **₹{t2:.2f}** ({t2_icon})")
                with p_c4:
                    st.caption(f"🛑 Trailing SL: **₹{sl:.2f}**")
                with p_c5:
                    tr_id = str(tr.get("id") or tr.get("symbol") or idx)
                    if st.button(f"🚪 Exit Trade", key=f"btn_exit_algo_trd_{tr_id}", help="આ પોઝિશન તાત્કાલિક સ્ક્વેર-ઓફ કરો"):
                        ok_exit, exit_msg, exit_pnl = close_algo_trade_by_id(trade_id=tr_id, exit_reason="CLOSED (MANUAL EXIT)")
                        if ok_exit:
                            exit_alert_text = (
                                f"🚪 <b>ALGO MANUAL EXIT!</b>\n"
                                f"• {c_name} બજારભાવે સ્ક્વેર-ઓફ કરાયો!\n"
                                f"• <b>P&L:</b> ₹{exit_pnl:+.2f}"
                            )
                            send_telegram_alert(exit_alert_text)
                            st.success(f"✅ {c_name} સફળતાપૂર્વક બંધ કરાયો (P&L: ₹{exit_pnl:+.2f})!")
                            time.sleep(0.5)
                            st.rerun()
                        else:
                            st.error(f"⚠️ {exit_msg}")

    st.markdown("<div style='height: 14px;'></div>", unsafe_allow_html=True)

    # Section: Recent Algo Audit Decision Logs
    algo_audit_logs = algo_trades_state.get("algo_logs", [])
    if algo_audit_logs:
        with st.expander("📜 છેલ્લા આલ્ગો નિર્ણયો (Recent Algo Decision Logs)", expanded=True):
            st.caption("સ્કેનરમાં સિગ્નલ આવ્યા પછી આલ્ગોએ લીધેલા તાજેતરના નિર્ણયો (ઓર્ડર એક્ઝિક્યુટ અથવા સ્ટેન્ડબાય/સ્કિપ થવાના કારણો):")
            df_logs = pd.DataFrame(list(reversed(algo_audit_logs)))
            st.dataframe(df_logs, use_container_width=True, hide_index=True)

    st.markdown("<div style='height: 20px;'></div>", unsafe_allow_html=True)

    # Section: Manual On-Demand Algo Test Trigger
    with st.expander("🧪 ટેસ્ટ ટ્રેડ ટ્રિગર કરો (Simulate / Test Algo Order on Any Stock)", expanded=False):
        st.caption("આલ્ગોનો ઓર્ડર ફ્લો, લોટ સાઈઝિંગ અને ટેલિગ્રામ એલર્ટ ટેસ્ટ કરવા માટે કોઈપણ સ્ટોક પર ટેસ્ટ ઓર્ડર આપો:")
        t_dir_col, t_space = st.columns([2, 4])
        with t_dir_col:
            test_type = st.radio("ટેસ્ટ ઓપ્શન પ્રકાર:", options=["Call (CE)", "Put (PE)"], horizontal=True, key="test_algo_type_sel")
        t_col1, t_col2, t_col3, t_col4 = st.columns([2, 1.5, 1.5, 1.5])
        with t_col1:
            test_sym = st.selectbox(
                "ટેસ્ટ સ્ટોક પસંદ કરો:",
                options=["LT", "TATASTEEL", "RELIANCE", "SBIN", "TCS", "INFY", "BHARTIARTL", "NIFTY"],
                key="test_algo_sym_select"
            )
        with t_col2:
            test_price = st.number_input("ટેસ્ટ ઓપ્શન LTP (₹):", min_value=1.0, value=25.0, step=1.0, key="test_algo_ltp")
        with t_col3:
            test_sl = st.number_input("ટેસ્ટ SL (₹):", min_value=0.5, value=18.0, step=1.0, key="test_algo_sl")
        with t_col4:
            st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
            if st.button("🚀 Fire Test Order", type="primary", key="btn_fire_test_algo_order"):
                is_pe = "PE" in test_type
                suffix = "PE" if is_pe else "CE"
                label = "Put" if is_pe else "Call"

                try:
                    from core.option_r3_engine import build_option_contract
                    sample_spots = {"LT": 3600, "TATASTEEL": 150, "RELIANCE": 1300, "SBIN": 800, "TCS": 4100, "INFY": 1850, "BHARTIARTL": 1600, "NIFTY": 24500}
                    approx_spot = sample_spots.get(test_sym, 1000)
                    opt_test_info = build_option_contract(test_sym, approx_spot, suffix)
                    sim_contract_name = opt_test_info["contract_name"]
                    sim_fyers_sym = opt_test_info["fyers_symbol"]
                except Exception:
                    sim_contract_name = f"{test_sym} 26-NOV-2026 {label}"
                    sim_fyers_sym = f"NSE:{test_sym}26NOV{suffix}"

                sim_res = {
                    "is_synthetic_test": True,
                    "symbol": test_sym,
                    "opt_type": suffix,
                    "opt_fyers_symbol": sim_fyers_sym,
                    "opt_contract_name": sim_contract_name,
                    "opt_ltp": test_price,
                    "opt_put_ltp": test_price,
                    "opt_put_fyers_symbol": sim_fyers_sym,
                    "opt_put_contract_name": sim_contract_name,
                    "opt_put_sl": test_sl,
                    "opt_put_t1": test_price * 1.20,
                    "opt_put_t2": test_price * 1.60,
                    "price": test_price,
                    "stop_loss": test_sl,
                    "t1": test_price * 1.20,
                    "t2": test_price * 1.60
                }
                ok_exec, exec_msg = execute_algo_entry(sim_res)
                if ok_exec:
                    st.success(f"✅ {exec_msg}")
                    st.rerun()
                else:
                    st.warning(f"⚠️ {exec_msg}")

    st.markdown("<div style='height: 20px;'></div>", unsafe_allow_html=True)

    # Section: Closed Trades History
    st.markdown("### 📜 આજના પૂર્ણ થયેલા ટ્રેડ્સ (Today's Closed Trades History)")
    today_disp = get_ist_now().strftime("%d %b %Y")
    today_closed = [ct for ct in closed_algo_trades if today_disp in str(ct.get("exit_time", ""))]
    if not today_closed:
        st.caption("આજે હજુ સુધી કોઈ ટ્રેડ પૂર્ણ થયો નથી. (ખુલ્લી પોઝિશન્સ સક્રિય છે)")
    else:
        closed_data = []
        for ct in reversed(today_closed):
            booked_part = float(ct.get("booked_pnl", 0.0) or 0.0)
            status_label = ct.get("status", "CLOSED")
            if booked_part != 0:
                status_label = f"{status_label} (T1/T2 Booked: ₹{booked_part:+,.0f})"
            closed_data.append({
                "સમય": ct.get("exit_time", "-"),
                "સ્ટોક / કોન્ટ્રાક્ટ": ct.get("contract_name", ct.get("symbol")),
                "મોડ": ct.get("mode", "PAPER"),
                "ખરીદ ભાવ": f"₹{float(ct.get('entry_price', 0)):.2f}",
                "એક્ઝિટ ભાવ": f"₹{float(ct.get('exit_price', 0)):.2f}",
                "P&L (₹)": f"₹{float(ct.get('realized_pnl', 0)):+,.2f}",
                "સ્ટેટસ / કારણ": status_label,
            })
        st.dataframe(pd.DataFrame(closed_data), use_container_width=True)

    st.markdown("<div style='height: 20px;'></div>", unsafe_allow_html=True)

    # Educational Rules Banner
    st.markdown(
        """
        <div style="background: rgba(15, 23, 42, 0.7); border: 1px solid rgba(56, 189, 248, 0.25);
                    border-radius: 14px; padding: 18px 22px;">
            <div style="font-size: 15px; font-weight: 700; color: #38BDF8; margin-bottom: 8px;">
                💡 દિગ્ગજ ટ્રેડર્સનો સુવર્ણ નિયમ અને આલ્ગો માર્ગદર્શિકા (Mentor Advice)
            </div>
            <div style="font-size: 13px; color: #94A3B8; line-height: 1.7;">
                1. <b>શરૂઆત હંમેશા Paper Mode થી કરો:</b> જ્યાં સુધી તમે સિસ્ટમના ઓર્ડર ફ્લો અને ટાર્ગેટ હિટ રેટથી ૧૦૦% આશ્વસ્ત ન થાઓ ત્યાં સુધી રિયલ પૈસા ન લગાવવા.<br>
                2. <b>કોસ્ટ-ટુ-કોસ્ટ ટ્રેઇલિંગ (Zero Risk):</b> Target 1 (+35%) અચીવ થતાં જ અડધી ક્વોન્ટિટીનો નફો ખિસ્સામાં આવી જાય છે અને બાકીની અડધી ક્વોન્ટિટીનો સ્ટોપલોસ ખરીદભાવ પર આવી જવાથી ટ્રેડ <b>શૂન્ય જોખમ (Risk-Free)</b> બની જાય છે.<br>
                3. <b>Daily Kill-Switch:</b> જો કોઈ દિવસ બજાર અત્યંત અસ્થિર કે સાઇડવેઝ હોય અને દૈનિક લોસ ₹3,000 અડી જાય તો આલ્ગો આપમેળે તે દિવસ માટે ટ્રેડિંગ બંધ કરી દે છે જેથી મૂડીનું રક્ષણ થાય.
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )


# =============================================================
# TAB 2: HEIKIN ASHI TREND RIDER (BRIJESH BHATIA REVERSAL SYSTEM)
# =============================================================
if selected_module == "🚀 Heikin Ashi Trend Rider (બ્રિજેશ ભાટિયા)":
    ha_header_html = (
        '<div style="background: linear-gradient(135deg, rgba(30, 41, 59, 0.85) 0%, rgba(15, 23, 42, 0.95) 100%); '
        'border: 1px solid rgba(255,255,255,0.08); border-radius: 16px; padding: 22px 26px; margin-bottom: 22px; '
        'box-shadow: 0 8px 25px rgba(0,0,0,0.3);">'
        '<div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 14px;">'
        '<div>'
        '<div style="font-size: 22px; font-weight: 800; color: #FFFFFF; display: flex; align-items: center; gap: 10px;">'
        '🚀 BRIJESH BHATIA HEIKIN ASHI REVERSAL & DONCHIAN TREND RIDER'
        '<span style="font-size: 11px; font-weight: 700; background: rgba(56, 189, 248, 0.2); color: #38BDF8; '
        'border: 1px solid #38BDF8; padding: 3px 10px; border-radius: 9999px;">PODCAST PRO SYSTEM</span>'
        '<span style="font-size: 11px; font-weight: 700; background: rgba(245, 158, 11, 0.2); color: #F59E0B; '
        'border: 1px solid rgba(245, 158, 11, 0.4); padding: 3px 10px; border-radius: 9999px;">🔘 SEPARATE ON-DEMAND SCAN</span>'
        '</div>'
        '<div style="font-size: 13.5px; color: #94A3B8; margin-top: 6px;">'
        '૫-૮ લાલ કેન્ડલ પછી તળિયે ડોજી પોઝ • પ્રથમ ફ્લેટ બોટમ ગ્રીન કેન્ડલ એન્ટ્રી • ડોન્ચિયન ચેનલ ટ્રેઇલિંગ સ્ટોપલોસ (નો ફિક્સ ટાર્ગેટ - રાઇડ ધ ટ્રેન્ડ)'
        '</div>'
        '</div>'
        '<div style="text-align: right;">'
        '<span style="font-size: 12px; font-weight: 700; color: #10B981; background: rgba(16, 185, 129, 0.12); '
        'border: 1px solid rgba(16, 185, 129, 0.3); padding: 6px 14px; border-radius: 10px;">'
        '🎯 1:10 થી 1:30+ Big Wave Hunting'
        '</span>'
        '</div>'
        '</div>'
        '</div>'
    )
    st.html(ha_header_html)
    
    # Golden Rules Expander
    with st.expander("📖 બ્રિજેશ ભાટિયા સિસ્ટમના ૬ સુવર્ણ નિયમો (Strategy Rules & How To Trade)", expanded=False):
        st.markdown("""
        1. 🔻 **૫ થી ૮ લાલ કેન્ડલ્સનો ઘટાડો (Oversold Correction):** સ્ટોકમાં ઓછામાં ઓછી 5 થી 8 સતત લાલ (Bearish) Heikin Ashi કેન્ડલ્સ બનેલી હોવી જોઈએ જેથી વીક હેન્ડ્સ નીકળી ગયા હોય.
        2. ⏸️ **ડોજી ટ્રાન્ઝિશન (Bottom Doji / Exhaustion):** તળિયે નાની બોડી અને બંને બાજુ શેડો વાળી Doji કેન્ડલ બને જે વેચાણ અટકી ગયું હોવાનો સંકેત આપે છે.
        3. 🟢 **પ્રથમ ફ્લેટ બોટમ ગ્રીન કેન્ડલ (First Flat Bottom Bullish HA):** રિવર્સલની પ્રથમ ગ્રીન કેન્ડલ બનવી જોઈએ જેમાં **નીચે કોઈ શેડો (Lower Wick) ન હોવી જોઈએ** (`Open == Low`). આ સંકેત આપે છે કે ખરીદદારો સંપૂર્ણ કંટ્રોલમાં છે.
        4. 📈 **વીકલી ટ્રેન્ડ સપોર્ટ (Weekly Macro Filter):** વીકલી ચાર્ટ પોઝિટિવ હોવો જોઈએ જેથી આપણે કોઈ મરી ગયેલા કે કંગાળ સ્ટોકમાં ના ફસાઈએ.
        5. 🛡️ **ડોન્ચિયન ચેનલ ટ્રેઇલિંગ સ્ટોપલોસ (Trailing Stop Loss):**
           - **Daily Timeframe:** ૧૧-દિવસનો સૌથી નીચો ભાવ (11-Day Lowest Low)
           - **2-Hour Timeframe:** ૩-બારનો સૌથી નીચો ભાવ (3-Bar Lowest Low)
           - **Weekly Timeframe:** ૫-અઠવાડિયાનો સૌથી નીચો ભાવ (5-Week Lowest Low)
        6. 💰 **કોઈ ફિક્સ ટાર્ગેટ નહીં (Pure Trend Following):** કોઈ 1:2 કે 1:3 પર વેચવાનું નથી! જ્યાં સુધી કેન્ડલ ડોન્ચિયન સ્ટોપલોસ નીચે બંધ ન થાય ત્યાં સુધી ટ્રેડને પકડી રાખો અને ૧:૧૦ થી ૧:૩૦+ નો મહાનફો લૂંટો.
        """)
    
    # Scanner Controls
    with st.container():
        c_ha_b1, c_ha_b2, c_ha_b3, c_ha_btn = st.columns([2.2, 1.4, 1.4, 1.4])
        with c_ha_b1:
            ha_selected_basket = st.selectbox(
                "સ્કેન કરવા માટે બાસ્કેટ પસંદ કરો:",
                options=list(BASKETS.keys()) + ["✍️ Custom Watchlist (પોતાની લિસ્ટ નાખો)"],
                index=1 if len(BASKETS) > 1 else 0,
                key="ha_basket_select"
            )
        with c_ha_b2:
            ha_timeframe = st.selectbox(
                "ટાઈમફ્રેમ પસંદ કરો:",
                options=["Daily (11-Day Donchian)", "2-Hour (3-Bar Donchian)", "Weekly (5-Week Donchian)"],
                index=0,
                key="ha_timeframe_select"
            )
        with c_ha_b3:
            ha_min_red = st.slider(
                "મિનિમમ Red Candles:",
                min_value=4,
                max_value=10,
                value=5,
                help="રિવર્સલ પહેલાં ઓછામાં ઓછી કેટલી લાલ Heikin Ashi કેન્ડલ્સ હોવી જોઈએ (5-8 શ્રેષ્ઠ છે)",
                key="ha_min_red_slider"
            )
        with c_ha_btn:
            st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
            start_ha_scan = st.button("🚀 Scan Reversals", type="primary", use_container_width=True, key="btn_run_ha_scan")
            
        ha_custom_text = ""
        if "Custom Watchlist" in ha_selected_basket:
            ha_custom_text = st.text_area(
                "તમારી પસંદના સ્ટોક નામો લખો (અલ્પવિરામ / Comma વડે અલગ કરો):",
                value="BHEL, ZYDUSLIFE, COALINDIA, RELIANCE, ADANIPOWER, TCS, BEL, SUZLON, TATASTEEL, SBIN",
                key="ha_custom_text"
            )

    tf_str = "Daily"
    if "2-Hour" in ha_timeframe:
        tf_str = "2-Hour"
    elif "Weekly" in ha_timeframe:
        tf_str = "Weekly"

    if "ha_screener_results" not in st.session_state or st.session_state.ha_screener_results is None:
        st.session_state.ha_screener_results = None
        st.session_state.ha_screener_filter = "ALL"
        st.session_state.ha_loaded_from_snapshot = None
        try:
            latest_snaps = load_scan_snapshots(strategy="Heikin Ashi Trend Rider")
            if latest_snaps and len(latest_snaps) > 0:
                st.session_state.ha_screener_results = latest_snaps[0].get("stocks", [])
                st.session_state.ha_loaded_from_snapshot = latest_snaps[0].get("scan_date", "")
        except Exception:
            pass

    if start_ha_scan:
        if "Custom Watchlist" in ha_selected_basket:
            ha_symbols_to_scan = [s.strip().upper() for s in ha_custom_text.split(",") if s.strip()]
        else:
            ha_symbols_to_scan = BASKETS.get(ha_selected_basket, [])

        if not ha_symbols_to_scan:
            st.warning("કોઈ સિમ્બોલ મળ્યા નથી!")
        else:
            progress_bar = st.progress(0, text="🔍 હાઇકિન-આશી અને ડોન્ચિયન સ્કેનિંગ ચાલુ છે...")
            results_ha = []
            # Pre-authenticate Fyers once on main thread before launching workers
            try:
                from core.fyers_auth import get_fyers_client
                get_fyers_client()
            except Exception:
                pass
            
            with ThreadPoolExecutor(max_workers=5) as executor:
                future_map = {
                    executor.submit(scan_heikin_ashi_stock, s, ha_min_red, tf_str): s 
                    for s in ha_symbols_to_scan
                }
                completed_count = 0
                total_s = len(future_map)
                for f in as_completed(future_map):
                    completed_count += 1
                    progress_bar.progress(completed_count / total_s, text=f"🔍 સ્કેનિંગ: {completed_count}/{total_s} પૂર્ણ...")
                    try:
                        res = f.result(timeout=10)
                        if res:
                            results_ha.append(res)
                    except Exception:
                        pass
                    
            progress_bar.empty()
            
            if results_ha:
                results_ha.sort(key=lambda x: (x['priority'], -x['red_count']))
                st.session_state.ha_screener_results = results_ha
                st.session_state.ha_loaded_from_snapshot = None
                st.toast(f"✅ {len(results_ha)} સ્ટોક્સનું હાઇકિન-આશી સ્કેનિંગ પૂર્ણ થયું!", icon="🚀")
            else:
                st.error("કોઈ સ્ટોકનો ડેટા મળ્યો નથી.")

    # Render Results if available
    if st.session_state.ha_screener_results:
        if st.session_state.get("ha_loaded_from_snapshot"):
            st.info(f"💾 **છેલ્લા સેવ કરેલ સ્કેનનો ડેટા ({st.session_state.ha_loaded_from_snapshot}) લોડ કરેલ છે.** આજના તાજા લાઈવ સ્કેન માટે ઉપર આપેલ લીલું **'🚀 Scan Reversals'** બટન દબાવો.")
        all_ha_res = st.session_state.ha_screener_results
        
        c_fresh = [r for r in all_ha_res if r['priority'] == 1]
        c_doji = [r for r in all_ha_res if r['priority'] == 2]
        c_selloff = [r for r in all_ha_res if r['priority'] == 3]
        c_riding = [r for r in all_ha_res if r['priority'] == 4]
        
        # 4 Interactive Filter Cards
        kpi_ha_cols = st.columns(5)
        curr_ha_filter = st.session_state.ha_screener_filter
        
        with kpi_ha_cols[0]:
            if st.button(
                f"🚀 FRESH REVERSAL BUY  \n**{len(c_fresh)}**  \n*Flat Bottom Green Trigger*",
                type="primary" if curr_ha_filter == "FRESH" else "secondary",
                use_container_width=True,
                key="btn_ha_kpi_fresh"
            ):
                st.session_state.ha_screener_filter = "ALL" if curr_ha_filter == "FRESH" else "FRESH"
                st.rerun()
                
        with kpi_ha_cols[1]:
            if st.button(
                f"👀 DOJI FORMING  \n**{len(c_doji)}**  \n*Exhaustion Reversal Watch*",
                type="primary" if curr_ha_filter == "DOJI" else "secondary",
                use_container_width=True,
                key="btn_ha_kpi_doji"
            ):
                st.session_state.ha_screener_filter = "ALL" if curr_ha_filter == "DOJI" else "DOJI"
                st.rerun()
                
        with kpi_ha_cols[2]:
            if st.button(
                f"📉 5+ REDS SELLOFF  \n**{len(c_selloff)}**  \n*Deep Correction Watch*",
                type="primary" if curr_ha_filter == "SELLOFF" else "secondary",
                use_container_width=True,
                key="btn_ha_kpi_selloff"
            ):
                st.session_state.ha_screener_filter = "ALL" if curr_ha_filter == "SELLOFF" else "SELLOFF"
                st.rerun()

        with kpi_ha_cols[3]:
            if st.button(
                f"🟢 RIDING THE TREND  \n**{len(c_riding)}**  \n*Hold with Trailing SL*",
                type="primary" if curr_ha_filter == "RIDING" else "secondary",
                use_container_width=True,
                key="btn_ha_kpi_riding"
            ):
                st.session_state.ha_screener_filter = "ALL" if curr_ha_filter == "RIDING" else "RIDING"
                st.rerun()

        with kpi_ha_cols[4]:
            if st.button(
                f"📋 ALL STOCKS  \n**{len(all_ha_res)}**  \n*બધા સ્ટોક્સ બતાવો*",
                type="primary" if curr_ha_filter == "ALL" else "secondary",
                use_container_width=True,
                key="btn_ha_kpi_all"
            ):
                st.session_state.ha_screener_filter = "ALL"
                st.rerun()

        # Filter the dataset
        if curr_ha_filter == "FRESH":
            filtered_ha = c_fresh
        elif curr_ha_filter == "DOJI":
            filtered_ha = c_doji
        elif curr_ha_filter == "SELLOFF":
            filtered_ha = c_selloff
        elif curr_ha_filter == "RIDING":
            filtered_ha = c_riding
        else:
            filtered_ha = all_ha_res

        st.markdown("<div style='height: 14px;'></div>", unsafe_allow_html=True)
        
        # Display Stock Cards & Summary Table
        if not filtered_ha:
            st.info(f"પસંદ કરેલ ફિલ્ટર ({curr_ha_filter}) માટે કોઈ સ્ટોક્સ મળ્યા નથી.")
        else:
            # Table View
            table_data = []
            for item in filtered_ha:
                table_data.append({
                    "Stock": item['symbol'],
                    "LTP (₹)": f"₹{item['price']:.2f}",
                    "Change %": f"{item['change']:+.2f}%",
                    "Status": item['status'],
                    "Red Candles": f"{item['red_count']} Bars",
                    "Donchian SL (₹)": f"₹{item['stop_loss']:.2f}",
                    "Risk %": f"{item['risk_pct']:.1f}%",
                    "Vol Ratio": f"{item['vol_ratio']:.1f}x",
                    "Weekly Trend": "🟢 Bullish" if item['weekly_bullish'] else "🔴 Bearish"
                })
            df_display = pd.DataFrame(table_data)
            st.dataframe(df_display, use_container_width=True, hide_index=True)

            # Snapshot & Export Action Bar
            col_act1, col_act2, col_act3 = st.columns([1.6, 1.4, 2.0])
            with col_act1:
                snap_btn_label = f"💾 આ સ્કેનનું Snapshot સેવ કરો ({len(filtered_ha)} Stocks)"
                if st.button(snap_btn_label, type="primary", use_container_width=True, key="btn_save_ha_snapshot"):
                    now_ts = int(time.time())
                    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
                    snap_id = f"SNAP_HA_{now_ts}"
                    save_scan_snapshot({
                        "id": snap_id,
                        "scan_date": now_str,
                        "strategy": "Heikin Ashi Trend Rider",
                        "basket": ha_selected_basket,
                        "timeframe": ha_timeframe,
                        "filter_type": curr_ha_filter,
                        "stock_count": len(filtered_ha),
                        "stocks": filtered_ha
                    })
                    st.session_state.ha_last_saved_snapshot_id = snap_id
                    st.toast(f"✅ {len(filtered_ha)} સ્ટોક્સનું Snapshot '{now_str}' તારીખ સાથે સેવ થઈ ગયું!", icon="💾")
                    st.rerun()

            with col_act2:
                # Prepare clean Excel-friendly CSV with BOM (utf-8-sig) to eliminate garbled characters in MS Excel
                csv_rows = []
                for item in filtered_ha:
                    clean_status = item.get('status', '')
                    for emoji_char in ["🚀 ", "👀 ", "📉 ", "🟢 ", "🔴 "]:
                        clean_status = clean_status.replace(emoji_char, "")
                    clean_trend = "Bullish" if item.get('weekly_bullish') else "Bearish"
                    csv_rows.append({
                        "Stock": item.get('symbol', ''),
                        "LTP (₹)": round(float(item.get('price', 0)), 2),
                        "Change %": round(float(item.get('change', 0)), 2),
                        "Status": clean_status,
                        "Red Candles": int(item.get('red_count', 0)),
                        "Donchian SL (₹)": round(float(item.get('stop_loss', 0)), 2),
                        "Risk %": round(float(item.get('risk_pct', 0)), 1),
                        "Vol Ratio": round(float(item.get('vol_ratio', 1)), 2),
                        "Weekly Trend": clean_trend
                    })
                df_clean_csv = pd.DataFrame(csv_rows)
                csv_bytes = df_clean_csv.to_csv(index=False).encode('utf-8-sig')
                csv_filename = f"HeikinAshi_{curr_ha_filter}_{datetime.datetime.now().strftime('%Y%m%d_%H%M')}.csv"
                st.download_button(
                    label=f"📥 Download Excel / CSV",
                    data=csv_bytes,
                    file_name=csv_filename,
                    mime="text/csv",
                    use_container_width=True,
                    key="btn_download_ha_csv"
                )

        # Interactive Chart Section
        st.divider()
        st.subheader("🕯️ ઇન્ટરેક્ટિવ Heikin Ashi કેન્ડલસ્ટિક & Donchian Trailing SL ચાર્ટ:")
        
        stock_options = [r['symbol'] for r in all_ha_res]
        default_idx = 0
        if c_fresh:
            default_idx = stock_options.index(c_fresh[0]['symbol']) if c_fresh[0]['symbol'] in stock_options else 0
            
        c_sel_sym, c_sel_p = st.columns([3, 1])
        with c_sel_sym:
            selected_chart_sym = st.selectbox(
                "ચાર્ટ જોવા માટે સ્ટોક પસંદ કરો:",
                options=stock_options,
                index=default_idx,
                key="ha_chart_sym_select"
            )
        with c_sel_p:
            donchian_lookback = st.selectbox(
                "ચાર્ટ લૂકબેક (કેન્ડલ્સ):",
                options=[60, 90, 120, 180],
                index=1,
                key="ha_chart_lookback_select"
            )

        if selected_chart_sym:
            # Fetch full history for chart
            t_chart = yf.Ticker(f"{selected_chart_sym}.NS")
            if tf_str == "2-Hour":
                df_chart_raw = t_chart.history(period="1mo", interval="1h").dropna(subset=['Open', 'High', 'Low', 'Close', 'Volume'])
                p_chart = 6
            elif tf_str == "Weekly":
                df_chart_raw = t_chart.history(period="3y", interval="1wk").dropna(subset=['Open', 'High', 'Low', 'Close', 'Volume'])
                p_chart = 5
            else:
                df_chart_raw = t_chart.history(period="1y", interval="1d").dropna(subset=['Open', 'High', 'Low', 'Close', 'Volume'])
                p_chart = 11

            if not df_chart_raw.empty and len(df_chart_raw) >= 15:
                df_chart_raw = calculate_volume_analysis(df_chart_raw)
                ha_chart_df = calculate_heikin_ashi(df_chart_raw)
                ha_chart_df = calculate_donchian_channel(ha_chart_df, period=p_chart)
                
                ha_tab_custom, ha_tab_tv = st.tabs([
                    "🚀 Heikin Ashi + Donchian Trailing SL (Custom Engine)",
                    "📊 GGPATEL VIEW (લાઈવ ચાર્ટ્સ)"
                ])
                with ha_tab_custom:
                    ha_altair = plot_heikin_ashi_donchian_chart(
                        ha_chart_df, 
                        donchian_p=p_chart, 
                        lookback=donchian_lookback, 
                        title_prefix=f"{selected_chart_sym} • {tf_str}"
                    )
                    st.altair_chart(ha_altair, width="stretch")
                with ha_tab_tv:
                    render_tradingview_widget(selected_chart_sym, df=ha_chart_df, height=520)
                
                # Trade Execution Card for Selected Stock
                curr_bar = ha_chart_df.iloc[-1]
                prev_bar = ha_chart_df.iloc[-2]
                sl_val = curr_bar.get(f'Donchian_Low_{p_chart}', curr_bar['Close'] * 0.95)
                cur_close = float(curr_bar['Close'])
                risk_amt = max(0.01, cur_close - sl_val)
                risk_p = (risk_amt / cur_close) * 100
                
                c_card1, c_card2, c_card3, c_card4 = st.columns(4)
                with c_card1:
                    st.metric("LTP (હાલનો ભાવ)", f"₹{cur_close:.2f}")
                with c_card2:
                    st.metric(f"🛡️ Donchian SL ({p_chart} Bar)", f"₹{sl_val:.2f}", delta=f"-{risk_p:.1f}% Risk", delta_color="inverse")
                with c_card3:
                    ha_type = "🟢 Flat Bottom Bullish" if curr_bar['HA_Is_Bullish'] else ("🔵 Doji / Pause" if curr_bar['HA_Is_Doji'] else ("🔴 Bearish" if curr_bar['HA_Close'] < curr_bar['HA_Open'] else "🟢 Green with Wick"))
                    st.metric("🕯️ Heikin Ashi State", ha_type)
                with c_card4:
                    st.metric("🎯 Target Strategy", "OPEN (Trend Following)", help="ડોન્ચિયન ટ્રેઇલિંગ સ્ટોપલોસ હિટ ન થાય ત્યાં સુધી રાઇડ કરો")
            else:
                st.warning(f"{selected_chart_sym} માટે ચાર્ટ ડેટા લોડ થઈ શક્યો નહીં.")

    # =============================================================
    # SECTION: HISTORICAL SCAN ARCHIVE & 10-DAY PERFORMANCE TRACKER
    # =============================================================
    st.divider()
    st.subheader("📜 જૂના સ્કેન્સનો ઇતિહાસ & ૧૦-દિવસનું લાઈવ પરફોર્મન્સ ટ્રેકર (Forward Testing)")
    
    saved_snaps = load_scan_snapshots(strategy="Heikin Ashi Trend Rider")
    
    if not saved_snaps:
        st.info("💡 **કોઈ જૂનો સ્કેન હજુ સેવ થયેલ નથી.**\n\nજ્યારે પણ તમે ઉપર સ્કેન ચલાવો ત્યારે ટેબલની નીચે આપેલા **'💾 આ સ્કેનનું Snapshot સેવ કરો'** બટન પર ક્લિક કરો, જેથી ૧૦ દિવસ પછી તમે અહીં એ જૂનું લિસ્ટ ખોલીને તેનું લાઈવ પરફોર્મન્સ ચકાસી શકો.")
    else:
        snap_labels = [
            f"📅 {s['scan_date']} | 🎯 {s['filter_type']} ({s['stock_count']} સ્ટોક્સ) | 🧺 {s.get('basket', 'F&O')} | ⏱️ {s.get('timeframe', 'Daily')}"
            for s in saved_snaps
        ]
        
        c_snap_sel, c_snap_del = st.columns([4, 1.2])
        with c_snap_sel:
            default_snap_idx = 0
            if "ha_last_saved_snapshot_id" in st.session_state:
                for idx, s in enumerate(saved_snaps):
                    if s["id"] == st.session_state.ha_last_saved_snapshot_id:
                        default_snap_idx = idx
                        break
            # Ensure chosen index is within bounds of saved_snaps
            if "ha_hist_snap_select" in st.session_state:
                if st.session_state.ha_hist_snap_select >= len(saved_snaps):
                    st.session_state.ha_hist_snap_select = 0
            chosen_snap_idx = st.selectbox(
                "તપાસવા માટે જૂનો સ્કેન પસંદ કરો:",
                options=range(len(saved_snaps)),
                index=default_snap_idx,
                format_func=lambda i: snap_labels[i],
                key="ha_hist_snap_select"
            )
        
        chosen_snap = saved_snaps[chosen_snap_idx]
        snap_id = chosen_snap["id"]
        
        with c_snap_del:
            st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
            if st.button("🗑️ સ્નેપશોટ ડિલીટ", key=f"del_snap_{snap_id}", use_container_width=True):
                delete_scan_snapshot(snap_id)
                st.toast("✅ સ્નેપશોટ સફળતાપૂર્વક ડિલીટ થઈ ગયો!", icon="🗑️")
                st.rerun()

        # Days elapsed
        try:
            snap_dt = datetime.datetime.strptime(chosen_snap["scan_date"], "%Y-%m-%d %H:%M")
            days_ago = (datetime.datetime.now() - snap_dt).days
        except Exception:
            days_ago = 0
            
        st.caption(f"📌 **સ્નેપશોટ વિગતો:** તારીખ: **{chosen_snap['scan_date']}** ({days_ago} દિવસ પહેલાં) • બાસ્કેટ: **{chosen_snap.get('basket', '-')}** • ફિલ્ટર: **{chosen_snap.get('filter_type', '-')}** • સ્ટોક્સ: **{chosen_snap.get('stock_count', 0)}**")
        
        snap_stocks = chosen_snap.get("stocks", [])
        eval_key = f"ha_perf_eval_{snap_id}"
        
        c_ev_btn, c_ev_down = st.columns([2.5, 1.5])
        with c_ev_btn:
            btn_eval = st.button(
                f"⚡ આજના લાઈવ ભાવ સાથે સરખાવો ({days_ago} દિવસ પછીનું લાઈવ પરફોર્મન્સ)",
                type="primary",
                use_container_width=True,
                key=f"btn_eval_{snap_id}"
            )
            
        if btn_eval:
            with st.spinner(f"⏳ {len(snap_stocks)} સ્ટોક્સના આજના લાઈવ ભાવ મેળવી પરફોર્મન્સ કેલ્ક્યુલેટ થઈ રહ્યું છે..."):
                # 1. Try batch fetching quotes from Fyers API (instant, ~1s for all 175 stocks)
                live_prices = {}
                try:
                    from core.fyers_auth import get_fyers_client, safe_fyers_quotes
                    ok_f, fyers_c = get_fyers_client()
                    if ok_f and fyers_c:
                        all_symbols = [s.get("symbol", "").replace(".NS", "").strip().upper() for s in snap_stocks]
                        chunk_size = 40
                        for i in range(0, len(all_symbols), chunk_size):
                            chunk = all_symbols[i:i+chunk_size]
                            fyers_sym_list = []
                            for sym in chunk:
                                b_sym = sym
                                if b_sym == "GMRINFRA": b_sym = "GMRAIRPORT"
                                elif b_sym in ["MCDOWELL-N", "MCDOWELL_N"]: b_sym = "UNITDSPR"
                                fyers_sym_list.append(f"NSE:{b_sym}-EQ")
                            q_resp = safe_fyers_quotes(fyers_c, {"symbols": ",".join(fyers_sym_list)})
                            if isinstance(q_resp, dict) and q_resp.get("s") == "ok":
                                for item in q_resp.get("d", []):
                                    v = item.get("v", {})
                                    lp = v.get("lp") or v.get("cmd", {}).get("c")
                                    if lp:
                                        raw_n = item.get("n", "").replace("NSE:", "").replace("-EQ", "")
                                        live_prices[raw_n] = float(lp)
                                        if raw_n == "GMRAIRPORT": live_prices["GMRINFRA"] = float(lp)
                                        if raw_n == "UNITDSPR": live_prices["MCDOWELL-N"] = float(lp)
                except Exception:
                    pass

                def fetch_perf_item(item):
                    sym = item.get("symbol", "").replace(".NS", "").strip().upper()
                    full_s = f"{sym}.NS"
                    entry_p = float(item.get("price", 0))
                    sl_val = float(item.get("stop_loss", entry_p * 0.95))
                    curr_p = live_prices.get(sym)
                    if curr_p is None:
                        try:
                            tkr = yf.Ticker(full_s)
                            h = tkr.history(period="5d", interval="1d")
                            if not h.empty:
                                curr_p = float(h['Close'].iloc[-1])
                        except Exception:
                            pass
                    if curr_p is None:
                        curr_p = entry_p

                    chg_pts = curr_p - entry_p
                    ret_pct = (chg_pts / entry_p) * 100 if entry_p > 0 else 0
                    
                    is_sl_hit = (curr_p <= sl_val)
                    risk_amt = entry_p - sl_val if entry_p > sl_val else entry_p * 0.02
                    target_2r = entry_p + (2.0 * risk_amt)
                    is_target_hit = (curr_p >= target_2r)
                    
                    if is_target_hit:
                        outcome = "🎉 TARGET 1:2+ HIT"
                    elif ret_pct >= 2.0:
                        outcome = "🟢 નફામાં (Profitable)"
                    elif is_sl_hit:
                        outcome = "🚨 DONCHIAN SL HIT"
                    elif ret_pct < 0:
                        outcome = "🟡 પુલબેક (SL બચેલો)"
                    else:
                        outcome = "⚪ ફ્લેટ / રેન્જમાં"
                        
                    return {
                        "Stock": sym,
                        "સ્કેન વખતે ભાવ": entry_p,
                        "આજનો લાઈવ ભાવ": curr_p,
                        "રીટર્ન (%)": ret_pct,
                        "Donchian SL": sl_val,
                        "પરિણામ (Outcome)": outcome,
                        "is_profit": ret_pct > 0,
                        "is_sl": is_sl_hit
                    }
                
                with ThreadPoolExecutor(max_workers=5) as ex:
                    perf_results = list(ex.map(fetch_perf_item, snap_stocks))
                    
                st.session_state[eval_key] = perf_results
                st.rerun()

        # Render Evaluated or Raw Data
        if eval_key in st.session_state and st.session_state[eval_key]:
            perf_data = st.session_state[eval_key]
            total_stk = len(perf_data)
            profitable = sum(1 for p in perf_data if p["is_profit"])
            sl_hit_cnt = sum(1 for p in perf_data if p["is_sl"])
            win_rate = (profitable / total_stk) * 100 if total_stk > 0 else 0
            avg_return = sum(p["રીટર્ન (%)"] for p in perf_data) / total_stk if total_stk > 0 else 0
            best_stk = max(perf_data, key=lambda x: x["રીટર્ન (%)"], default=None)
            
            p_c1, p_c2, p_c3, p_c4 = st.columns(4)
            with p_c1:
                st.metric("🏆 Win-Rate", f"{win_rate:.1f}%", f"{profitable}/{total_stk} નફામાં")
            with p_c2:
                avg_sign = "+" if avg_return >= 0 else ""
                st.metric("💰 સરેરાશ રીટર્ન (Avg Return)", f"{avg_sign}{avg_return:.2f}%")
            with p_c3:
                if best_stk:
                    st.metric("🚀 Best Performer", f"{best_stk['Stock']}", f"{best_stk['રીટર્ન (%)']:+.2f}%")
                else:
                    st.metric("🚀 Best Performer", "-")
            with p_c4:
                st.metric("🛡️ Donchian SL Hit", f"{sl_hit_cnt} Stocks", f"-{((sl_hit_cnt/total_stk)*100):.1f}% Loss Rate", delta_color="inverse")
                
            perf_df = pd.DataFrame([
                {
                    "Stock": p["Stock"],
                    "સ્કેન વખતે ભાવ": f"₹{p['સ્કેન વખતે ભાવ']:.2f}",
                    "આજનો લાઈવ ભાવ": f"₹{p['આજનો લાઈવ ભાવ']:.2f}",
                    "રીટર્ન (%)": f"{p['રીટર્ન (%)']:+.2f}%",
                    "Donchian SL": f"₹{p['Donchian SL']:.2f}",
                    "પરિણામ (Outcome)": p["પરિણામ (Outcome)"]
                }
                for p in perf_data
            ])
            st.dataframe(perf_df, use_container_width=True, hide_index=True)
            
            with c_ev_down:
                eval_csv = perf_df.to_csv(index=False).encode('utf-8-sig')
                st.download_button(
                    label=f"📥 Download Report (CSV)",
                    data=eval_csv,
                    file_name=f"Performance_{chosen_snap['filter_type']}_{days_ago}Days_{chosen_snap['scan_date'][:10]}.csv",
                    mime="text/csv",
                    use_container_width=True,
                    key=f"dl_perf_csv_{snap_id}"
                )
        else:
            raw_table = []
            clean_raw_csv_rows = []
            for item in snap_stocks:
                clean_stat = item.get('status', '-')
                for emoji_char in ["🚀 ", "👀 ", "📉 ", "🟢 ", "🔴 "]:
                    clean_stat = clean_stat.replace(emoji_char, "")
                clean_trend = "Bullish" if item.get('weekly_bullish') else "Bearish"

                raw_table.append({
                    "Stock": item.get('symbol', '-'),
                    "સ્કેન વખતનો ભાવ": f"₹{float(item.get('price', 0)):.2f}",
                    "સ્કેન દિવસનો Change %": f"{float(item.get('change', 0)):+.2f}%",
                    "Status": item.get('status', '-'),
                    "Red Candles": f"{item.get('red_count', 0)} Bars",
                    "Donchian SL": f"₹{float(item.get('stop_loss', 0)):.2f}",
                    "Risk %": f"{float(item.get('risk_pct', 0)):.1f}%",
                    "Weekly Trend": "🟢 Bullish" if item.get('weekly_bullish') else "🔴 Bearish"
                })
                clean_raw_csv_rows.append({
                    "Stock": item.get('symbol', '-'),
                    "સ્કેન વખતનો ભાવ (₹)": round(float(item.get('price', 0)), 2),
                    "Change %": round(float(item.get('change', 0)), 2),
                    "Status": clean_stat,
                    "Red Candles": int(item.get('red_count', 0)),
                    "Donchian SL (₹)": round(float(item.get('stop_loss', 0)), 2),
                    "Risk %": round(float(item.get('risk_pct', 0)), 1),
                    "Weekly Trend": clean_trend
                })
            st.dataframe(pd.DataFrame(raw_table), use_container_width=True, hide_index=True)
            with c_ev_down:
                raw_csv = pd.DataFrame(clean_raw_csv_rows).to_csv(index=False).encode('utf-8-sig')
                st.download_button(
                    label=f"📥 Download Snapshot (CSV)",
                    data=raw_csv,
                    file_name=f"Snapshot_{chosen_snap['filter_type']}_{chosen_snap['scan_date'][:10]}.csv",
                    mime="text/csv",
                    use_container_width=True,
                    key=f"dl_raw_csv_{snap_id}"
                )


# =============================================================
# TAB 2.5: GFS MULTI-TIMEFRAME SWING SCANNER (GRANDFATHER, FATHER, SON)
# =============================================================
if selected_module == "🏔️ GFS Multi-Timeframe Swing (ગ્રાન્ડફાધર-ફાધર-સન)":
    gfs_header_html = (
        '<div style="background: linear-gradient(135deg, rgba(30, 41, 59, 0.85) 0%, rgba(15, 23, 42, 0.95) 100%); '
        'border: 1px solid rgba(255,255,255,0.08); border-radius: 16px; padding: 22px 26px; margin-bottom: 22px; '
        'box-shadow: 0 8px 25px rgba(0,0,0,0.3);">'
        '<div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 14px;">'
        '<div>'
        '<div style="font-size: 22px; font-weight: 800; color: #FFFFFF; display: flex; align-items: center; gap: 10px;">'
        '🏔️ GFS MULTI-TIMEFRAME SWING & POSITIONAL SCANNER'
        '<span style="font-size: 11px; font-weight: 700; background: rgba(56, 189, 248, 0.2); color: #38BDF8; '
        'border: 1px solid #38BDF8; padding: 3px 10px; border-radius: 9999px;">GRANDFATHER • FATHER • SON</span>'
        '<span style="font-size: 11px; font-weight: 700; background: rgba(16, 185, 129, 0.2); color: #10B981; '
        'border: 1px solid rgba(16, 185, 129, 0.4); padding: 3px 10px; border-radius: 9999px;">🔘 SEPARATE ON-DEMAND SCAN</span>'
        '</div>'
        '<div style="font-size: 13.5px; color: #94A3B8; margin-top: 6px;">'
        'Monthly & Weekly RSI >= 60 ટ્રેન્ડ ફિલ્ટર • Daily RSI 37-49 સસ્તો પુલબેક સપોર્ટ • Scipy RSI Bullish Divergence • Bollinger Bands 20 SMA બાઉન્સ'
        '</div>'
        '</div>'
        '<div style="text-align: right;">'
        '<span style="font-size: 12px; font-weight: 700; color: #10B981; background: rgba(16, 185, 129, 0.12); '
        'border: 1px solid rgba(16, 185, 129, 0.3); padding: 6px 14px; border-radius: 10px;">'
        '🎯 Swing Target: +8% | +15% | +25%+'
        '</span>'
        '</div>'
        '</div>'
        '</div>'
    )
    st.html(gfs_header_html)

    # Strategy explanation expander
    with st.expander("📖 GFS (Grandfather, Father, Son) સિસ્ટમના ૪ સુવર્ણ નિયમો (Strategy Rules & How To Trade)", expanded=False):
        st.markdown("""
        1. 👴 **Grandfather (Monthly RSI >= 60 - મોટો ટ્રેન્ડ):** મંથલી ચાર્ટ પર RSI 60 ની ઉપર હોવો જોઈએ. આ દર્શાવે છે કે મોટા સંસ્થાકીય રોકાણકારો (FII / DII) વર્ષોથી આ સ્ટોકમાં ખરીદી કરી રહ્યા છે.
        2. 👨 **Father (Weekly RSI >= 60 - માધ્યમિક મોમેન્ટમ):** વીકલી ચાર્ટ પર RSI 60 ની ઉપર હોવો જોઈએ. આ દર્શાવે છે કે મધ્યમ ગાળામાં પણ સ્ટોકમાં મજબૂત બુલિશ મોમેન્ટમ અકબંધ છે.
        3. 👦 **Son (Daily RSI 37-49 - સસ્તો ખરીદ ઝોન):** ડેઇલી ચાર્ટ પર RSI ઘટીને 37 થી 49.5 વચ્ચે આવવો જોઈએ. આને "હેલ્ધી પુલબેક" કહેવાય છે. સારા સ્ટોકમાં સસ્તા ભાવે એન્ટ્રી લેવાની આ શ્રેષ્ઠ તક છે.
        4. 🛡️ **Bollinger Bands Support & Reversal Trigger:**
           - સ્ટોકનો ભાવ ડેઇલી ચાર્ટ પર **૨૦ SMA (Middle Band)** અથવા **Lower Band** ના સપોર્ટ ઝોનમાં હોવો જોઈએ.
           - સપોર્ટ પર **Hammer 🔨** કે **Doji ➕** કેન્ડલ બને અથવા **Bullish Divergence 💥** બને એટલે ૧૦૦% કન્ફર્મ સ્વિંગ બાય એન્ટ્રી!
        5. 💰 **રિસ્ક અને ટાર્ગેટ્સ:**
           - **Stop Loss:** સપોર્ટ કેન્ડલનો લો (માત્ર ૪% થી ૫% રિસ્ક).
           - **Targets:** શોર્ટ-ટર્મ **+૮%**, સ્વિંગ **+૧૫%**, અને પોઝિશનલ જેકપોટ **+૨૫% થી +૩૫%**.
        """)

    # -------------------------------------------------------------
    # GFS Multi-Day Swing Paper Trading Cockpit & Portfolio
    # -------------------------------------------------------------
    from core.gfs_order_engine import (
        load_gfs_config,
        save_gfs_config,
        load_gfs_trades,
        execute_gfs_paper_entry,
        close_gfs_paper_trade,
        monitor_gfs_paper_positions
    )

    try:
        monitor_gfs_paper_positions()
    except Exception:
        pass

    gfs_cfg = load_gfs_config()
    gfs_trades_data = load_gfs_trades()
    active_gfs = gfs_trades_data.get("active_trades", [])
    closed_gfs = gfs_trades_data.get("closed_trades", [])
    gfs_stats = gfs_trades_data.get("stats", {})

    total_active_inv = sum(t.get("invested_amount", 0.0) for t in active_gfs)
    total_unrealized_pnl = sum(t.get("unrealized_pnl", 0.0) for t in active_gfs)
    unrealized_pnl_pct = (total_unrealized_pnl / total_active_inv * 100) if total_active_inv > 0 else 0.0
    realized_pnl_total = gfs_stats.get("total_realized_pnl", 0.0)
    win_rate_val = gfs_stats.get("win_rate", 0.0)

    with st.expander("💼 GFS Multi-Day Swing Paper Trading Cockpit (સ્વિંગ પોર્ટફોલિયો & સેટિંગ્સ)", expanded=True):
        # 4 Metric Cards for GFS Paper Trading
        gp_c1, gp_c2, gp_c3, gp_c4 = st.columns(4)
        with gp_c1:
            st.markdown(f'<div class="metric-card"><div class="metric-value">₹{total_active_inv:,.0f}</div><div class="metric-label">💼 Active Swing Capital ({len(active_gfs)} Stocks)</div></div>', unsafe_allow_html=True)
        with gp_c2:
            pnl_c = "#34D399" if total_unrealized_pnl >= 0 else "#F87171"
            st.markdown(f'<div class="metric-card"><div class="metric-value" style="color: {pnl_c};">₹{total_unrealized_pnl:+,.1f}</div><div class="metric-label">📈 Open Swing P&L ({unrealized_pnl_pct:+.2f}%)</div></div>', unsafe_allow_html=True)
        with gp_c3:
            rpnl_c = "#34D399" if realized_pnl_total >= 0 else "#F87171"
            st.markdown(f'<div class="metric-card"><div class="metric-value" style="color: {rpnl_c};">₹{realized_pnl_total:+,.1f}</div><div class="metric-label">🏆 Realized Swing P&L ({len(closed_gfs)} Closed)</div></div>', unsafe_allow_html=True)
        with gp_c4:
            st.markdown(f'<div class="metric-card"><div class="metric-value" style="color: #60A5FA;">{win_rate_val:.1f}%</div><div class="metric-label">🎯 GFS Swing Win Rate</div></div>', unsafe_allow_html=True)

        # Settings sub-expander
        with st.expander("⚙️ GFS Paper Trading Settings (સેટિંગ્સ કોન્ફિગરેશન)", expanded=False):
            st.caption("અહીં તમે GFS સ્વિંગ પેપર ટ્રેડિંગ માટે મૂડી, ટાર્ગેટ્સ, સ્ટોપલોસ અને ઓટો-એન્ટ્રી કસ્ટમાઇઝ કરી શકો છો.")
            set_c1, set_c2, set_c3 = st.columns(3)
            with set_c1:
                new_gfs_capital = st.number_input(
                    "💰 Capital Per Trade (₹):",
                    min_value=5000.0,
                    max_value=10000000.0,
                    value=float(gfs_cfg.get("capital_per_trade", 50000.0)),
                    step=5000.0,
                    key="input_gfs_capital"
                )
                new_max_trades = st.number_input(
                    "📊 Max Active Swing Trades:",
                    min_value=1,
                    max_value=30,
                    value=int(gfs_cfg.get("max_active_trades", 10)),
                    step=1,
                    key="input_gfs_max_trades"
                )
            with set_c2:
                new_t1_pct = st.number_input(
                    "🎯 Target 1 (%):",
                    min_value=2.0,
                    max_value=30.0,
                    value=float(gfs_cfg.get("target1_pct", 8.0)),
                    step=0.5,
                    key="input_gfs_t1"
                )
                new_t2_pct = st.number_input(
                    "🎯 Target 2 (%):",
                    min_value=5.0,
                    max_value=50.0,
                    value=float(gfs_cfg.get("target2_pct", 15.0)),
                    step=1.0,
                    key="input_gfs_t2"
                )
                new_t3_pct = st.number_input(
                    "🚀 Target 3 Jackpot (%):",
                    min_value=10.0,
                    max_value=100.0,
                    value=float(gfs_cfg.get("target3_pct", 25.0)),
                    step=1.0,
                    key="input_gfs_t3"
                )
            with set_c3:
                new_sl_pct = st.number_input(
                    "🛡️ Stop Loss (%):",
                    min_value=1.0,
                    max_value=15.0,
                    value=float(gfs_cfg.get("stoploss_pct", 4.5)),
                    step=0.5,
                    key="input_gfs_sl"
                )
                new_trail_sl = st.checkbox(
                    "🔄 Target 1 પહોંચતા SL કોસ્ટ (Breakeven) પર ખસેડો",
                    value=bool(gfs_cfg.get("trailing_sl_enabled", True)),
                    key="chk_gfs_trail_sl"
                )
                new_auto_trade = st.checkbox(
                    "🤖 સ્કેનમાં High-Confidence 3-TF મળે ત્યારે આપમેળે પેપર ટ્રેડ લો",
                    value=bool(gfs_cfg.get("auto_trade_enabled", False)),
                    key="chk_gfs_auto_trade"
                )
                new_tg_alerts = st.checkbox(
                    "📱 Telegram એલર્ટ્સ મોકલો",
                    value=bool(gfs_cfg.get("telegram_alerts", True)),
                    key="chk_gfs_tg_alerts"
                )

            if st.button("💾 Save GFS Settings", type="primary", key="btn_save_gfs_cfg"):
                gfs_cfg["capital_per_trade"] = float(new_gfs_capital)
                gfs_cfg["max_active_trades"] = int(new_max_trades)
                gfs_cfg["target1_pct"] = float(new_t1_pct)
                gfs_cfg["target2_pct"] = float(new_t2_pct)
                gfs_cfg["target3_pct"] = float(new_t3_pct)
                gfs_cfg["stoploss_pct"] = float(new_sl_pct)
                gfs_cfg["trailing_sl_enabled"] = bool(new_trail_sl)
                gfs_cfg["auto_trade_enabled"] = bool(new_auto_trade)
                gfs_cfg["telegram_alerts"] = bool(new_tg_alerts)
                save_gfs_config(gfs_cfg)
                st.toast("✅ GFS Settings સફળતાપૂર્વક સેવ થઈ ગયા!", icon="💾")
                st.rerun()

        # Active Positions Section
        st.markdown("#### 📋 ચાલુ GFS સ્વિંગ પોઝિશન્સ (Active Positions)")
        if active_gfs:
            for act_t in active_gfs:
                t_col1, t_col2, t_col3, t_col4, t_col5, t_col6 = st.columns([1.6, 1.4, 1.4, 1.6, 2.2, 1.2])
                with t_col1:
                    st.markdown(f"**{act_t['symbol']}**<br><span style='font-size:11px; color:#94A3B8;'>📅 {act_t['entry_date']}</span>", unsafe_allow_html=True)
                with t_col2:
                    st.markdown(f"Entry: **₹{act_t['entry_price']:.2f}**<br>LTP: **₹{act_t['current_price']:.2f}**", unsafe_allow_html=True)
                with t_col3:
                    st.markdown(f"Qty: **{act_t['quantity']}**<br>Inv: **₹{act_t['invested_amount']:,.0f}**", unsafe_allow_html=True)
                with t_col4:
                    pnl_val = act_t.get('unrealized_pnl', 0.0)
                    pnl_p = act_t.get('unrealized_pnl_pct', 0.0)
                    col_p = "#34D399" if pnl_val >= 0 else "#F87171"
                    st.markdown(f"<span style='color:{col_p}; font-weight:700; font-size:14px;'>₹{pnl_val:+,.1f}</span><br><span style='color:{col_p}; font-size:11px;'>({pnl_p:+.2f}%)</span>", unsafe_allow_html=True)
                with t_col5:
                    t1_icon = "✅" if act_t.get('target1_hit') else "⏳"
                    t2_icon = "✅" if act_t.get('target2_hit') else "⏳"
                    t3_icon = "✅" if act_t.get('target3_hit') else "⏳"
                    curr_sl = act_t.get('trailing_sl_price', act_t.get('stop_loss', 0.0))
                    st.markdown(f"<span style='font-size:11px;'>T1: {t1_icon} ₹{act_t.get('target1', 0):.1f} | T2: {t2_icon} ₹{act_t.get('target2', 0):.1f}<br>T3: {t3_icon} ₹{act_t.get('target3', 0):.1f} | 🛡️ SL: ₹{curr_sl:.1f}</span>", unsafe_allow_html=True)
                with t_col6:
                    if st.button("❌ Exit", key=f"btn_exit_gfs_{act_t['trade_id']}", help="હાલના બજાર ભાવે આ સ્વિંગ પોઝિશન સ્ક્વેર ઓફ કરો"):
                        ok_ex, msg_ex = close_gfs_paper_trade(act_t['trade_id'], exit_reason="MANUAL_SQUARE_OFF")
                        if ok_ex:
                            st.toast(msg_ex, icon="✅")
                            st.rerun()
                        else:
                            st.error(msg_ex)
                st.divider()
        else:
            st.info("ℹ️ હાલ કોઈ GFS સ્વિંગ પોઝિશન ચાલુ નથી. નીચે સ્કેન થયેલા કોઈપણ સ્ટોક કાર્ડ પર '📝 Paper Buy' ક્લિક કરીને નવો સ્વિંગ પેપર ટ્રેડ શરૂ કરો.")

        # Closed Trades History Sub-Expander
        if closed_gfs:
            with st.expander(f"📜 પૂર્ણ થયેલા GFS સ્વિંગ ટ્રેડ્સનો ઈતિહાસ ({len(closed_gfs)} ટ્રેડ્સ)", expanded=False):
                df_closed = pd.DataFrame(closed_gfs)[["symbol", "entry_date", "exit_date", "holding_days", "entry_price", "exit_price", "quantity", "realized_pnl", "realized_pnl_pct", "exit_reason"]]
                st.dataframe(
                    df_closed,
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "symbol": "Stock",
                        "entry_date": "Entry Date",
                        "exit_date": "Exit Date",
                        "holding_days": "Holding Days",
                        "entry_price": st.column_config.NumberColumn("Entry Price (₹)", format="₹%.2f"),
                        "exit_price": st.column_config.NumberColumn("Exit Price (₹)", format="₹%.2f"),
                        "quantity": "Qty",
                        "realized_pnl": st.column_config.NumberColumn("Realized P&L (₹)", format="₹%.2f"),
                        "realized_pnl_pct": st.column_config.NumberColumn("P&L (%)", format="%+.2f%%"),
                        "exit_reason": "Exit Reason"
                    }
                )

    # Controls
    if "gfs_results" not in st.session_state or st.session_state.gfs_results is None:
        st.session_state.gfs_results = load_cached_gfs_results()

    with st.container():
        c_gfs1, c_gfs2, c_gfs3 = st.columns([2.4, 1.6, 1.4])
        with c_gfs1:
            gfs_basket_choice = st.selectbox(
                "સ્કેન કરવા માટે સ્ટોક બાસ્કેટ પસંદ કરો:",
                options=list(BASKETS.keys()) + ["✍️ Custom Watchlist (પોતાની લિસ્ટ નાખો)"],
                index=2,
                key="gfs_basket_select_box"
            )
        with c_gfs2:
            gfs_filter_choice = st.selectbox(
                "સેટઅપ ફિલ્ટર:",
                options=[
                    "બધા ક્વોલિફાઇડ સ્ટોક્સ (M & W ≥ 58)",
                    "🎯 માત્ર 40-Pullback Trampoline (Daily RSI 38-42)",
                    "⚡ માત્ર GFS Dip Buys (Daily RSI 38-45)",
                    "💥 માત્ર High-Confidence GFS Setups",
                    "📈 માત્ર RSI Bullish Divergence વાળા"
                ],
                index=0,
                key="gfs_filter_choice_box"
            )
        with c_gfs3:
            st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
            gfs_scan_btn = st.button("🚀 Scan GFS Setups Now", type="primary", use_container_width=True, key="btn_gfs_scan")

    # Scanning Action: Only executed when user clicks the Scan button!
    if gfs_scan_btn:
        if "Custom Watchlist" in gfs_basket_choice:
            tickers_gfs = ["RELIANCE", "TCS", "INFY", "LODHA", "HDFCBANK", "SBIN", "BHARTIARTL", "TRENT"]
        else:
            tickers_gfs = BASKETS.get(gfs_basket_choice, DEFAULT_WATCHLIST)

        total_gfs = len(tickers_gfs)
        gfs_results_list = []
        progress_gfs = st.progress(0, text="GFS Multi-Timeframe સ્કેનિંગ શરૂ થઈ રહ્યું છે...")
        with ThreadPoolExecutor(max_workers=6) as executor:
            future_to_stock = {executor.submit(scan_gfs_stock, sym): sym for sym in tickers_gfs}
            completed = 0
            for future in as_completed(future_to_stock):
                completed += 1
                progress_gfs.progress(completed / total_gfs, text=f"GFS સ્કેનિંગ પ્રગતિમાં છે... ({completed}/{total_gfs} શેરો)")
                try:
                    res = future.result(timeout=10)
                    if res:
                        gfs_results_list.append(res)
                except Exception:
                    pass
        progress_gfs.empty()
        if gfs_results_list:
            df_gfs_all = pd.DataFrame(gfs_results_list)
            df_gfs_all = df_gfs_all.sort_values(by=["Is_High_Confidence", "GFS_Score", "Change"], ascending=[False, False, False])
            st.session_state.gfs_results = df_gfs_all
            if gfs_cfg.get("auto_trade_enabled", False):
                auto_candidates = df_gfs_all[df_gfs_all["Is_High_Confidence"] == True]
                for _, a_row in auto_candidates.iterrows():
                    execute_gfs_paper_entry(a_row.to_dict())
        else:
            st.warning("લાઈવ ડેટા મેળવવામાં મુશ્કેલી આવી અથવા બજાર બંધ છે. ઉપલબ્ધ કેશ્ડ ડેટા દર્શાવવામાં આવી રહ્યો છે.")
            if st.session_state.gfs_results is None:
                st.session_state.gfs_results = load_cached_gfs_results()

    # Display Results
    if st.session_state.gfs_results is not None and not st.session_state.gfs_results.empty:
        df_gfs_display = st.session_state.gfs_results.copy()

        # Basket filter if not Total F&O
        if "Custom Watchlist" not in gfs_basket_choice and "Total F&O" not in gfs_basket_choice:
            b_syms = set(s.replace(".NS", "").replace(".BO", "").replace("^", "").strip().upper() for s in BASKETS.get(gfs_basket_choice, []))
            matched_subset = df_gfs_display[df_gfs_display["Symbol"].str.upper().isin(b_syms)]
            if not matched_subset.empty:
                df_gfs_display = matched_subset

        # Apply user filter (Strict Malkansview GFS Rules)
        # Ensure only qualified stocks (Monthly & Weekly >= 58) are displayed
        df_gfs_display = df_gfs_display[(df_gfs_display["RSI_M"] >= 58.0) & (df_gfs_display["RSI_W"] >= 58.0)]

        if "40-Pullback Trampoline" in gfs_filter_choice:
            df_gfs_display = df_gfs_display[(df_gfs_display["RSI_D"] >= 38.0) & (df_gfs_display["RSI_D"] <= 42.0)]
        elif "GFS Dip Buys" in gfs_filter_choice:
            df_gfs_display = df_gfs_display[(df_gfs_display["RSI_D"] >= 38.0) & (df_gfs_display["RSI_D"] <= 45.0)]
        elif "High-Confidence" in gfs_filter_choice:
            df_gfs_display = df_gfs_display[df_gfs_display["Is_High_Confidence"] == True]
        elif "Bullish Divergence" in gfs_filter_choice:
            df_gfs_display = df_gfs_display[df_gfs_display["Has_Bull_Div"] == True]

        # Summary Metric Chips
        qualified_res = st.session_state.gfs_results[(st.session_state.gfs_results["RSI_M"] >= 58.0) & (st.session_state.gfs_results["RSI_W"] >= 58.0)]
        total_scanned = len(qualified_res)
        trampoline_count = int(((qualified_res["RSI_D"] >= 38.0) & (qualified_res["RSI_D"] <= 42.0)).sum())
        dip_count = int(((qualified_res["RSI_D"] >= 38.0) & (qualified_res["RSI_D"] <= 45.0)).sum())
        high_conf_count = int(qualified_res["Is_High_Confidence"].sum())

        m_col1, m_col2, m_col3, m_col4 = st.columns(4)
        with m_col1:
            st.markdown(f'<div class="metric-card"><div class="metric-value" style="color: #38BDF8;">{total_scanned}</div><div class="metric-label">✅ ક્વોલિફાઇડ સ્ટોક્સ (M & W ≥ 58)</div></div>', unsafe_allow_html=True)
        with m_col2:
            st.markdown(f'<div class="metric-card"><div class="metric-value" style="color: #FBBF24;">{trampoline_count}</div><div class="metric-label">🎯 40-Pullback Sweet Spot (38-42)</div></div>', unsafe_allow_html=True)
        with m_col3:
            st.markdown(f'<div class="metric-card"><div class="metric-value" style="color: #34D399;">{dip_count}</div><div class="metric-label">⚡ Active GFS Dips (38-45)</div></div>', unsafe_allow_html=True)
        with m_col4:
            st.markdown(f'<div class="metric-card"><div class="metric-value" style="color: #EC4899;">{high_conf_count}</div><div class="metric-label">💥 High-Confidence Setups</div></div>', unsafe_allow_html=True)

        st.divider()

        # View Selector: Visual Cards or Data Table
        view_opt = st.radio("ડિસ્પ્લે ફોર્મેટ પસંદ કરો:", options=["🗂️ Visual Strategy Cards (કાર્ડ્સ)", "📊 Pro Data Table (વિગતવાર ટેબલ)"], horizontal=True, key="gfs_view_toggle")

        if "Cards" in view_opt:
            if df_gfs_display.empty:
                st.info("પસંદ કરેલા ફિલ્ટરમાં હાલ કોઈ સ્ટોક નથી. કૃપા કરીને ફિલ્ટર બદલો અથવા 'બધા પરિણામો' પસંદ કરો.")
            else:
                card_cols = st.columns(3)
                for idx, row in df_gfs_display.reset_index(drop=True).iterrows():
                    c_idx = idx % 3
                    div_badge = '<span style="font-size: 10px; font-weight: 700; color: #FCD34D; background: rgba(245, 158, 11, 0.2); padding: 2px 7px; border-radius: 6px; border: 1px solid rgba(245, 158, 11, 0.4);">💥 Bullish Div</span>' if row["Has_Bull_Div"] else ""
                    gfs_badge = f'<span style="font-size: 10px; font-weight: 700; color: #34D399; background: rgba(16, 185, 129, 0.15); padding: 2px 7px; border-radius: 6px; border: 1px solid rgba(16, 185, 129, 0.3);">{row["GFS_Badge"]}</span>'
                    chg_color = "#34D399" if row["Change"] >= 0 else "#F87171"
                    chg_bg = "rgba(16, 185, 129, 0.15)" if row["Change"] >= 0 else "rgba(239, 68, 68, 0.15)"
                    chg_arrow = "▲" if row["Change"] >= 0 else "▼"

                    rsi_d_num = float(row["RSI_D"])
                    if 38.0 <= rsi_d_num <= 42.0:
                        rsi_d_badge = f'<span style="color: #FBBF24; font-weight: 800;">🎯 {rsi_d_num:.1f} (40-Pullback)</span>'
                    elif 42.0 < rsi_d_num <= 45.0:
                        rsi_d_badge = f'<span style="color: #34D399; font-weight: 700;">⚡ {rsi_d_num:.1f} (Dip Buy)</span>'
                    elif rsi_d_num >= 58.0:
                        rsi_d_badge = f'<span style="color: #60A5FA; font-weight: 700;">🚀 {rsi_d_num:.1f} (Trending)</span>'
                    else:
                        rsi_d_badge = f'<span style="color: #94A3B8; font-weight: 600;">{rsi_d_num:.1f}</span>'

                    gfs_card_html = (
                        f'<div class="stock-card" style="border: 1px solid rgba(56, 189, 248, 0.2);">'
                        f'<div style="display: flex; justify-content: space-between; align-items: flex-start;">'
                        f'<div><div style="font-size: 22px; font-weight: 800; color: #FFFFFF; font-family: monospace;">{row["Symbol"]}</div>'
                        f'<div style="display: flex; gap: 6px; margin-top: 4px;">{gfs_badge}{div_badge}</div></div>'
                        f'<div style="text-align: right;"><div style="font-size: 20px; font-weight: 800; color: #F8FAFC; font-family: monospace;">₹{row["Price"]:.2f}</div>'
                        f'<span style="font-size: 12px; font-weight: 700; color: {chg_color}; background: {chg_bg}; padding: 2px 8px; border-radius: 6px;">{chg_arrow} {row["Change"]:+.2f}%</span></div>'
                        f'</div>'
                        f'<div style="margin: 14px 0 10px 0; background: rgba(15, 23, 42, 0.7); border: 1px solid rgba(255, 255, 255, 0.06); border-radius: 8px; padding: 10px;">'
                        f'<div style="font-size: 11.5px; color: #94A3B8; display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 6px; text-align: center;">'
                        f'<div>👴 <b>Monthly:</b><br><span style="color: #34D399; font-weight: 700;">🟢 {row["RSI_M"]:.1f}</span></div>'
                        f'<div>👨 <b>Weekly:</b><br><span style="color: #34D399; font-weight: 700;">🟢 {row["RSI_W"]:.1f}</span></div>'
                        f'<div>👦 <b>Daily Dip:</b><br>{rsi_d_badge}</div>'
                        f'</div>'
                        f'</div>'
                        f'<div style="font-size: 11px; color: #94A3B8; margin-bottom: 8px; display: flex; flex-wrap: wrap; gap: 6px;">'
                        f'<span style="background: rgba(30, 41, 59, 0.6); padding: 3px 8px; border-radius: 5px;">🛡️ 20 SMA: ₹{row["BB_Middle"]:.1f} ({row["BB_Support"]})</span>'
                        f'<span style="background: rgba(30, 41, 59, 0.6); padding: 3px 8px; border-radius: 5px;">🕯️ કેન્ડલ: {row["Candle_Pattern"]}</span>'
                        f'</div>'
                        f'<div style="background: rgba(16, 185, 129, 0.08); border: 1px solid rgba(16, 185, 129, 0.2); border-radius: 8px; padding: 8px 10px; font-size: 11px; color: #D1FAE5;">'
                        f'🛡️ <b>Swing SL:</b> ₹{row["StopLoss"]:.2f} (-{row["RiskPct"]}%)<br>'
                        f'🎯 <b>Target 1 (+8%):</b> ₹{row["Target1"]:.2f} | 🎯 <b>Target 2 (+15%):</b> ₹{row["Target2"]:.2f}<br>'
                        f'🚀 <b>Target 3 (+25% Multibagger):</b> ₹{row["Target3"]:.2f}'
                        f'</div>'
                        f'</div>'
                    )
                    with card_cols[c_idx]:
                        st.html(gfs_card_html)
                        cap_disp = int(gfs_cfg.get('capital_per_trade', 50000))
                        is_active_sym = any(t.get("symbol", "").upper() == str(row["Symbol"]).upper() for t in active_gfs)
                        if is_active_sym:
                            st.button(f"✅ Active ({row['Symbol']})", key=f"btn_gfs_act_{row['Symbol']}_{idx}", disabled=True, use_container_width=True)
                        else:
                            if st.button(f"📝 Paper Buy {row['Symbol']} (₹{cap_disp:,})", key=f"btn_gfs_buy_{row['Symbol']}_{idx}", use_container_width=True, type="secondary"):
                                ok_b, msg_b = execute_gfs_paper_entry(row.to_dict())
                                if ok_b:
                                    st.toast(msg_b, icon="🚀")
                                    st.rerun()
                                else:
                                    st.warning(msg_b)
        else:
            # Data Table
            table_gfs_cols = [
                "Symbol", "Price", "Change", "GFS_Badge", "GFS_Action", "RSI_M", "RSI_W", "RSI_D",
                "BB_Support", "Candle_Pattern", "Has_Bull_Div", "StopLoss", "Target1", "Target2", "Target3"
            ]
            st.dataframe(
                df_gfs_display[table_gfs_cols],
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Price": st.column_config.NumberColumn("Price (₹)", format="₹%.2f"),
                    "Change": st.column_config.NumberColumn("Change (%)", format="%+.2f%%"),
                    "RSI_M": st.column_config.NumberColumn("Monthly RSI (≥58 🟢)", format="%.1f"),
                    "RSI_W": st.column_config.NumberColumn("Weekly RSI (≥58 🟢)", format="%.1f"),
                    "RSI_D": st.column_config.NumberColumn("Daily RSI (38-45 🎯)", format="%.1f"),
                    "StopLoss": st.column_config.NumberColumn("Swing SL (₹)", format="₹%.2f"),
                    "Target1": st.column_config.NumberColumn("Target 1 (+8%)", format="₹%.2f"),
                    "Target2": st.column_config.NumberColumn("Target 2 (+15%)", format="₹%.2f"),
                    "Target3": st.column_config.NumberColumn("Target 3 (+25%)", format="₹%.2f")
                }
            )

            # Quick 1-Click Paper Buy from Table
            st.markdown("##### 📝 ટેબલમાંથી સ્ટોક પસંદ કરી GFS પેપર ટ્રેડ શરૂ કરો:")
            q_col1, q_col2 = st.columns([3, 1.2])
            with q_col1:
                stock_to_buy = st.selectbox(
                    "સ્ટોક પસંદ કરો:",
                    options=df_gfs_display["Symbol"].tolist(),
                    key="sel_gfs_table_buy"
                )
            with q_col2:
                st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
                if st.button("🚀 Paper Buy Selected Stock", key="btn_gfs_tbl_buy", type="primary", use_container_width=True):
                    matched_row = df_gfs_display[df_gfs_display["Symbol"] == stock_to_buy]
                    if not matched_row.empty:
                        ok_tb, msg_tb = execute_gfs_paper_entry(matched_row.iloc[0].to_dict())
                        if ok_tb:
                            st.toast(msg_tb, icon="🚀")
                            st.rerun()
                        else:
                            st.warning(msg_tb)


# =============================================================
# TAB 3: SINGLE STOCK DEEP CANDLESTICK ANALYSIS
# =============================================================
if selected_module == "🕯️ Single Stock (ડીપ કેન્ડલસ્ટિક ચાર્ટ્સ)":
    st.subheader("🕯️ સિંગલ સ્ટોક ડીપ કેન્ડલસ્ટિક એનાલિસિસ (Cockpit View)")
    col_in, col_btn = st.columns([3, 1])
    with col_in:
        stock_symbol = st.text_input(
            "Stock Symbol દાખલ કરો:",
            value="BHEL.NS",
            placeholder="e.g. BHEL, ZYDUSLIFE, RELIANCE, COALINDIA, ADANIPOWER",
            key="single_stock_input"
        )
    with col_btn:
        st.write("")
        st.write("")
        analyze_btn = st.button("🚀 Analyze This Stock", type="primary", width="stretch", key="single_stock_btn")

    if analyze_btn or stock_symbol:
        raw_sym = stock_symbol.strip().upper()
        if raw_sym:
            if "." not in raw_sym and not raw_sym.startswith("^"):
                sym = f"{raw_sym}.NS"
            else:
                sym = raw_sym
                
            with st.spinner(f"⏳ {sym} માટે સંપૂર્ણ કેન્ડલસ્ટિક અને મલ્ટી-ટાઇમફ્રેમ ડેટા પ્રોસેસ થઈ રહ્યો છે..."):
                try:
                    ticker = yf.Ticker(sym)
                    df_monthly = ticker.history(period="10y", interval="1mo").dropna(subset=['Close', 'High', 'Low', 'Volume'])
                    df_weekly = ticker.history(period="5y", interval="1wk").dropna(subset=['Close', 'High', 'Low', 'Volume'])
                    df_daily = ticker.history(period="1y", interval="1d").dropna(subset=['Close', 'High', 'Low', 'Volume'])
                    df_1h = ticker.history(period="3mo", interval="1h").dropna(subset=['Close', 'High', 'Low', 'Volume'])
                    
                    if df_daily.empty or len(df_daily) < 30:
                        st.error(f"❌ {sym} માટે પૂરતો ડેટા મળ્યો નથી. કૃપા કરીને સાચો સિમ્બોલ લખો.")
                    else:
                        # Indicators
                        df_monthly = calculate_volume_analysis(calculate_trend_craft_ict(calculate_hilega_milega(df_monthly), default_period=24), sma_period=20)
                        df_weekly = calculate_volume_analysis(calculate_trend_craft_ict(calculate_hilega_milega(df_weekly), default_period=30), sma_period=20)
                        df_daily = calculate_adx_dmi(calculate_volume_analysis(calculate_trend_craft_ict(calculate_hilega_milega(df_daily), default_period=45), sma_period=20))
                        df_1h = calculate_adx_dmi(calculate_volume_analysis(calculate_trend_craft_ict(calculate_hilega_milega(df_1h), default_period=45), sma_period=20))
                        
                        m_hm = analyze_hm_timeframe(df_monthly, "Monthly")
                        w_hm = analyze_hm_timeframe(df_weekly, "Weekly")
                        d_hm = analyze_hm_timeframe(df_daily, "Daily")
                        h1_hm = analyze_hm_timeframe(df_1h, "1-Hour")
                        
                        m_tc = analyze_trend_craft_timeframe(df_monthly, "Monthly")
                        w_tc = analyze_trend_craft_timeframe(df_weekly, "Weekly")
                        d_tc = analyze_trend_craft_timeframe(df_daily, "Daily")
                        h1_tc = analyze_trend_craft_timeframe(df_1h, "1-Hour")
                        
                        m_vol = analyze_volume_timeframe(df_monthly, "Monthly")
                        w_vol = analyze_volume_timeframe(df_weekly, "Weekly")
                        d_vol = analyze_volume_timeframe(df_daily, "Daily")
                        h1_vol = analyze_volume_timeframe(df_1h, "1-Hour")

                        d_adx = analyze_adx_dmi(df_daily, "Daily")
                        h1_adx = analyze_adx_dmi(df_1h, "1-Hour")
                        
                        conf = calculate_master_confluence_vpa(m_hm, w_hm, d_hm, h1_hm, m_tc, w_tc, d_tc, h1_tc, m_vol, w_vol, d_vol, h1_vol, d_adx=d_adx)
                        
                        curr_p = df_daily['Close'].iloc[-1]
                        prev_p = df_daily['Close'].iloc[-2]
                        chg = curr_p - prev_p
                        pct_chg = (chg / prev_p) * 100
                        
                        levels = calculate_trade_levels(curr_p, conf['stoploss_1h'])
                        
                        # Top Cockpit Executive Card
                        chg_color = "#34D399" if chg >= 0 else "#F87171"
                        chg_bg = "rgba(16, 185, 129, 0.15)" if chg >= 0 else "rgba(239, 68, 68, 0.15)"
                        chg_arrow = "▲" if chg >= 0 else "▼"
                        score_color = "#34D399" if conf['score'] >= 75 else ("#38BDF8" if conf['score'] >= 60 else "#F87171")
                        
                        cockpit_html = f'<div style="background: linear-gradient(135deg, rgba(22, 31, 48, 0.95) 0%, rgba(15, 23, 42, 0.98) 100%); border: 1px solid rgba(255,255,255,0.08); border-radius: 16px; padding: 22px 26px; margin: 16px 0 20px 0; box-shadow: 0 10px 30px rgba(0,0,0,0.35);"><div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 16px;"><div><div style="display: flex; align-items: center; gap: 14px;"><h2 style="margin: 0; font-size: 32px; font-weight: 800; color: #FFFFFF; font-family: monospace;">{sym}</h2><span style="font-size: 22px; font-weight: 700; color: #F1F5F9; font-family: monospace;">₹{curr_p:.2f}</span><span style="font-size: 13px; font-weight: 700; color: {chg_color}; background: {chg_bg}; padding: 3px 10px; border-radius: 6px;">{chg_arrow} {chg:+.2f} ({pct_chg:+.2f}%)</span></div><div style="margin-top: 10px; display: flex; align-items: center; gap: 10px;"><span class="signal-pill {conf["pill_class"]}">{conf["verdict"]}</span><span style="font-size: 15px; color: #FBBF24;">{conf["stars"]}</span></div></div><div style="text-align: right; background: rgba(15, 23, 42, 0.7); padding: 12px 22px; border-radius: 12px; border: 1px solid rgba(255,255,255,0.06);"><div style="font-size: 11px; font-weight: 700; color: #94A3B8; text-transform: uppercase; letter-spacing: 0.8px;">Confluence Score</div><div style="font-size: 34px; font-weight: 800; color: {score_color}; font-family: monospace; line-height: 1.1;">{conf["score"]}%</div><div style="font-size: 11px; color: #64748B;">4-Timeframe & VPA</div></div></div><div style="margin-top: 14px; color: #CBD5E1; font-size: 13px; line-height: 1.6; border-top: 1px solid rgba(255,255,255,0.06); padding-top: 12px;">{conf["explanation"]}</div></div>'
                        st.html(cockpit_html)
                        
                        # 4 Target & Risk Matrix Cards (Adapts to Option Selling vs Short vs Directional Buy)
                        ce_sell_strike = max(d_tc['tc_high'], curr_p * 1.015)
                        pe_sell_strike = min(d_tc['tc_low'], curr_p * 0.985)
                        is_short_verdict = ("SHORT" in conf["verdict"] or "BEARISH" in conf["verdict"] or "AVOID" in conf["verdict"])
                        levels_short = calculate_trade_levels(curr_p, conf['stoploss_1h_short'], is_short=True)
                        
                        is_sniper_buy_verdict = ("SNIPER DIP BUY" in conf["verdict"])
                        is_buy_dips_verdict = ("BUY ON DIPS" in conf["verdict"])
                        
                        if "OPTION SELLING" in conf["verdict"]:
                            targets_matrix_html = (
                                f'<div class="kpi-grid">'
                                f'<div class="kpi-card" style="border-top: 3px solid #EC4899; background: rgba(236, 72, 153, 0.06);"><div class="kpi-title" style="color: #F472B6;">📉 CALL SELL STRIKE (CE)</div><div class="kpi-value" style="color: #F472B6;">&gt; ₹{ce_sell_strike:.1f}</div><div class="kpi-subtitle" style="color: #EC4899; font-weight: 600;">આ લેવલથી ઉપરનો કૉલ વેચવો</div></div>'
                                f'<div class="kpi-card" style="border-top: 3px solid #38BDF8; background: rgba(56, 189, 248, 0.06);"><div class="kpi-title" style="color: #38BDF8;">📈 PUT SELL STRIKE (PE)</div><div class="kpi-value" style="color: #38BDF8;">&lt; ₹{pe_sell_strike:.1f}</div><div class="kpi-subtitle" style="color: #0284C7; font-weight: 600;">આ લેવલથી નીચેનો પુટ વેચવો</div></div>'
                                f'<div class="kpi-card" style="border-top: 3px solid #A855F7; background: rgba(168, 85, 247, 0.06);"><div class="kpi-title" style="color: #C084FC;">🛡️ SAFE EXPIRY RANGE</div><div class="kpi-value" style="color: #C084FC;">₹{pe_sell_strike:.0f} - ₹{ce_sell_strike:.0f}</div><div class="kpi-subtitle" style="color: #A855F7; font-weight: 600;">ADX: {d_adx["adx"]:.1f} (ટ્રેન્ડલેસ સાઈડવેઝ)</div></div>'
                                f'<div class="kpi-card" style="border-top: 3px solid #10B981; background: rgba(168, 85, 247, 0.06);"><div class="kpi-title" style="color: #34D399;">⚖️ STRATEGY TYPE</div><div class="kpi-value" style="color: #34D399; font-size: 20px;">SHORT STRANGLE</div><div class="kpi-subtitle" style="color: #10B981; font-weight: 600;">+DI: {d_adx["plus_di"]:.1f} | -DI: {d_adx["minus_di"]:.1f}</div></div>'
                                f'</div>'
                            )
                        elif is_short_verdict:
                            targets_matrix_html = (
                                f'<div class="kpi-grid">'
                                f'<div class="kpi-card" style="border-top: 3px solid #F87171; background: rgba(239, 68, 68, 0.06);"><div class="kpi-title" style="color: #FCA5A5;">🎯 SHORT TARGET 1 (1:1.5)</div><div class="kpi-value" style="color: #F87171;">₹{levels_short["t1"]:.2f}</div><div class="kpi-subtitle" style="color: #F87171; font-weight: 600;">-{levels_short["t1_pct"]:.2f}% (પ્રથમ શોર્ટ લક્ષ્ય)</div></div>'
                                f'<div class="kpi-card" style="border-top: 3px solid #EF4444; background: rgba(239, 68, 68, 0.08);"><div class="kpi-title" style="color: #F87171;">🚀 SHORT TARGET 2 (1:2.5)</div><div class="kpi-value" style="color: #EF4444;">₹{levels_short["t2"]:.2f}</div><div class="kpi-subtitle" style="color: #EF4444; font-weight: 600;">-{levels_short["t2_pct"]:.2f}% (મહત્તમ શોર્ટ લક્ષ્ય)</div></div>'
                                f'<div class="kpi-card" style="border-top: 3px solid #F59E0B; background: rgba(245, 158, 11, 0.06);"><div class="kpi-title" style="color: #FCD34D;">🛡️ SNIPER STOP-LOSS</div><div class="kpi-value" style="color: #FCD34D;">₹{levels_short["stop_loss"]:.2f}</div><div class="kpi-subtitle" style="color: #F59E0B; font-weight: 600;">+{levels_short["risk_pct"]:.2f}% (જોખમ સપાટી)</div></div>'
                                f'<div class="kpi-card" style="border-top: 3px solid #EC4899; background: rgba(236, 72, 153, 0.06);"><div class="kpi-title" style="color: #F472B6;">💡 OPTIONS ACTION</div><div class="kpi-value" style="color: #F472B6; font-size: 19px;">BUY PUT / SELL CALL</div><div class="kpi-subtitle" style="color: #EC4899; font-weight: 600;">Bearish Strategy</div></div>'
                                f'</div>'
                            )
                        elif is_sniper_buy_verdict:
                            targets_matrix_html = (
                                f'<div class="kpi-grid">'
                                f'<div class="kpi-card" style="border-top: 3px solid #10B981; background: rgba(16, 185, 129, 0.06);"><div class="kpi-title" style="color: #34D399;">🎯 BUY TARGET 1 (1:1.5)</div><div class="kpi-value" style="color: #34D399;">₹{levels["t1"]:.2f}</div><div class="kpi-subtitle" style="color: #10B981; font-weight: 600;">+{levels["t1_pct"]:.2f}% (પ્રથમ લક્ષ્ય)</div></div>'
                                f'<div class="kpi-card" style="border-top: 3px solid #06B6D4; background: rgba(6, 182, 212, 0.06);"><div class="kpi-title" style="color: #38BDF8;">🚀 BUY TARGET 2 (1:2.5)</div><div class="kpi-value" style="color: #38BDF8;">₹{levels["t2"]:.2f}</div><div class="kpi-subtitle" style="color: #06B6D4; font-weight: 600;">+{levels["t2_pct"]:.2f}% (મહત્તમ લક્ષ્ય)</div></div>'
                                f'<div class="kpi-card" style="border-top: 3px solid #EF4444; background: rgba(239, 68, 68, 0.06);"><div class="kpi-title" style="color: #F87171;">🛡️ SNIPER STOP-LOSS</div><div class="kpi-value" style="color: #F87171;">₹{levels["stop_loss"]:.2f}</div><div class="kpi-subtitle" style="color: #EF4444; font-weight: 600;">-{levels["risk_pct"]:.2f}% (જોખમ)</div></div>'
                                f'<div class="kpi-card" style="border-top: 3px solid #10B981; background: rgba(16, 185, 129, 0.06);"><div class="kpi-title" style="color: #34D399;">💡 OPTIONS ACTION</div><div class="kpi-value" style="color: #34D399; font-size: 19px;">BUY CALL / SELL PUT</div><div class="kpi-subtitle" style="color: #10B981; font-weight: 600;">Bullish Strategy</div></div>'
                                f'</div>'
                            )
                        else:
                            targets_matrix_html = f'<div class="kpi-grid"><div class="kpi-card" style="border-top: 3px solid #10B981; background: rgba(16, 185, 129, 0.06);"><div class="kpi-title" style="color: #34D399;">🎯 TARGET 1 (1:1.5 R:R)</div><div class="kpi-value" style="color: #34D399;">₹{levels["t1"]:.2f}</div><div class="kpi-subtitle" style="color: #10B981; font-weight: 600;">+{levels["t1_pct"]:.2f}% (પ્રથમ લક્ષ્ય)</div></div><div class="kpi-card" style="border-top: 3px solid #06B6D4; background: rgba(6, 182, 212, 0.06);"><div class="kpi-title" style="color: #38BDF8;">🚀 TARGET 2 (1:2.5 R:R)</div><div class="kpi-value" style="color: #38BDF8;">₹{levels["t2"]:.2f}</div><div class="kpi-subtitle" style="color: #06B6D4; font-weight: 600;">+{levels["t2_pct"]:.2f}% (મહત્તમ લક્ષ્ય)</div></div><div class="kpi-card" style="border-top: 3px solid #EF4444; background: rgba(239, 68, 68, 0.06);"><div class="kpi-title" style="color: #F87171;">🛡️ SNIPER STOP-LOSS</div><div class="kpi-value" style="color: #F87171;">₹{levels["stop_loss"]:.2f}</div><div class="kpi-subtitle" style="color: #EF4444; font-weight: 600;">-{levels["risk_pct"]:.2f}% (જોખમ)</div></div><div class="kpi-card" style="border-top: 3px solid #8B5CF6; background: rgba(139, 92, 246, 0.06);"><div class="kpi-title" style="color: #A78BFA;">⚖️ RISK : REWARD</div><div class="kpi-value" style="color: #DDD6FE;">1 : 2.5</div><div class="kpi-subtitle" style="color: #A78BFA; font-weight: 600;">High Probability Setup</div></div></div>'
                        st.html(targets_matrix_html)
                        
                        # Checklist & Levels
                        r1, r2 = st.columns([2, 1])
                        with r1:
                            st.write("**🔍 Confluence Checklist:**")
                            for chk in conf['checks']:
                                st.write(f"- {chk}")
                        with r2:
                            with st.container(border=True):
                                if "OPTION SELLING" in conf["verdict"]:
                                    st.markdown("#### ⚖️ ઓપ્શન સેલિંગ લેવલ્સ")
                                    st.write(f"**હાલનો ભાવ:** ₹{curr_p:.2f}")
                                    st.write(f"**Call Sell Strike (CE):** &gt; ₹{ce_sell_strike:.1f}")
                                    st.write(f"**Put Sell Strike (PE):** &lt; ₹{pe_sell_strike:.1f}")
                                    st.write(f"**રેન્જ કન્સોલિડેશન:** ₹{pe_sell_strike:.1f} થી ₹{ce_sell_strike:.1f}")
                                    st.write(f"**રિસ્ક એક્ઝિટ:** ₹{pe_sell_strike*0.98:.1f} અથવા ₹{ce_sell_strike*1.02:.1f} ની બહાર નીકળે ત્યારે")
                                elif is_short_verdict:
                                    st.markdown("#### 🩸 શોર્ટ સેલ કી-લેવલ્સ")
                                    st.write(f"**શોર્ટ એન્ટ્રી ભાવ:** ₹{curr_p:.2f}")
                                    st.write(f"**શોર્ટ ટાર્ગેટ ૧:** ₹{levels_short['t1']:.2f} (-{levels_short['t1_pct']:.1f}%)")
                                    st.write(f"**શોર્ટ ટાર્ગેટ ૨:** ₹{levels_short['t2']:.2f} (-{levels_short['t2_pct']:.1f}%)")
                                    st.write(f"**ચુસ્ત સ્ટોપલોસ:** ₹{levels_short['stop_loss']:.2f} (+{levels_short['risk_pct']:.1f}%)")
                                    st.write(f"💡 **Put Buy Strike:** ₹{curr_p*0.995:.0f} PE")
                                    st.write(f"💡 **Call Sell Strike:** &gt; ₹{ce_sell_strike:.0f} CE")
                                elif is_sniper_buy_verdict:
                                    st.markdown("#### 🎯 સ્નાઈપર બાય કી-લેવલ્સ")
                                    st.write(f"**એન્ટ્રી ભાવ:** ₹{curr_p:.2f}")
                                    st.write(f"**ટાર્ગેટ ૧:** ₹{levels['t1']:.2f} (+{levels['t1_pct']:.1f}%)")
                                    st.write(f"**ટાર્ગેટ ૨:** ₹{levels['t2']:.2f} (+{levels['t2_pct']:.1f}%)")
                                    st.write(f"**ચુસ્ત સ્ટોપલોસ (1H Low):** ₹{levels['stop_loss']:.2f} (-{levels['risk_pct']:.1f}%)")
                                    st.write(f"💡 **Call Buy Strike (CE):** ₹{curr_p*1.005:.0f} CE")
                                    st.write(f"💡 **Put Sell Strike (PE):** &lt; ₹{pe_sell_strike:.0f} PE")
                                elif is_buy_dips_verdict:
                                    st.markdown("#### ⏳ પુલબેક મોનિટરિંગ")
                                    st.write(f"**હાલનો ભાવ:** ₹{curr_p:.2f}")
                                    st.warning("🛑 **૧ કલાકમાં કરેક્શન/પુલબેક ચાલુ છે.** ઉતાવળે ખરીદી ના કરો! 1-Hour માં Green લાઈન Red લાઈન ઉપર ક્રોસ (Bull Cross ⬆️) કરે ત્યારે જ સ્નાઈપર બાય એન્ટ્રી કરવી.")
                                    st.write(f"**સંભવિત ટાર્ગેટ ૧:** ₹{levels['t1']:.2f}")
                                    st.write(f"**સંભવિત ટાર્ગેટ ૨:** ₹{levels['t2']:.2f}")
                                    st.write(f"**કી સપોર્ટ / સ્ટોપલોસ:** ₹{levels['stop_loss']:.2f}")
                                else:
                                    st.markdown("#### 🎯 કી-લેવલ્સ સારાંશ")
                                    st.write(f"**એન્ટ્રી ભાવ:** ₹{curr_p:.2f}")
                                    st.write(f"**ટાર્ગેટ ૧:** ₹{levels['t1']:.2f} (+{levels['t1_pct']:.1f}%)")
                                    st.write(f"**ટાર્ગેટ ૨:** ₹{levels['t2']:.2f} (+{levels['t2_pct']:.1f}%)")
                                    st.write(f"**ચુસ્ત સ્ટોપલોસ:** ₹{levels['stop_loss']:.2f}")
                        
                        # 4-Timeframe Breakdown Columns
                        st.divider()
                        st.subheader("🧭 4-Timeframe Breakdown:")
                        b1, b2, b3, b4 = st.columns(4)
                        with b1:
                            with st.container(border=True):
                                st.markdown("### 📅 Monthly")
                                st.write(f"**HM:** {m_hm['status']}")
                                st.write(f"**TC:** {m_tc['status']}")
                                st.write(f"**Vol:** {m_vol['status']}")
                        with b2:
                            with st.container(border=True):
                                st.markdown("### 📆 Weekly")
                                st.write(f"**HM:** {w_hm['status']}")
                                st.write(f"**TC:** {w_tc['status']}")
                                st.write(f"**Vol:** {w_vol['status']}")
                        with b3:
                            with st.container(border=True):
                                st.markdown("### ⏰ Daily")
                                st.write(f"**HM:** {d_hm['status']}")
                                st.write(f"**TC:** {d_tc['status']}")
                                st.write(f"**Vol:** {d_vol['status']}")
                        with b4:
                            with st.container(border=True):
                                st.markdown("### ⚡ 1-Hour")
                                st.write(f"**HM:** {h1_hm['status']}")
                                st.write(f"**TC:** {h1_tc['status']}")
                                st.write(f"**Vol:** {h1_vol['status']}")
                        
                        # Institutional Daily Pivot Points Matrix & R3 Option Rocket Radar
                        pivots_single = calculate_daily_pivot_points(df_daily)
                        if pivots_single:
                            st.divider()
                            st.subheader("🎯 Institutional Daily Pivot Points Matrix (સ્ટાન્ડર્ડ પિવટ લેવલ્સ):")
                            
                            p_v = pivots_single['p']
                            r1_v = pivots_single['r1']
                            r2_v = pivots_single['r2']
                            r3_v = pivots_single['r3']
                            s1_v = pivots_single['s1']
                            s2_v = pivots_single['s2']
                            s3_v = pivots_single['s3']
                            
                            # Determine level highlights
                            is_r3_cross = curr_p >= r3_v
                            is_r2_cross = curr_p >= r2_v
                            is_r1_cross = curr_p >= r1_v
                            
                            strike_step_single = 20 if curr_p < 500 else (50 if curr_p < 2500 else 100)
                            otm_ce_single = int((int(curr_p / strike_step_single) + 1) * strike_step_single)
                            is_r3_radar_single = (pct_chg >= 1.5 or curr_p >= r2_v) and (curr_p >= r1_v) and (d_hm.get('bullish', False) or pct_chg >= 2.0)
                            
                            # 7 columns for S3, S2, S1, P, R1, R2, R3
                            p_cols = st.columns(7)
                            with p_cols[0]:
                                st.markdown(f'<div style="background: rgba(239, 68, 68, 0.08); border-top: 3px solid #EF4444; border-radius: 8px; padding: 10px; text-align: center;"><div style="font-size: 11px; color: #FCA5A5; font-weight: 700;">SUPPORT S3</div><div style="font-size: 16px; font-weight: 800; color: #EF4444; font-family: monospace;">₹{s3_v:.1f}</div></div>', unsafe_allow_html=True)
                            with p_cols[1]:
                                st.markdown(f'<div style="background: rgba(239, 68, 68, 0.06); border-top: 3px solid #F87171; border-radius: 8px; padding: 10px; text-align: center;"><div style="font-size: 11px; color: #FCA5A5; font-weight: 700;">SUPPORT S2</div><div style="font-size: 16px; font-weight: 800; color: #F87171; font-family: monospace;">₹{s2_v:.1f}</div></div>', unsafe_allow_html=True)
                            with p_cols[2]:
                                st.markdown(f'<div style="background: rgba(245, 158, 11, 0.08); border-top: 3px solid #F59E0B; border-radius: 8px; padding: 10px; text-align: center;"><div style="font-size: 11px; color: #FCD34D; font-weight: 700;">SUPPORT S1</div><div style="font-size: 16px; font-weight: 800; color: #F59E0B; font-family: monospace;">₹{s1_v:.1f}</div></div>', unsafe_allow_html=True)
                            with p_cols[3]:
                                st.markdown(f'<div style="background: rgba(56, 189, 248, 0.1); border-top: 3px solid #38BDF8; border-radius: 8px; padding: 10px; text-align: center;"><div style="font-size: 11px; color: #7DD3FC; font-weight: 700;">PIVOT (P)</div><div style="font-size: 16px; font-weight: 800; color: #38BDF8; font-family: monospace;">₹{p_v:.1f}</div></div>', unsafe_allow_html=True)
                            with p_cols[4]:
                                border_r1 = "#10B981" if is_r1_cross else "#64748B"
                                bg_r1 = "rgba(16, 185, 129, 0.12)" if is_r1_cross else "rgba(100, 116, 139, 0.06)"
                                col_r1 = "#34D399" if is_r1_cross else "#94A3B8"
                                st.markdown(f'<div style="background: {bg_r1}; border-top: 3px solid {border_r1}; border-radius: 8px; padding: 10px; text-align: center;"><div style="font-size: 11px; color: {col_r1}; font-weight: 700;">RESIST R1</div><div style="font-size: 16px; font-weight: 800; color: {col_r1}; font-family: monospace;">₹{r1_v:.1f}</div>{"<div style=\'font-size:9px;color:#34D399;font-weight:700;\'>CROSS ✓</div>" if is_r1_cross else ""}</div>', unsafe_allow_html=True)
                            with p_cols[5]:
                                border_r2 = "#F59E0B" if is_r2_cross else "#64748B"
                                bg_r2 = "rgba(245, 158, 11, 0.15)" if is_r2_cross else "rgba(100, 116, 139, 0.06)"
                                col_r2 = "#FBBF24" if is_r2_cross else "#94A3B8"
                                st.markdown(f'<div style="background: {bg_r2}; border-top: 3px solid {border_r2}; border-radius: 8px; padding: 10px; text-align: center;"><div style="font-size: 11px; color: {col_r2}; font-weight: 700;">RESIST R2</div><div style="font-size: 16px; font-weight: 800; color: {col_r2}; font-family: monospace;">₹{r2_v:.1f}</div>{"<div style=\'font-size:9px;color:#FBBF24;font-weight:700;\'>CROSS ✓</div>" if is_r2_cross else ""}</div>', unsafe_allow_html=True)
                            with p_cols[6]:
                                border_r3 = "#EC4899" if is_r3_cross else "#64748B"
                                bg_r3 = "rgba(236, 72, 153, 0.18)" if is_r3_cross else "rgba(100, 116, 139, 0.06)"
                                col_r3 = "#F472B6" if is_r3_cross else "#94A3B8"
                                st.markdown(f'<div style="background: {bg_r3}; border-top: 3px solid {border_r3}; border-radius: 8px; padding: 10px; text-align: center;"><div style="font-size: 11px; color: {col_r3}; font-weight: 700;">RESIST R3 🚀</div><div style="font-size: 16px; font-weight: 800; color: {col_r3}; font-family: monospace;">₹{r3_v:.1f}</div>{"<div style=\'font-size:9px;color:#F472B6;font-weight:700;\'>BOOM 🚀</div>" if is_r3_cross else ""}</div>', unsafe_allow_html=True)

                            if is_r3_radar_single:
                                st.markdown(
                                    f'<div style="margin-top: 14px; background: linear-gradient(135deg, rgba(245, 158, 11, 0.18) 0%, rgba(217, 119, 6, 0.25) 100%); border: 1.5px solid #F59E0B; border-radius: 12px; padding: 14px 18px; box-shadow: 0 4px 20px rgba(245, 158, 11, 0.25);">'
                                    f'<div style="display: flex; justify-content: space-between; align-items: center;">'
                                    f'<span style="font-size: 14px; font-weight: 800; color: #FCD34D;">⚡ R3 OPTION ROCKET SETUP ACTIVATED</span>'
                                    f'<span style="font-size: 11px; font-weight: 700; color: #FFFFFF; background: #D97706; padding: 3px 10px; border-radius: 6px;">OPTION LEADS FUTURE</span>'
                                    f'</div>'
                                    f'<div style="font-size: 13px; color: #FEF3C7; margin-top: 8px; line-height: 1.6;">'
                                    f'• <b>વોચલિસ્ટ OTM Call Strike:</b> <b style="color: #38BDF8; font-size: 15px;">₹{otm_ce_single} CE</b><br>'
                                    f'• <b>સુવર્ણ નિયમ (Golden Rule):</b> જ્યારે આ OTM CE તેના પોતાના <b>Daily R3</b> લેવલને ક્રોસ કરે ત્યારે જ બાય એન્ટ્રી કરવી!<br>'
                                    f'• <b>સ્ટોપલોસ (SL):</b> ઓપ્શનની 5m/15m બ્રેકઆઉટ કેન્ડલનો લો (Low)<br>'
                                    f'• <b>ટાર્ગેટ (Target):</b> 100% થી 200%+ (ડબલ / મલ્ટિબેગર કેપિટલ ગેઇન)'
                                    f'</div>'
                                    f'</div>',
                                    unsafe_allow_html=True
                                )

                        # Interactive 3-Panel Candlestick Charts
                        st.divider()
                        st.subheader("🕯️ ઇન્ટરેક્ટિવ કેન્ડલસ્ટિક ચાર્ટ્સ (3 Panels Synchronized):")
                        t_tv, t1, t2, t3, t4, t5, t_oc = st.tabs([
                            "📊 GGPATEL VIEW (ઇન્ટરેક્ટિવ)",
                            "⚡ 1-Hour Candlestick View",
                            "⏰ Daily Candlestick View",
                            "📆 Weekly Candlestick View",
                            "📅 Monthly Candlestick View",
                            "🚀 Heikin Ashi + Donchian SL (બ્રિજેશ ભાટિયા)",
                            "⚡ Option Chain & OI Matrix"
                        ])
                        with t_tv:
                            render_tradingview_widget(sym, df=df_daily, height=600)
                        with t1:
                            chart_1h = plot_candlestick_triple_chart(df_1h, title_prefix="1-Hour", lookback=100, is_hourly=True)
                            st.altair_chart(chart_1h, width="stretch")
                        with t2:
                            chart_d = plot_candlestick_triple_chart(df_daily, title_prefix="Daily", lookback=120, is_hourly=False)
                            st.altair_chart(chart_d, width="stretch")
                        with t3:
                            chart_w = plot_candlestick_triple_chart(df_weekly, title_prefix="Weekly", lookback=80, is_hourly=False)
                            st.altair_chart(chart_w, width="stretch")
                        with t4:
                            chart_m = plot_candlestick_triple_chart(df_monthly, title_prefix="Monthly", lookback=60, is_hourly=False)
                            st.altair_chart(chart_m, width="stretch")
                        with t5:
                            ha_single = calculate_volume_analysis(df_daily.copy())
                            ha_single = calculate_heikin_ashi(ha_single)
                            ha_single = calculate_donchian_channel(ha_single, period=11)
                            chart_ha = plot_heikin_ashi_donchian_chart(ha_single, donchian_p=11, lookback=100, title_prefix=f"{sym} Daily")
                            st.altair_chart(chart_ha, width="stretch")
                            
                            c_ha_s = ha_single.iloc[-1]
                            sl_val = c_ha_s.get('Donchian_Low_11', c_ha_s['Close'] * 0.95)
                            cur_p = float(c_ha_s['Close'])
                            r_pct = max(0.1, ((cur_p - sl_val) / cur_p) * 100)
                            
                            st.markdown(
                                f'<div style="background: rgba(15, 23, 42, 0.7); border: 1px solid rgba(255,255,255,0.08); border-radius: 12px; padding: 14px 18px; margin-top: 10px;">'
                                f'<div style="display: flex; gap: 24px; flex-wrap: wrap; align-items: center;">'
                                f'<div><b>LTP:</b> ₹{cur_p:.2f}</div>'
                                f'<div><b>🛡️ 11-Day Donchian SL:</b> <span style="color: #F59E0B; font-weight: 700;">₹{sl_val:.2f}</span> (-{r_pct:.1f}%)</div>'
                                f'<div><b>🎯 Target:</b> <span style="color: #10B981; font-weight: 700;">OPEN / NO TARGET (Ride Multi-Bagger Waves)</span></div>'
                                f'<div><b>Candle Type:</b> {"🟢 Bullish Flat Bottom" if c_ha_s["HA_Is_Bullish"] else ("🔵 Doji / Reversal Watch" if c_ha_s["HA_Is_Doji"] else "🔴 Bearish / In Correction")}</div>'
                                f'</div>'
                                f'</div>',
                                unsafe_allow_html=True
                            )
                        with t_oc:
                            st.markdown(f"#### ⚡ {sym} Live Option Chain & Open Interest (OI) Analysis")
                            st_opt = fetch_live_option_chain(symbol=sym, spot_price=curr_p)
                            if st_opt:
                                s_pcr = st_opt["pcr"]
                                s_col = st_opt["pcr_badge_color"]
                                
                                oc_c1, oc_c2, oc_c3, oc_c4 = st.columns(4)
                                with oc_c1:
                                    st.metric("Put-Call Ratio (PCR)", f"{s_pcr:.2f}", st_opt["pcr_sentiment"])
                                with oc_c2:
                                    st.metric("🎯 Max Pain Strike", f"₹{st_opt['max_pain']:,}")
                                with oc_c3:
                                    st.metric("🧱 Call Wall (Resistance)", f"₹{st_opt['resistance']:,}", f"OI: {st_opt['resistance_oi']:,}")
                                with oc_c4:
                                    st.metric("🛡️ Put Wall (Support)", f"₹{st_opt['support']:,}", f"OI: {st_opt['support_oi']:,}")
                                
                                df_so = st_opt.get("df_chain")
                                if df_so is not None and not df_so.empty:
                                    atm_s = st_opt["atm_strike"]
                                    step_s = get_strike_step(sym, curr_p)
                                    min_s = atm_s - (step_s * 7)
                                    max_s = atm_s + (step_s * 7)
                                    sub_so = df_so[(df_so["Strike"] >= min_s) & (df_so["Strike"] <= max_s)].copy()
                                    
                                    disp_so = pd.DataFrame()
                                    disp_so["Call OI"] = sub_so["Call_OI"].apply(lambda v: f"{v:,.0f}")
                                    disp_so["Call Chg OI"] = sub_so["Call_Chg_OI"].apply(lambda v: f"{v:+,.0f}")
                                    disp_so["Call LTP"] = sub_so["Call_LTP"].apply(lambda v: f"₹{v:,.2f}")
                                    disp_so["STRIKE"] = sub_so["Strike"].apply(lambda v: f"🎯 {v:.0f} (ATM)" if v == atm_s else (f"🧱 {v:.0f} (CW)" if v == st_opt['resistance'] else (f"🛡️ {v:.0f} (PW)" if v == st_opt['support'] else f"{v:.0f}")))
                                    disp_so["Put LTP"] = sub_so["Put_LTP"].apply(lambda v: f"₹{v:,.2f}")
                                    disp_so["Put Chg OI"] = sub_so["Put_Chg_OI"].apply(lambda v: f"{v:+,.0f}")
                                    disp_so["Put OI"] = sub_so["Put_OI"].apply(lambda v: f"{v:,.0f}")
                                    st.dataframe(disp_so, use_container_width=True, hide_index=True)

                except Exception as e:
                    st.error(f"ક્ષતિ આવી: {e}")


# =============================================================
# TAB 3: MY ACTIVE TRADES & RISK GUARDIAN (AUTO-EXIT WATCHDOG)
# =============================================================
if selected_module == "🛡️ Risk Guardian (લાઈવ પોઝિશન & મોનિટર)":
    guardian_header_html = (
        '<div style="background: linear-gradient(135deg, rgba(30, 41, 59, 0.8) 0%, rgba(15, 23, 42, 0.95) 100%); '
        'border: 1px solid rgba(255,255,255,0.08); border-radius: 16px; padding: 20px 24px; margin-bottom: 22px; '
        'box-shadow: 0 8px 25px rgba(0,0,0,0.3);">'
        '<div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;">'
        '<div>'
        '<div style="font-size: 22px; font-weight: 800; color: #FFFFFF; display: flex; align-items: center; gap: 10px;">'
        '🛡️ MY ACTIVE TRADES & RISK GUARDIAN'
        '<span style="font-size: 11px; font-weight: 700; background: rgba(16, 185, 129, 0.2); color: #34D399; '
        'border: 1px solid #10B981; padding: 3px 10px; border-radius: 9999px;">24x7 WATCHDOG ACTIVE</span>'
        '</div>'
        '<div style="font-size: 13px; color: #94A3B8; margin-top: 6px;">'
        'તમે લીધેલા <b>Buy</b> અથવા <b>Option Selling</b> ટ્રેડ્સ અહીં એડ કરો. જો ભાવ ધારણાથી વિરુદ્ધ જશે તો સિસ્ટમ તાત્કાલિક ટેલિગ્રામ પર <b>EXIT સાયરન</b> વગાડશે!'
        '</div>'
        '</div>'
        '<div style="text-align: right;">'
        '<span style="font-size: 12px; font-weight: 700; color: #38BDF8; background: rgba(56, 189, 248, 0.12); '
        'border: 1px solid rgba(56, 189, 248, 0.3); padding: 6px 14px; border-radius: 10px;">'
        '⚡ Instant Mobile Telegram Alerts'
        '</span>'
        '</div>'
        '</div>'
        '</div>'
    )
    st.html(guardian_header_html)
    
    # Section A: Add New Trade Form
    with st.expander("➕ નવો ટ્રેડ મોનિટરિંગમાં ઉમેરો (Add New Position to Watchdog)", expanded=False):
        col_f1, col_f2 = st.columns(2)
        with col_f1:
            t_type_selected = st.radio(
                "ટ્રેડનો પ્રકાર (Trade Type):",
                options=["📈 BUY Trade (ખરીદી પોઝિશન)", "📉 SHORT Trade (વેચાણ પોઝિશન)", "⚖️ Option Selling (રેન્જ સેલિંગ)"],
                horizontal=True,
                key="trd_type_radio"
            )
            t_sym_input = st.text_input(
                "સ્ટોક સિમ્બોલ (Stock Symbol):",
                value="TATASTEEL",
                placeholder="દા.ત. TATASTEEL, ITC, BHEL, HEROMOTOCO, RELIANCE",
                key="trd_sym_input"
            ).strip().upper()
            t_entry_p = st.number_input(
                "તમારો એન્ટ્રી ભાવ (Entry Price ₹):",
                min_value=0.1,
                value=185.0,
                step=0.5,
                key="trd_entry_price"
            )
            t_qty = st.number_input(
                "શેર / લોટ ક્વોન્ટિટી (Quantity):",
                min_value=1,
                value=100,
                step=1,
                key="trd_qty"
            )
            
        with col_f2:
            if "BUY" in t_type_selected:
                auto_sl = round(t_entry_p * 0.985, 2)
                auto_t1 = round(t_entry_p * 1.03, 2)
                auto_t2 = round(t_entry_p * 1.06, 2)
                
                t_sl = st.number_input(
                    "સ્ટોપ-લોસ લેવલ (Stop-Loss ₹):",
                    min_value=0.1,
                    value=auto_sl,
                    step=0.5,
                    help="આ લેવલથી નીચે ભાવ જતાં જ તમને તાત્કાલિક EXIT એલર્ટ મળશે!",
                    key="trd_sl"
                )
                sub_col1, sub_col2 = st.columns(2)
                with sub_col1:
                    t_t1 = st.number_input("Target 1 (₹):", min_value=0.1, value=auto_t1, step=0.5, key="trd_t1")
                with sub_col2:
                    t_t2 = st.number_input("Target 2 (₹):", min_value=0.1, value=auto_t2, step=0.5, key="trd_t2")
                t_ce_strike = None
                t_pe_strike = None
            elif "SHORT" in t_type_selected:
                auto_sl = round(t_entry_p * 1.015, 2)
                auto_t1 = round(t_entry_p * 0.97, 2)
                auto_t2 = round(t_entry_p * 0.94, 2)
                
                t_sl = st.number_input(
                    "શોર્ટ સ્ટોપ-લોસ લેવલ (Short Stop-Loss ₹):",
                    min_value=0.1,
                    value=auto_sl,
                    step=0.5,
                    help="આ ભાવથી ઉપર નીકળે તો શોર્ટ પોઝિશનમાંથી તાત્કાલિક EXIT એલર્ટ મળશે!",
                    key="trd_sl"
                )
                sub_col1, sub_col2 = st.columns(2)
                with sub_col1:
                    t_t1 = st.number_input("Short Target 1 (₹):", min_value=0.1, value=auto_t1, step=0.5, key="trd_t1")
                with sub_col2:
                    t_t2 = st.number_input("Short Target 2 (₹):", min_value=0.1, value=auto_t2, step=0.5, key="trd_t2")
                t_ce_strike = None
                t_pe_strike = None
            else:
                auto_ce = round(t_entry_p * 1.025, 2)
                auto_pe = round(t_entry_p * 0.975, 2)
                c_c1, c_c2 = st.columns(2)
                with c_c1:
                    t_ce_strike = st.number_input(
                        "Call Sell Strike (CE Resistance ₹):",
                        min_value=0.1,
                        value=auto_ce,
                        step=0.5,
                        help="આ ભાવથી ઉપર નીકળે તો કૉલમાંથી એક્ઝિટ સાયરન વાગશે.",
                        key="trd_ce"
                    )
                with c_c2:
                    t_pe_strike = st.number_input(
                        "Put Sell Strike (PE Support ₹):",
                        min_value=0.1,
                        value=auto_pe,
                        step=0.5,
                        help="આ ભાવથી નીચે પડે તો પુટમાંથી એક્ઝિટ સાયરન વાગશે.",
                        key="trd_pe"
                    )
                t_opt_tf = st.selectbox(
                    "🎯 ઓપ્શન સેલિંગ મોનિટરિંગ ટાઇમફ્રેમ (Exit Monitoring TF):",
                    options=["60m (1-Hour - સ્મૂથ અને સેફ્ટી માટે ભલામણ કરેલ)", "30m (ઇન્ટ્રાડે ઝડપી મોમેન્ટમ એક્ઝિટ)"],
                    index=0,
                    help="આ ટાઇમફ્રેમ પર RSI, ADX અને +DI/-DI તપાસવામાં આવશે જેથી ભાવ સ્ટ્રાઈક તોડે તે પહેલાં જ અર્લી એક્ઝિટ એલર્ટ મળી જાય.",
                    key="trd_opt_tf"
                )
                t_sl = None
                t_t1 = None
                t_t2 = None
                
            t_notes = st.text_input(
                "ટ્રેડ નોંધ / વ્યૂહરચના (Notes):",
                value="Sniper Alignment Strategy",
                key="trd_notes"
            )
            
        add_btn = st.button("🚀 Add Trade to Risk Guardian", type="primary", use_container_width=True)
        if add_btn and t_sym_input:
            clean_s = t_sym_input.replace(".NS", "").replace(".BO", "").strip()
            full_s = f"{clean_s}.NS"
            actual_type = "BUY" if "BUY" in t_type_selected else ("SHORT" if "SHORT" in t_type_selected else "OPTION_SELLING")
            chosen_tf = "30m" if (actual_type == "OPTION_SELLING" and "30m" in t_opt_tf) else "60m"
            new_trd = {
                "id": f"TRD_{int(time.time())}",
                "symbol": clean_s,
                "full_symbol": full_s,
                "trade_type": actual_type,
                "entry_price": float(t_entry_p),
                "qty": int(t_qty),
                "entry_date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                "stop_loss": float(t_sl) if t_sl else None,
                "target_1": float(t_t1) if t_t1 else None,
                "target_2": float(t_t2) if t_t2 else None,
                "ce_strike": float(t_ce_strike) if t_ce_strike else None,
                "pe_strike": float(t_pe_strike) if t_pe_strike else None,
                "timeframe": chosen_tf,
                "status": "ACTIVE",
                "notes": t_notes
            }
            all_trades = load_active_trades()
            all_trades.append(new_trd)
            save_active_trades(all_trades)
            st.toast(f"✅ {clean_s} સફળતાપૂર્વક Risk Guardian મોનિટરિંગમાં એડ થઈ ગયો!", icon="🛡️")
            st.rerun()

    # Section B: Live Position Dashboard
    all_trades = load_active_trades()
    active_positions = [t for t in all_trades if t.get("status") == "ACTIVE"]
    closed_positions = [t for t in all_trades if t.get("status") == "CLOSED"]
    
    if not active_positions:
        st.info("💡 તમારી પાસે હાલમાં કોઈ સક્રિય ટ્રેડ મોનિટરિંગમાં નથી. ઉપરના ફોર્મમાંથી તમારો **Buy** અથવા **Option Selling** ટ્રેડ ઉમેરો.")
    else:
        # Fetch live prices & indicators for active positions in parallel
        # Note: OPTION_SELLING trades fetch their specified timeframe (30m or 60m)
        pos_tasks = list(set([
            (t.get("full_symbol", f"{t['symbol']}.NS"), t.get("timeframe", "60m") if t.get("trade_type") == "OPTION_SELLING" else "60m")
            for t in active_positions
        ]))
        live_prices = {}
        
        def fetch_live_pos(item):
            s, tf = item
            try:
                tkr = yf.Ticker(s)
                h = tkr.history(period="2d", interval="1d")
                interval_str = "30m" if tf == "30m" else "1h"
                df_tf = tkr.history(period="1mo", interval=interval_str).dropna(subset=['Close', 'High', 'Low', 'Volume'])
                
                hm_info = {"status": "સામાન્ય", "is_bear": False, "green": 50.0, "red": 50.0}
                opt_info = {
                    "rsi": 50.0, "rsi_slope": 0.0, "adx": 15.0, "prev_adx": 15.0,
                    "plus_di": 20.0, "minus_di": 20.0, "tf": tf,
                    "is_call_threat": False, "is_put_threat": False
                }
                
                if not df_tf.empty and len(df_tf) >= 25:
                    df_tf = calculate_hilega_milega(df_tf)
                    df_tf = calculate_adx_dmi(df_tf)
                    
                    # Hilega-Milega (for BUY/SHORT)
                    cg = float(df_tf['Green_EMA3'].iloc[-1])
                    cr = float(df_tf['Red_WMA21'].iloc[-1])
                    pg = float(df_tf['Green_EMA3'].iloc[-2])
                    pr = float(df_tf['Red_WMA21'].iloc[-2])
                    is_bear = (pg >= pr and cg < cr) or (cg < cr and cg < 50.0)
                    if pg >= pr and cg < cr:
                        st_txt = "🔴 તાજો બેરિશ ક્રોસ"
                    elif cg < cr and cg < 50:
                        st_txt = "🔴 મંદી (પાણી 50 નીચે)"
                    elif cg > cr and cg >= 50:
                        st_txt = "🟢 સુપર તેજી (પાણી ઉપર)"
                    else:
                        st_txt = "🟡 રિવર્સલ / પુલબેક"
                    hm_info = {"status": st_txt, "is_bear": is_bear, "green": cg, "red": cr}
                    
                    # Dedicated Option Selling Exit Engine (RSI + ADX + DI)
                    rsi_now = float(df_tf['RSI_9'].iloc[-1]) if 'RSI_9' in df_tf.columns else 50.0
                    rsi_p2 = float(df_tf['RSI_9'].iloc[-3]) if len(df_tf) >= 3 else rsi_now
                    rsi_slope = rsi_now - rsi_p2
                    adx_now = float(df_tf['ADX_14'].iloc[-1]) if 'ADX_14' in df_tf.columns else 15.0
                    adx_prev = float(df_tf['ADX_14'].iloc[-2]) if len(df_tf) >= 2 and 'ADX_14' in df_tf.columns else adx_now
                    p_di = float(df_tf['Plus_DI_14'].iloc[-1]) if 'Plus_DI_14' in df_tf.columns else 20.0
                    m_di = float(df_tf['Minus_DI_14'].iloc[-1]) if 'Minus_DI_14' in df_tf.columns else 20.0
                    
                    call_threat = bool(
                        (rsi_now >= 60.0 and rsi_slope >= 2.5) or
                        (p_di >= 25.0 and p_di > (m_di + 3.0) and adx_now >= 20.0 and adx_now >= adx_prev)
                    )
                    put_threat = bool(
                        (rsi_now <= 40.0 and rsi_slope <= -2.5) or
                        (m_di >= 25.0 and m_di > (p_di + 3.0) and adx_now >= 20.0 and adx_now >= adx_prev)
                    )
                    
                    opt_info = {
                        "rsi": round(rsi_now, 1),
                        "rsi_slope": round(rsi_slope, 1),
                        "adx": round(adx_now, 1),
                        "prev_adx": round(adx_prev, 1),
                        "plus_di": round(p_di, 1),
                        "minus_di": round(m_di, 1),
                        "tf": tf,
                        "is_call_threat": call_threat,
                        "is_put_threat": put_threat
                    }
                    
                if not h.empty:
                    c_p = float(h['Close'].iloc[-1])
                    p_p = float(h['Close'].iloc[-2]) if len(h) > 1 else c_p
                    return (s, tf), c_p, p_p, hm_info, opt_info
            except Exception:
                pass
            return (s, tf), None, None, {"status": "અપૂરતો ડેટા", "is_bear": False, "green": 50, "red": 50}, {"rsi": 50.0, "rsi_slope": 0.0, "adx": 15.0, "prev_adx": 15.0, "plus_di": 20.0, "minus_di": 20.0, "tf": tf, "is_call_threat": False, "is_put_threat": False}
            
        with ThreadPoolExecutor(max_workers=5) as executor:
            for (s, tf), c_price, p_price, hm_info, opt_info in executor.map(fetch_live_pos, pos_tasks):
                if c_price is not None:
                    live_prices[(s, tf)] = {"curr": c_price, "prev": p_price, "hm": hm_info, "opt": opt_info}
                    if s not in live_prices:
                        live_prices[s] = {"curr": c_price, "prev": p_price, "hm": hm_info, "opt": opt_info}

        # Calculate Portfolio Overview KPIs
        total_pnl = 0.0
        danger_count = 0
        target_count = 0
        safe_count = 0
        
        for trd in active_positions:
            s_full = trd.get("full_symbol", f"{trd['symbol']}.NS")
            tf_used = trd.get("timeframe", "60m") if trd.get("trade_type") == "OPTION_SELLING" else "60m"
            p_data = live_prices.get((s_full, tf_used), live_prices.get(s_full, {"curr": trd["entry_price"], "prev": trd["entry_price"]}))
            curr_p = p_data["curr"]
            entry_p = trd["entry_price"]
            qty = trd.get("qty", 1)
            t_type = trd["trade_type"]
            
            if t_type == "BUY":
                pnl = (curr_p - entry_p) * qty
                total_pnl += pnl
                sl = trd.get("stop_loss", entry_p * 0.98)
                t1 = trd.get("target_1", entry_p * 1.03)
                if curr_p <= sl or curr_p <= sl * 1.012:
                    danger_count += 1
                elif curr_p >= t1:
                    target_count += 1
                else:
                    safe_count += 1
            elif t_type == "SHORT":
                pnl = (entry_p - curr_p) * qty
                total_pnl += pnl
                sl = trd.get("stop_loss", entry_p * 1.02)
                t1 = trd.get("target_1", entry_p * 0.97)
                if curr_p >= sl or curr_p >= sl * 0.988:
                    danger_count += 1
                elif curr_p <= t1:
                    target_count += 1
                else:
                    safe_count += 1
            else: # OPTION_SELLING
                ce = trd.get("ce_strike", entry_p * 1.03)
                pe = trd.get("pe_strike", entry_p * 0.97)
                opt_d = p_data.get("opt", {})
                is_c_threat = opt_d.get("is_call_threat", False)
                is_p_threat = opt_d.get("is_put_threat", False)
                if curr_p >= ce or curr_p <= pe or is_c_threat or is_p_threat:
                    danger_count += 1
                elif curr_p >= ce * 0.99 or curr_p <= pe * 1.01:
                    danger_count += 1
                else:
                    safe_count += 1

        pnl_color = "#34D399" if total_pnl >= 0 else "#F87171"
        pnl_sign = "+" if total_pnl >= 0 else ""
        
        # Summary KPI Cards
        kpi_guard_html = (
            f'<div class="kpi-grid">'
            f'<div class="kpi-card" style="border-top: 3px solid #38BDF8;">'
            f'<div class="kpi-title" style="color: #38BDF8;">📊 ACTIVE TRADES</div>'
            f'<div class="kpi-value">{len(active_positions)}</div>'
            f'<div class="kpi-subtitle">સક્રિય પોઝિશન્સ</div>'
            f'</div>'
            f'<div class="kpi-card" style="border-top: 3px solid {pnl_color};">'
            f'<div class="kpi-title" style="color: {pnl_color};">💰 UNREALIZED P&L</div>'
            f'<div class="kpi-value" style="color: {pnl_color};">{pnl_sign}₹{total_pnl:,.2f}</div>'
            f'<div class="kpi-subtitle">લાઈવ નફો / નુકસાન</div>'
            f'</div>'
            f'<div class="kpi-card kpi-green">'
            f'<div class="kpi-title">🟢 ON TRACK (SAFE)</div>'
            f'<div class="kpi-value">{safe_count}</div>'
            f'<div class="kpi-subtitle">સુરક્ષિત રેન્જમાં</div>'
            f'</div>'
            f'<div class="kpi-card kpi-cyan">'
            f'<div class="kpi-title">🎯 TARGETS HIT</div>'
            f'<div class="kpi-value">{target_count}</div>'
            f'<div class="kpi-subtitle">પ્રોફિટ બુકિંગ ઝોન</div>'
            f'</div>'
            f'<div class="kpi-card kpi-red">'
            f'<div class="kpi-title">🚨 AT RISK / EXIT</div>'
            f'<div class="kpi-value">{danger_count}</div>'
            f'<div class="kpi-subtitle">સ્ટોપલોસ / રેન્જ જોખમ</div>'
            f'</div>'
            f'</div>'
        )
        st.html(kpi_guard_html)
        
        st.write("### 📌 સક્રિય ટ્રેડ્સ વિગતો (Live Position Watchlist):")
        
        # Display each trade in dedicated Risk Ticket
        for idx, trd in enumerate(active_positions):
            tid = trd["id"]
            sym = trd["symbol"]
            s_full = trd.get("full_symbol", f"{sym}.NS")
            p_data = live_prices.get(s_full, {"curr": trd["entry_price"], "prev": trd["entry_price"]})
            curr_p = p_data["curr"]
            prev_p = p_data["prev"]
            entry_p = trd["entry_price"]
            qty = trd.get("qty", 1)
            t_type = trd["trade_type"]
            entry_dt = trd.get("entry_date", "Today")
            
            day_chg = curr_p - prev_p
            day_pct = (day_chg / prev_p) * 100 if prev_p else 0
            day_color = "#34D399" if day_chg >= 0 else "#F87171"
            day_arrow = "▲" if day_chg >= 0 else "▼"
            
            with st.container(border=True):
                head_col1, head_col2, head_col3 = st.columns([3, 3, 2])
                with head_col1:
                    hm_meta = p_data.get("hm", {"status": "સામાન્ય", "is_bear": False, "green": 50, "red": 50})
                    hm_pill_color = "#F87171" if hm_meta.get("is_bear") else "#34D399"
                    hm_pill_bg = "rgba(239, 68, 68, 0.15)" if hm_meta.get("is_bear") else "rgba(16, 185, 129, 0.15)"
                    hm_badge_html = f'<span style="background: {hm_pill_bg}; color: {hm_pill_color}; border: 1px solid {hm_pill_color}; padding: 2px 8px; border-radius: 6px; font-size: 11px; font-weight: 700;">⚡ 1H HM: {hm_meta["status"]}</span>'
                    if t_type == "BUY":
                        type_pill = '<span style="background: rgba(16, 185, 129, 0.2); color: #34D399; border: 1px solid #10B981; padding: 2px 8px; border-radius: 6px; font-size: 11px; font-weight: 700;">📈 BUY POSITION</span>'
                        sub_badges = hm_badge_html
                    elif t_type == "SHORT":
                        type_pill = '<span style="background: rgba(239, 68, 68, 0.2); color: #F87171; border: 1px solid #EF4444; padding: 2px 8px; border-radius: 6px; font-size: 11px; font-weight: 700;">📉 SHORT POSITION</span>'
                        sub_badges = hm_badge_html
                    else:
                        type_pill = '<span style="background: rgba(168, 85, 247, 0.2); color: #C084FC; border: 1px solid #A855F7; padding: 2px 8px; border-radius: 6px; font-size: 11px; font-weight: 700;">⚖️ OPTION SELLING</span>'
                        opt_meta = p_data.get("opt", {})
                        opt_tf = opt_meta.get("tf", trd.get("timeframe", "60m"))
                        opt_radar = f'<span style="background: rgba(168, 85, 247, 0.15); color: #C084FC; border: 1px solid #A855F7; padding: 2px 8px; border-radius: 6px; font-size: 11px; font-weight: 700;">⏱️ {opt_tf} RADAR</span>'
                        if opt_meta.get("is_call_threat"):
                            opt_status_pill = '<span style="background: rgba(239, 68, 68, 0.25); color: #F87171; border: 1px solid #EF4444; padding: 2px 8px; border-radius: 6px; font-size: 11px; font-weight: 800;">🚨 CALL EXIT WARNING</span>'
                        elif opt_meta.get("is_put_threat"):
                            opt_status_pill = '<span style="background: rgba(239, 68, 68, 0.25); color: #F87171; border: 1px solid #EF4444; padding: 2px 8px; border-radius: 6px; font-size: 11px; font-weight: 800;">🚨 PUT EXIT WARNING</span>'
                        else:
                            opt_status_pill = f'<span style="background: rgba(16, 185, 129, 0.15); color: #34D399; border: 1px solid #10B981; padding: 2px 8px; border-radius: 6px; font-size: 11px; font-weight: 700;">🟢 RSI {opt_meta.get("rsi", 50.0):.1f} • ADX {opt_meta.get("adx", 15.0):.1f}</span>'
                        sub_badges = f"{opt_radar} {opt_status_pill}"
                    st.html(f'<div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;"><span style="font-size: 24px; font-weight: 800; font-family: monospace; color: #FFFFFF;">{sym}</span>{type_pill}{sub_badges}</div><div style="font-size: 11px; color: #94A3B8; margin-top: 2px;">એન્ટ્રી તારીખ: {entry_dt} • Qty: {qty} • મોનિટરિંગ: {trd.get("timeframe", "60m") if t_type == "OPTION_SELLING" else "1-Hour"}</div>')
                
                with head_col2:
                    st.html(f'<div><span style="font-size: 20px; font-weight: 800; font-family: monospace; color: #F8FAFC;">₹{curr_p:.2f}</span> <span style="font-size: 12px; font-weight: 700; color: {day_color};">{day_arrow} {day_chg:+.2f} ({day_pct:+.2f}%)</span></div><div style="font-size: 11px; color: #94A3B8;">એન્ટ્રી ભાવ: <b style="color: #F1F5F9;">₹{entry_p:.2f}</b></div>')
                    
                with head_col3:
                    if st.button("🛑 Close Trade", key=f"close_{tid}", use_container_width=True):
                        for item in all_trades:
                            if item["id"] == tid:
                                item["status"] = "CLOSED"
                                item["exit_price"] = curr_p
                                item["exit_date"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
                        save_active_trades(all_trades)
                        st.toast(f"✅ {sym} ટ્રેડ સફળતાપૂર્વક ક્લોઝ થઈ ગયો!", icon="🔒")
                        st.rerun()

                # Status Evaluation & Risk Matrix
                if t_type == "BUY":
                    pnl_val = (curr_p - entry_p) * qty
                    pnl_pct = ((curr_p - entry_p) / entry_p) * 100
                    pnl_color_cls = "#34D399" if pnl_val >= 0 else "#F87171"
                    pnl_sign_cls = "+" if pnl_val >= 0 else ""
                    
                    sl = float(trd.get("stop_loss", entry_p * 0.985))
                    t1 = float(trd.get("target_1", entry_p * 1.03))
                    t2 = float(trd.get("target_2", entry_p * 1.06))
                    
                    hm_info = p_data.get("hm", {})
                    is_hm_bear = hm_info.get("is_bear", False)
                    
                    if curr_p <= sl:
                        status_banner = f'<div style="background: rgba(239, 68, 68, 0.15); border: 1px solid #EF4444; border-radius: 8px; padding: 8px 12px; margin: 10px 0;"><span style="color: #F87171; font-weight: 800;">🚨 EMERGENCY EXIT TRIGGERED:</span> <span style="color: #FCA5A5; font-size: 12px;">સ્ટોક તમારા સ્ટોપ-લોસ (₹{sl:.2f}) ની નીચે ગયો છે! મૂડી બચાવવા હમણાં જ EXIT કરો.</span></div>'
                    elif curr_p <= sl * 1.012:
                        status_banner = f'<div style="background: rgba(245, 158, 11, 0.15); border: 1px solid #F59E0B; border-radius: 8px; padding: 8px 12px; margin: 10px 0;"><span style="color: #FBBF24; font-weight: 800;">⚠️ DANGER ZONE:</span> <span style="color: #FDE68A; font-size: 12px;">ભાવ સ્ટોપલોસથી માત્ર ₹{curr_p - sl:.2f} ઉપર છે. સાવચેત રહો.</span></div>'
                    elif curr_p >= t2:
                        status_banner = f'<div style="background: rgba(16, 185, 129, 0.15); border: 1px solid #10B981; border-radius: 8px; padding: 8px 12px; margin: 10px 0;"><span style="color: #34D399; font-weight: 800;">🎉 TARGET 2 ACHIEVED:</span> <span style="color: #A7F3D0; font-size: 12px;">૧૦૦% પ્રોફિટ ટાર્ગેટ આવી ગયો છે. પૂરો પ્રોફિટ બુક કરો!</span></div>'
                    elif curr_p >= t1:
                        status_banner = f'<div style="background: rgba(6, 182, 212, 0.15); border: 1px solid #06B6D4; border-radius: 8px; padding: 8px 12px; margin: 10px 0;"><span style="color: #38BDF8; font-weight: 800;">🎯 TARGET 1 HIT:</span> <span style="color: #BAE6FD; font-size: 12px;">૫૦% પ્રોફિટ બુક કરો અને બાકીના સ્ટોપ-લોસને એન્ટ્રી ભાવે ટ્રેલ કરો.</span></div>'
                    elif is_hm_bear:
                        status_banner = f'<div style="background: rgba(245, 158, 11, 0.12); border: 1px solid #F59E0B; border-radius: 8px; padding: 8px 12px; margin: 10px 0;"><span style="color: #FBBF24; font-weight: 800;">⚠️ EARLY EXIT ADVICE (HILEGA-MILEGA REVERSAL):</span> <span style="color: #FDE68A; font-size: 12px;">૧-Hour માં ગ્રીન લાઈન રેડ લાઈનની નીચે સરકી ગઈ છે અને મોમેન્ટમ ગુમાવી રહ્યું છે. પૂરો સ્ટોપલોસ હિટ થવાની રાહ જોવાને બદલે અત્યારે જ સેફ એક્ઝિટ લઈ શકાય!</span></div>'
                    else:
                        status_banner = f'<div style="background: rgba(16, 185, 129, 0.08); border: 1px solid rgba(16, 185, 129, 0.3); border-radius: 8px; padding: 8px 12px; margin: 10px 0;"><span style="color: #34D399; font-weight: 700;">🟢 ON TRACK:</span> <span style="color: #CBD5E1; font-size: 12px;">પોઝિશન સામાન્ય અને સુરક્ષિત રીતે ચાલે છે.</span></div>'
                    
                    st.html(status_banner)
                    
                    # Levels Grid
                    m_c1, m_c2, m_c3, m_c4, m_c5 = st.columns(5)
                    with m_c1:
                        st.metric("P&L (નફો/નુકસાન)", f"{pnl_sign_cls}₹{pnl_val:,.2f}", f"{pnl_sign_cls}{pnl_pct:.2f}%")
                    with m_c2:
                        st.metric("🛡️ Stop Loss", f"₹{sl:.2f}", f"-{((entry_p - sl)/entry_p)*100:.1f}%")
                    with m_c3:
                        st.metric("🎯 Target 1", f"₹{t1:.2f}", f"+{((t1 - entry_p)/entry_p)*100:.1f}%")
                    with m_c4:
                        st.metric("🚀 Target 2", f"₹{t2:.2f}", f"+{((t2 - entry_p)/entry_p)*100:.1f}%")
                    with m_c5:
                        rr_ratio = (t2 - entry_p) / (entry_p - sl) if (entry_p - sl) > 0 else 2.5
                        st.metric("⚖️ Risk:Reward", f"1 : {rr_ratio:.1f}")
                elif t_type == "SHORT":
                    pnl_val = (entry_p - curr_p) * qty
                    pnl_pct = ((entry_p - curr_p) / entry_p) * 100
                    pnl_color_cls = "#34D399" if pnl_val >= 0 else "#F87171"
                    pnl_sign_cls = "+" if pnl_val >= 0 else ""
                    
                    sl = float(trd.get("stop_loss", entry_p * 1.015))
                    t1 = float(trd.get("target_1", entry_p * 0.97))
                    t2 = float(trd.get("target_2", entry_p * 0.94))
                    
                    hm_info = p_data.get("hm", {})
                    is_hm_bull = (hm_info.get("green", 50) > hm_info.get("red", 50)) and (hm_info.get("green", 50) >= 50.0)
                    
                    if curr_p >= sl:
                        status_banner = f'<div style="background: rgba(239, 68, 68, 0.15); border: 1px solid #EF4444; border-radius: 8px; padding: 8px 12px; margin: 10px 0;"><span style="color: #F87171; font-weight: 800;">🚨 EMERGENCY EXIT TRIGGERED (SHORT SL HIT):</span> <span style="color: #FCA5A5; font-size: 12px;">ભાવ શોર્ટ સ્ટોપ-લોસ (₹{sl:.2f}) ની ઉપર નીકળી ગયો છે! નુકસાન અટકાવવા હમણાં જ EXIT કરો.</span></div>'
                    elif curr_p >= sl * 0.988:
                        status_banner = f'<div style="background: rgba(245, 158, 11, 0.15); border: 1px solid #F59E0B; border-radius: 8px; padding: 8px 12px; margin: 10px 0;"><span style="color: #FBBF24; font-weight: 800;">⚠️ DANGER ZONE:</span> <span style="color: #FDE68A; font-size: 12px;">ભાવ સ્ટોપલોસથી માત્ર ₹{sl - curr_p:.2f} નીચે છે. સાવચેત રહો.</span></div>'
                    elif curr_p <= t2:
                        status_banner = f'<div style="background: rgba(16, 185, 129, 0.15); border: 1px solid #10B981; border-radius: 8px; padding: 8px 12px; margin: 10px 0;"><span style="color: #34D399; font-weight: 800;">🎉 TARGET 2 ACHIEVED (MAX SHORT PROFIT):</span> <span style="color: #A7F3D0; font-size: 12px;">૧૦૦% શોર્ટ નફા લક્ષ્ય આવી ગયું છે. પૂરો નફો બુક કરો!</span></div>'
                    elif curr_p <= t1:
                        status_banner = f'<div style="background: rgba(6, 182, 212, 0.15); border: 1px solid #06B6D4; border-radius: 8px; padding: 8px 12px; margin: 10px 0;"><span style="color: #38BDF8; font-weight: 800;">🎯 TARGET 1 HIT:</span> <span style="color: #BAE6FD; font-size: 12px;">૫૦% શોર્ટ નફો બુક કરો અને બાકીના સ્ટોપ-લોસને એન્ટ્રી ભાવે ટ્રેલ કરો.</span></div>'
                    elif is_hm_bull:
                        status_banner = f'<div style="background: rgba(245, 158, 11, 0.12); border: 1px solid #F59E0B; border-radius: 8px; padding: 8px 12px; margin: 10px 0;"><span style="color: #FBBF24; font-weight: 800;">⚠️ EARLY EXIT ADVICE (HILEGA-MILEGA BULLISH REVERSAL):</span> <span style="color: #FDE68A; font-size: 12px;">૧-Hour માં ગ્રીન લાઈન રેડ લાઈન ઉપર નીકળી ગઈ છે. શોર્ટ પોઝિશનમાંથી સેફ એક્ઝિટ લઈ શકાય!</span></div>'
                    else:
                        status_banner = f'<div style="background: rgba(16, 185, 129, 0.08); border: 1px solid rgba(16, 185, 129, 0.3); border-radius: 8px; padding: 8px 12px; margin: 10px 0;"><span style="color: #34D399; font-weight: 700;">🟢 ON TRACK:</span> <span style="color: #CBD5E1; font-size: 12px;">શોર્ટ પોઝિશન સામાન્ય અને સુરક્ષિત રીતે ચાલે છે.</span></div>'
                    
                    st.html(status_banner)
                    
                    # Levels Grid for Short
                    m_c1, m_c2, m_c3, m_c4, m_c5 = st.columns(5)
                    with m_c1:
                        st.metric("P&L (નફો/નુકસાન)", f"{pnl_sign_cls}₹{pnl_val:,.2f}", f"{pnl_sign_cls}{pnl_pct:.2f}%")
                    with m_c2:
                        st.metric("🛡️ Short SL", f"₹{sl:.2f}", f"+{((sl - entry_p)/entry_p)*100:.1f}%")
                    with m_c3:
                        st.metric("🎯 Short Target 1", f"₹{t1:.2f}", f"-{((entry_p - t1)/entry_p)*100:.1f}%")
                    with m_c4:
                        st.metric("🚀 Short Target 2", f"₹{t2:.2f}", f"-{((entry_p - t2)/entry_p)*100:.1f}%")
                    with m_c5:
                        rr_ratio = (entry_p - t2) / (sl - entry_p) if (sl - entry_p) > 0 else 2.5
                        st.metric("⚖️ Risk:Reward", f"1 : {rr_ratio:.1f}")
                else: # OPTION SELLING
                    ce = float(trd.get("ce_strike", entry_p * 1.025))
                    pe = float(trd.get("pe_strike", entry_p * 0.975))
                    opt_meta = p_data.get("opt", {
                        "rsi": 50.0, "rsi_slope": 0.0, "adx": 15.0, "prev_adx": 15.0,
                        "plus_di": 20.0, "minus_di": 20.0, "tf": trd.get("timeframe", "60m"),
                        "is_call_threat": False, "is_put_threat": False
                    })
                    rsi_val = opt_meta.get("rsi", 50.0)
                    rsi_slope = opt_meta.get("rsi_slope", 0.0)
                    adx_val = opt_meta.get("adx", 15.0)
                    p_di = opt_meta.get("plus_di", 20.0)
                    m_di = opt_meta.get("minus_di", 20.0)
                    opt_tf = opt_meta.get("tf", trd.get("timeframe", "60m"))
                    is_c_threat = opt_meta.get("is_call_threat", False)
                    is_p_threat = opt_meta.get("is_put_threat", False)
                    
                    if curr_p >= ce:
                        status_banner = f'<div style="background: rgba(239, 68, 68, 0.2); border: 2px solid #EF4444; border-radius: 8px; padding: 10px 14px; margin: 10px 0;"><span style="color: #F87171; font-weight: 800; font-size: 14px;">🚨 HARD CALL BREACH:</span> <span style="color: #FECACA; font-size: 12px;">ભાવ Call Strike (₹{ce:.1f}) થી ઉપર નીકળી ગયો છે! શોર્ટ કરેલા Call (CE) માંથી તાત્કાલિક EXIT કરો અથવા પોઝિશન હેજ કરો.</span></div>'
                    elif curr_p <= pe:
                        status_banner = f'<div style="background: rgba(239, 68, 68, 0.2); border: 2px solid #EF4444; border-radius: 8px; padding: 10px 14px; margin: 10px 0;"><span style="color: #F87171; font-weight: 800; font-size: 14px;">🚨 HARD PUT BREACH:</span> <span style="color: #FECACA; font-size: 12px;">ભાવ Put Strike (₹{pe:.1f}) થી નીચે ઉતરી ગયો છે! શોર્ટ કરેલા Put (PE) માંથી તાત્કાલિક EXIT કરો અથવા પોઝિશન હેજ કરો.</span></div>'
                    elif is_c_threat:
                        status_banner = (
                            f'<div style="background: rgba(239, 68, 68, 0.18); border: 2px solid #EF4444; border-radius: 8px; padding: 10px 14px; margin: 10px 0;">'
                            f'<span style="color: #F87171; font-weight: 800; font-size: 14px;">⚠️ EARLY EXIT WARNING (CALL SIDE MOMENTUM):</span><br>'
                            f'<span style="color: #FDE68A; font-size: 12px;">સ્ટોકમાં {opt_tf} ચાર્ટ પર તીવ્ર તેજી મોમેન્ટમ શરૂ થયું છે: '
                            f'<b>+DI: {p_di:.1f}</b> > 25 (બુલિશ પ્રેશર) | <b>ADX: {adx_val:.1f}</b> (ટ્રેન્ડ વધે છે) | <b>RSI: {rsi_val:.1f}</b> (Slope: {rsi_slope:+.1f}). '
                            f'Call Strike (₹{ce:.1f}) તૂટે તે પહેલાં જ <b>Call Sell (CE) માંથી અત્યારે જ સુરક્ષિત EXIT</b> કરી લો!</span>'
                            f'</div>'
                        )
                    elif is_p_threat:
                        status_banner = (
                            f'<div style="background: rgba(239, 68, 68, 0.18); border: 2px solid #EF4444; border-radius: 8px; padding: 10px 14px; margin: 10px 0;">'
                            f'<span style="color: #F87171; font-weight: 800; font-size: 14px;">⚠️ EARLY EXIT WARNING (PUT SIDE BREAKDOWN):</span><br>'
                            f'<span style="color: #FDE68A; font-size: 12px;">સ્ટોકમાં {opt_tf} ચાર્ટ પર તીવ્ર મંદી બ્રેકડાઉન શરૂ થયું છે: '
                            f'<b>-DI: {m_di:.1f}</b> > 25 (બેરિશ પ્રેશર) | <b>ADX: {adx_val:.1f}</b> (ટ્રેન્ડ વધે છે) | <b>RSI: {rsi_val:.1f}</b> (Slope: {rsi_slope:+.1f}). '
                            f'Put Strike (₹{pe:.1f}) તૂટે તે પહેલાં જ <b>Put Sell (PE) માંથી અત્યારે જ સુરક્ષિત EXIT</b> કરી લો!</span>'
                            f'</div>'
                        )
                    elif (ce - curr_p) <= (ce * 0.008) or (curr_p - pe) <= (pe * 0.008):
                        status_banner = f'<div style="background: rgba(245, 158, 11, 0.15); border: 1px solid #F59E0B; border-radius: 8px; padding: 8px 12px; margin: 10px 0;"><span style="color: #FBBF24; font-weight: 800;">⚠️ NEAR RANGE BOUNDARY:</span> <span style="color: #FDE68A; font-size: 12px;">ભાવ રેન્જની કિનારી પર આવી ગયો છે (Call થી ₹{ce - curr_p:.1f} / Put થી ₹{curr_p - pe:.1f}). સતર્ક રહો.</span></div>'
                    elif adx_val <= 22.0 and 40 <= rsi_val <= 60 and abs(p_di - m_di) <= 10:
                        status_banner = (
                            f'<div style="background: rgba(16, 185, 129, 0.1); border: 1px solid #10B981; border-radius: 8px; padding: 10px 14px; margin: 10px 0;">'
                            f'<span style="color: #34D399; font-weight: 800;">🟢 IDEAL THETA DECAY (સંપૂર્ણ સાઇડવેઝ):</span> '
                            f'<span style="color: #D1FAE5; font-size: 12px;">{opt_tf} ADX: <b>{adx_val:.1f}</b> (શાંત/ટ્રેન્ડલેસ) • RSI: <b>{rsi_val:.1f}</b> (કન્સોલિડેશન) • +DI ({p_di:.1f}) vs -DI ({m_di:.1f}). પ્રીમિયમ ઝડપથી ઓગળી રહ્યું છે, પોઝિશન HOLD રાખો!</span>'
                            f'</div>'
                        )
                    else:
                        status_banner = f'<div style="background: rgba(168, 85, 247, 0.1); border: 1px solid #A855F7; border-radius: 8px; padding: 8px 12px; margin: 10px 0;"><span style="color: #C084FC; font-weight: 800;">⚖️ SAFE OPTION RANGE:</span> <span style="color: #E2E8F0; font-size: 12px;">સ્ટોક ₹{pe:.1f} થી ₹{ce:.1f} ની સેફ રેન્જમાં છે. {opt_tf} ADX: {adx_val:.1f} | RSI: {rsi_val:.1f}.</span></div>'
                    
                    st.html(status_banner)
                    
                    m_c1, m_c2, m_c3, m_c4, m_c5 = st.columns(5)
                    with m_c1:
                        rsi_delta = f"Slope: {rsi_slope:+.1f}"
                        st.metric(f"📊 RSI ({opt_tf})", f"{rsi_val:.1f}", rsi_delta)
                    with m_c2:
                        adx_state = "શાંત (<22)" if adx_val <= 22 else "ટ્રેન્ડિંગ (>22)"
                        st.metric(f"📉 ADX ({opt_tf})", f"{adx_val:.1f}", adx_state)
                    with m_c3:
                        di_diff = p_di - m_di
                        di_label = "તેજી પક્ષ (+DI)" if di_diff > 0 else "મંદી પક્ષ (-DI)"
                        st.metric(f"⚖️ +DI / -DI", f"{p_di:.1f} | {m_di:.1f}", di_label)
                    with m_c4:
                        st.metric("🛡️ Expiry Range", f"₹{pe:.0f} - ₹{ce:.0f}", f"LTP: ₹{curr_p:.1f}")
                    with m_c5:
                        c_buf = ((ce - curr_p) / curr_p) * 100
                        p_buf = ((curr_p - pe) / curr_p) * 100
                        st.metric("🎯 Strike Buffer", f"CE: +{c_buf:.1f}%", f"PE: -{p_buf:.1f}%")

    # Section C: Closed Trades History
    if closed_positions:
        with st.expander(f"📜 બંધ કરેલા જૂના ટ્રેડ્સ (Closed History - {len(closed_positions)} Trades)", expanded=False):
            st.dataframe(
                pd.DataFrame([
                    {
                        "Symbol": t["symbol"],
                        "Type": t["trade_type"],
                        "Entry Price": f"₹{t['entry_price']:.2f}",
                        "Exit Price": f"₹{t.get('exit_price', 0):.2f}",
                        "Entry Date": t.get("entry_date", "-"),
                        "Exit Date": t.get("exit_date", "-"),
                        "Notes": t.get("notes", "-")
                    } for t in closed_positions
                ]),
                use_container_width=True,
                hide_index=True
            )

# =============================================================
# TAB 4: DR. SHUBHENDU GANGULY'S MELTING STRADDLES COCKPIT
# =============================================================
# Note: calculate_camarilla_levels is imported from core.indicators

@st.cache_data(ttl=60)
def fetch_index_data_for_melting(symbol):
    try:
        t = yf.Ticker(symbol)
        df_d = t.history(period="10d", interval="1d").dropna(subset=['Close', 'High', 'Low'])
        df_5m = t.history(period="2d", interval="5m").dropna(subset=['Close', 'High', 'Low'])
        return df_d, df_5m
    except Exception:
        return None, None

if selected_module == "🎯 Melting Straddles (ડૉ. ગાંગુલી 0DTE)":
    melting_header_html = (
        '<div style="background: linear-gradient(135deg, rgba(20, 30, 48, 0.95) 0%, rgba(15, 23, 42, 0.98) 100%); '
        'border: 1px solid rgba(255,255,255,0.08); border-radius: 16px; padding: 22px 26px; margin-bottom: 20px; '
        'box-shadow: 0 10px 30px rgba(0,0,0,0.35);">'
        '<div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 14px;">'
        '<div>'
        '<div style="font-size: 24px; font-weight: 800; color: #FFFFFF; display: flex; align-items: center; gap: 12px;">'
        '🎯 MELTING STRADDLES COCKPIT'
        '<span style="font-size: 11px; font-weight: 700; background: linear-gradient(135deg, #10B981, #059669); '
        'color: #FFFFFF; padding: 4px 12px; border-radius: 9999px; box-shadow: 0 0 14px rgba(16, 185, 129, 0.4);">'
        'DR. GANGULY 0DTE STRATEGY</span>'
        '<span style="font-size: 11px; font-weight: 700; background: rgba(56, 189, 248, 0.2); color: #38BDF8; '
        'border: 1px solid rgba(56, 189, 248, 0.4); padding: 4px 12px; border-radius: 9999px;">🔘 SEPARATE ON-DEMAND SCAN</span>'
        '</div>'
        '<div style="font-size: 13px; color: #94A3B8; margin-top: 6px;">'
        'ઇન્ટ્રાડે ATM કમ્બાઈન્ડ સ્ટ્રેડલ ડીકે • દૈનિક <b>૧૦-પોઇન્ટ્સ નિયમ</b> • <b>Camarilla S3/R3</b> બાઉન્ડ્રી ફિલ્ટર • <b>3-Straddle</b> કોકપિટ રડાર'
        '</div>'
        '</div>'
        '<div style="text-align: right;">'
        '<span style="font-size: 12px; font-weight: 700; color: #38BDF8; background: rgba(56, 189, 248, 0.12); '
        'border: 1px solid rgba(56, 189, 248, 0.3); padding: 6px 14px; border-radius: 10px;">'
        '⚡ Mathematical Theta Decay'
        '</span>'
        '</div>'
        '</div>'
        '</div>'
    )
    st.html(melting_header_html)

    # 1. Day Detection & Auto-Selector
    now_dt = datetime.datetime.now()
    cur_weekday = now_dt.weekday()
    day_labels = ["સોમવાર (Monday)", "મંગળવાર (Tuesday)", "બુધવાર (Wednesday)", "ગુરુવાર (Thursday)", "શુક્રવાર (Friday)", "શનિવાર (Saturday)", "રવિવાર (Sunday)"]
    today_label = day_labels[cur_weekday]

    if cur_weekday in [4, 0, 1]:  # Fri, Mon, Tue -> Nifty
        default_index_pos = 0
        rule_info = f"💡 <b>આજનો વાર {today_label}:</b> ડૉ. ગાંગુલીના નિયમ મુજબ શુક્રવાર, સોમવાર અને મંગળવારે <b>NIFTY 50</b> પર ટ્રેડ કરવું (મંગળવાર એક્સપાયરી ડીકે સાયકલ)."
    elif cur_weekday in [2, 3]:  # Wed, Thu -> Sensex
        default_index_pos = 1
        rule_info = f"💡 <b>આજનો વાર {today_label}:</b> ડૉ. ગાંગુલીના નિયમ મુજબ બુધવાર અને ગુરુવારે <b>SENSEX</b> પર ટ્રેડ કરવું (ગુરુવાર એક્સપાયરી ડીકે સાયકલ)."
    else:
        default_index_pos = 0
        rule_info = f"⏸️ <b>આજનો વાર {today_label} (વીકેન્ડ):</b> હાલ બજાર બંધ છે. તમે Nifty અથવા Sensex પર બેકટેસ્ટ અને સ્ટ્રેટેજી સમજી શકો છો."

    st.markdown(f'<div style="background: rgba(30, 41, 59, 0.7); border-left: 4px solid #38BDF8; border-radius: 8px; padding: 10px 16px; margin-bottom: 16px; font-size: 13px; color: #E2E8F0;">{rule_info}</div>', unsafe_allow_html=True)

    c_inst1, c_inst2 = st.columns([2.5, 1.5])
    with c_inst1:
        selected_inst = st.radio(
            "ટ્રેડિંગ ઇન્ડેક્સ પસંદ કરો:",
            options=["🏛️ NIFTY 50 (^NSEI) [શુક્ર, સોમ, મંગળ]", "📈 BSE SENSEX (^BSESN) [બુધ, ગુરુ]"],
            index=default_index_pos,
            horizontal=True,
            key="melting_inst_selector"
        )
    with c_inst2:
        st.markdown("<div style='height: 24px;'></div>", unsafe_allow_html=True)
        refresh_melting = st.button("🔄 Refresh Index Data", key="refresh_melting_btn", use_container_width=True)

    is_nifty = "NIFTY" in selected_inst
    inst_sym = "^NSEI" if is_nifty else "^BSESN"
    inst_title = "NIFTY 50" if is_nifty else "BSE SENSEX"
    strike_round = 100 if is_nifty else 500
    straddle_delta = 200 if is_nifty else 500
    lot_size_default = 25 if is_nifty else 10

    # Fetch Data
    df_d_m, df_5m_m = fetch_index_data_for_melting(inst_sym)

    if df_d_m is None or df_d_m.empty or len(df_d_m) < 2:
        st.error(f"❌ {inst_title} નો ડેટા લોડ થઈ શક્યો નથી. થોડીવાર પછી ફરી પ્રયાસ કરો.")
    else:
        curr_p = float(df_d_m['Close'].iloc[-1])
        prev_p = float(df_d_m['Close'].iloc[-2])
        p_chg = curr_p - prev_p
        p_pct = (p_chg / prev_p) * 100
        cam = calculate_camarilla_levels(df_d_m)

        # 3 Straddle Strikes
        atm_strike = int(round(curr_p / float(strike_round)) * strike_round)
        lower_strike = atm_strike - straddle_delta
        higher_strike = atm_strike + straddle_delta

        # Camarilla Regime Check
        h3 = cam['h3']
        l3 = cam['l3']
        h4 = cam['h4']
        l4 = cam['l4']

        is_neutral_zone = (curr_p >= l3 and curr_p <= h3)
        is_bull_expansion = (curr_p > h3)
        is_bear_expansion = (curr_p < l3)

        # Regime Banner
        if is_neutral_zone:
            regime_class = "border: 1.5px solid #10B981; background: rgba(16, 185, 129, 0.12);"
            regime_badge = '<span style="background: #10B981; color: #FFFFFF; font-size: 11px; font-weight: 800; padding: 4px 10px; border-radius: 6px;">🟢 NEUTRAL S3 - R3 ZONE (100% ATM STRADDLE DAY)</span>'
            regime_text = (
                f"<b>સુવર્ણ તક:</b> ભાવ <b>S3 (₹{l3:.1f})</b> અને <b>R3 (₹{h3:.1f})</b> ની વચ્ચે સંપૂર્ણ રેન્જબાઉન્ડ છે! "
                f"ડૉ. ગાંગુલીના નિયમ મુજબ આજે <b>માત્ર ATM Straddle (₹{atm_strike} CE+PE)</b> જ સેલ કરવો. "
                f"બંને બાજુ પ્રીમિયમ ઝડપથી ઓગળશે (Theta Melt). ઓપ્શન ખરીદનારાઓ માટે જોખમી દિવસ!"
            )
        elif is_bull_expansion:
            regime_class = "border: 1.5px solid #38BDF8; background: rgba(56, 189, 248, 0.12);"
            regime_badge = '<span style="background: #0284C7; color: #FFFFFF; font-size: 11px; font-weight: 800; padding: 4px 10px; border-radius: 6px;">🚀 BULLISH EXPANSION (Above R3)</span>'
            regime_text = (
                f"<b>ટ્રેન્ડિંગ તેજી:</b> ભાવ R3 (₹{h3:.1f}) ની ઉપર નીકળી ગયો છે! "
                f"ATM Straddle છોડીને <b>HIGHER STRADDLE (₹{higher_strike} CE+PE)</b> પર શિફ્ટ થાઓ. "
                f"પુટ ઇન-ધ-મની (ITM) હોવાથી હાયર સ્ટ્રેડલ ઝડપથી ઓગળીને નફો આપશે."
            )
        else:
            regime_class = "border: 1.5px solid #EF4444; background: rgba(239, 68, 68, 0.12);"
            regime_badge = '<span style="background: #DC2626; color: #FFFFFF; font-size: 11px; font-weight: 800; padding: 4px 10px; border-radius: 6px;">🩸 BEARISH EXPANSION (Below S3)</span>'
            regime_text = (
                f"<b>ટ્રેન્ડિંગ મંદી:</b> ભાવ S3 (₹{l3:.1f}) ની નીચે ઉતરી ગયો છે! "
                f"ATM Straddle છોડીને <b>LOWER STRADDLE (₹{lower_strike} CE+PE)</b> પર શિફ્ટ થાઓ. "
                f"કૉલ ઇન-ધ-મની (ITM) હોવાથી લોઅર સ્ટ્રેડલ ઝડપથી ડીકે થશે."
            )

        regime_card_html = (
            f'<div style="{regime_class} border-radius: 14px; padding: 18px 22px; margin-bottom: 22px;">'
            f'<div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px;">'
            f'<div style="display: flex; align-items: center; gap: 12px;">'
            f'<span style="font-size: 20px; font-weight: 800; color: #FFFFFF; font-family: monospace;">{inst_title}: ₹{curr_p:,.1f}</span>'
            f'<span style="font-size: 12px; font-weight: 700; color: {"#34D399" if p_chg >= 0 else "#F87171"}; '
            f'background: {"rgba(16, 185, 129, 0.15)" if p_chg >= 0 else "rgba(239, 68, 68, 0.15)"}; padding: 3px 8px; border-radius: 6px;">'
            f'{"▲" if p_chg >= 0 else "▼"} {p_chg:+.1f} ({p_pct:+.2f}%)</span>'
            f'</div>'
            f'<div>{regime_badge}</div>'
            f'</div>'
            f'<div style="margin-top: 10px; color: #E2E8F0; font-size: 13px; line-height: 1.6;">{regime_text}</div>'
            f'</div>'
        )
        st.html(regime_card_html)

        # 1.1 Live Option Chain & OI Buildup Radar
        st.markdown("### ⚡ Live Option Chain & OI Buildup (ઓપન ઇન્ટરેસ્ટ વિશ્લેષણ)")
        opt_data = fetch_live_option_chain(symbol=inst_title, spot_price=curr_p)
        
        if opt_data:
            pcr_val = opt_data["pcr"]
            pcr_badge = opt_data["pcr_sentiment"]
            pcr_col = opt_data["pcr_badge_color"]
            max_pain = opt_data["max_pain"]
            call_wall = opt_data["resistance"]
            call_wall_oi = opt_data["resistance_oi"]
            put_wall = opt_data["support"]
            put_wall_oi = opt_data["support_oi"]
            source_tag = "🟢 Live NSE Exchange Data" if opt_data.get("is_live_nse") else "🔵 Calibrated Real-Time Analytical Chain (Black-Scholes)"

            st.caption(f"ડેટા સ્ત્રોત: **{source_tag}** | Expiry: **{opt_data.get('expiry', 'Current')}** | ATM Combined Straddle: **₹{opt_data.get('atm_straddle_price', 0):.2f}**")

            op1, op2, op3, op4 = st.columns(4)
            with op1:
                st.markdown(
                    f'<div style="background: rgba(22, 31, 48, 0.95); border-top: 3px solid {pcr_col}; border-radius: 12px; padding: 14px 16px;">'
                    f'<div style="font-size: 11px; font-weight: 700; color: #94A3B8; text-transform: uppercase;">📊 PUT-CALL RATIO (PCR)</div>'
                    f'<div style="font-size: 26px; font-weight: 800; color: {pcr_col}; font-family: monospace; margin: 4px 0;">{pcr_val:.2f}</div>'
                    f'<div style="font-size: 11px; font-weight: 700; color: {pcr_col};">{pcr_badge}</div>'
                    f'</div>',
                    unsafe_allow_html=True
                )
            with op2:
                st.markdown(
                    f'<div style="background: rgba(22, 31, 48, 0.95); border-top: 3px solid #F59E0B; border-radius: 12px; padding: 14px 16px;">'
                    f'<div style="font-size: 11px; font-weight: 700; color: #94A3B8; text-transform: uppercase;">🎯 MAX PAIN STRIKE</div>'
                    f'<div style="font-size: 26px; font-weight: 800; color: #FCD34D; font-family: monospace; margin: 4px 0;">₹{max_pain:,}</div>'
                    f'<div style="font-size: 11px; color: #CBD5E1;">સેલર્સનું સૌથી સુરક્ષિત એક્સપાયરી ઝોન</div>'
                    f'</div>',
                    unsafe_allow_html=True
                )
            with op3:
                st.markdown(
                    f'<div style="background: rgba(22, 31, 48, 0.95); border-top: 3px solid #EF4444; border-radius: 12px; padding: 14px 16px;">'
                    f'<div style="font-size: 11px; font-weight: 700; color: #94A3B8; text-transform: uppercase;">🧱 CALL WALL (RESISTANCE)</div>'
                    f'<div style="font-size: 26px; font-weight: 800; color: #F87171; font-family: monospace; margin: 4px 0;">₹{call_wall:,}</div>'
                    f'<div style="font-size: 11px; color: #CBD5E1;">મહત્તમ Call OI: {call_wall_oi:,}</div>'
                    f'</div>',
                    unsafe_allow_html=True
                )
            with op4:
                st.markdown(
                    f'<div style="background: rgba(22, 31, 48, 0.95); border-top: 3px solid #10B981; border-radius: 12px; padding: 14px 16px;">'
                    f'<div style="font-size: 11px; font-weight: 700; color: #94A3B8; text-transform: uppercase;">🛡️ PUT WALL (SUPPORT)</div>'
                    f'<div style="font-size: 26px; font-weight: 800; color: #34D399; font-family: monospace; margin: 4px 0;">₹{put_wall:,}</div>'
                    f'<div style="font-size: 11px; color: #CBD5E1;">મહત્તમ Put OI: {put_wall_oi:,}</div>'
                    f'</div>',
                    unsafe_allow_html=True
                )

            with st.expander(f"📋 {inst_title} Detailed Option Chain Matrix (ATM ± 8 Strikes)", expanded=False):
                df_oc = opt_data.get("df_chain")
                if df_oc is not None and not df_oc.empty:
                    atm_s = opt_data["atm_strike"]
                    step_s = get_strike_step(inst_title, curr_p)
                    min_s = atm_s - (step_s * 8)
                    max_s = atm_s + (step_s * 8)
                    sub_oc = df_oc[(df_oc["Strike"] >= min_s) & (df_oc["Strike"] <= max_s)].copy()

                    display_df = pd.DataFrame()
                    display_df["Call OI"] = sub_oc["Call_OI"].apply(lambda v: f"{v:,.0f}")
                    display_df["Call Chg OI"] = sub_oc["Call_Chg_OI"].apply(lambda v: f"{v:+,.0f}")
                    display_df["Call LTP (₹)"] = sub_oc["Call_LTP"].apply(lambda v: f"₹{v:,.2f}")
                    display_df["STRIKE"] = sub_oc["Strike"].apply(
                        lambda v: f"🎯 {v:.0f} (ATM)" if v == atm_s else (
                            f"🧱 {v:.0f} (CW)" if v == call_wall else (
                                f"🛡️ {v:.0f} (PW)" if v == put_wall else f"{v:.0f}"
                            )
                        )
                    )
                    display_df["Put LTP (₹)"] = sub_oc["Put_LTP"].apply(lambda v: f"₹{v:,.2f}")
                    display_df["Put Chg OI"] = sub_oc["Put_Chg_OI"].apply(lambda v: f"{v:+,.0f}")
                    display_df["Put OI"] = sub_oc["Put_OI"].apply(lambda v: f"{v:,.0f}")
                    st.dataframe(display_df, use_container_width=True, hide_index=True)

        st.markdown("<div style='height: 14px;'></div>", unsafe_allow_html=True)

        # 2. 3-Straddle Cockpit Radar (Visual KPI Cards)
        st.markdown("### 🎛️ 3-Straddle Cockpit Setup (ડૉ. ગાંગુલીના ૩ સ્ટ્રેડલ્સ)")

        sc1, sc2, sc3 = st.columns(3)

        with sc1:
            lower_active = "border: 2px solid #EF4444;" if is_bear_expansion else "border: 1px solid rgba(255,255,255,0.08);"
            lower_badge = "🔥 ACTIVE SHORT TARGET" if is_bear_expansion else "Cushion / Trend Buffer"
            lower_html = (
                f'<div style="background: rgba(22, 31, 48, 0.95); {lower_active} border-radius: 12px; padding: 16px 18px; box-shadow: 0 4px 16px rgba(0,0,0,0.3);">'
                f'<div style="display: flex; justify-content: space-between; align-items: center;">'
                f'<span style="font-size: 11px; font-weight: 700; color: #94A3B8; text-transform: uppercase;">📉 LOWER STRADDLE (-{straddle_delta} pts)</span>'
                f'<span style="font-size: 10px; font-weight: 700; color: #FCA5A5; background: rgba(239, 68, 68, 0.2); padding: 2px 7px; border-radius: 4px;">{lower_badge}</span>'
                f'</div>'
                f'<div style="font-size: 26px; font-weight: 800; color: #FFFFFF; font-family: monospace; margin: 8px 0 4px 0;">₹{lower_strike} CE+PE</div>'
                f'<div style="font-size: 12px; color: #CBD5E1;">જ્યારે બજાર S3 તોડીને નીચે જાય ત્યારે આ સ્ટ્રેડલ શોર્ટ કરવો.</div>'
                f'<div style="font-size: 11px; color: #64748B; margin-top: 8px; border-top: 1px solid rgba(255,255,255,0.06); padding-top: 6px;">Distance: -{curr_p - lower_strike:.0f} pts from Spot</div>'
                f'</div>'
            )
            st.html(lower_html)

        with sc2:
            atm_active = "border: 2px solid #10B981; box-shadow: 0 0 20px rgba(16, 185, 129, 0.3);" if is_neutral_zone else "border: 1px solid rgba(255,255,255,0.08);"
            atm_badge = "🎯 100% FOCUS STRADDLE" if is_neutral_zone else "Hold / Neutral"
            atm_html = (
                f'<div style="background: rgba(22, 31, 48, 0.95); {atm_active} border-radius: 12px; padding: 16px 18px; box-shadow: 0 4px 16px rgba(0,0,0,0.3);">'
                f'<div style="display: flex; justify-content: space-between; align-items: center;">'
                f'<span style="font-size: 11px; font-weight: 700; color: #34D399; text-transform: uppercase;">🟢 ATM STRADDLE (PRIMARY)</span>'
                f'<span style="font-size: 10px; font-weight: 700; color: #FFFFFF; background: #10B981; padding: 2px 7px; border-radius: 4px;">{atm_badge}</span>'
                f'</div>'
                f'<div style="font-size: 26px; font-weight: 800; color: #34D399; font-family: monospace; margin: 8px 0 4px 0;">₹{atm_strike} CE+PE</div>'
                f'<div style="font-size: 12px; color: #CBD5E1;">બજાર S3 અને R3 વચ્ચે હોય ત્યાં સુધી માત્ર આ સ્ટ્રેડલ મેલ્ટ થશે.</div>'
                f'<div style="font-size: 11px; color: #64748B; margin-top: 8px; border-top: 1px solid rgba(255,255,255,0.06); padding-top: 6px;">Distance: {abs(curr_p - atm_strike):.0f} pts from Spot (At The Money)</div>'
                f'</div>'
            )
            st.html(atm_html)

        with sc3:
            higher_active = "border: 2px solid #38BDF8;" if is_bull_expansion else "border: 1px solid rgba(255,255,255,0.08);"
            higher_badge = "🔥 ACTIVE SHORT TARGET" if is_bull_expansion else "Cushion / Trend Buffer"
            higher_html = (
                f'<div style="background: rgba(22, 31, 48, 0.95); {higher_active} border-radius: 12px; padding: 16px 18px; box-shadow: 0 4px 16px rgba(0,0,0,0.3);">'
                f'<div style="display: flex; justify-content: space-between; align-items: center;">'
                f'<span style="font-size: 11px; font-weight: 700; color: #94A3B8; text-transform: uppercase;">📈 HIGHER STRADDLE (+{straddle_delta} pts)</span>'
                f'<span style="font-size: 10px; font-weight: 700; color: #38BDF8; background: rgba(56, 189, 248, 0.2); padding: 2px 7px; border-radius: 4px;">{higher_badge}</span>'
                f'</div>'
                f'<div style="font-size: 26px; font-weight: 800; color: #FFFFFF; font-family: monospace; margin: 8px 0 4px 0;">₹{higher_strike} CE+PE</div>'
                f'<div style="font-size: 12px; color: #CBD5E1;">જ્યારે બજાર R3 તોડીને ઉપર જાય ત્યારે આ સ્ટ્રેડલ શોર્ટ કરવો.</div>'
                f'<div style="font-size: 11px; color: #64748B; margin-top: 8px; border-top: 1px solid rgba(255,255,255,0.06); padding-top: 6px;">Distance: +{higher_strike - curr_p:.0f} pts from Spot</div>'
                f'</div>'
            )
            st.html(higher_html)

        st.markdown("<div style='height: 14px;'></div>", unsafe_allow_html=True)

        # 3. Camarilla Pivot Levels Matrix
        with st.expander(f"📊 {inst_title} Daily Camarilla Levels Breakdown (H5 to L5)", expanded=True):
            cam_cols = st.columns(6)
            with cam_cols[0]:
                st.metric("H5 (Extreme High)", f"₹{cam['h5']:.1f}", "Target Above")
            with cam_cols[1]:
                st.metric("H4 (Breakout Buy)", f"₹{cam['h4']:.1f}", "Bull Extension")
            with cam_cols[2]:
                st.metric("H3 (Range Top / R3)", f"₹{cam['h3']:.1f}", "ATM Upper Limit")
            with cam_cols[3]:
                st.metric("L3 (Range Bottom / S3)", f"₹{cam['l3']:.1f}", "ATM Lower Limit")
            with cam_cols[4]:
                st.metric("L4 (Breakdown Sell)", f"₹{cam['l4']:.1f}", "Bear Extension")
            with cam_cols[5]:
                st.metric("L5 (Extreme Low)", f"₹{cam['l5']:.1f}", "Target Below")

        st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)

        # 4. The 10-Point Mechanical Profit & SL Calculator
        st.markdown("### 🧮 ૧૦-પોઇન્ટ્સ રૂલ કેલ્ક્યુલેટર (The 10-Point Mechanical Engine)")
        st.caption("ડૉ. ગાંગુલીનો સુવર્ણ નિયમ: દરરોજ માત્ર ૧૦ પોઇન્ટ્સ કમ્બાઈન્ડ પ્રીમિયમ મેળવો, લોભ ન કરો. આ કેલ્ક્યુલેટર તમારા લેવલ્સ ગણી આપશે:")

        calc_col1, calc_col2 = st.columns([1.2, 1.8])
        with calc_col1:
            user_entry_prem = st.number_input(
                "તમારી કમ્બાઈન્ડ Straddle એન્ટ્રી કિંમત (CE+PE Combined ₹):",
                min_value=5.0,
                max_value=2000.0,
                value=160.0,
                step=5.0,
                key="melting_entry_price_input"
            )
            user_lots = st.number_input(
                "લોટ્સ સંખ્યા (Number of Lots):",
                min_value=1,
                max_value=100,
                value=4,
                step=1,
                key="melting_lots_input"
            )
            user_lot_size = st.number_input(
                "લોટ સાઈઝ (Lot Size):",
                min_value=1,
                max_value=500,
                value=lot_size_default,
                step=1,
                key="melting_lot_size_input"
            )

        total_qty = user_lots * user_lot_size
        calc_sl = user_entry_prem + 10.0
        calc_t1 = user_entry_prem - 10.0
        calc_t2 = user_entry_prem - 20.0
        calc_t3 = user_entry_prem - 30.0

        pnl_10 = 10.0 * total_qty
        pnl_20 = 20.0 * total_qty
        pnl_sl = -10.0 * total_qty

        with calc_col2:
            calc_matrix_html = (
                f'<div class="kpi-grid">'
                f'<div class="kpi-card" style="border-top: 3px solid #EF4444; background: rgba(239, 68, 68, 0.08);">'
                f'<div class="kpi-title" style="color: #F87171;">🛡️ STRICT STOP-LOSS (+10 pts)</div>'
                f'<div class="kpi-value" style="color: #F87171;">₹{calc_sl:.1f}</div>'
                f'<div class="kpi-subtitle" style="color: #EF4444; font-weight: 700;">Loss: -₹{abs(pnl_sl):,.0f} (Above VWAP Exit)</div>'
                f'</div>'
                f'<div class="kpi-card" style="border-top: 3px solid #10B981; background: rgba(16, 185, 129, 0.08);">'
                f'<div class="kpi-title" style="color: #34D399;">🎯 TARGET 1 (-10 pts)</div>'
                f'<div class="kpi-value" style="color: #34D399;">₹{calc_t1:.1f}</div>'
                f'<div class="kpi-subtitle" style="color: #10B981; font-weight: 700;">Profit: +₹{pnl_10:,.0f} (Book Lot 1 & Move SL to Cost)</div>'
                f'</div>'
                f'<div class="kpi-card" style="border-top: 3px solid #06B6D4; background: rgba(6, 182, 212, 0.08);">'
                f'<div class="kpi-title" style="color: #38BDF8;">🚀 TARGET 2 (-20 pts)</div>'
                f'<div class="kpi-value" style="color: #38BDF8;">₹{calc_t2:.1f}</div>'
                f'<div class="kpi-subtitle" style="color: #06B6D4; font-weight: 700;">Profit: +₹{pnl_20:,.0f} (Book Lot 2)</div>'
                f'</div>'
                f'<div class="kpi-card" style="border-top: 3px solid #8B5CF6; background: rgba(139, 92, 246, 0.08);">'
                f'<div class="kpi-title" style="color: #A78BFA;">💰 WEEKLY POTENTIAL</div>'
                f'<div class="kpi-value" style="color: #C084FC;">50 Points</div>'
                f'<div class="kpi-subtitle" style="color: #A78BFA; font-weight: 700;">2,600 Points / Year (No Greed)</div>'
                f'</div>'
                f'</div>'
            )
            st.html(calc_matrix_html)

        st.markdown("<div style='height: 14px;'></div>", unsafe_allow_html=True)

        # 4.1 Definedge P&F (Point & Figure) 0.5% Straddle Execution Engine
        st.markdown("### 📐 P&F (Point & Figure) 0.5% ચાર્ટ એક્ઝિક્યુશન ગાઈડ")
        st.caption("કેન્ડલસ્ટિકના અવાજ (Noise) વગર શુદ્ધ ભાવ નક્કી કરવા Definedge TradePoint પર કમ્બાઈન્ડ પ્રીમિયમનો 0.5% P&F ચાર્ટ વાપરવામાં આવે છે:")

        pnf_c1, pnf_c2 = st.columns([1.6, 1.4])
        with pnf_c1:
            pnf_box_html = (
                '<div style="background: rgba(30, 41, 59, 0.7); border: 1px solid rgba(255,255,255,0.08); border-radius: 12px; padding: 16px 20px;">'
                '<div style="font-size: 15px; font-weight: 800; color: #FCD34D; margin-bottom: 10px;">🛠️ Definedge TradePoint P&F સેટિંગ્સ:</div>'
                '<ul style="margin: 0; padding-left: 20px; font-size: 13px; color: #E2E8F0; line-height: 1.8;">'
                '<li><b>ચાર્ટ પ્રકાર:</b> Point & Figure (P&F Chart)</li>'
                '<li><b>બોક્સ સાઈઝ (Box Size):</b> <b style="color: #38BDF8;">0.5% (Point Five Percent)</b></li>'
                '<li><b>રિવર્સલ (Reversal):</b> <b>3 Boxes</b> (લગભગ 2.5 થી 3 પોઇન્ટ્સ)</li>'
                '<li><b>ટાઇમફ્રેમ:</b> <b>1-Minute (૧ મિનિટ)</b></li>'
                '<li><b>ઇન્ડિકેટર:</b> <b>VWAP</b> (P&F કમ્બાઈન્ડ પ્રીમિયમ પર)</li>'
                '</ul>'
                '</div>'
            )
            st.html(pnf_box_html)

            st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)
            st.markdown("##### 🎯 P&F ના ૪ સુવર્ણ સેલ સિગ્નલ્સ (All Below VWAP):")
            st.markdown("""
            1. 📉 **Double Bottom Sell (DBS):** અગાઉના 'O' કૉલમનું તળિયું નવો 'O' કૉલમ તોડીને નીચે જાય ત્યારે સૌથી ક્લીન સેલ એન્ટ્રી.
            2. ⚓ **Anchor Follow-Through (AFT):** મોટો બેરિશ એન્કર કૉલમ બન્યા પછી વધારાનું સેલ કન્ફર્મેશન.
            3. 🗼 **High Pole Follow-Through (HPFT):** અચાનક 'X' કૉલમ ઉછળીને ૫૦% થી વધુ પાછો ઘટે અને સેલ સિગ્નલ આપે.
            4. 🐢 **Turtle Sell Breakdown:** મલ્ટી-કૉલમ / ૨૦-પીરિયડ લો તૂટે ત્યારે બ્રેકડાઉન સેલ.
            """)

        with pnf_c2:
            st.markdown("##### ✅ લાઈવ ટ્રેડ એક્ઝિક્યુશન ચેકલિસ્ટ:")
            chk1 = st.checkbox("1. શું કમ્બાઈન્ડ પ્રીમિયમ તેના VWAP ની નીચે ટ્રેડ કરી રહ્યું છે?", value=True, key="chk_pnf_vwap")
            chk2 = st.checkbox("2. શું P&F (0.5% x 3) પર Double Bottom Sell કે Follow-Through બન્યું છે?", value=True, key="chk_pnf_sig")
            chk3 = st.checkbox("3. શું સ્ટોપ-લોસ VWAP ની ઉપર (ચુસ્ત ૧૦ પોઇન્ટ્સ) સિસ્ટમમાં મૂકેલ છે?", value=True, key="chk_pnf_sl")
            chk4 = st.checkbox("4. શું કૉલમ રિવર્સલ (O -> X) અથવા VWAP ક્રોસ થતાં જ તાત્કાલિક એક્ઝિટ માટે તૈયાર છો?", value=True, key="chk_pnf_exit")

            if chk1 and chk2 and chk3 and chk4:
                st.success("🟢 બધા નિયમો પાળવામાં આવ્યા છે: તમે ડૉ. ગાંગુલીના 10-પોઇન્ટ્સ રૂલ મુજબ પરફેક્ટ ટ્રેડમાં છો!")
            else:
                st.warning("⚠️ ચેતવણી: તમામ નિયમો કન્ફર્મ ન થાય ત્યાં સુધી એન્ટ્રી ન કરો.")

        st.markdown("<div style='height: 14px;'></div>", unsafe_allow_html=True)

        # 5. Decay Statistics Table from Dr. Ganguly's 20-week study
        col_t1, col_t2 = st.columns(2)
        with col_t1:
            with st.expander("📈 નિફ્ટી ઐતિહાસિક ડીકે સ્ટેટિસ્ટિક્સ (20-Week Average Data)", expanded=False):
                st.markdown("""
                | ટ્રેડિંગ દિવસ | સરેરાશ ઇન્ટ્રાડે ડીકે | અપેક્ષિત ડીકે % | નોંધ |
                |---|---|---|---|
                | **શુક્રવાર (Friday)** | ~27 Points | ~35% | ધીમો ડીકે શરૂ થાય છે |
                | **સોમવાર (Monday)** | ~56 Points | ~60% | વીકેન્ડ પછી ઝડપી મેલ્ટિંગ |
                | **મંગળવાર (Tuesday Expiry)** | ~133 Points | ~90% | એક્સપાયરી દિવસ - સુપ્રીમ ડીકે |
                | **કુલ ઉપલબ્ધ ડીકે:** | **~217 Points** | - | **તમારો ટાર્ગેટ માત્ર 50 પોઇન્ટ્સ છે!** |
                """)
        with col_t2:
            with st.expander("📈 સેન્સેક્સ ઐતિહાસિક ડીકે સ્ટેટિસ્ટિક્સ (20-Week Average Data)", expanded=False):
                st.markdown("""
                | ટ્રેડિંગ દિવસ | સરેરાશ ઇન્ટ્રાડે ડીકે | અપેક્ષિત ડીકે % | નોંધ |
                |---|---|---|---|
                | **બુધવાર (Wednesday)** | ~119 Points | ~65% | મધ્યમ ડીકે દિવસ |
                | **ગુરુવાર (Thursday Expiry)**| ~422 Points | ~95% | એક્સપાયરી દિવસ - એક્સ્ટ્રીમ મેલ્ટિંગ |
                | **કુલ ઉપલબ્ધ ડીકે:** | **~541 Points** | - | **નિફ્ટી સ્કેલમાં ~180 પોઇન્ટ્સ બરાબર** |
                """)

        # 6. The 7 Golden Commandments of Melting Straddles
        with st.expander("📜 ડૉ. શુભેન્દુ ગાંગુલીના ૭ સુવર્ણ નિયમો (The 7 Golden Rules)", expanded=False):
            st.markdown("""
            1. 🧠 **ગણિત સર્વોપરી છે (Mathematics > Prediction):** બજાર ક્યાં જશે તે કોઈ નથી જાણતું, પણ ગણિત ફિક્સ છે કે ATM Straddle એક્સપાયરી સુધીમાં શૂન્ય (0) થશે જ.
            2. 🎯 **રોજના માત્ર ૧૦ પોઇન્ટ્સ (No FOMO):** 200 પોઇન્ટ્સ ડીકેમાંથી આખો નફો લેવાની લાલચ ન કરવી. દરરોજ 10 પોઇન્ટ્સ લેશો તો પણ વર્ષે 2600 પોઇન્ટ્સ થશે.
            3. ⚖️ **કમ્બાઈન્ડ પ્રીમિયમ પર જ ટ્રેડ:** ક્યારેય સિંગલ લેગ (ફક્ત કૉલ કે ફક્ત પુટ) ન વેચવો. હંમેશા બંને લેગ કમ્બાઈન્ડ શોર્ટ કરવા.
            4. 📉 **VWAP નીચે જ એન્ટ્રી:** કમ્બાઈન્ડ પ્રીમિયમ જ્યારે તેના VWAP ની નીચે સેલ સિગ્નલ આપે ત્યારે જ શોર્ટ કરવો.
            5. 🛡️ **ચુસ્ત ૧૦-પોઇન્ટ્સનો SL:** જો પ્રીમિયમ VWAP ની ઉપર નીકળે તો કોઈ પણ હિચકિચાટ વગર તાત્કાલિક એક્ઝિટ કરવું.
            6. 🔄 **Shift Straddles Like Trains:** જો બજાર S3 કે R3 તોડે તો પાટા બદલો—ATM છોડીને Higher કે Lower Straddle પકડો.
            7. ⚡ **બાસ્કેટ ઓર્ડર્સ (Basket Orders):** સ્લિપેજ ઘટાડવા માટે એક જ ક્લિકમાં CE અને PE સેલ અને એક્ઝિટ માટે બાસ્કેટ ઓર્ડર વાપરવા.
            """)

# =============================================================
# TAB 6: HISTORICAL STRATEGY BACKTESTER & WIN-RATE VERIFIER
# =============================================================
if selected_module == "🧪 Strategy Backtester (વિન-રેટ ચકાસો)":
    backtest_header_html = (
        '<div style="background: linear-gradient(135deg, rgba(30, 41, 59, 0.9) 0%, rgba(15, 23, 42, 0.95) 100%); '
        'border: 1px solid rgba(255,255,255,0.08); border-radius: 14px; padding: 18px 24px; margin-bottom: 20px;">'
        '<div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;">'
        '<div>'
        '<div style="font-size: 24px; font-weight: 800; color: #FFFFFF; display: flex; align-items: center; gap: 12px;">'
        '🧪 HISTORICAL STRATEGY BACKTESTER'
        '<span style="font-size: 11px; font-weight: 700; background: linear-gradient(135deg, #8B5CF6, #6D28D9); '
        'color: #FFFFFF; padding: 4px 10px; border-radius: 6px;">WIN-RATE VERIFIER</span>'
        '</div>'
        '<div style="color: #94A3B8; font-size: 13px; margin-top: 6px;">'
        'કોઈપણ લાઈવ ટ્રેડ લેતા પહેલાં ઐતિહાસિક કેન્ડલ્સ પર સચોટ ગણતરી: વાસ્તવિક વિન-રેટ %, પ્રોફિટ ફેક્ટર, મેક્સ ડ્રોડાઉન અને ઇક્વિટી ગ્રોથ ગ્રાફ.'
        '</div>'
        '</div>'
        '</div>'
        '</div>'
    )
    st.html(backtest_header_html)

    # Configuration Form
    with st.container(border=True):
        st.markdown("#### ⚙️ બેકટેસ્ટ પરિમાણો સેટ કરો (Backtest Parameters)")
        c_bk1, c_bk2, c_bk3, c_bk4, c_bk5 = st.columns([1.5, 2.5, 1.2, 1.3, 1.0])
        
        with c_bk1:
            bk_symbol = st.text_input(
                "NSE સ્ટોક સિમ્બોલ:",
                value="WAAREEENER",
                help="દા.ત. WAAREEENER, TRENT, BHARTIARTL, BEL, RELIANCE, TATAMOTORS",
                key="bk_custom_sym"
            ).strip().upper()
            if not bk_symbol:
                bk_symbol = "WAAREEENER"
            st.caption("💡 દા.ત. WAAREEENER • TRENT • BEL")

        with c_bk2:
            strat_options = list(STRATEGIES.keys())
            bk_strat = st.selectbox(
                "ટ્રેડિંગ સ્ટ્રેટેજી પસંદ કરો:",
                options=strat_options,
                format_func=lambda k: STRATEGIES[k],
                key="bk_strat_select"
            )

        with c_bk3:
            bk_period = st.selectbox(
                "સમયગાળો (Period):",
                options=["6mo", "1y", "2y", "3mo"],
                index=1,
                format_func=lambda p: {"3mo": "3 મહિના (3M)", "6mo": "6 મહિના (6M)", "1y": "1 વર્ષ (1Y)", "2y": "2 વર્ષ (2Y)"}.get(p, p),
                key="bk_period_select"
            )

        with c_bk4:
            bk_capital = st.number_input(
                "પ્રારંભિક મૂડી (₹):",
                min_value=10000.0,
                max_value=10000000.0,
                value=100000.0,
                step=10000.0,
                key="bk_capital_input"
            )

        with c_bk5:
            bk_risk_pct = st.number_input(
                "રિસ્ક % / ટ્રેડ:",
                min_value=0.5,
                max_value=10.0,
                value=2.0,
                step=0.5,
                key="bk_risk_input"
            )

        st.markdown("<div style='height: 6px;'></div>", unsafe_allow_html=True)
        run_bk_btn = st.button("🚀 રન બેકટેસ્ટ (Run Backtest Engine)", use_container_width=True, type="primary", key="btn_run_backtest")

    # Session State for Backtest
    if run_bk_btn:
        with st.spinner(f"⏳ {bk_symbol} પર {STRATEGIES[bk_strat]} નું ઐતિહાસિક સિમ્યુલેશન થઈ રહ્યું છે..."):
            bk_result = run_backtest(
                symbol=bk_symbol,
                strategy=bk_strat,
                period=bk_period,
                initial_capital=float(bk_capital),
                risk_per_trade_pct=float(bk_risk_pct)
            )
            st.session_state["last_backtest_result"] = bk_result

    # Display Results
    if "last_backtest_result" in st.session_state:
        res = st.session_state["last_backtest_result"]

        if "error" in res:
            st.error(f"❌ {res['error']}")
        elif res.get("total_trades", 0) == 0:
            st.warning("⚠️ આ પસંદ કરેલ સમયગાળામાં અને નિયમો મુજબ કોઈ ટ્રેડ સિગ્નલ મળ્યા નથી. સમયગાળો લંબાવો અથવા અન્ય સ્ટોક પસંદ કરો.")
        else:
            win_r = res["win_rate"]
            win_color = "#10B981" if win_r >= 60 else ("#F59E0B" if win_r >= 45 else "#EF4444")
            pnl_color = "#10B981" if res["net_pnl"] >= 0 else "#EF4444"
            pf_val = res["profit_factor"]
            dd_val = res["max_drawdown"]

            # KPI Grid Cards
            st.markdown("### 📊 પરફોર્મન્સ મેટ્રિક્સ (Performance Report)")
            kpi_bk_html = (
                f'<div class="kpi-grid">'
                f'<div class="kpi-card" style="border-top: 3px solid {win_color};">'
                f'<div class="kpi-title" style="color: {win_color};">🎯 WIN RATE (વિન-રેટ %)</div>'
                f'<div class="kpi-value" style="color: {win_color};">{win_r:.1f}%</div>'
                f'<div class="kpi-subtitle" style="color: #94A3B8;">{res["win_trades"]} Wins / {res["loss_trades"]} Losses ({res["total_trades"]} Trades)</div>'
                f'</div>'
                f'<div class="kpi-card" style="border-top: 3px solid {pnl_color};">'
                f'<div class="kpi-title" style="color: {pnl_color};">💰 NET P&L (ચોખ્ખો નફો)</div>'
                f'<div class="kpi-value" style="color: {pnl_color};">₹{res["net_pnl"]:,.2f}</div>'
                f'<div class="kpi-subtitle" style="color: {pnl_color}; font-weight: 700;">{res["return_pct"]:+.2f}% ROI (Return on Capital)</div>'
                f'</div>'
                f'<div class="kpi-card" style="border-top: 3px solid #38BDF8;">'
                f'<div class="kpi-title" style="color: #38BDF8;">⚖️ PROFIT FACTOR</div>'
                f'<div class="kpi-value" style="color: #38BDF8;">{pf_val:.2f}</div>'
                f'<div class="kpi-subtitle" style="color: #94A3B8;">Gross Profit / Gross Loss</div>'
                f'</div>'
                f'<div class="kpi-card" style="border-top: 3px solid #F87171;">'
                f'<div class="kpi-title" style="color: #F87171;">🛡️ MAX DRAWDOWN</div>'
                f'<div class="kpi-value" style="color: #F87171;">-{dd_val:.1f}%</div>'
                f'<div class="kpi-subtitle" style="color: #94A3B8;">સૌથી મોટો ઘટાડો (Peak to Valley)</div>'
                f'</div>'
                f'</div>'
            )
            st.html(kpi_bk_html)

            # Interactive Altair Equity Curve
            st.markdown("#### 📈 પોર્ટફોલિયો ઈક્વિટી ગ્રોથ ગ્રાફ (Portfolio Equity Curve)")
            df_eq = res.get("df_equity")
            if df_eq is not None and not df_eq.empty:
                chart_equity = plot_equity_curve_chart(df_eq, title=f"{res['symbol']} • {res['strategy']}")
                if chart_equity:
                    st.altair_chart(chart_equity, width="stretch")

            # Trade Log Table
            st.markdown("#### 📋 ઐતિહાસિક ટ્રેડ લોગ (Executed Trades Log)")
            df_tr = res.get("df_trades")
            if df_tr is not None and not df_tr.empty:
                st.dataframe(df_tr, use_container_width=True, hide_index=True)

            st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)
            st.info(
                "💡 **પ્રોફેશનલ ટ્રેડિંગ નિયમ:** બ્રિજેશ ભાટિયા સિસ્ટમ એ **અપટ્રેન્ડ પુલબેક સ્ટ્રેટેજી** છે. "
                "જ્યારે કોઈ સ્ટોક પાછલા ૧ વર્ષથી સતત મંદીમાં હોય (દા.ત. RELIANCE ૧૫૬૦ થી ૧૧૬૦ ઘટતો રહ્યો), ત્યારે કેપિટલ પ્રોટેક્શન ફિલ્ટર ફોલિંગ નાઈફ ખરીદવાનું અટકાવે છે. "
                "આ સ્ટ્રેટેજીને અપટ્રેન્ડ ધરાવતા શેર્સ (જેમ કે TATAMOTORS, BHARTIARTL, BEL, TATASTEEL) પર ટેસ્ટ કરવાથી સાચો વિન-રેટ જોવા મળશે."
            )

# =============================================================
# STANDALONE TAB: INDEX F&O INTRADAY (V4)
# =============================================================
elif selected_module == "⚡ Index F&O Intraday (V4)":
    from index_fno_ui import render_index_fno_intraday_tab
    render_index_fno_intraday_tab()

# =============================================================
# STANDALONE TAB: STOCK OPTIONS SWING (V5)
# =============================================================
elif selected_module == "🔥 Stock Options Swing (V5)":
    from stock_options_ui import render_stock_options_swing_tab
    render_stock_options_swing_tab()



