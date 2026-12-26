"""
Index F&O Intraday (V4) — Standalone Analysis Engine
Strict On-Demand Architecture:
- NO background loops, NO auto-refresh, NO multi-stock scans.
- Only fetches data when `analyze_index_fno()` is explicitly called.
- 30-second in-memory TTL cache per (symbol, use_fyers_api) to protect FYERS API limits.
- When `use_fyers_api=False` (default), NEVER touches FYERS API; uses yfinance fallback.
"""

from __future__ import annotations

import time
import math
from datetime import datetime, timedelta, time as dt_time
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

IST_TZ = ZoneInfo("Asia/Kolkata")

# Strict 30-second TTL cache for raw fetched market data + option chain
_CACHE_TTL_SECONDS = 30.0
_MARKET_DATA_CACHE: Dict[Tuple[str, bool], Tuple[float, Dict[str, Any]]] = {}

INDEX_CONFIG: Dict[str, Dict[str, Any]] = {
    "NIFTY": {
        "display_name": "NIFTY 50",
        "fyers_symbol": "NSE:NIFTY50-INDEX",
        "yf_symbol": "^NSEI",
        "max_sl_pts": 35.0,
        "theta_buffer": 2.5,
        "oi_strike_buffer": 100.0,
        "lot_size": 75,
        "strike_step": 50,
        "default_ce_strike": 24500,
        "default_pe_strike": 24200,
    },
    "BANKNIFTY": {
        "display_name": "BANKNIFTY",
        "fyers_symbol": "NSE:NIFTYBANK-INDEX",
        "yf_symbol": "^NSEBANK",
        "max_sl_pts": 90.0,
        "theta_buffer": 6.5,
        "oi_strike_buffer": 250.0,
        "lot_size": 30,
        "strike_step": 100,
        "default_ce_strike": 52500,
        "default_pe_strike": 51800,
    },
    "FINNIFTY": {
        "display_name": "FINNIFTY",
        "fyers_symbol": "NSE:FINNIFTY-INDEX",
        "yf_symbol": "NIFTY_FIN_SERVICE.NS",
        "max_sl_pts": 40.0,
        "theta_buffer": 3.0,
        "oi_strike_buffer": 100.0,
        "lot_size": 65,
        "strike_step": 50,
        "default_ce_strike": 24500,
        "default_pe_strike": 24200,
    },
    "MIDCPNIFTY": {
        "display_name": "MIDCPNIFTY",
        "fyers_symbol": "NSE:MIDCPNIFTY-INDEX",
        "yf_symbol": "NIFTY_MIDCAP_100.NS",
        "max_sl_pts": 25.0,
        "theta_buffer": 2.0,
        "oi_strike_buffer": 50.0,
        "lot_size": 120,
        "strike_step": 25,
        "default_ce_strike": 12700,
        "default_pe_strike": 12400,
    },
    "SENSEX": {
        "display_name": "SENSEX",
        "fyers_symbol": "BSE:SENSEX-INDEX",
        "yf_symbol": "^BSESN",
        "max_sl_pts": 110.0,
        "theta_buffer": 8.0,
        "oi_strike_buffer": 300.0,
        "lot_size": 20,
        "strike_step": 100,
        "default_ce_strike": 82500,
        "default_pe_strike": 81500,
    },
    "BANKEX": {
        "display_name": "BANKEX",
        "fyers_symbol": "BSE:BANKEX-INDEX",
        "yf_symbol": "BSE-BANK.BO",
        "max_sl_pts": 95.0,
        "theta_buffer": 7.0,
        "oi_strike_buffer": 250.0,
        "lot_size": 30,
        "strike_step": 100,
        "default_ce_strike": 59500,
        "default_pe_strike": 58500,
    },
}


# ---------------------------------------------------------------------------
# Pure pandas/numpy Technical Indicators (Wilder smoothing)
# ---------------------------------------------------------------------------
def _ema(series: pd.Series, period: int) -> pd.Series:
    return series.ewm(span=period, adjust=False).mean()


def _rsi_wilder(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return rsi.fillna(50.0)


def _atr_wilder(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high = df["High"]
    low = df["Low"]
    prev_close = df["Close"].shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()


def _adx_wilder(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high = df["High"]
    low = df["Low"]
    prev_high = high.shift(1)
    prev_low = low.shift(1)
    prev_close = df["Close"].shift(1)

    up_move = high - prev_high
    down_move = prev_low - low

    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)

    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)

    atr = tr.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    plus_di = 100.0 * (
        pd.Series(plus_dm, index=df.index).ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
        / atr.replace(0.0, np.nan)
    )
    minus_di = 100.0 * (
        pd.Series(minus_dm, index=df.index).ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
        / atr.replace(0.0, np.nan)
    )
    di_sum = (plus_di + minus_di).replace(0.0, np.nan)
    dx = 100.0 * ((plus_di - minus_di).abs() / di_sum)
    adx = dx.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    return adx.fillna(0.0)


def _compute_intraday_vwap(df: pd.DataFrame) -> pd.Series:
    """
    Computes session-reset intraday VWAP in IST.
    For cash indices where volume is 0/missing across the day, falls back to
    equal-weighted cumulative typical price (TWAP proxy) so VWAP is never NaN.
    """
    typical = (df["High"] + df["Low"] + df["Close"]) / 3.0
    vol = df["Volume"].fillna(0.0).clip(lower=0.0)
    session_date = df.index.date

    vwap_values = pd.Series(index=df.index, dtype=float)
    for d in pd.unique(session_date):
        mask = session_date == d
        tp_d = typical.loc[mask]
        v_d = vol.loc[mask]
        if float(v_d.sum()) > 0.0:
            cum_v = v_d.cumsum().replace(0.0, np.nan)
            vwap_d = (tp_d * v_d).cumsum() / cum_v
            vwap_d = vwap_d.fillna(tp_d.expanding().mean())
        else:
            vwap_d = tp_d.expanding().mean()
        vwap_values.loc[mask] = vwap_d
    return vwap_values


def _normalize_ist_index(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    out = df.copy()
    if isinstance(out.columns, pd.MultiIndex):
        out.columns = [c[0] for c in out.columns]
    if out.index.tz is None:
        out.index = out.index.tz_localize("UTC").tz_convert(IST_TZ)
    else:
        out.index = out.index.tz_convert(IST_TZ)
    out = out.sort_index()
    out = out[~out.index.duplicated(keep="last")]
    for col in ["Open", "High", "Low", "Close", "Volume"]:
        if col not in out.columns:
            out[col] = 0.0
        out[col] = pd.to_numeric(out[col], errors="coerce")
    out = out.dropna(subset=["Open", "High", "Low", "Close"])
    return out


# ---------------------------------------------------------------------------
# Strict On-Demand Market Data Fetchers
# ---------------------------------------------------------------------------
def _fetch_fyers_5m_and_oi(symbol: str) -> Dict[str, Any]:
    """Fetches ONLY the single selected index from FYERS API (history + option chain)."""
    from core.fyers_auth import get_fyers_client, safe_fyers_history, safe_fyers_optionchain

    cfg = INDEX_CONFIG[symbol]
    ok, client_or_err = get_fyers_client(force_refresh=False)
    if not ok:
        raise RuntimeError(f"FYERS API login/token unavailable: {client_or_err}")

    now_ist = datetime.now(IST_TZ)
    range_from = (now_ist - timedelta(days=7)).strftime("%Y-%m-%d")
    range_to = now_ist.strftime("%Y-%m-%d")

    hist_res = safe_fyers_history(
        client_or_err,
        {
            "symbol": cfg["fyers_symbol"],
            "resolution": "5",
            "date_format": "1",
            "range_from": range_from,
            "range_to": range_to,
            "cont_flag": "1",
        },
        retries=1,
    )

    if not isinstance(hist_res, dict) or hist_res.get("s") != "ok":
        msg = hist_res.get("message", hist_res) if isinstance(hist_res, dict) else str(hist_res)
        raise RuntimeError(f"FYERS history error: {msg}")

    candles = hist_res.get("candles", [])
    if not candles:
        raise RuntimeError("FYERS returned empty 5m candle data.")

    df = pd.DataFrame(candles, columns=["epoch", "Open", "High", "Low", "Close", "Volume"])
    df["dt"] = pd.to_datetime(df["epoch"], unit="s", utc=True).dt.tz_convert(IST_TZ)
    df = df.set_index("dt")[["Open", "High", "Low", "Close", "Volume"]]
    df = _normalize_ist_index(df)

    # Fetch Option Chain for auto OI/PCR checklist (ONLY this index)
    oi_data: Dict[str, Any] = {
        "available": False,
        "source": "FYERS_OC",
        "pcr": None,
        "total_call_oi": 0,
        "total_put_oi": 0,
        "call_chg_oi": 0,
        "put_chg_oi": 0,
        "max_call_oi_strike": None,
        "max_put_oi_strike": None,
        "error": None,
    }
    try:
        oc_res = safe_fyers_optionchain(
            client_or_err,
            {"symbol": cfg["fyers_symbol"], "strikecount": 10},
            retries=1,
        )
        if isinstance(oc_res, dict) and oc_res.get("s") == "ok":
            chain = oc_res.get("data", {}).get("optionsChain", []) or []
            total_ce_oi = 0.0
            total_pe_oi = 0.0
            total_ce_chg_oi = 0.0
            total_pe_chg_oi = 0.0
            max_ce_oi = -1.0
            max_pe_oi = -1.0
            max_ce_strike: Optional[float] = None
            max_pe_strike: Optional[float] = None

            for item in chain:
                opt_type = str(item.get("option_type", "")).upper()
                strike = float(item.get("strike_price", 0) or 0)
                if strike <= 0 or opt_type not in ("CE", "PE"):
                    continue
                oi = float(item.get("oi", item.get("open_interest", 0)) or 0)
                chg_oi = float(
                    item.get("oich", item.get("oi_change", item.get("change_in_oi", 0))) or 0
                )
                if opt_type == "CE":
                    total_ce_oi += oi
                    total_ce_chg_oi += chg_oi
                    if oi > max_ce_oi:
                        max_ce_oi = oi
                        max_ce_strike = strike
                else:
                    total_pe_oi += oi
                    total_pe_chg_oi += chg_oi
                    if oi > max_pe_oi:
                        max_pe_oi = oi
                        max_pe_strike = strike

            pcr = (total_pe_oi / total_ce_oi) if total_ce_oi > 0 else None
            oi_data.update(
                {
                    "available": True,
                    "pcr": round(pcr, 3) if pcr is not None else None,
                    "total_call_oi": int(total_ce_oi),
                    "total_put_oi": int(total_pe_oi),
                    "call_chg_oi": int(total_ce_chg_oi),
                    "put_chg_oi": int(total_pe_chg_oi),
                    "max_call_oi_strike": max_ce_strike,
                    "max_put_oi_strike": max_pe_strike,
                }
            )
        else:
            oi_data["error"] = (
                oc_res.get("message", "Option chain unavailable")
                if isinstance(oc_res, dict)
                else str(oc_res)
            )
    except Exception as ex:
        oi_data["error"] = str(ex)

    return {
        "df_5m": df,
        "oi_data": oi_data,
        "data_source": "FYERS_LIVE",
        "fetched_at_ist": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
        "warning": None,
    }


def _fetch_yfinance_5m(symbol: str) -> Dict[str, Any]:
    """Fallback fetcher using yfinance (^NSEI / ^NSEBANK). Never touches FYERS API."""
    import yfinance as yf

    cfg = INDEX_CONFIG[symbol]
    now_ist = datetime.now(IST_TZ)
    raw = yf.download(
        cfg["yf_symbol"],
        period="5d",
        interval="5m",
        progress=False,
        auto_adjust=False,
    )
    if raw is None or raw.empty:
        raise RuntimeError(f"yfinance returned empty 5m data for {cfg['yf_symbol']}.")

    df = _normalize_ist_index(raw)
    return {
        "df_5m": df,
        "oi_data": {
            "available": False,
            "source": "MANUAL_OR_OFF",
            "pcr": None,
            "total_call_oi": 0,
            "total_put_oi": 0,
            "call_chg_oi": 0,
            "put_chg_oi": 0,
            "max_call_oi_strike": None,
            "max_put_oi_strike": None,
            "error": None,
        },
        "data_source": "YFINANCE_FALLBACK",
        "fetched_at_ist": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
        "warning": None,
    }


def _get_market_bundle(symbol: str, use_fyers_api: bool) -> Tuple[Dict[str, Any], bool, int]:
    """
    Returns (bundle, cache_hit, cache_age_seconds).
    Strict 30-second TTL cache prevents wasting FYERS API tokens on rapid clicks.
    """
    key = (symbol, bool(use_fyers_api))
    now_ts = time.time()
    cached = _MARKET_DATA_CACHE.get(key)
    if cached is not None:
        c_ts, c_val = cached
        age = now_ts - c_ts
        if age < _CACHE_TTL_SECONDS:
            return c_val, True, int(age)

    if use_fyers_api:
        bundle = _fetch_fyers_5m_and_oi(symbol)
    else:
        bundle = _fetch_yfinance_5m(symbol)

    _MARKET_DATA_CACHE[key] = (now_ts, bundle)
    return bundle, False, 0


# ---------------------------------------------------------------------------
# Helpers for last closed candle, trading hours, ORB, and choppy filter
# ---------------------------------------------------------------------------
def _select_last_closed_5m_candle(df: pd.DataFrame, now_ist: datetime) -> pd.DataFrame:
    """Drops the currently forming 5-minute candle so signals use ONLY closed candles."""
    if df.empty:
        return df
    last_ts = df.index[-1]
    candle_end = last_ts + timedelta(minutes=5)
    # If the latest candle belongs to today and hasn't finished closing yet, drop it
    if last_ts.date() == now_ist.date() and now_ist < candle_end and len(df) > 1:
        return df.iloc[:-1]
    return df


def _is_within_trading_window(ts_ist: pd.Timestamp) -> bool:
    t = ts_ist.time()
    morning = dt_time(9, 30) <= t <= dt_time(12, 15)
    afternoon = dt_time(13, 15) <= t <= dt_time(14, 45)
    return morning or afternoon


def _count_vwap_crosses(close_s: pd.Series, vwap_s: pd.Series, lookback: int = 5) -> int:
    diff = (close_s - vwap_s).iloc[-lookback:]
    if len(diff) < 2:
        return 0
    signs = np.sign(diff.values)
    # Carry forward non-zero sign for exact touch cases
    last_nonzero = 0.0
    cleaned = []
    for s in signs:
        if s == 0:
            cleaned.append(last_nonzero)
        else:
            last_nonzero = s
            cleaned.append(s)
    crosses = 0
    for i in range(1, len(cleaned)):
        if cleaned[i] != 0 and cleaned[i - 1] != 0 and cleaned[i] != cleaned[i - 1]:
            crosses += 1
    return crosses


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
        return default if (math.isnan(f) or math.isinf(f)) else f
    except Exception:
        return default


# ---------------------------------------------------------------------------
# Public Engine Entry Point (matches POST /api/index-fno/analyze spec)
# ---------------------------------------------------------------------------
def analyze_index_fno(
    symbol: str = "NIFTY",
    use_fyers_api: bool = False,
    use_adx_filter: bool = False,
    capital: float = 100000.0,
    risk_pct: float = 1.0,
    option_delta: float = 0.60,
    option_ltp: float = 150.0,
    manual_oi_override: Optional[Dict[str, Any]] = None,
    _override_df_5m: Optional[pd.DataFrame] = None,
) -> Dict[str, Any]:
    """
    Core V4 analyzer for all supported F&O indices intraday option buying.
    `_override_df_5m` is optional for offline testing/verification only.
    """
    sym = str(symbol or "NIFTY").upper().strip()
    if sym not in INDEX_CONFIG:
        supported = ", ".join(INDEX_CONFIG.keys())
        raise ValueError(f"Unsupported symbol '{sym}'. Supported: {supported}.")

    cfg = INDEX_CONFIG[sym]
    now_ist = datetime.now(IST_TZ)

    cache_hit = False
    cache_age_sec = 0
    if _override_df_5m is not None:
        df_raw = _normalize_ist_index(_override_df_5m)
        oi_data = {
            "available": False,
            "source": "OVERRIDE",
            "pcr": None,
            "total_call_oi": 0,
            "total_put_oi": 0,
            "call_chg_oi": 0,
            "put_chg_oi": 0,
            "max_call_oi_strike": None,
            "max_put_oi_strike": None,
            "error": None,
        }
        data_source = "UNIT_TEST"
        fetched_at_ist = now_ist.strftime("%Y-%m-%d %H:%M:%S IST")
        warning = None
    else:
        bundle, cache_hit, cache_age_sec = _get_market_bundle(sym, bool(use_fyers_api))
        df_raw = bundle["df_5m"]
        oi_data = bundle["oi_data"]
        data_source = bundle["data_source"]
        fetched_at_ist = bundle["fetched_at_ist"]
        warning = bundle.get("warning")

    # Filter regular NSE session candles (09:15 to 15:30 IST)
    df_session = df_raw[
        (df_raw.index.time >= dt_time(9, 15)) & (df_raw.index.time <= dt_time(15, 25))
    ].copy()
    if df_session.empty:
        df_session = df_raw.copy()

    df_closed = _select_last_closed_5m_candle(df_session, now_ist)
    if len(df_closed) < 25:
        raise RuntimeError(f"Insufficient 5m closed candles ({len(df_closed)}) for {sym}.")

    # --- 5m Indicators ---
    df_5m = df_closed.copy()
    df_5m["VWAP"] = _compute_intraday_vwap(df_5m)
    df_5m["EMA9"] = _ema(df_5m["Close"], 9)
    df_5m["EMA21"] = _ema(df_5m["Close"], 21)
    df_5m["RSI14"] = _rsi_wilder(df_5m["Close"], 14)
    df_5m["ATR14"] = _atr_wilder(df_5m, 14)

    # --- 15m HTF Indicators (Non-Repainting with .shift(1)) ---
    df_15m = (
        df_5m.resample("15min", label="left", closed="left")
        .agg(
            {
                "Open": "first",
                "High": "max",
                "Low": "min",
                "Close": "last",
                "Volume": "sum",
            }
        )
        .dropna(subset=["Open", "High", "Low", "Close"])
    )
    df_15m["EMA20_15m"] = _ema(df_15m["Close"], 20)
    df_15m["RSI14_15m"] = _rsi_wilder(df_15m["Close"], 14)
    df_15m["ADX14_15m"] = _adx_wilder(df_15m, 14)

    # Strictly non-repainting shift(1): each 5m bar sees ONLY the previous completed 15m bar
    htf_shifted = df_15m[["Close", "EMA20_15m", "RSI14_15m", "ADX14_15m"]].shift(1)
    htf_shifted = htf_shifted.rename(columns={"Close": "Close_15m"})

    df_5m = df_5m.join(htf_shifted, how="left")
    df_5m[["Close_15m", "EMA20_15m", "RSI14_15m", "ADX14_15m"]] = df_5m[
        ["Close_15m", "EMA20_15m", "RSI14_15m", "ADX14_15m"]
    ].ffill()

    # Latest closed 5m candle & previous candle
    c0 = df_5m.iloc[-1]
    c1 = df_5m.iloc[-2]
    last_ts: pd.Timestamp = df_5m.index[-1]
    last_date = last_ts.date()

    # --- ORB Range (09:15–09:30 AM IST High/Low for the candle's session date) ---
    same_day = df_5m[df_5m.index.date == last_date]
    orb_df = same_day[
        (same_day.index.time >= dt_time(9, 15)) & (same_day.index.time < dt_time(9, 30))
    ]
    if not orb_df.empty:
        orb_high = _safe_float(orb_df["High"].max())
        orb_low = _safe_float(orb_df["Low"].min())
        orb_ready = True
    else:
        orb_high = _safe_float(same_day["High"].iloc[:3].max())
        orb_low = _safe_float(same_day["Low"].iloc[:3].min())
        orb_ready = False

    # --- Trading Window & Choppy Filter ---
    in_trading_window = _is_within_trading_window(last_ts)
    vwap_crosses = _count_vwap_crosses(same_day["Close"], same_day["VWAP"], lookback=5)
    is_choppy = vwap_crosses >= 2

    # Values
    close_0 = _safe_float(c0["Close"])
    open_0 = _safe_float(c0["Open"])
    high_0 = _safe_float(c0["High"])
    low_0 = _safe_float(c0["Low"])
    vwap_0 = _safe_float(c0["VWAP"])
    ema9_0 = _safe_float(c0["EMA9"])
    ema21_0 = _safe_float(c0["EMA21"])
    rsi5_0 = _safe_float(c0["RSI14"])
    atr5_0 = _safe_float(c0["ATR14"])

    close_1 = _safe_float(c1["Close"])
    high_1 = _safe_float(c1["High"])
    low_1 = _safe_float(c1["Low"])
    vwap_1 = _safe_float(c1["VWAP"])

    close_15m = _safe_float(c0["Close_15m"], close_0)
    ema20_15m = _safe_float(c0["EMA20_15m"], close_0)
    rsi_15m = _safe_float(c0["RSI14_15m"], 50.0)
    adx_15m = _safe_float(c0["ADX14_15m"], 0.0)

    max_sl_pts = float(cfg["max_sl_pts"])
    theta_buffer = float(cfg["theta_buffer"])
    strike_buf = float(cfg["oi_strike_buffer"])

    # --- SL Calculations ---
    ce_sl = min(low_0, ema21_0) - (0.3 * atr5_0)
    ce_risk = close_0 - ce_sl
    pe_sl = max(high_0, ema21_0) + (0.3 * atr5_0)
    pe_risk = pe_sl - close_0

    # --- ADX Optional Filter ---
    adx_pass = (adx_15m >= 18.0) if use_adx_filter else True

    # --- CE BUY Conditions ---
    ce_vwap = (close_0 > vwap_0) and (close_1 > vwap_1)
    ce_ema = (ema9_0 > ema21_0) and (close_0 > ema9_0)
    ce_htf = (close_15m > ema20_15m) and (rsi_15m >= 52.0)
    ce_orb = orb_ready and (close_0 > orb_high)
    ce_rsi = 55.0 <= rsi5_0 <= 72.0
    ce_candle = (close_0 > open_0) and (close_0 > high_1)
    ce_sl_ok = 0.0 < ce_risk <= max_sl_pts
    ce_all_pass = all([ce_vwap, ce_ema, ce_htf, ce_orb, ce_rsi, ce_candle, ce_sl_ok, adx_pass])

    # --- PE BUY Conditions ---
    pe_vwap = (close_0 < vwap_0) and (close_1 < vwap_1)
    pe_ema = (ema9_0 < ema21_0) and (close_0 < ema9_0)
    pe_htf = (close_15m < ema20_15m) and (rsi_15m <= 48.0)
    pe_orb = orb_ready and (close_0 < orb_low)
    pe_rsi = 28.0 <= rsi5_0 <= 45.0
    pe_candle = (close_0 < open_0) and (close_0 < low_1)
    pe_sl_ok = 0.0 < pe_risk <= max_sl_pts
    pe_all_pass = all([pe_vwap, pe_ema, pe_htf, pe_orb, pe_rsi, pe_candle, pe_sl_ok, adx_pass])

    # --- Determine Primary Signal ---
    if is_choppy:
        signal = "CHOPPY - CASH"
        signal_reason = f"Last 5 closed candles crossed VWAP {vwap_crosses} times (>= 2)."
        active_side = "CE" if close_0 >= vwap_0 else "PE"
    elif not in_trading_window:
        signal = "NO TRADE"
        signal_reason = (
            f"Candle time {last_ts.strftime('%H:%M')} IST is outside trading windows "
            "(09:30–12:15 & 13:15–14:45 IST)."
        )
        active_side = "CE" if close_0 >= vwap_0 else "PE"
    elif ce_all_pass and not pe_all_pass:
        signal = "CE BUY"
        signal_reason = "All V4 CE BUY rules passed on last closed 5m candle."
        active_side = "CE"
    elif pe_all_pass and not ce_all_pass:
        signal = "PE BUY"
        signal_reason = "All V4 PE BUY rules passed on last closed 5m candle."
        active_side = "PE"
    else:
        signal = "NO TRADE"
        signal_reason = "Not all V4 confluence conditions are met on the last closed 5m candle."
        active_side = "CE" if (ema9_0 >= ema21_0 and close_0 >= vwap_0) else "PE"

    # --- OI / PCR Evaluation (Auto when FYERS ON, or Manual Override) ---
    oi_source_used = oi_data.get("source", "NONE")
    pcr_val = oi_data.get("pcr")
    call_chg_oi = float(oi_data.get("call_chg_oi") or 0.0)
    put_chg_oi = float(oi_data.get("put_chg_oi") or 0.0)
    max_ce_strike = oi_data.get("max_call_oi_strike")
    max_pe_strike = oi_data.get("max_put_oi_strike")
    oi_available = bool(oi_data.get("available"))

    if manual_oi_override and manual_oi_override.get("enabled"):
        oi_source_used = "MANUAL_OVERRIDE"
        oi_available = True
        pcr_val = _safe_float(manual_oi_override.get("pcr"), 1.0)
        call_chg_oi = _safe_float(manual_oi_override.get("call_chg_oi"), 0.0)
        put_chg_oi = _safe_float(manual_oi_override.get("put_chg_oi"), 0.0)
        mc = manual_oi_override.get("max_call_oi_strike")
        mp = manual_oi_override.get("max_put_oi_strike")
        max_ce_strike = _safe_float(mc) if mc not in (None, "", 0) else None
        max_pe_strike = _safe_float(mp) if mp not in (None, "", 0) else None

    if active_side == "CE":
        oi_pcr_ok = (pcr_val is not None) and (pcr_val >= 1.10)
        oi_chg_ok = (call_chg_oi > 0 and put_chg_oi >= 1.3 * call_chg_oi) or (
            call_chg_oi <= 0 and put_chg_oi > 0
        )
        oi_strike_ok = (max_ce_strike is not None) and (max_ce_strike >= close_0 + strike_buf)
        oi_detail = (
            f"PCR {pcr_val if pcr_val is not None else 'N/A'} (≥1.10), "
            f"Put/Call Chg OI: {int(put_chg_oi):,}/{int(call_chg_oi):,}, "
            f"Max CE OI Strike: {int(max_ce_strike) if max_ce_strike else 'N/A'} (≥{int(close_0 + strike_buf)})"
        )
    else:
        oi_pcr_ok = (pcr_val is not None) and (pcr_val <= 0.85)
        oi_chg_ok = (put_chg_oi > 0 and call_chg_oi >= 1.3 * put_chg_oi) or (
            put_chg_oi <= 0 and call_chg_oi > 0
        )
        oi_strike_ok = (max_pe_strike is not None) and (max_pe_strike <= close_0 - strike_buf)
        oi_detail = (
            f"PCR {pcr_val if pcr_val is not None else 'N/A'} (≤0.85), "
            f"Call/Put Chg OI: {int(call_chg_oi):,}/{int(put_chg_oi):,}, "
            f"Max PE OI Strike: {int(max_pe_strike) if max_pe_strike else 'N/A'} (≤{int(close_0 - strike_buf)})"
        )

    oi_all_ok = bool(oi_available and oi_pcr_ok and oi_chg_ok and oi_strike_ok)

    # --- 5-Step Checklist for UI ---
    if active_side == "CE":
        step1_ok = ce_vwap and ce_ema and (not is_choppy)
        step1_detail = (
            f"Close {close_0:.2f} vs VWAP {vwap_0:.2f} | Prev {close_1:.2f} vs {vwap_1:.2f} | "
            f"EMA9 {ema9_0:.2f} > EMA21 {ema21_0:.2f} | VWAP crosses(5): {vwap_crosses}"
        )
        step2_ok = ce_htf and adx_pass
        step2_detail = (
            f"15m Close {close_15m:.2f} vs EMA20 {ema20_15m:.2f} | 15m RSI {rsi_15m:.1f} (≥52) | "
            f"15m ADX {adx_15m:.1f} ({'Req ≥18' if use_adx_filter else 'Filter OFF'})"
        )
        step3_ok = ce_orb and ce_rsi and ce_candle
        step3_detail = (
            f"Close {close_0:.2f} vs ORB High {orb_high:.2f} | 5m RSI {rsi5_0:.1f} (55–72) | "
            f"Green & > Prev High {high_1:.2f}"
        )
        step4_ok = ce_sl_ok and in_trading_window
        index_sl = ce_sl
        index_risk = max(ce_risk, 0.0)
        step4_detail = (
            f"Window {last_ts.strftime('%H:%M')} IST ({'OK' if in_trading_window else 'Outside'}) | "
            f"SL {ce_sl:.2f} | Risk {ce_risk:.2f} pts (Max {max_sl_pts:.0f})"
        )
    else:
        step1_ok = pe_vwap and pe_ema and (not is_choppy)
        step1_detail = (
            f"Close {close_0:.2f} vs VWAP {vwap_0:.2f} | Prev {close_1:.2f} vs {vwap_1:.2f} | "
            f"EMA9 {ema9_0:.2f} < EMA21 {ema21_0:.2f} | VWAP crosses(5): {vwap_crosses}"
        )
        step2_ok = pe_htf and adx_pass
        step2_detail = (
            f"15m Close {close_15m:.2f} vs EMA20 {ema20_15m:.2f} | 15m RSI {rsi_15m:.1f} (≤48) | "
            f"15m ADX {adx_15m:.1f} ({'Req ≥18' if use_adx_filter else 'Filter OFF'})"
        )
        step3_ok = pe_orb and pe_rsi and pe_candle
        step3_detail = (
            f"Close {close_0:.2f} vs ORB Low {orb_low:.2f} | 5m RSI {rsi5_0:.1f} (28–45) | "
            f"Red & < Prev Low {low_1:.2f}"
        )
        step4_ok = pe_sl_ok and in_trading_window
        index_sl = pe_sl
        index_risk = max(pe_risk, 0.0)
        step4_detail = (
            f"Window {last_ts.strftime('%H:%M')} IST ({'OK' if in_trading_window else 'Outside'}) | "
            f"SL {pe_sl:.2f} | Risk {pe_risk:.2f} pts (Max {max_sl_pts:.0f})"
        )

    checklist: List[Dict[str, Any]] = [
        {
            "step": 1,
            "title": "VWAP & EMA Alignment + Choppy Filter",
            "passed": bool(step1_ok),
            "detail": step1_detail,
        },
        {
            "step": 2,
            "title": "15m HTF Trend (Non-Repainting) + ADX",
            "passed": bool(step2_ok),
            "detail": step2_detail,
        },
        {
            "step": 3,
            "title": "ORB Breakout + 5m RSI + Trigger Candle",
            "passed": bool(step3_ok),
            "detail": step3_detail,
        },
        {
            "step": 4,
            "title": "Trading Window & Max SL Risk Limit",
            "passed": bool(step4_ok),
            "detail": step4_detail,
        },
        {
            "step": 5,
            "title": f"OI / PCR Confirmation ({oi_source_used})",
            "passed": bool(oi_all_ok),
            "detail": oi_detail if oi_available else "FYERS API OFF — Use Manual OI Override below.",
            "available": bool(oi_available),
        },
    ]

    # --- Delta Option SL / Target 1 ---
    opt_ltp = max(_safe_float(option_ltp, 0.0), 0.0)
    opt_delta = max(min(_safe_float(option_delta, 0.60), 1.0), 0.05)
    cap = max(_safe_float(capital, 100000.0), 0.0)
    rpct = max(_safe_float(risk_pct, 1.0), 0.0)

    option_sl = max(0.0, opt_ltp - (index_risk * opt_delta) - theta_buffer)
    option_target_1 = opt_ltp + (index_risk * 1.5 * opt_delta)
    option_risk_per_unit = max(opt_ltp - option_sl, 0.0)
    max_risk_rupees = cap * (rpct / 100.0)
    suggested_qty = int(max_risk_rupees // option_risk_per_unit) if option_risk_per_unit > 0 else 0
    lot_size = int(cfg["lot_size"])
    suggested_lots = suggested_qty // lot_size if lot_size > 0 else 0

    return {
        "symbol": sym,
        "display_name": cfg["display_name"],
        "data_source": data_source,
        "cache_hit": cache_hit,
        "cache_age_sec": cache_age_sec,
        "fetched_at_ist": fetched_at_ist,
        "candle_time_ist": last_ts.strftime("%Y-%m-%d %H:%M IST"),
        "warning": warning,
        "signal": signal,
        "signal_reason": signal_reason,
        "active_side": active_side,
        "in_trading_window": in_trading_window,
        "is_choppy": is_choppy,
        "vwap_crosses_last5": vwap_crosses,
        "use_fyers_api": bool(use_fyers_api),
        "use_adx_filter": bool(use_adx_filter),
        "metrics": {
            "close": round(close_0, 2),
            "open": round(open_0, 2),
            "high": round(high_0, 2),
            "low": round(low_0, 2),
            "orb_high": round(orb_high, 2),
            "orb_low": round(orb_low, 2),
            "orb_ready": orb_ready,
            "vwap": round(vwap_0, 2),
            "ema9": round(ema9_0, 2),
            "ema21": round(ema21_0, 2),
            "rsi5": round(rsi5_0, 2),
            "atr5": round(atr5_0, 2),
            "close_15m": round(close_15m, 2),
            "ema20_15m": round(ema20_15m, 2),
            "rsi_15m": round(rsi_15m, 2),
            "adx_15m": round(adx_15m, 2),
            "index_sl": round(index_sl, 2),
            "index_risk_pts": round(index_risk, 2),
            "max_sl_pts": max_sl_pts,
        },
        "oi": {
            "available": oi_available,
            "source": oi_source_used,
            "pcr": pcr_val,
            "total_call_oi": oi_data.get("total_call_oi", 0),
            "total_put_oi": oi_data.get("total_put_oi", 0),
            "call_chg_oi": int(call_chg_oi),
            "put_chg_oi": int(put_chg_oi),
            "max_call_oi_strike": max_ce_strike,
            "max_put_oi_strike": max_pe_strike,
            "pcr_ok": bool(oi_pcr_ok),
            "chg_oi_ok": bool(oi_chg_ok),
            "strike_ok": bool(oi_strike_ok),
            "all_ok": bool(oi_all_ok),
            "error": oi_data.get("error"),
        },
        "checklist": checklist,
        "execution": {
            "option_side": active_side,
            "option_ltp": round(opt_ltp, 2),
            "option_delta": round(opt_delta, 2),
            "theta_buffer": theta_buffer,
            "index_risk_pts": round(index_risk, 2),
            "option_sl": round(option_sl, 2),
            "option_target_1": round(option_target_1, 2),
            "option_risk_per_unit": round(option_risk_per_unit, 2),
            "capital": round(cap, 2),
            "risk_pct": round(rpct, 2),
            "max_risk_rupees": round(max_risk_rupees, 2),
            "lot_size": lot_size,
            "suggested_qty": suggested_qty,
            "suggested_lots": suggested_lots,
            "trail_rule": "Target 1 પર 50% બુક કરો → બાકીનો SL એન્ટ્રી પર લાવો → 5m EMA(9) પર ટ્રેલ કરો.",
        },
    }
