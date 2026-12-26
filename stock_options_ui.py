"""
Stock Options Swing Scanner (V5) — Standalone Streamlit UI Module
100% isolated from Stock Search and Index F&O Intraday (V4).
Zero automatic API calls on page load. Zero auto-polling.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from stock_options_engine import scan_stock_options_swing, MAX_STAGE2_SYMBOLS


def _fmt_oi_vol(oi, vol) -> str:
    if oi is None or vol is None:
        return "—"
    oi_lakh = oi / 100000.0
    vol_k = vol / 1000.0
    return f"{oi_lakh:.1f}L / {vol_k:.1f}K"


def render_stock_options_swing_tab() -> None:
    """Renders the standalone 'Stock Options Swing (V5)' tab."""
    st.markdown(
        """
        <div style="background: linear-gradient(135deg, rgba(15,23,42,0.95), rgba(30,41,59,0.92));
                    border: 1px solid rgba(16,185,129,0.35); border-radius: 12px;
                    padding: 16px 20px; margin-bottom: 14px;">
            <div style="font-size: 20px; font-weight: 800; color: #F8FAFC;">
                🔥 Stock Options Swing Scanner (V5)
                <span style="font-size: 11px; font-weight: 700; color: #10B981;
                             background: rgba(16,185,129,0.15); padding: 3px 8px;
                             border-radius: 999px; margin-left: 8px;">2-STAGE SMART SCAN</span>
            </div>
            <div style="font-size: 12.5px; color: #94A3B8; margin-top: 4px;">
                Stage 1: Free yfinance Batch Scan (Daily + 1H + RS vs Nifty • 0 FYERS Tokens) •
                Stage 2: FYERS Live Option Chain (Max {MAX_STAGE2_SYMBOLS} Stocks • 5-Min TTL Cache)
            </div>
        </div>
        """.replace("{MAX_STAGE2_SYMBOLS}", str(MAX_STAGE2_SYMBOLS)),
        unsafe_allow_html=True,
    )

    # ------------------------------------------------------------------
    # Control Bar
    # ------------------------------------------------------------------
    c_fyers, c_dir, c_liq = st.columns([1.45, 1.35, 1.1])
    with c_fyers:
        use_fyers_oi = st.toggle(
            "FYERS Live Option Chain",
            value=False,
            key="sos_v5_use_fyers",
            help="ડિફોલ્ટ OFF રહે છે જેથી FYERS API ટોકન બચે. ON કરવાથી ફક્ત Stage 1 પાસ થયેલા ટોપ 10 સ્ટોક્સની જ ઓપ્શન ચેઈન ચેક થશે (5-મિનિટ કેશ સાથે).",
        )
        f_lbl = "🟢 ON (Check Liquidity)" if use_fyers_oi else "🛡️ OFF (Save Tokens)"
        f_col = "#10B981" if use_fyers_oi else "#F59E0B"
        st.markdown(
            f"<div style='font-size:12px; font-weight:700; color:{f_col}; margin-top:-6px;'>{f_lbl}</div>",
            unsafe_allow_html=True,
        )

    with c_dir:
        dir_choice = st.radio(
            "Direction (દિશા):",
            options=["BOTH", "CE BUY", "PE BUY"],
            horizontal=True,
            key="sos_v5_direction",
        )
        direction = "CE" if dir_choice == "CE BUY" else ("PE" if dir_choice == "PE BUY" else "BOTH")

    with c_liq:
        st.markdown("<div style='height:24px;'></div>", unsafe_allow_html=True)
        only_liquid = st.checkbox(
            "Only Liquid F&O Stocks",
            value=True,
            key="sos_v5_only_liquid",
            help="FYERS ON હોય ત્યારે Spread ≤ 0.8%, OI ≥ 5L અને Vol ≥ 1,000 પાસ કરતા સ્ટોક્સ જ બતાવો.",
        )

    st.markdown("<div style='height:6px;'></div>", unsafe_allow_html=True)

    c_cap, c_risk, c_delta, c_btn = st.columns([1.2, 0.9, 0.9, 1.4])
    with c_cap:
        capital = st.number_input(
            "Capital (₹)",
            min_value=1000.0,
            value=100000.0,
            step=10000.0,
            key="sos_v5_capital",
        )
    with c_risk:
        risk_pct = st.number_input(
            "Risk %",
            min_value=0.1,
            max_value=10.0,
            value=1.5,
            step=0.25,
            key="sos_v5_risk_pct",
        )
    with c_delta:
        option_delta = st.number_input(
            "Option Delta",
            min_value=0.10,
            max_value=1.00,
            value=0.58,
            step=0.02,
            key="sos_v5_delta",
        )
    with c_btn:
        st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
        scan_clicked = st.button(
            "🔍 Scan All F&O Stocks",
            type="primary",
            use_container_width=True,
            key="sos_v5_scan_btn",
        )

    # ------------------------------------------------------------------
    # Manual Safety Note (always visible above results)
    # ------------------------------------------------------------------
    st.warning(
        "મેન્યુઅલી ચેક કરો: (1) રિઝલ્ટ ડેટ 5 દિવસ દૂર હોય, (2) F&O Ban લિસ્ટમાં ન હોય, (3) એક્સપાયરીને 4+ દિવસ બાકી હોય."
    )

    # ------------------------------------------------------------------
    # Strict On-Demand Scan Execution
    # ------------------------------------------------------------------
    if scan_clicked:
        with st.spinner(
            "Stage 1: Batch scanning F&O stocks via yfinance (0 FYERS tokens)"
            + (" → Stage 2: Checking FYERS Option Chain liquidity..." if use_fyers_oi else "...")
        ):
            try:
                res = scan_stock_options_swing(
                    direction=direction,
                    use_fyers_oi=use_fyers_oi,
                    only_liquid=only_liquid,
                    capital=capital,
                    risk_pct=risk_pct,
                    option_delta=option_delta,
                )
                st.session_state["sos_v5_last_result"] = res
                st.session_state["sos_v5_last_error"] = None
            except Exception as ex:
                st.session_state["sos_v5_last_error"] = str(ex)

    last_error = st.session_state.get("sos_v5_last_error")
    if last_error:
        st.error(f"❌ Scan નિષ્ફળ: {last_error}")

    scan_res = st.session_state.get("sos_v5_last_result")
    if not scan_res:
        st.info(
            "🛡️ **API ટોકન સુરક્ષા મોડ:** પેજ લોડ થતાં કોઈ પણ API કોલ થયો નથી. "
            "ઉપરના ફિલ્ટર પસંદ કરીને **'🔍 Scan All F&O Stocks'** બટન દબાવો."
        )
        return

    if scan_res.get("fyers_error"):
        st.error(f"⚠️ Stage 2 FYERS Error: {scan_res['fyers_error']}")

    sym_errors = scan_res.get("fyers_symbol_errors") or []
    if sym_errors:
        st.warning(
            "⚠️ કેટલાક સ્ટોક્સ માટે FYERS Option Chain ઉપલબ્ધ નથી (ટેકનિકલ સિગ્નલ અંદાજિત LTP સાથે બતાવ્યા છે): "
            + " | ".join(sym_errors[:5])
        )

    # ------------------------------------------------------------------
    # KPI Summary Strip
    # ------------------------------------------------------------------
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Universe", f"{scan_res['universe_count']}")
    k2.metric("Nifty 20d", f"{scan_res['nifty_roc_20']:+.1f}%")
    k3.metric("5/5 Passed", f"{scan_res['stage1_passed_count']}")
    k4.metric("FYERS Calls", f"{scan_res['fyers_live_calls']}")
    k5.metric("Near (4/5)", f"{len(scan_res.get('near_setups', []))}")

    st.caption(
        f"🕒 Last Scan: {scan_res['scanned_at_ist']} • "
        f"FYERS Option Chain: {'ON (Max 10)' if scan_res['use_fyers_oi'] else 'OFF (Save Tokens)'} • "
        f"Cache Hits: {scan_res.get('fyers_cache_hits', 0)} • "
        f"Estimated LTP (`*`) is shown when FYERS is OFF/Unavailable (~2.5% of Spot)."
    )

    rows = scan_res.get("results", [])
    filtered_rows = scan_res.get("filtered_out_results", [])
    if not rows:
        if filtered_rows:
            st.warning(
                f"⚠️ **{len(filtered_rows)} સ્ટોક** તમામ 5/5 V5 ટેકનિકલ નિયમો પાસ કરે છે, "
                "પરંતુ `'Only Liquid F&O Stocks'` ફિલ્ટરમાં અટક્યા છે. "
                "નીચેનું **Liquidity Filtered** ટેબલ જુઓ (અથવા `'Only Liquid F&O Stocks'` અનચેક કરીને ફરી સ્કેન કરો)."
            )
        else:
            st.info(
                "હાલની બજાર સ્થિતિમાં કોઈ પણ F&O સ્ટોક તમામ 5/5 V5 નિયમો "
                "(અથવા લિક્વિડિટી ફિલ્ટર) પાસ કરતો નથી. "
                "જો FYERS ON હોય તો 'Only Liquid F&O Stocks' અનચેક કરીને ફરી ચકાસી શકો."
            )
    else:
        table_data = []
        for r in rows:
            ltp_suffix = "*" if r.get("option_ltp_estimated") else ""
            spread_str = f"{r['spread_pct']:.2f}% ({r['spread_quality']})" if r.get("spread_pct") is not None else "—"
            iv_str = f"{r['iv_pct']:.1f}% • {r['iv_zone']}" if r.get("iv_pct") else r["iv_zone"]
            table_data.append(
                {
                    "Symbol": r["symbol"],
                    "Direction (CE/PE)": f"🟢 {r['direction']} BUY" if r["direction"] == "CE" else f"🔴 {r['direction']} BUY",
                    "Suggested Strike": r["suggested_strike"],
                    "Spot LTP": f"₹{r['spot_ltp']:.2f}",
                    "D-RSI / RS vs Nifty": f"{r['daily_rsi']:.1f} / {r['rs_vs_nifty']:+.2f}%",
                    "Bid-Ask Spread %": spread_str,
                    "OI / Vol": _fmt_oi_vol(r.get("oi"), r.get("volume")),
                    "IV Zone": iv_str,
                    "Opt SL": f"₹{r['option_sl']:.2f} (LTP ₹{r['option_ltp']:.1f}{ltp_suffix})",
                    "Target 1 (1:2)": f"₹{r['option_target_1']:.2f}",
                    "Time Stop": r["time_stop"],
                }
            )

        df_display = pd.DataFrame(table_data)
        st.dataframe(df_display, use_container_width=True, hide_index=True)

        st.info(
            "💡 **એક્ઝિક્યુશન નિયમ:** Target 1 (1:2 R:R) પર **50% બુક** કરો, "
            "બાકીની પોઝિશનને **1H EMA(20)** પર ટ્રેલ કરો, અને **4 સેશન્સનો Time Stop** રાખો."
        )

    # ------------------------------------------------------------------
    # Filtered-Out by Liquidity Check (5/5 Passed, Failed Spread/OI/Vol)
    # ------------------------------------------------------------------
    if filtered_rows:
        st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)
        with st.expander(
            f"⚠️ 5/5 Passed — Liquidity Filter દ્વારા અલગ કરેલા સ્ટોક્સ ({len(filtered_rows)})",
            expanded=not bool(rows),
        ):
            st.caption(
                "આ સ્ટોક્સ તમામ 5/5 ટેકનિકલ નિયમો પાસ કરે છે, પરંતુ લાઈવ ઓપ્શન ચેઈનમાં "
                "Spread ≤ 0.8%, OI ≥ 5L અને Vol ≥ 1,000 શરત પૂરી થતી નથી (માર્કેટ બંધ હોય ત્યારે પણ Bid/Ask/Vol = 0 હોઈ શકે છે)."
            )
            filt_data = []
            for r in filtered_rows:
                ltp_suffix = "*" if r.get("option_ltp_estimated") else ""
                spread_str = f"{r['spread_pct']:.2f}% ({r['spread_quality']})" if r.get("spread_pct") is not None else "—"
                iv_str = f"{r['iv_pct']:.1f}% • {r['iv_zone']}" if r.get("iv_pct") else r["iv_zone"]
                filt_data.append(
                    {
                        "Symbol": r["symbol"],
                        "Direction (CE/PE)": f"🟢 {r['direction']} BUY" if r["direction"] == "CE" else f"🔴 {r['direction']} BUY",
                        "Suggested Strike": r["suggested_strike"],
                        "Spot LTP": f"₹{r['spot_ltp']:.2f}",
                        "D-RSI / RS vs Nifty": f"{r['daily_rsi']:.1f} / {r['rs_vs_nifty']:+.2f}%",
                        "Bid-Ask Spread %": spread_str,
                        "OI / Vol": _fmt_oi_vol(r.get("oi"), r.get("volume")),
                        "IV Zone": iv_str,
                        "Opt SL": f"₹{r['option_sl']:.2f} (LTP ₹{r['option_ltp']:.1f}{ltp_suffix})",
                        "Target 1 (1:2)": f"₹{r['option_target_1']:.2f}",
                        "Filter Reason": r.get("filter_reason") or "Liquidity check failed",
                    }
                )
            st.dataframe(pd.DataFrame(filt_data), use_container_width=True, hide_index=True)

    # ------------------------------------------------------------------
    # Separate Near-Setup Watchlist (4/5 Passed — Missing 1H Breakout/Breakdown)
    # ------------------------------------------------------------------
    near_rows = scan_res.get("near_setups", [])
    if near_rows:
        st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)
        with st.expander(
            f"👀 Near-Setup Watchlist (4/5 Rules Passed — {len(near_rows)} સ્ટોક્સ • ફક્ત 1H બ્રેકઆઉટ બાકી)",
            expanded=True,
        ):
            st.caption(
                "આ સ્ટોક્સ Daily EMA, Daily RSI, RS vs Nifty અને 1H EMA(20) — ચારેય નિયમ પાસ કરે છે. "
                "ફક્ત **1H 10-candle Breakout/Breakdown** થાય ત્યારે ટ્રિગર થશે. (આના માટે 0 FYERS ટોકન વપરાય છે.)"
            )
            near_table = []
            for r in near_rows:
                trig_lbl = f"≥ ₹{r['trigger_level']:.2f}" if r["direction"] == "CE" else f"≤ ₹{r['trigger_level']:.2f}"
                near_table.append(
                    {
                        "Symbol": r["symbol"],
                        "Bias": f"🟢 {r['direction']}" if r["direction"] == "CE" else f"🔴 {r['direction']}",
                        "Spot LTP": f"₹{r['spot_ltp']:.2f}",
                        "1H Trigger": trig_lbl,
                        "Distance": f"{r['distance_to_trigger_pct']:.2f}%",
                        "D-RSI / RS vs Nifty": f"{r['daily_rsi']:.1f} / {r['rs_vs_nifty']:+.2f}%",
                        "Suggested Strike": f"{r['suggested_strike']} {r['direction']}",
                    }
                )
            st.dataframe(pd.DataFrame(near_table), use_container_width=True, hide_index=True)
