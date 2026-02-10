import streamlit as st
import pandas as pd
import yfinance as yf
import plotly.graph_objects as go
from fredapi import Fred
from datetime import datetime, timedelta

# --- Page Configuration ---
st.set_page_config(page_title="Strategic Pivot Dashboard", layout="wide")

# --- Sidebar: API Key Setup ---
with st.sidebar:
    st.header("⚙️ Configuration")
    api_key = st.text_input("Enter FRED API Key:", type="password",
                            help="Paste your 32-character key from fred.stlouisfed.org")
    st.info("No Key? Get one free at: https://fred.stlouisfed.org/docs/api/api_key.html")
    if not api_key:
        st.warning("⚠️ Please enter your API Key to unlock economic data.")
        st.stop()

    # --- Data Fetching Functions ---


@st.cache_data(ttl=3600)
def get_fred_data(series_id, start_date, key):
    try:
        fred = Fred(api_key=key)
        data = fred.get_series(series_id, observation_start=start_date)
        df = pd.DataFrame(data, columns=[series_id])
        df.index.name = 'DATE'
        return df
    except Exception as e:
        st.error(f"Error fetching {series_id}: {e}")
        return pd.DataFrame()


@st.cache_data(ttl=3600)
def get_market_data(tickers, start_date):
    try:
        df = yf.download(tickers, start=start_date, progress=False)['Close']
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        return df
    except Exception as e:
        st.warning(f"Yahoo Fetch Error: {e}")
        return pd.DataFrame()


# --- Main Logic & Calculations ---
start_date_lookback = datetime.today() - timedelta(days=5 * 365)  # 5 Years
buffer_date = start_date_lookback - timedelta(days=5 * 365 * 2)

# 1. ECONOMIST DATA
# Yield Curve
yield_curve = get_fred_data('T10Y2Y', start_date_lookback, api_key)
curr_yield = yield_curve.iloc[-1, 0] if not yield_curve.empty else 0.0

# Sahm Rule
unrate = get_fred_data('UNRATE', buffer_date, api_key)
if not unrate.empty:
    unrate = unrate.resample('MS').first().ffill()
    unrate['3M_Avg'] = unrate['UNRATE'].rolling(window=3).mean()
    unrate['12M_Low'] = unrate['3M_Avg'].rolling(window=12).min()
    unrate['Sahm_Indicator'] = unrate['3M_Avg'] - unrate['12M_Low']
    unrate_chart = unrate[unrate.index >= pd.to_datetime(start_date_lookback)]
    curr_sahm = unrate_chart['Sahm_Indicator'].iloc[-1] if not unrate_chart.empty else 0
else:
    curr_sahm = 0.0
    unrate_chart = pd.DataFrame()

# Refi Shock
corp_yield = get_fred_data('BAMLH0A0HYM2EY', buffer_date, api_key)
if not corp_yield.empty:
    corp_yield = corp_yield.resample('D').ffill()
    corp_yield['Refi_Shock'] = corp_yield['BAMLH0A0HYM2EY'] - corp_yield['BAMLH0A0HYM2EY'].shift(1825)
    corp_chart = corp_yield[corp_yield.index >= pd.to_datetime(start_date_lookback)]
    curr_corp_shock = corp_chart['Refi_Shock'].iloc[-1] if not corp_chart.empty else 0
else:
    curr_corp_shock = 0.0
    corp_chart = pd.DataFrame()

# 2. TRADER DATA
# Net Liquidity
fed_assets = get_fred_data('WALCL', start_date_lookback, api_key)
tga = get_fred_data('WTREGEN', start_date_lookback, api_key)
rrp = get_fred_data('RRPONTSYD', start_date_lookback, api_key)

if not fed_assets.empty and not tga.empty and not rrp.empty:
    liq_df = pd.concat([fed_assets, tga, rrp], axis=1).ffill().dropna()
    liq_df['Net_Liquidity'] = liq_df['WALCL'] - liq_df['WTREGEN'] - liq_df['RRPONTSYD']
    liq_df['Net_Liquidity_Tril'] = liq_df['Net_Liquidity'] / 1000000
    curr_liq = liq_df['Net_Liquidity_Tril'].iloc[-1]
    liq_delta = curr_liq - liq_df['Net_Liquidity_Tril'].shift(90).iloc[-1]
    liq_status = "EXPANDING" if liq_delta > 0 else "CONTRACTING"
else:
    curr_liq, liq_delta = 0.0, 0.0
    liq_status = "No Data"
    liq_df = pd.DataFrame()

# Market Prices
trader_tickers = ['LBS=F', 'GC=F', 'SPY', 'CPER']
trader_data = get_market_data(trader_tickers, start_date_lookback)

if not trader_data.empty:
    # Copper (Economist)
    copper = trader_data['CPER']
    curr_copper = copper.iloc[-1]

    # Lumber/Gold (Trader)
    lg_ratio = trader_data['LBS=F'].ffill() / trader_data['GC=F'].ffill()
    curr_lg = lg_ratio.iloc[-1]
    lg_200 = lg_ratio.rolling(window=200).mean().iloc[-1]

    # 10-Month MA (Trader)
    spy_monthly = trader_data['SPY'].resample('MS').last()
    spy_10m_ma = spy_monthly.rolling(window=10).mean()
    curr_spy_price = spy_monthly.iloc[-1]
    curr_spy_ma = spy_10m_ma.iloc[-1]

    # EXECUTIVE SUMMARY LOGIC
    if curr_spy_price > curr_spy_ma:
        overall_signal = "🟢 BULLISH (RISK ON)"
        main_action = "Maintain Aggressive Portfolio"
    else:
        overall_signal = "🔴 BEARISH (DEFENSIVE)"
        main_action = "Switch to Cash/Bonds"
else:
    curr_copper, curr_lg, lg_200, curr_spy_price, curr_spy_ma = 0, 0, 0, 0, 0
    overall_signal, main_action = "No Data", "No Data"
    lg_ratio, spy_monthly, spy_10m_ma, copper = pd.Series(), pd.Series(), pd.Series(), pd.Series()

# ==============================================================================
# 🖥️ DASHBOARD DISPLAY
# ==============================================================================

# Executive Summary Header
st.title(f"Strategic Pivot Dashboard: {overall_signal}")
st.markdown(f"**Current Action:** {main_action}")
st.markdown("---")

# Main Tabs
view_economist, view_trader = st.tabs(["🏛️ The Economist View (Macro Risk)", "⚡ The Trader View (Timing Signals)"])

# --- VIEW 1: ECONOMIST (Refactored to match Trader View) ---
with view_economist:
    st.header("Macroeconomic Health Check")
    st.markdown("These indicators measure the underlying health of the economy. *Use these to gauge long-term risk.*")

    # Metrics
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("Yield Curve", f"{curr_yield:.2f}%", "Inverted = Warning",
                  delta_color="inverse" if curr_yield < 0 else "normal")
    with c2:
        st.metric("Sahm Rule", f"{curr_sahm:.2f}", "Threshold: 0.50", delta_color="inverse")
    with c3:
        st.metric("Corp Refi Shock", f"{curr_corp_shock:.2f}%", "Refi Pain",
                  delta_color="inverse" if curr_corp_shock > 0 else "normal")
    with c4:
        st.metric("Copper Price", f"${curr_copper:.2f}", "Industrial Demand")

    st.divider()

    # Charts (Now with Tabs!)
    e_tab1, e_tab2, e_tab3, e_tab4 = st.tabs(["📉 Yield Curve", "🚨 Labor (Sahm)", "💳 Debt Shock", "🏭 Real Economy"])

    with e_tab1:
        st.subheader("Yield Curve (10Y - 2Y)")
        st.markdown(
            "**What to watch:** The 'Un-Inversion'. Recessions typically start when this line shoots back up to 0.0 after being negative.")
        if not yield_curve.empty:
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=yield_curve.index, y=yield_curve['T10Y2Y'], fill='tozeroy', name='Spread'))
            fig.add_hline(y=0, line_color="red")
            st.plotly_chart(fig, use_container_width=True)

    with e_tab2:
        st.subheader("Sahm Rule (Unemployment Momentum)")
        st.markdown(
            "**What to watch:** If the purple line crosses the red line (0.50), a recession is mathematically underway.")
        if not unrate_chart.empty:
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=unrate_chart.index, y=unrate_chart['Sahm_Indicator'], line_color='purple'))
            fig.add_hline(y=0.50, line_color="red", line_dash="solid")
            st.plotly_chart(fig, use_container_width=True)

    with e_tab3:
        st.subheader("Corporate Refinancing Shock")
        st.markdown(
            "**What to watch:** A high positive number means companies are rolling cheap debt into expensive debt. This triggers bankruptcies.")
        if not corp_chart.empty:
            fig = go.Figure()
            fig.add_trace(
                go.Scatter(x=corp_chart.index, y=corp_chart['Refi_Shock'], line_color='red', name='Cost Shock'))
            fig.add_hline(y=0, line_color="grey", line_dash="dash")
            st.plotly_chart(fig, use_container_width=True)

    with e_tab4:
        st.subheader("Dr. Copper (Industrial Demand)")
        st.markdown("**What to watch:** Falling copper prices usually signal a global manufacturing slowdown.")
        if not copper.empty:
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=copper.index, y=copper, name='Copper Price'))
            st.plotly_chart(fig, use_container_width=True)

# --- VIEW 2: TRADER (Polished) ---
with view_trader:
    st.header("Market Timing Signals")
    st.markdown("These indicators tell you when to actually *push the button* to switch portfolios.")

    # Metrics
    t1, t2, t3 = st.columns(3)
    with t1:
        st.metric("Net Liquidity", f"${curr_liq:.2f} T", liq_status,
                  delta_color="normal" if "EXPANDING" in liq_status else "inverse")
    with t2:
        st.metric("Lumber/Gold", f"{curr_lg:.4f}", "Deflation Risk",
                  delta_color="normal" if curr_lg > lg_200 else "inverse")
    with t3:
        st.metric("10-Month Trend", f"${curr_spy_price:.0f}", "Switch Signal",
                  delta_color="normal" if curr_spy_price > curr_spy_ma else "inverse")

    st.divider()

    # Charts
    t_tab1, t_tab2, t_tab3 = st.tabs(["💧 Fed Liquidity", "🪵 Sentiment (Lumber/Gold)", "🚦 The Switch (10M MA)"])

    with t_tab1:
        st.subheader("Fed Net Liquidity")
        st.markdown("**Rule:** Don't short a market with rising liquidity (Green line going up).")
        if not liq_df.empty:
            fig = go.Figure()
            fig.add_trace(
                go.Scatter(x=liq_df.index, y=liq_df['Net_Liquidity_Tril'], line_color='green', name='Net Liq'))
            st.plotly_chart(fig, use_container_width=True)

    with t_tab2:
        st.subheader("Lumber / Gold Ratio")
        st.markdown("**Rule:** If this ratio crashes, the market is expecting a deflationary bust.")
        if not pd.Series(lg_ratio).empty:
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=lg_ratio.index, y=lg_ratio, name='Ratio'))
            fig.add_trace(go.Scatter(x=lg_ratio.index, y=lg_ratio.rolling(window=200).mean(), name='200D Trend',
                                     line=dict(dash='dash')))
            st.plotly_chart(fig, use_container_width=True)

    with t_tab3:
        st.subheader("The 'Switch' Signal (10-Month MA)")
        st.markdown("**THE GOLDEN RULE:** Stay Aggressive if Price > Line. Switch to Defensive if Price < Line.")
        if not spy_monthly.empty:
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=spy_monthly.index, y=spy_monthly, name='S&P 500'))
            fig.add_trace(go.Scatter(x=spy_10m_ma.index, y=spy_10m_ma, name='10-Month MA', line_color='orange'))
            st.plotly_chart(fig, use_container_width=True)

# --- EDUCATIONAL FOOTER ---
st.markdown("---")
with st.expander("📘 User Guide: How to Interpret These Signals"):
    st.markdown("""
    ### 1. The Executive Summary (Top of Page)
    * **Green:** The primary trend is UP. You can ignore most "Macro warnings" because momentum is on your side.
    * **Red:** The primary trend is DOWN. Even if the economy looks okay, you should be in "Capital Preservation" mode.

    ### 2. The Economist vs. The Trader
    * **Economist (Left Tab):** Use this to understand *why* things are happening. If the Yield Curve is inverted, you know the *risk* of a crash is high, so you should be mentally prepared.
    * **Trader (Right Tab):** Use this to decide *when* to act. Even if the Yield Curve is scary, if the **10-Month Trend** is up, you keep making money. You only sell when the price crosses the orange line.
    """)