"""
Index F&O Intraday (V4) — Standalone Streamlit UI Module
100% isolated from existing Stock Search tabs and background scanners.
Strict On-Demand Rule:
- NO automatic API call on page load.
- NO auto-polling / auto-refresh loop.
- FYERS API Switch defaults to OFF (Save Tokens).
- Calls FYERS API ONLY when user turns switch ON AND clicks 'Analyze Now'.
"""

from __future__ import annotations

import streamlit as st

from index_fno_engine import analyze_index_fno, INDEX_CONFIG


def _adx_badge_style(adx_val: float) -> tuple[str, str, str]:
    if adx_val >= 25.0:
        return "#10B981", "rgba(16,185,129,0.16)", "STRONG TREND"
    if adx_val >= 18.0:
        return "#38BDF8", "rgba(56,189,248,0.16)", "TRENDING"
    return "#F59E0B", "rgba(245,158,11,0.16)", "WEAK / RANGE"


def _signal_badge_style(signal: str) -> tuple[str, str, str]:
    if signal == "CE BUY":
        return "#10B981", "rgba(16,185,129,0.18)", "🟢 CE BUY"
    if signal == "PE BUY":
        return "#EF4444", "rgba(239,68,68,0.18)", "🔴 PE BUY"
    if signal == "CHOPPY - CASH":
        return "#F59E0B", "rgba(245,158,11,0.18)", "🟡 CHOPPY - CASH"
    return "#94A3B8", "rgba(148,163,184,0.15)", "⚪ NO TRADE"


def render_index_fno_intraday_tab() -> None:
    """Renders the standalone 'Index F&O Intraday (V4)' tab."""
    st.markdown(
        """
        <div style="background: linear-gradient(135deg, rgba(15,23,42,0.95), rgba(30,41,59,0.92));
                    border: 1px solid rgba(56,189,248,0.35); border-radius: 12px;
                    padding: 16px 20px; margin-bottom: 14px;">
            <div style="font-size: 20px; font-weight: 800; color: #F8FAFC;">
                ⚡ Index F&O Intraday (V4)
                <span style="font-size: 11px; font-weight: 700; color: #38BDF8;
                             background: rgba(56,189,248,0.15); padding: 3px 8px;
                             border-radius: 999px; margin-left: 8px;">STRICT ON-DEMAND</span>
            </div>
            <div style="font-size: 12.5px; color: #94A3B8; margin-top: 4px;">
                NIFTY 50, BANKNIFTY, FINNIFTY, MIDCPNIFTY, SENSEX & BANKEX • Last Closed 5m Candle (IST) • 15m Non-Repainting HTF (.shift(1)) • 30s TTL Cache • Zero Auto-Polling
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ------------------------------------------------------------------
    # Top Control Bar
    # ------------------------------------------------------------------
    c_api, c_idx, c_adx = st.columns([1.2, 2.0, 1.1])
    with c_api:
        use_fyers_api = st.toggle(
            "FYERS API Active",
            value=False,
            key="ifno_v4_use_fyers",
            help="ડિફોલ્ટ OFF રહે છે જેથી FYERS API ટોકન બચે. ફક્ત ON કરીને 'Analyze Now' દબાવો ત્યારે જ સિંગલ ઈન્ડેક્સ માટે કોલ થશે.",
        )
        api_label = "🟢 ON (Live Active)" if use_fyers_api else "🛡️ OFF (Save Tokens — yfinance)"
        api_color = "#10B981" if use_fyers_api else "#F59E0B"
        st.markdown(
            f"<div style='font-size:12px; font-weight:700; color:{api_color}; margin-top:-6px;'>{api_label}</div>",
            unsafe_allow_html=True,
        )

    with c_idx:
        idx_display_map = {cfg["display_name"]: key for key, cfg in INDEX_CONFIG.items()}
        idx_choice = st.radio(
            "ઈન્ડેક્સ પસંદ કરો:",
            options=list(idx_display_map.keys()),
            horizontal=True,
            key="ifno_v4_symbol",
        )
        symbol = idx_display_map[idx_choice]

    with c_adx:
        use_adx_filter = st.toggle(
            "ADX Filter (15m ADX ≥ 18)",
            value=False,
            key="ifno_v4_use_adx",
            help="ON હોય તો CE/PE BUY માટે 15m ADX(14) ≥ 18 ફરજિયાત રહેશે. 15m ADX બેજ હંમેશા દેખાશે.",
        )
        adx_state = "ON (≥18 ફરજિયાત)" if use_adx_filter else "OFF (માત્ર માહિતી માટે)"
        st.markdown(
            f"<div style='font-size:12px; color:#94A3B8; margin-top:-6px;'>ADX ફિલ્ટર: <b>{adx_state}</b></div>",
            unsafe_allow_html=True,
        )

    st.markdown("<div style='height:6px;'></div>", unsafe_allow_html=True)

    c_cap, c_risk, c_delta, c_ltp, c_btn = st.columns([1.2, 0.9, 0.9, 1.0, 1.2])
    with c_cap:
        capital = st.number_input(
            "Capital (₹)",
            min_value=1000.0,
            value=100000.0,
            step=10000.0,
            key="ifno_v4_capital",
        )
    with c_risk:
        risk_pct = st.number_input(
            "Risk %",
            min_value=0.1,
            max_value=10.0,
            value=1.0,
            step=0.25,
            key="ifno_v4_risk_pct",
        )
    with c_delta:
        option_delta = st.number_input(
            "Option Delta",
            min_value=0.10,
            max_value=1.00,
            value=0.60,
            step=0.05,
            key="ifno_v4_delta",
        )
    with c_ltp:
        option_ltp = st.number_input(
            "Option LTP (₹)",
            min_value=1.0,
            value=150.0,
            step=5.0,
            key="ifno_v4_opt_ltp",
        )
    with c_btn:
        st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
        analyze_clicked = st.button(
            "⚡ Analyze Now",
            type="primary",
            use_container_width=True,
            key="ifno_v4_analyze_btn",
        )

    # ------------------------------------------------------------------
    # Manual OI Override Panel (usable when FYERS is OFF or to override)
    # ------------------------------------------------------------------
    with st.expander("🧩 Manual OI / PCR Override (મેન્યુઅલ OI/PCR ચેકલિસ્ટ)", expanded=not use_fyers_api):
        m_en, m_pcr, m_ce_chg, m_pe_chg, m_max_ce, m_max_pe = st.columns([1.0, 0.9, 1.1, 1.1, 1.0, 1.0])
        with m_en:
            manual_oi_enabled = st.checkbox(
                "Override વાપરો",
                value=False,
                key="ifno_v4_manual_oi_on",
            )
        with m_pcr:
            manual_pcr = st.number_input("PCR", min_value=0.0, value=1.15, step=0.05, key="ifno_v4_m_pcr")
        with m_ce_chg:
            manual_ce_chg = st.number_input("Call Chg OI", value=100000, step=10000, key="ifno_v4_m_ce_chg")
        with m_pe_chg:
            manual_pe_chg = st.number_input("Put Chg OI", value=150000, step=10000, key="ifno_v4_m_pe_chg")
        with m_max_ce:
            default_ce_strike = int(INDEX_CONFIG[symbol].get("default_ce_strike", 24500))
            manual_max_ce = st.number_input(
                "Max Call OI Strike",
                min_value=0,
                value=default_ce_strike,
                step=int(INDEX_CONFIG[symbol]["strike_step"]),
                key="ifno_v4_m_max_ce",
            )
        with m_max_pe:
            default_pe_strike = int(INDEX_CONFIG[symbol].get("default_pe_strike", 24200))
            manual_max_pe = st.number_input(
                "Max Put OI Strike",
                min_value=0,
                value=default_pe_strike,
                step=int(INDEX_CONFIG[symbol]["strike_step"]),
                key="ifno_v4_m_max_pe",
            )

    manual_oi_override = {
        "enabled": manual_oi_enabled,
        "pcr": manual_pcr,
        "call_chg_oi": manual_ce_chg,
        "put_chg_oi": manual_pe_chg,
        "max_call_oi_strike": manual_max_ce,
        "max_put_oi_strike": manual_max_pe,
    }

    # ------------------------------------------------------------------
    # STRICT ON-DEMAND EXECUTION (NO API CALL ON LOAD!)
    # ------------------------------------------------------------------
    if analyze_clicked:
        with st.spinner(
            f"Analyzing {INDEX_CONFIG[symbol]['display_name']} "
            f"({'FYERS Live API' if use_fyers_api else 'yfinance fallback'})..."
        ):
            try:
                result = analyze_index_fno(
                    symbol=symbol,
                    use_fyers_api=use_fyers_api,
                    use_adx_filter=use_adx_filter,
                    capital=capital,
                    risk_pct=risk_pct,
                    option_delta=option_delta,
                    option_ltp=option_ltp,
                    manual_oi_override=manual_oi_override,
                )
                st.session_state["ifno_v4_last_result"] = result
                st.session_state["ifno_v4_last_error"] = None
            except Exception as ex:
                st.session_state["ifno_v4_last_error"] = str(ex)

    last_error = st.session_state.get("ifno_v4_last_error")
    if last_error:
        st.error(f"❌ Analysis નિષ્ફળ: {last_error}")
        if use_fyers_api:
            st.info(
                "💡 જો FYERS ટોકન/લિમિટ સમસ્યા હોય, તો ઉપર 'FYERS API Active' ને OFF કરીને "
                "yfinance ફોલબેક + Manual OI Override વાપરી શકો છો."
            )

    result = st.session_state.get("ifno_v4_last_result")
    if not result:
        st.info(
            "🛡️ **API ટોકન સુરક્ષા મોડ સક્રિય:** પેજ લોડ થતાં કોઈ પણ API કોલ થયો નથી. "
            "ઉપરના ઈનપુટ ચકાસીને **'⚡ Analyze Now'** બટન દબાવો."
        )
        return

    # ------------------------------------------------------------------
    # Signal Banner + Always-Visible 15m ADX(14) Badge
    # ------------------------------------------------------------------
    metrics = result["metrics"]
    exec_box = result["execution"]
    sig_color, sig_bg, sig_label = _signal_badge_style(result["signal"])
    adx_val = float(metrics["adx_15m"])
    adx_color, adx_bg, adx_label = _adx_badge_style(adx_val)

    cache_note = (
        f"⚡ 30s Cache HIT ({result['cache_age_sec']}s old — 0 API tokens used)"
        if result["cache_hit"]
        else f"🔄 Fresh Fetch ({result['data_source']})"
    )

    st.markdown(
        f"""
        <div style="display:flex; flex-wrap:wrap; gap:14px; align-items:center; justify-content:space-between;
                    background: rgba(15,23,42,0.85); border: 1px solid {sig_color};
                    border-radius: 12px; padding: 14px 18px; margin: 12px 0;">
            <div>
                <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap;">
                    <span style="background:{sig_bg}; color:{sig_color}; border:1px solid {sig_color};
                                 font-size:20px; font-weight:800; padding:6px 14px; border-radius:8px;">
                        {sig_label}
                    </span>
                    <span style="background:{adx_bg}; color:{adx_color}; border:1px solid {adx_color};
                                 font-size:13px; font-weight:800; padding:6px 12px; border-radius:8px;">
                        📊 15m ADX(14): {adx_val:.1f} • {adx_label}
                    </span>
                </div>
                <div style="font-size:12.5px; color:#CBD5E1; margin-top:8px;">
                    {result['signal_reason']}
                </div>
            </div>
            <div style="text-align:right; font-size:12px; color:#94A3B8;">
                <div><b style="color:#F8FAFC;">{result['display_name']}</b> • Last Closed 5m: <b style="color:#38BDF8;">{result['candle_time_ist']}</b></div>
                <div style="margin-top:3px;">{cache_note} • {result['fetched_at_ist']}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ------------------------------------------------------------------
    # Key Indicator Strip
    # ------------------------------------------------------------------
    k1, k2, k3, k4, k5, k6 = st.columns(6)
    k1.metric("Close (5m)", f"{metrics['close']:.2f}")
    k2.metric("ORB High / Low", f"{metrics['orb_high']:.0f} / {metrics['orb_low']:.0f}")
    k3.metric("VWAP", f"{metrics['vwap']:.2f}")
    k4.metric("EMA 9 / 21", f"{metrics['ema9']:.1f} / {metrics['ema21']:.1f}")
    k5.metric("5m RSI / ATR", f"{metrics['rsi5']:.1f} / {metrics['atr5']:.1f}")
    k6.metric("15m RSI / ADX", f"{metrics['rsi_15m']:.1f} / {metrics['adx_15m']:.1f}")

    st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)

    # ------------------------------------------------------------------
    # Left: 5-Step Checklist | Right: Option SL / Target 1 Execution Box
    # ------------------------------------------------------------------
    col_chk, col_exec = st.columns([1.35, 1.0])

    with col_chk:
        st.markdown(f"#### ✅ 5-Step V4 Checklist (`{result['active_side']}` Bias)")
        for item in result["checklist"]:
            passed = bool(item["passed"])
            icon = "✓" if passed else "✗"
            color = "#10B981" if passed else "#EF4444"
            bg = "rgba(16,185,129,0.10)" if passed else "rgba(239,68,68,0.10)"
            st.markdown(
                f"""
                <div style="background:{bg}; border-left:4px solid {color}; border-radius:8px;
                            padding:10px 12px; margin-bottom:8px;">
                    <div style="font-size:13.5px; font-weight:700; color:{color};">
                        {icon} Step {item['step']}: {item['title']}
                    </div>
                    <div style="font-size:12px; color:#CBD5E1; margin-top:3px;">
                        {item['detail']}
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    with col_exec:
        st.markdown("#### 🎯 Option SL / Target 1 Execution Box")
        st.markdown(
            f"""
            <div style="background: rgba(15,23,42,0.92); border: 1px solid rgba(56,189,248,0.4);
                        border-radius: 12px; padding: 14px 16px;">
                <div style="display:flex; justify-content:space-between; margin-bottom:8px;">
                    <span style="color:#94A3B8; font-size:12.5px;">Option Side & LTP</span>
                    <span style="color:#F8FAFC; font-weight:800; font-size:14px;">{exec_box['option_side']} @ ₹{exec_box['option_ltp']:.2f}</span>
                </div>
                <div style="display:flex; justify-content:space-between; margin-bottom:8px;">
                    <span style="color:#94A3B8; font-size:12.5px;">Index SL / Risk (Max {metrics['max_sl_pts']:.0f})</span>
                    <span style="color:#F8FAFC; font-weight:700;">{metrics['index_sl']:.2f} ({exec_box['index_risk_pts']:.2f} pts)</span>
                </div>
                <div style="display:flex; justify-content:space-between; margin-bottom:8px;">
                    <span style="color:#94A3B8; font-size:12.5px;">Delta / Theta Buffer</span>
                    <span style="color:#38BDF8; font-weight:700;">{exec_box['option_delta']:.2f} / ₹{exec_box['theta_buffer']:.1f}</span>
                </div>
                <hr style="border-color: rgba(148,163,184,0.2); margin: 10px 0;"/>
                <div style="display:flex; justify-content:space-between; margin-bottom:10px;">
                    <span style="color:#FCA5A5; font-size:13px; font-weight:700;">🛑 Option SL</span>
                    <span style="color:#EF4444; font-size:17px; font-weight:800;">₹{exec_box['option_sl']:.2f}</span>
                </div>
                <div style="display:flex; justify-content:space-between; margin-bottom:10px;">
                    <span style="color:#6EE7B7; font-size:13px; font-weight:700;">🎯 Option Target 1 (1.5R)</span>
                    <span style="color:#10B981; font-size:17px; font-weight:800;">₹{exec_box['option_target_1']:.2f}</span>
                </div>
                <hr style="border-color: rgba(148,163,184,0.2); margin: 10px 0;"/>
                <div style="display:flex; justify-content:space-between; margin-bottom:6px; font-size:12.5px;">
                    <span style="color:#94A3B8;">Max Risk ({exec_box['risk_pct']:.2f}% of ₹{exec_box['capital']:,.0f})</span>
                    <span style="color:#F8FAFC; font-weight:700;">₹{exec_box['max_risk_rupees']:,.0f}</span>
                </div>
                <div style="display:flex; justify-content:space-between; margin-bottom:8px; font-size:12.5px;">
                    <span style="color:#94A3B8;">Suggested Qty (Lot {exec_box['lot_size']})</span>
                    <span style="color:#38BDF8; font-weight:800;">{exec_box['suggested_qty']} ({exec_box['suggested_lots']} lots)</span>
                </div>
                <div style="background:rgba(56,189,248,0.10); border-radius:8px; padding:8px 10px;
                            font-size:12px; color:#BAE6FD; margin-top:8px;">
                    <b>ટ્રેલિંગ નિયમ:</b> {exec_box['trail_rule']}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
