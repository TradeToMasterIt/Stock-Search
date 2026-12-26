"""
Stock Options Swing Scanner (V5) — Standalone 2-Stage Smart Scanner Engine
100% isolated from Stock Search and Index F&O Intraday (V4).

Strict API Token-Saving Rules:
- NO automatic API calls on import or page load.
- Stage 1 (Free Batch Scan): Uses yfinance.download(..., threads=True) across F&O stocks
  for Daily + 1H data (ZERO FYERS API token usage).
- Stage 2 (Targeted Liquidity Check): Runs ONLY for the top <= 10 stocks passing Stage 1
  AND ONLY when `use_fyers_oi=True`. Protected by a 5-minute (300s) TTL cache.
"""

from __future__ import annotations

import math
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

IST_TZ = ZoneInfo("Asia/Kolkata")

# Strict 5-minute TTL cache for Stage 2 FYERS option chain liquidity checks
_OC_CACHE_TTL_SECONDS = 300.0
_STAGE2_OC_CACHE: Dict[Tuple[str, str], Tuple[float, Dict[str, Any]]] = {}

# Max Stage 1 matches sent to FYERS Stage 2 (strict quota guard)
MAX_STAGE2_SYMBOLS = 10


# ---------------------------------------------------------------------------
# Universe Loader (reuses repo's existing watchlist without modifying it)
# ---------------------------------------------------------------------------
def get_fno_universe() -> List[str]:
    """Returns deduplicated NSE F&O stock tickers (with .NS suffix) from existing config."""
    try:
        from core.config import DEFAULT_WATCHLIST
        base = list(DEFAULT_WATCHLIST)
    except Exception:
        from core.option_r3_engine import TOP_MOMENTUM_FNO_BASKET
        base = list(TOP_MOMENTUM_FNO_BASKET)

    excluded = set()
    try:
        from core.fyers_order_engine import EXCLUDED_FNO_STOCKS
        excluded = {str(x).upper().strip() for x in EXCLUDED_FNO_STOCKS}
    except Exception:
        pass

    seen = set()
    result = []
    for raw in base:
        sym = str(raw).strip().upper()
        if not sym:
            continue
        clean = sym.replace(".NS", "").replace(".BO", "")
        if clean in excluded or clean in seen:
            continue
        seen.add(clean)
        result.append(sym if sym.endswith(".NS") else f"{clean}.NS")
    return result


# ---------------------------------------------------------------------------
# Pure pandas/numpy Technical Indicators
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


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
        return default if (math.isnan(f) or math.isinf(f)) else f
    except Exception:
        return default


def _extract_ticker_df(batch_df: pd.DataFrame, ticker: str) -> pd.DataFrame:
    """Safely extracts a single ticker OHLCV DataFrame from yfinance batch download output."""
    if batch_df is None or batch_df.empty:
        return pd.DataFrame()
    if isinstance(batch_df.columns, pd.MultiIndex):
        lvl0 = set(batch_df.columns.get_level_values(0))
        lvl1 = set(batch_df.columns.get_level_values(1))
        if ticker in lvl0:
            sub = batch_df[ticker].copy()
        elif ticker in lvl1:
            sub = batch_df.xs(ticker, axis=1, level=1).copy()
        else:
            return pd.DataFrame()
    else:
        sub = batch_df.copy()

    for col in ["Open", "High", "Low", "Close"]:
        if col not in sub.columns:
            return pd.DataFrame()
        sub[col] = pd.to_numeric(sub[col], errors="coerce")
    sub = sub.dropna(subset=["Open", "High", "Low", "Close"])
    sub = sub.sort_index()
    return sub


def _estimate_strike_step(spot: float) -> int:
    if spot >= 5000:
        return 100
    if spot >= 2000:
        return 50
    if spot >= 1000:
        return 20
    if spot >= 500:
        return 10
    if spot >= 200:
        return 5
    return 2


def _nearest_strike(spot: float, side: str) -> int:
    step = _estimate_strike_step(spot)
    if side == "CE":
        return int(math.ceil(spot / step) * step)
    return int(math.floor(spot / step) * step)


def _classify_iv_zone(iv_pct: Optional[float]) -> str:
    if iv_pct is None or iv_pct <= 0:
        return "N/A"
    if iv_pct <= 50.0:
        return "BEST (Naked Buy)"
    if iv_pct <= 70.0:
        return "CAUTION"
    return "SPREAD ONLY"


# ---------------------------------------------------------------------------
# Stage 1: Evaluate a Single Stock (Daily + 1H, Non-Repainting)
# ---------------------------------------------------------------------------
def evaluate_stage1_stock(
    ticker: str,
    df_daily: pd.DataFrame,
    df_1h: pd.DataFrame,
    nifty_roc_20: float,
    direction: str = "BOTH",
) -> Optional[Dict[str, Any]]:
    """
    Applies V5 Stage 1 technical rules for a single stock.
    Returns candidate dict if matched, else None.
    """
    if df_daily is None or df_1h is None or len(df_daily) < 55 or len(df_1h) < 25:
        return None

    # Daily indicators
    d = df_daily.copy()
    d["EMA20"] = _ema(d["Close"], 20)
    d["EMA50"] = _ema(d["Close"], 50)
    d["RSI14"] = _rsi_wilder(d["Close"], 14)
    d["ATR14"] = _atr_wilder(d, 14)

    d_last = d.iloc[-1]
    d_close = _safe_float(d_last["Close"])
    d_ema20 = _safe_float(d_last["EMA20"])
    d_ema50 = _safe_float(d_last["EMA50"])
    d_rsi = _safe_float(d_last["RSI14"])
    d_atr = _safe_float(d_last["ATR14"])

    if d_close <= 0 or d_atr <= 0:
        return None

    # 20-day ROC
    if len(d) >= 21:
        close_20_ago = _safe_float(d["Close"].iloc[-21])
        stock_roc_20 = ((d_close - close_20_ago) / close_20_ago) * 100.0 if close_20_ago > 0 else 0.0
    else:
        stock_roc_20 = 0.0

    # 1H indicators (non-repainting breakout: ta.highest(high, 10)[1] / ta.lowest(low, 10)[1])
    h = df_1h.copy()
    h["EMA20"] = _ema(h["Close"], 20)
    h["HH10_prev"] = h["High"].shift(1).rolling(10).max()
    h["LL10_prev"] = h["Low"].shift(1).rolling(10).min()

    h_last = h.iloc[-1]
    h_close = _safe_float(h_last["Close"])
    h_ema20 = _safe_float(h_last["EMA20"])
    hh10_prev = _safe_float(h_last["HH10_prev"])
    ll10_prev = _safe_float(h_last["LL10_prev"])

    dir_req = str(direction or "BOTH").upper().strip()

    ce_ok = (
        d_close > d_ema20 > d_ema50
        and 55.0 <= d_rsi <= 68.0
        and hh10_prev > 0
        and h_close > hh10_prev
        and h_close > h_ema20
        and stock_roc_20 > nifty_roc_20
    )

    pe_ok = (
        d_close < d_ema20 < d_ema50
        and 32.0 <= d_rsi <= 45.0
        and ll10_prev > 0
        and h_close < ll10_prev
        and h_close < h_ema20
        and stock_roc_20 < nifty_roc_20
    )

    matched_side: Optional[str] = None
    near_side: Optional[str] = None
    if dir_req in ("BOTH", "CE") and ce_ok:
        matched_side = "CE"
    elif dir_req in ("BOTH", "PE") and pe_ok:
        matched_side = "PE"
    else:
        ce_near_ok = (
            d_close > d_ema20 > d_ema50
            and 55.0 <= d_rsi <= 68.0
            and hh10_prev > 0
            and h_close > h_ema20
            and stock_roc_20 > nifty_roc_20
            and not (h_close > hh10_prev)
        )
        pe_near_ok = (
            d_close < d_ema20 < d_ema50
            and 32.0 <= d_rsi <= 45.0
            and ll10_prev > 0
            and h_close < h_ema20
            and stock_roc_20 < nifty_roc_20
            and not (h_close < ll10_prev)
        )
        if dir_req in ("BOTH", "CE") and ce_near_ok:
            near_side = "CE"
        elif dir_req in ("BOTH", "PE") and pe_near_ok:
            near_side = "PE"

    if matched_side is None and near_side is None:
        return None

    active_side = matched_side if matched_side is not None else near_side
    clean_sym = ticker.replace(".NS", "").replace(".BO", "").upper()
    rs_spread = stock_roc_20 - nifty_roc_20
    trigger_level = hh10_prev if active_side == "CE" else ll10_prev
    dist_pct = (
        ((trigger_level - h_close) / h_close) * 100.0
        if (active_side == "CE" and h_close > 0)
        else (
            ((h_close - trigger_level) / h_close) * 100.0
            if (active_side == "PE" and h_close > 0)
            else 0.0
        )
    )

    return {
        "symbol": clean_sym,
        "ticker": ticker,
        "direction": active_side,
        "is_near_setup": matched_side is None,
        "trigger_level": round(trigger_level, 2),
        "distance_to_trigger_pct": round(max(dist_pct, 0.0), 2),
        "spot_ltp": round(d_close, 2),
        "daily_ema20": round(d_ema20, 2),
        "daily_ema50": round(d_ema50, 2),
        "daily_rsi": round(d_rsi, 2),
        "daily_atr": round(d_atr, 2),
        "h1_close": round(h_close, 2),
        "h1_ema20": round(h_ema20, 2),
        "h1_hh10_prev": round(hh10_prev, 2),
        "h1_ll10_prev": round(ll10_prev, 2),
        "stock_roc_20": round(stock_roc_20, 2),
        "nifty_roc_20": round(nifty_roc_20, 2),
        "rs_vs_nifty": round(rs_spread, 2),
        "suggested_strike": _nearest_strike(d_close, active_side),
        "rank_score": abs(rs_spread),
    }


# ---------------------------------------------------------------------------
# Stage 2: Targeted FYERS Option Chain Liquidity Check (5-min TTL Cache)
# ---------------------------------------------------------------------------
def _check_fyers_option_liquidity(
    symbol: str,
    side: str,
    spot_ltp: float,
    fyers_client: Any,
) -> Dict[str, Any]:
    """
    Fetches live FYERS option chain for ONE stock symbol with a 5-minute TTL cache.
    Evaluates Bid-Ask Spread %, Open Interest, Option Volume, and IV Zone.
    """
    cache_key = (symbol.upper(), side.upper())
    now_ts = time.time()
    cached = _STAGE2_OC_CACHE.get(cache_key)
    if cached is not None:
        c_ts, c_val = cached
        if (now_ts - c_ts) < _OC_CACHE_TTL_SECONDS:
            out = dict(c_val)
            out["cache_hit"] = True
            return out

    from core.fyers_auth import safe_fyers_optionchain

    fyers_sym = f"NSE:{symbol.upper()}-EQ"
    res = safe_fyers_optionchain(
        fyers_client,
        {"symbol": fyers_sym, "strikecount": 5},
        retries=1,
    )

    data_out: Dict[str, Any] = {
        "checked": False,
        "cache_hit": False,
        "option_symbol": None,
        "suggested_strike": _nearest_strike(spot_ltp, side),
        "option_ltp": None,
        "bid": 0.0,
        "ask": 0.0,
        "spread_pct": None,
        "oi": 0,
        "volume": 0,
        "iv_pct": None,
        "iv_zone": "N/A",
        "is_liquid": False,
        "spread_quality": "N/A",
        "error": None,
    }

    if not isinstance(res, dict) or res.get("s") != "ok":
        msg = res.get("message", res) if isinstance(res, dict) else str(res)
        data_out["error"] = str(msg)
        return data_out

    chain = res.get("data", {}).get("optionsChain", []) or []
    matching = [
        item
        for item in chain
        if str(item.get("option_type", "")).upper() == side.upper()
        and _safe_float(item.get("strike_price", 0)) > 0
    ]
    if not matching:
        data_out["error"] = "No active option contracts found."
        return data_out

    # Nearest ATM / 1st OTM
    if side.upper() == "CE":
        otm = [m for m in matching if _safe_float(m.get("strike_price")) >= spot_ltp]
        best = min(otm, key=lambda m: _safe_float(m.get("strike_price"))) if otm else max(
            matching, key=lambda m: _safe_float(m.get("strike_price"))
        )
    else:
        otm = [m for m in matching if _safe_float(m.get("strike_price")) <= spot_ltp]
        best = max(otm, key=lambda m: _safe_float(m.get("strike_price"))) if otm else min(
            matching, key=lambda m: _safe_float(m.get("strike_price"))
        )

    strike = _safe_float(best.get("strike_price"))
    opt_ltp = _safe_float(best.get("ltp"))
    bid = _safe_float(best.get("bid", best.get("bp", 0.0)))
    ask = _safe_float(best.get("ask", best.get("sp", 0.0)))
    oi = int(_safe_float(best.get("oi", best.get("open_interest", 0.0))))
    vol = int(_safe_float(best.get("volume", best.get("v", 0.0))))
    iv_raw = best.get("iv", best.get("implied_volatility", None))
    iv_pct = _safe_float(iv_raw, 0.0) if iv_raw not in (None, "") else None
    if iv_pct is not None and 0 < iv_pct < 2.0:
        iv_pct = iv_pct * 100.0  # handle decimal IV if returned

    if ask > 0 and bid > 0:
        spread_pct = round(((ask - bid) / ask) * 100.0, 2)
    else:
        spread_pct = None

    spread_ok = (spread_pct is not None) and (spread_pct <= 0.8)
    spread_quality = (
        "BEST (≤0.5%)" if (spread_pct is not None and spread_pct <= 0.5)
        else ("OK (≤0.8%)" if spread_ok else ("WIDE" if spread_pct is not None else "N/A"))
    )
    oi_ok = oi >= 500000
    vol_ok = vol >= 1000
    is_liquid = bool(spread_ok and oi_ok and vol_ok)

    data_out.update(
        {
            "checked": True,
            "option_symbol": best.get("symbol"),
            "suggested_strike": int(strike) if strike == int(strike) else round(strike, 2),
            "option_ltp": round(opt_ltp, 2) if opt_ltp > 0 else None,
            "bid": round(bid, 2),
            "ask": round(ask, 2),
            "spread_pct": spread_pct,
            "oi": oi,
            "volume": vol,
            "iv_pct": round(iv_pct, 1) if iv_pct else None,
            "iv_zone": _classify_iv_zone(iv_pct),
            "is_liquid": is_liquid,
            "spread_quality": spread_quality,
        }
    )

    _STAGE2_OC_CACHE[cache_key] = (now_ts, data_out)
    return data_out


# ---------------------------------------------------------------------------
# Option SL / Target 1 (1:2 R:R) Calculator
# ---------------------------------------------------------------------------
def _compute_option_plan(
    spot_ltp: float,
    daily_atr: float,
    option_ltp: Optional[float],
    option_delta: float,
    capital: float,
    risk_pct: float,
) -> Dict[str, Any]:
    is_estimated = False
    if option_ltp is None or option_ltp <= 0:
        # Conservative ATM option premium estimate (~2.5% of spot) when FYERS OI is OFF
        opt_ltp = round(max(spot_ltp * 0.025, 1.0), 2)
        is_estimated = True
    else:
        opt_ltp = round(option_ltp, 2)

    stock_risk = 1.5 * daily_atr
    opt_sl = max(0.0, opt_ltp - (stock_risk * option_delta) - (opt_ltp * 0.04))
    opt_target_1 = opt_ltp + (stock_risk * 2.0 * option_delta)
    risk_per_unit = max(opt_ltp - opt_sl, 0.0)
    max_risk_rupees = capital * (risk_pct / 100.0)
    suggested_qty = int(max_risk_rupees // risk_per_unit) if risk_per_unit > 0 else 0

    return {
        "option_ltp": opt_ltp,
        "option_ltp_estimated": is_estimated,
        "stock_risk_pts": round(stock_risk, 2),
        "option_sl": round(opt_sl, 2),
        "option_target_1": round(opt_target_1, 2),
        "risk_per_unit": round(risk_per_unit, 2),
        "suggested_qty": suggested_qty,
        "time_stop": "4 Sessions (ટ્રેલ: 1H EMA 20)",
    }


# ---------------------------------------------------------------------------
# Public Entry Point (matches POST /api/stock-options/scan spec)
# ---------------------------------------------------------------------------
def scan_stock_options_swing(
    direction: str = "BOTH",
    use_fyers_oi: bool = False,
    only_liquid: bool = True,
    capital: float = 100000.0,
    risk_pct: float = 1.5,
    option_delta: float = 0.58,
    tickers: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Executes the 2-Stage Smart Scan across all F&O stocks.
    - Stage 1: Free yfinance batch download (Daily + 1H + ^NSEI).
    - Stage 2: Targeted FYERS live option chain check (max 10 stocks, ONLY if use_fyers_oi=True).
    """
    import yfinance as yf

    now_ist = datetime.now(IST_TZ)
    universe = list(tickers) if tickers else get_fno_universe()
    dir_clean = str(direction or "BOTH").upper().strip()
    opt_delta = max(min(_safe_float(option_delta, 0.58), 1.0), 0.1)
    cap = max(_safe_float(capital, 100000.0), 0.0)
    rpct = max(_safe_float(risk_pct, 1.5), 0.0)

    all_symbols_daily = universe + ["^NSEI"]

    # Stage 1: FREE Batch Download (threads=True, ZERO FYERS tokens)
    daily_batch = yf.download(
        all_symbols_daily,
        period="6mo",
        interval="1d",
        group_by="ticker",
        threads=True,
        progress=False,
        auto_adjust=False,
    )
    h1_batch = yf.download(
        universe,
        period="1mo",
        interval="1h",
        group_by="ticker",
        threads=True,
        progress=False,
        auto_adjust=False,
    )

    nifty_df = _extract_ticker_df(daily_batch, "^NSEI")
    if len(nifty_df) >= 21:
        n_now = _safe_float(nifty_df["Close"].iloc[-1])
        n_20 = _safe_float(nifty_df["Close"].iloc[-21])
        nifty_roc_20 = ((n_now - n_20) / n_20) * 100.0 if n_20 > 0 else 0.0
    else:
        nifty_roc_20 = 0.0

    stage1_matches: List[Dict[str, Any]] = []
    near_setup_matches: List[Dict[str, Any]] = []
    for tkr in universe:
        d_df = _extract_ticker_df(daily_batch, tkr)
        h_df = _extract_ticker_df(h1_batch, tkr)
        cand = evaluate_stage1_stock(tkr, d_df, h_df, nifty_roc_20, direction=dir_clean)
        if cand is not None:
            if cand.get("is_near_setup"):
                near_setup_matches.append(cand)
            else:
                stage1_matches.append(cand)

    # Sort strongest RS vs Nifty first; near setups closest to breakout first
    stage1_matches.sort(key=lambda x: x["rank_score"], reverse=True)
    near_setup_matches.sort(key=lambda x: (x["distance_to_trigger_pct"], -x["rank_score"]))
    top_candidates = stage1_matches[:MAX_STAGE2_SYMBOLS]

    # Stage 2: Targeted FYERS Liquidity Check (ONLY when switch is ON)
    fyers_client = None
    fyers_error: Optional[str] = None
    fyers_calls_made = 0
    fyers_cache_hits = 0

    if use_fyers_oi and top_candidates:
        try:
            from core.fyers_auth import get_fyers_client
            ok, cl_or_err = get_fyers_client(force_refresh=False)
            if ok:
                fyers_client = cl_or_err
            else:
                fyers_error = f"FYERS login unavailable: {cl_or_err}"
        except Exception as ex:
            fyers_error = str(ex)

    final_results: List[Dict[str, Any]] = []
    filtered_out_results: List[Dict[str, Any]] = []
    fyers_symbol_errors: List[str] = []
    for cand in top_candidates:
        oc_info: Dict[str, Any] = {
            "checked": False,
            "cache_hit": False,
            "option_symbol": None,
            "suggested_strike": cand["suggested_strike"],
            "option_ltp": None,
            "spread_pct": None,
            "oi": None,
            "volume": None,
            "iv_pct": None,
            "iv_zone": "OFF (Save Tokens)",
            "is_liquid": True,  # don't hide Stage 1 hits when FYERS check is OFF
            "spread_quality": "N/A",
            "error": None,
        }

        filter_reason: Optional[str] = None
        is_filtered_out = False

        if fyers_client is not None:
            oc_info = _check_fyers_option_liquidity(
                cand["symbol"], cand["direction"], cand["spot_ltp"], fyers_client
            )
            if oc_info.get("cache_hit"):
                fyers_cache_hits += 1
            elif oc_info.get("checked") or oc_info.get("error"):
                fyers_calls_made += 1

            if not oc_info.get("checked"):
                err_msg = oc_info.get("error") or "Option chain unavailable"
                fyers_symbol_errors.append(f"{cand['symbol']}: {err_msg}")
                filter_reason = f"FYERS Error: {err_msg}"
                oc_info["iv_zone"] = "FYERS ERR"
                oc_info["spread_quality"] = "ERR"
            elif not oc_info.get("is_liquid", False):
                reasons = []
                sp = oc_info.get("spread_pct")
                if sp is None:
                    reasons.append("Bid-Ask N/A (Market Closed / No Quotes)")
                elif sp > 0.8:
                    reasons.append(f"Spread {sp:.2f}% > 0.8%")
                oi_val = int(oc_info.get("oi") or 0)
                if oi_val < 500000:
                    reasons.append(f"OI {oi_val/100000.0:.1f}L < 5L")
                vol_val = int(oc_info.get("volume") or 0)
                if vol_val < 1000:
                    reasons.append(f"Vol {vol_val:,} < 1,000")
                filter_reason = " | ".join(reasons) if reasons else "Liquidity check failed"
                if only_liquid:
                    is_filtered_out = True

        plan = _compute_option_plan(
            spot_ltp=cand["spot_ltp"],
            daily_atr=cand["daily_atr"],
            option_ltp=oc_info.get("option_ltp"),
            option_delta=opt_delta,
            capital=cap,
            risk_pct=rpct,
        )

        row_item = {
            "symbol": cand["symbol"],
            "direction": cand["direction"],
            "suggested_strike": f"{oc_info['suggested_strike']} {cand['direction']}",
            "option_symbol": oc_info.get("option_symbol"),
            "spot_ltp": cand["spot_ltp"],
            "daily_rsi": cand["daily_rsi"],
            "rs_vs_nifty": cand["rs_vs_nifty"],
            "stock_roc_20": cand["stock_roc_20"],
            "nifty_roc_20": cand["nifty_roc_20"],
            "daily_atr": cand["daily_atr"],
            "spread_pct": oc_info.get("spread_pct"),
            "spread_quality": oc_info.get("spread_quality"),
            "oi": oc_info.get("oi"),
            "volume": oc_info.get("volume"),
            "iv_pct": oc_info.get("iv_pct"),
            "iv_zone": oc_info.get("iv_zone"),
            "is_liquid": bool(oc_info.get("is_liquid", False)),
            "fyers_checked": bool(oc_info.get("checked", False)),
            "fyers_error": oc_info.get("error"),
            "filter_reason": filter_reason,
            "option_ltp": plan["option_ltp"],
            "option_ltp_estimated": plan["option_ltp_estimated"],
            "stock_risk_pts": plan["stock_risk_pts"],
            "option_sl": plan["option_sl"],
            "option_target_1": plan["option_target_1"],
            "suggested_qty": plan["suggested_qty"],
            "time_stop": plan["time_stop"],
        }

        if is_filtered_out:
            filtered_out_results.append(row_item)
        else:
            final_results.append(row_item)

    return {
        "scanned_at_ist": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
        "direction": dir_clean,
        "use_fyers_oi": bool(use_fyers_oi),
        "only_liquid": bool(only_liquid),
        "universe_count": len(universe),
        "nifty_roc_20": round(nifty_roc_20, 2),
        "stage1_passed_count": len(stage1_matches),
        "stage2_candidates_count": len(top_candidates),
        "fyers_live_calls": fyers_calls_made,
        "fyers_cache_hits": fyers_cache_hits,
        "fyers_error": fyers_error,
        "fyers_symbol_errors": fyers_symbol_errors,
        "results": final_results,
        "filtered_out_results": filtered_out_results,
        "near_setups": near_setup_matches,
    }
