import streamlit as st
import pandas as pd
import yfinance as yf
import plotly.graph_objects as go
from fredapi import Fred
from datetime import datetime, timedelta

# --- Page Configuration ---
st.set_page_config(page_title="Strategic Pivot Dashboard", layout="wide")
st.title("⚖️ Strategic Portfolio Monitor: Economist vs. Trader")
st.markdown("Use the **Economist View** to understand the *Risk*, and the **Trader View** to time the *Switch*.")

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
buffer_date = start_date_lookback - timedelta(days=5 * 365 * 2)

# ==============================================================================
# 🏛️ ECONOMIST DATA (Macro, Debt, Jobs)
# ==============================================================================

# 1. Yield Curve (T10Y2Y)
yield_curve = get_fred_data('T10Y2Y', start_date_lookback, api_key)
curr_yield = yield_curve.iloc[-1, 0] if not yield_curve.empty else 0.0

# 2. Sahm Rule (UNRATE)
unrate = get_fred_data('UNRATE', buffer_date, api_key)
if not unrate.empty:
    unrate = unrate.resample('MS').first()
    unrate['UNRATE'] = unrate['UNRATE'].ffill().bfill()
    unrate['3M_Avg'] = unrate['UNRATE'].rolling(window=3).mean()
    unrate['12M_Low'] = unrate['3M_Avg'].rolling(window=12).min()
    unrate['Sahm_Indicator'] = unrate['3M_Avg'] - unrate['12M_Low']
    unrate_chart = unrate[unrate.index >= pd.to_datetime(start_date_lookback)]
    curr_sahm = unrate_chart['Sahm_Indicator'].iloc[-1] if not unrate_chart.empty else 0
else:
    curr_sahm = 0.0
    unrate_chart = pd.DataFrame()

# 3. Refinancing Shock (Corp & Govt)
corp_yield = get_fred_data('BAMLH0A0HYM2EY', buffer_date, api_key)
if not corp_yield.empty:
    corp_yield = corp_yield.resample('D').ffill()
    corp_yield['Refi_Shock'] = corp_yield['BAMLH0A0HYM2EY'] - corp_yield['BAMLH0A0HYM2EY'].shift(1825)
    corp_chart = corp_yield[corp_yield.index >= pd.to_datetime(start_date_lookback)]
    curr_corp_shock = corp_chart['Refi_Shock'].iloc[-1] if not corp_chart.empty else 0
else:
    curr_corp_shock = 0.0
    corp_chart = pd.DataFrame()

# ==============================================================================
# ⚡ TRADER DATA (Liquidity, Momentum, Ratios)
# ==============================================================================

# 1. Net Liquidity (Fed Assets - TGA - Reverse Repo)
# WALCL = Fed Total Assets
# WTREGEN = Treasury General Account
# RRPONTSYD = Reverse Repo
fed_assets = get_fred_data('WALCL', start_date_lookback, api_key)
tga = get_fred_data('WTREGEN', start_date_lookback, api_key)
rrp = get_fred_data('RRPONTSYD', start_date_lookback, api_key)

# Merge and Calculate Liquidity
if not fed_assets.empty and not tga.empty and not rrp.empty:
    liq_df = pd.concat([fed_assets, tga, rrp], axis=1).ffill().dropna()
    # Formula: Assets - TGA - RRP
    liq_df['Net_Liquidity'] = liq_df['WALCL'] - liq_df['WTREGEN'] - liq_df['RRPONTSYD']
    # Convert to Trillions for display
    liq_df['Net_Liquidity_Tril'] = liq_df['Net_Liquidity'] / 1000000
    curr_liq = liq_df['Net_Liquidity_Tril'].iloc[-1]

    # Trend (vs 3 months ago)
    liq_3m_ago = liq_df['Net_Liquidity_Tril'].shift(90).iloc[-1]
    liq_delta = curr_liq - liq_3m_ago
    liq_status = "EXPANDING (BUY)" if liq_delta > 0 else "CONTRACTING (SELL)"
    liq_color = "normal" if liq_delta > 0 else "inverse"
else:
    curr_liq, liq_delta = 0.0, 0.0
    liq_status = "No Data"
    liq_df = pd.DataFrame()

# 2. Market Tickers (Lumber, Gold, SPY)
trader_tickers = ['LBS=F', 'GC=F', 'SPY']
trader_data = get_market_data(trader_tickers, start_date_lookback)

if not trader_data.empty:
    # A. Lumber / Gold Ratio
    # Lumber is "cyclical" (housing), Gold is "defensive" (fear).
    # Falling ratio = Deflation/Recession signal.
    lumber = trader_data['LBS=F'].ffill()
    gold = trader_data['GC=F'].ffill()
    lg_ratio = lumber / gold

    curr_lg = lg_ratio.iloc[-1]
    lg_200 = lg_ratio.rolling(window=200).mean().iloc[-1]
    lg_status = "RISK ON" if curr_lg > lg_200 else "DEFENSIVE"

    # B. 10-Month Moving Average Rule (The "Switch" Signal)
    # Resample SPY to Monthly Close
    spy_monthly = trader_data['SPY'].resample('MS').last()
    spy_10m_ma = spy_monthly.rolling(window=10).mean()

    curr_spy_price = spy_monthly.iloc[-1]
    curr_spy_ma = spy_10m_ma.iloc[-1]

    ma_diff = ((curr_spy_price - curr_spy_ma) / curr_spy_ma) * 100
    ma_signal = "BULLISH TREND" if curr_spy_price > curr_spy_ma else "BEARISH (SWITCH TO CASH)"
    ma_color = "normal" if curr_spy_price > curr_spy_ma else "inverse"
else:
    curr_lg, lg_200, curr_spy_price, curr_spy_ma = 0, 0, 0, 0
    lg_status, ma_signal = "No Data", "No Data"
    lg_ratio, spy_monthly, spy_10m_ma = pd.Series(), pd.Series(), pd.Series()

# ==============================================================================
# 🖥️ DASHBOARD DISPLAY
# ==============================================================================

# Create Two Main Tabs
view_economist, view_trader = st.tabs(["🏛️ The Economist View (Macro)", "⚡ The Trader View (Timing)"])

# --- VIEW 1: ECONOMIST (Existing Indicators) ---
with view_economist:
    st.header("Macroeconomic Health Check")
    st.markdown("These indicators tell you if the *environment* is safe or dangerous.")

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Yield Curve", f"{curr_yield:.2f}%", "Inverted = Danger",
                  delta_color="inverse" if curr_yield < 0 else "normal")
    with col2:
        st.metric("Sahm Rule", f"{curr_sahm:.2f}", "Threshold: 0.50", delta_color="inverse")
    with col3:
        st.metric("Corp Refi Shock", f"{curr_corp_shock:.2f}%", "Refinancing Pain",
                  delta_color="inverse" if curr_corp_shock > 0 else "normal")
    with col4:
        st.metric("Copper Demand", f"Demand Proxy", "Industrial Health")

    st.divider()

    # Economist Charts
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Yield Curve History")
        if not yield_curve.empty:
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=yield_curve.index, y=yield_curve['T10Y2Y'], fill='tozeroy'))
            fig.add_hline(y=0, line_color="red")
            st.plotly_chart(fig, use_container_width=True)
    with c2:
        st.subheader("Refinancing 'Wall of Worry'")
        if not corp_chart.empty:
            fig = go.Figure()
            fig.add_trace(
                go.Scatter(x=corp_chart.index, y=corp_chart['Refi_Shock'], line_color='red', name='Cost Shock'))
            fig.add_hline(y=0, line_color="grey", line_dash="dash")
            st.plotly_chart(fig, use_container_width=True)

# --- VIEW 2: TRADER (New Indicators) ---
with view_trader:
    st.header("Market Timing Signals")
    st.markdown("These indicators tell you when to actually *push the button* to switch portfolios.")

    t_col1, t_col2, t_col3 = st.columns(3)

    with t_col1:
        st.metric("Fed Net Liquidity", f"${curr_liq:.2f} T", liq_status, delta_color=liq_color)
        st.caption("Fuel for the Stock Market (Assets - TGA - RRP)")

    with t_col2:
        st.metric("Lumber / Gold Ratio", f"{curr_lg:.4f}", lg_status,
                  delta_color="normal" if "RISK ON" in lg_status else "inverse")
        st.caption("Construction vs. Safety. Falling = Deflation.")

    with t_col3:
        st.metric("10-Month Trend Rule", f"${curr_spy_price:.0f}", ma_signal, delta_color=ma_color)
        st.caption(f"{ma_diff:.1f}% vs 10-Month Moving Avg")

    st.divider()

    # Trader Charts
    tc1, tc2, tc3 = st.tabs(["💧 Net Liquidity", "🪵 Lumber/Gold", "📈 10-Month Trend"])

    with tc1:
        st.subheader("Fed Net Liquidity (The Fuel)")
        st.markdown(
            "When this line goes UP, stocks usually rally (regardless of the economy). When DOWN, stocks struggle.")
        if not liq_df.empty:
            fig = go.Figure()
            fig.add_trace(
                go.Scatter(x=liq_df.index, y=liq_df['Net_Liquidity_Tril'], line_color='green', name='Net Liquidity'))
            st.plotly_chart(fig, use_container_width=True)

    with tc2:
        st.subheader("Lumber to Gold Ratio")
        st.markdown(
            "A leading indicator for deflation. If Lumber (Housing) crashes while Gold (Fear) rises, this line collapses.")
        if not lg_ratio.empty:
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=lg_ratio.index, y=lg_ratio, name='Lumber/Gold'))
            fig.add_trace(go.Scatter(x=lg_ratio.index, y=lg_ratio.rolling(window=200).mean(), name='Trend',
                                     line=dict(dash='dash')))
            st.plotly_chart(fig, use_container_width=True)

    with tc3:
        st.subheader("The 'Switch' Signal (10-Month MA)")
        st.markdown("The classic rule: **Stay in Stocks if Price > Line. Switch to Cash/Bonds if Price < Line.**")
        if not spy_monthly.empty:
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=spy_monthly.index, y=spy_monthly, name='S&P 500 (Monthly)'))
            fig.add_trace(go.Scatter(x=spy_10m_ma.index, y=spy_10m_ma, name='10-Month MA', line_color='orange'))
            st.plotly_chart(fig, use_container_width=True)

# ==============================================================================
# 📘 EDUCATIONAL GUIDE
# ==============================================================================
st.markdown("---")
st.header("📘 Dashboard User Guide")

with st.expander("🏛️ The Economist's Handbook (Understanding Risk)"):
    st.markdown("""
    The Economist looks at **Lagging Indicators** to understand the "weather."

    1.  **Yield Curve:** Predicts rain 12 months in advance. (Inverted = Storm coming).
    2.  **Sahm Rule:** Tells you if it is raining *right now*. (0.50 = Recession started).
    3.  **Refinancing Shock:** Tells you if the foundation of the house is rotting. (Positive = Debt is becoming unpayable).

    *Use this view to decide HOW MUCH risk you want to take generally.*
    """)

with st.expander("⚡ The Trader's Playbook (Timing the Switch)"):
    st.markdown("""
    The Trader looks at **Leading Indicators** and **Price** to make money.

    1.  **Net Liquidity (The Gas Pedal):** * Even if the economy is bad, if the Fed prints money (Liquidity UP), stocks go UP.
        * **Rule:** Don't short a market with rising liquidity.

    2.  **Lumber / Gold Ratio (The Canary):**
        * Lumber is the most sensitive asset to interest rates. Gold is the ultimate fear asset.
        * **Signal:** If this ratio crashes, the market is sniffing out a deflationary bust *before* the news reports it.

    3.  **10-Month Moving Average (The Eject Button):**
        * This is your final "Switch" signal.
        * **Green:** Price is above the average. Keep your Aggressive Portfolio.
        * **Red:** Price closes below the average. **Switch to Defensive Portfolio immediately.** * *History:* This rule triggered "Sell" before the worst crashes of 2000, 2008, and 2022.
    """)