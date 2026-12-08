import yfinance as yf
import pandas as pd

def download_market_data(symbol, period, interval):
    df = yf.download(
        symbol,
        period=period,
        interval=interval,
        progress=False,
        auto_adjust=False,
    )

    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    if not df.empty:
        index = pd.DatetimeIndex(pd.to_datetime(df.index, errors="coerce"))
        if index.tz is not None:
            index = index.tz_convert("Asia/Kolkata").tz_localize(None)
        else:
            index = index.tz_localize(None)
        df.index = index
        df.sort_index(inplace=True)

    return df


def get_nifty(period, interval="5m"):
    return download_market_data("^NSEI", period, interval)


def get_banknifty(period, interval="5m"):
    return download_market_data("^NSEBANK", period, interval)


import streamlit as st

@st.cache_data(ttl=10)
def load_indices(period, interval="5m"):

    nifty = get_nifty(period, interval)
    banknifty = get_banknifty(period, interval)

    return nifty, banknifty