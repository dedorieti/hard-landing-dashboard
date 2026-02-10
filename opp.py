import streamlit as st
import pandas as pd
import yfinance as yf
import plotly.graph_objects as go
from fredapi import Fred
from datetime import datetime, timedelta

# --- Page Configuration ---
st.set_page_config(page_title="Hard Landing Monitor Pro", layout="wide")
st.title("📉 Hard Landing Monitor (Professional Edition)")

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


# --- Main Logic ---
start_date_lookback = datetime.today() - timedelta(days=5 * 365)  # 5 Years
buffer_date = start_date_lookback - timedelta(days=5 * 365 * 2)  # 10 Years for Refi calc

# --- 1. ECONOMIC INDICATORS (FRED) ---

# Yield Curve
yield_curve = get_fred_data('T10Y2Y', start_date_lookback, api_key)
curr_yield = yield_curve.iloc[-1, 0] if not yield_curve.empty else 0.0
yield_status = "INVERTED (WARNING)" if curr_yield < 0 else "NORMAL"
yield_color = "inverse" if curr_yield < 0 else "normal"

# Sahm Rule (Unemployment)
unrate = get_fred_data('UNRATE', buffer_date, api_key)
if not unrate.empty:
    unrate = unrate.resample('MS').first()
    unrate['UNRATE'] = unrate['UNRATE'].ffill().bfill()
    unrate['3M_Avg'] = unrate['UNRATE'].rolling(window=3).mean()
    unrate['12M_Low'] = unrate['3M_Avg'].rolling(window=12).min()
    unrate['Sahm_Indicator'] = unrate['3M_Avg'] - unrate['12M_Low']
    unrate_chart = unrate[unrate.index >= pd.to_datetime(start_date_lookback)]
    curr_sahm = unrate_chart['Sahm_Indicator'].iloc[-1] if not unrate_chart.empty else 0
    curr_unrate = unrate_chart['UNRATE'].iloc[-1] if not unrate_chart.empty else 0
else:
    curr_sahm, curr_unrate = 0.0, 0.0
    unrate_chart = pd.DataFrame()

# --- 2. REFINANCING RISK INDICATORS (FRED) ---

# Corporate Refinancing Shock
corp_yield = get_fred_data('BAMLH0A0HYM2EY', buffer_date, api_key)

if not corp_yield.empty:
    corp_yield = corp_yield.resample('D').ffill()
    corp_yield['5Y_Lag'] = corp_yield['BAMLH0A0HYM2EY'].shift(1825)  # 5 calendar years
    corp_yield['Refi_Shock'] = corp_yield['BAMLH0A0HYM2EY'] - corp_yield['5Y_Lag']
    corp_chart = corp_yield[corp_yield.index >= pd.to_datetime(start_date_lookback)]
    curr_corp_shock = corp_chart['Refi_Shock'].iloc[-1] if not corp_chart.empty else 0
    curr_corp_rate = corp_chart['BAMLH0A0HYM2EY'].iloc[-1] if not corp_chart.empty else 0
else:
    curr_corp_shock, curr_corp_rate = 0.0, 0.0
    corp_chart = pd.DataFrame()

# Government Refinancing Shock
gov_yield = get_fred_data('GS5', buffer_date, api_key)

if not gov_yield.empty:
    gov_yield = gov_yield.resample('MS').ffill()
    gov_yield['5Y_Lag'] = gov_yield['GS5'].shift(60)  # 60 months
    gov_yield['Refi_Shock'] = gov_yield['GS5'] - gov_yield['5Y_Lag']
    gov_chart = gov_yield[gov_yield.index >= pd.to_datetime(start_date_lookback)]
    curr_gov_shock = gov_chart['Refi_Shock'].iloc[-1] if not gov_chart.empty else 0
else:
    curr_gov_shock = 0.0
    gov_chart = pd.DataFrame()

# --- 3. MARKET INDICATORS (YAHOO) ---
market_tickers = ['CPER', '^VIX', 'SPY', 'XLY', 'XLP']
market_data = get_market_data(market_tickers, start_date_lookback)

if not market_data.empty and len(market_data.columns) == 5:
    copper = market_data['CPER']
    curr_copper = copper.iloc[-1]

    vix = market_data['^VIX']
    curr_vix = vix.iloc[-1]
    vix_status = "PANIC" if curr_vix > 30 else "FEAR" if curr_vix > 20 else "CALM"
    vix_color = "inverse" if curr_vix > 20 else "normal"

    spy = market_data['SPY']
    spy_200 = spy.rolling(window=200).mean()
    curr_spy = spy.iloc[-1]
    curr_spy_200 = spy_200.iloc[-1]
    trend_status = "BULLISH" if curr_spy > curr_spy_200 else "BEARISH"
    trend_color = "normal" if curr_spy > curr_spy_200 else "inverse"

    rotation = market_data['XLY'] / market_data['XLP']
    curr_rot = rotation.iloc[-1]
    rot_200 = rotation.rolling(window=200).mean().iloc[-1]
    rot_status = "RISK ON" if curr_rot > rot_200 else "DEFENSIVE"
else:
    curr_vix, curr_spy, curr_rot, curr_copper = 0, 0, 0, 0
    vix_status, trend_status, rot_status = "No Data", "No Data", "No Data"

# --- DASHBOARD LAYOUT ---

st.header("1. Economic Early Warnings")
col1, col2, col3, col4 = st.columns(4)

with col1:
    st.metric("Yield Curve (10Y-2Y)", f"{curr_yield:.2f}%", yield_status, delta_color=yield_color)
with col2:
    st.metric("Sahm Rule", f"{curr_sahm:.2f} pts", "Threshold: 0.50", delta_color="inverse")
with col3:
    st.metric("Unemployment", f"{curr_unrate}%", "Live Rate")
with col4:
    st.metric("Copper Price", f"${curr_copper:.2f}", "Demand Proxy")

st.divider()

st.header("2. Refinancing 'Wall of Worry'")
r_col1, r_col2 = st.columns(2)

with r_col1:
    st.metric("Corporate Refi Shock", f"+{curr_corp_shock:.2f}%", f"Current Rate: {curr_corp_rate:.2f}%",
              delta_color="inverse")
    st.caption("Change in High Yield rate vs 5 years ago. Positive = Danger.")

with r_col2:
    st.metric("Govt Refi Shock", f"+{curr_gov_shock:.2f}%", "5Y Treasury Rollover", delta_color="inverse")
    st.caption("Change in 5Y Treasury Yield vs 5 years ago.")

st.divider()

st.header("3. Market Signals")
m_col1, m_col2, m_col3 = st.columns(3)

with m_col1:
    st.metric("VIX (Fear Gauge)", f"{curr_vix:.2f}", vix_status, delta_color=vix_color)
with m_col2:
    pct_above_ma = ((curr_spy - curr_spy_200) / curr_spy_200) * 100 if curr_spy_200 > 0 else 0
    st.metric("S&P 500 Trend", f"${curr_spy:.0f}", trend_status, delta_color=trend_color)
    st.caption(f"{pct_above_ma:.1f}% vs 200-Day Avg")
with m_col3:
    st.metric("Sector Rotation", f"{curr_rot:.2f}", rot_status)

# --- CHARTS ---
tab1, tab2, tab3, tab4 = st.tabs(["📉 Economy", "💸 Refinancing Shock", "😱 Market Fear", "🛡️ Rotation"])

with tab1:
    col_a, col_b = st.columns(2)
    with col_a:
        st.subheader("Yield Curve")
        if not yield_curve.empty:
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=yield_curve.index, y=yield_curve['T10Y2Y'], fill='tozeroy', name='Spread'))
            fig.add_hline(y=0, line_color="red", line_dash="dash")
            st.plotly_chart(fig, use_container_width=True)
    with col_b:
        st.subheader("Sahm Rule")
        if not unrate_chart.empty:
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=unrate_chart.index, y=unrate_chart['Sahm_Indicator'], line_color='purple'))
            fig.add_hline(y=0.50, line_color="red", line_dash="solid")
            st.plotly_chart(fig, use_container_width=True)

with tab2:
    st.subheader("The Refinancing Wall")
    st.markdown(
        "If these lines are high positive (Green/Red), companies/govts are rolling over cheap debt into expensive debt. This triggers defaults.")
    if not corp_chart.empty:
        fig = go.Figure()
        fig.add_trace(
            go.Scatter(x=corp_chart.index, y=corp_chart['Refi_Shock'], name='Corp Refi Shock', line_color='red'))
        fig.add_trace(
            go.Scatter(x=gov_chart.index, y=gov_chart['Refi_Shock'], name='Govt Refi Shock', line_color='blue'))
        fig.add_hline(y=0, line_color="grey", line_dash="dash", annotation_text="Neutral Rollover")
        st.plotly_chart(fig, use_container_width=True)

with tab3:
    st.subheader("Volatility Index (VIX)")
    if not market_data.empty:
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=vix.index, y=vix, line_color='orange', name='VIX'))
        fig.add_hline(y=30, line_color="red", line_dash="solid")
        st.plotly_chart(fig, use_container_width=True)

with tab4:
    st.subheader("Defensive Rotation (XLY vs XLP)")
    if not market_data.empty:
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=rotation.index, y=rotation, name='Risk Ratio'))
        fig.add_trace(go.Scatter(x=rotation.index, y=rotation.rolling(window=200).mean(), name='200-Day Trend',
                                 line=dict(dash='dash')))
        st.plotly_chart(fig, use_container_width=True)

# --- EDUCATIONAL GUIDE ---
st.markdown("---")
st.header("📘 How to Read This Dashboard")

with st.expander("1. Economic Indicators (The Engine Light)", expanded=False):
    st.markdown("""
    | Indicator | Normal | Warning | Panic | Meaning |
    | :--- | :--- | :--- | :--- | :--- |
    | **Yield Curve** | **+0.5% to +2.0%** | **Negative** | **Fast Rise from Negative** | Inverted means banks stop lending. De-inversion (rising back to 0) signals the recession start. |
    | **Sahm Rule** | **0.00 to 0.30** | **0.30 to 0.49** | **> 0.50** | Momentum of job losses. 0.50 is the historical mathematical trigger for a recession. |
    | **Copper** | **Rising Trend** | **Flat** | **Falling Trend** | "Dr. Copper" predicts global manufacturing. Falling prices = Slowdown. |
    """)

with st.expander("2. Refinancing Risk (The Debt Trap)", expanded=False):
    st.markdown("""
    | Indicator | Safe (-2%) | Neutral (0%) | Danger (+2% or more) | Meaning |
    | :--- | :--- | :--- | :--- | :--- |
    | **Refi Shock** | **"Free Cash"** | **"Painless"** | **"Sticker Shock"** | Measures the **change** in interest rates vs 5 years ago. If positive, companies must pay MORE to renew old loans. This causes bankruptcies. |
    """)

with st.expander("3. Market Signals (The Driver's Fear)", expanded=False):
    st.markdown("""
    | Indicator | Normal | Warning | Panic | Meaning |
    | :--- | :--- | :--- | :--- | :--- |
    | **VIX** | **12 - 19** | **20 - 29** | **> 30** | The cost of insurance (puts). Above 30 usually means a crash is happening. |
    | **S&P 500 Trend** | **Above 200 Avg** | **Testing Line** | **Below 200 Avg** | The 200-Day Moving Average is the line between Bull and Bear markets. |
    | **Sector Rotation** | **Rising** | **Flat** | **Falling** | Ratio of Discretionary (XLY) to Staples (XLP). Falling means investors are fleeing to safety (Walmart/Coke). |
    """)