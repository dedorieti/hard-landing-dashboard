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
        st.stop()  # Stop execution until key is provided


# --- Data Fetching Functions ---

@st.cache_data(ttl=3600)
def get_fred_data(series_id, start_date, key):
    """Fetches official data from Federal Reserve using the API Key."""
    try:
        fred = Fred(api_key=key)
        # Fetch the series
        data = fred.get_series(series_id, observation_start=start_date)
        # Convert to DataFrame
        df = pd.DataFrame(data, columns=[series_id])
        df.index.name = 'DATE'
        return df
    except Exception as e:
        st.error(f"Error fetching {series_id}: {e}")
        return pd.DataFrame()


@st.cache_data(ttl=3600)
def get_market_data(ticker, start_date):
    """Fetches market data from Yahoo Finance."""
    try:
        df = yf.download(ticker, start=start_date, progress=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        return df
    except Exception as e:
        st.warning(f"Yahoo Fetch Error ({ticker}): {e}")
        return pd.DataFrame()


# --- Main Logic ---
start_date_lookback = datetime.today() - timedelta(days=5 * 365)  # 5 Years

# 1. Yield Curve (10Y - 2Y)
# ID: T10Y2Y
yield_curve = get_fred_data('T10Y2Y', start_date_lookback, api_key)

if not yield_curve.empty:
    curr_yield = yield_curve.iloc[-1, 0]
    if curr_yield < 0:
        yield_status = "INVERTED (WARNING)"
        yield_color = "inverse"
    elif 0 <= curr_yield < 0.25:
        yield_status = "DE-INVERTING (DANGER)"
        yield_color = "off"  # Grey/Critical
    else:
        yield_status = "NORMAL"
        yield_color = "normal"
else:
    curr_yield = 0.0
    yield_status = "No Data"
    yield_color = "off"

# 2. Sahm Rule (Unemployment)
# ID: UNRATE

# BUFFER: Fetch 7 years to calculate the 5-year trend correctly
buffer_date = start_date_lookback - timedelta(days=730)
unrate = get_fred_data('UNRATE', buffer_date, api_key)

if not unrate.empty:
    # --- DATA CLEANING (The "Gap Filler") ---
    # Force Monthly Start index and fill gaps
    unrate = unrate.resample('MS').first()
    unrate['UNRATE'] = unrate['UNRATE'].ffill().bfill()

    # --- CALCULATION ---
    # 1. Calculate 3-month moving average
    unrate['3M_Avg'] = unrate['UNRATE'].rolling(window=3).mean()
    # 2. Find the lowest 3-month average in the past 12 months
    unrate['12M_Low'] = unrate['3M_Avg'].rolling(window=12).min()
    # 3. Calculate the indicator (Difference)
    unrate['Sahm_Indicator'] = unrate['3M_Avg'] - unrate['12M_Low']

    # --- FILTERING ---
    # Slice to the user's requested 5-year view
    unrate_chart = unrate[unrate.index >= pd.to_datetime(start_date_lookback)]

    if not unrate_chart.empty:
        curr_sahm = unrate_chart['Sahm_Indicator'].iloc[-1]
        curr_unrate = unrate_chart['UNRATE'].iloc[-1]
    else:
        # Fallback
        curr_sahm = unrate['Sahm_Indicator'].iloc[-1]
        curr_unrate = unrate['UNRATE'].iloc[-1]
else:
    curr_sahm = 0.0
    curr_unrate = 0.0
    unrate_chart = pd.DataFrame()

# 3. Credit Stress (High Yield OAS)
# ID: BAMLH0A0HYM2
credit_spreads = get_fred_data('BAMLH0A0HYM2', start_date_lookback, api_key)

if not credit_spreads.empty:
    curr_spread = credit_spreads.iloc[-1, 0]
else:
    curr_spread = 0.0

# 4. Copper (Market Data)
copper = get_market_data('CPER', start_date_lookback)

if not copper.empty:
    copper['200_SMA'] = copper['Close'].rolling(window=200).mean()
    curr_copper = copper['Close'].iloc[-1]
    copper_trend = "BULLISH" if curr_copper > copper['200_SMA'].iloc[-1] else "BEARISH (SLOWDOWN)"
else:
    curr_copper = 0.0
    copper_trend = "No Data"

# --- Dashboard Layout ---

col1, col2, col3, col4 = st.columns(4)

with col1:
    st.metric("Yield Curve (10Y-2Y)", f"{curr_yield:.2f}%", yield_status,
              delta_color="off" if "DANGER" in yield_status else "normal")

with col2:
    st.metric("Sahm Rule Indicator", f"{curr_sahm:.2f} pts", "Threshold: 0.50", delta_color="inverse")
    st.caption(f"Unemployment: **{curr_unrate}%**")

with col3:
    st.metric("High Yield Spread", f"{curr_spread:.2f}%", f"{curr_spread - 5.0:.2f} vs Danger", delta_color="inverse")

with col4:
    st.metric("Copper Price (CPER)", f"${curr_copper:.2f}", copper_trend)

st.divider()

# Charts & Data Inspectors
tab1, tab2, tab3, tab4 = st.tabs(["📉 Yield Curve", "🚨 Sahm Recession Rule", "🏦 Credit Stress", "🏗️ Real Economy"])

with tab1:
    st.subheader("The 'De-Inversion' Signal")
    st.markdown(
        "Recessions (Grey Bars in history) typically start when this blue line shoots up above 0.00 after being negative.")
    if not yield_curve.empty:
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=yield_curve.index, y=yield_curve['T10Y2Y'], fill='tozeroy', name='10Y-2Y Spread'))
        fig.add_hline(y=0, line_color="red", line_dash="dash")
        st.plotly_chart(fig, use_container_width=True)

        # --- DEBUG EXPANDER ---
        with st.expander("🕵️ View Raw Yield Data"):
            st.dataframe(yield_curve.sort_index(ascending=False))

with tab2:
    st.subheader("The Sahm Rule (Unemployment)")
    st.markdown("If the Purple line crosses the Red dashed line (0.50), a recession is mathematically underway.")
    if not unrate_chart.empty:
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=unrate_chart.index, y=unrate_chart['Sahm_Indicator'], line_color='purple',
                                 name='Sahm Indicator'))
        fig.add_hline(y=0.50, line_color="red", line_dash="solid", annotation_text="Recession Threshold")
        st.plotly_chart(fig, use_container_width=True)

        # --- DEBUG EXPANDER ---
        with st.expander("🕵️ View Raw Unemployment Calculation"):
            st.dataframe(unrate_chart[['UNRATE', '3M_Avg', '12M_Low', 'Sahm_Indicator']].sort_index(ascending=False))
    else:
        st.warning("No data available for chart.")

with tab3:
    st.subheader("Credit Stress (High Yield Spreads)")
    st.markdown("Spikes above 5.0% indicate financial panic.")
    if not credit_spreads.empty:
        fig = go.Figure()
        fig.add_trace(
            go.Scatter(x=credit_spreads.index, y=credit_spreads['BAMLH0A0HYM2'], line_color='orange', name='Spread'))
        fig.add_hline(y=5.0, line_color="red", line_dash="dash")
        st.plotly_chart(fig, use_container_width=True)

        # --- DEBUG EXPANDER ---
        with st.expander("🕵️ View Raw Credit Data"):
            st.dataframe(credit_spreads.sort_index(ascending=False))

with tab4:
    st.subheader("Global Demand (Copper)")
    if not copper.empty:
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=copper.index, y=copper['Close'], name='Copper'))
        fig.add_trace(
            go.Scatter(x=copper.index, y=copper['200_SMA'], name='200-Day Avg', line=dict(dash='dash', color='orange')))
        st.plotly_chart(fig, use_container_width=True)

        # --- DEBUG EXPANDER ---
        with st.expander("🕵️ View Raw Copper Data"):
            st.dataframe(copper.sort_index(ascending=False))