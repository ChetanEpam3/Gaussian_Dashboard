import os
import pandas as pd
import yfinance as yf

DATA_FOLDER = "Stock_Market_Data"

os.makedirs(DATA_FOLDER, exist_ok=True)


def normalize_datetime_column(df):
    df = df.copy()
    datetime_column = "Datetime" if "Datetime" in df.columns else "Date"
    if datetime_column not in df.columns:
        return df

    parsed = pd.to_datetime(df[datetime_column], errors="coerce")
    if isinstance(parsed.dtype, pd.DatetimeTZDtype):
        parsed = parsed.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    else:
        parsed = parsed.dt.tz_localize(None)

    df[datetime_column] = parsed
    df.rename(columns={datetime_column: "Datetime"}, inplace=True)
    df.drop_duplicates(subset=["Datetime"], keep="last", inplace=True)
    df.sort_values("Datetime", inplace=True)
    return df


SYMBOLS = [
    "^NSEI",
    "^NSEBANK",

    "MARUTI.NS",
    "RELIANCE.NS",
    "APOLLOHOSP.NS",
    "NTPC.NS",
    "HEROMOTOCO.NS",
    "POWERGRID.NS",
    "M&M.NS",
    "ONGC.NS",
    "COALINDIA.NS",
    "BAJAJ-AUTO.NS",
    "BAJAJFINSV.NS",
    "KOTAKBANK.NS",
    "TITAN.NS",
    "EICHERMOT.NS",
    "UPL.NS",
    "NESTLEIND.NS",
    "LT.NS",
    "TMCV.NS",
    "BRITANNIA.NS",
    "BAJFINANCE.NS",
    "HDFCBANK.NS",
    "INDUSINDBK.NS",
    "ASIANPAINT.NS",
    "HINDUNILVR.NS",
    "BHARTIARTL.NS",
    "WIPRO.NS",
    "TCS.NS",
    "ULTRACEMCO.NS",
    "ITC.NS",
    "ADANIENT.NS",
    "SBILIFE.NS",
    "HCLTECH.NS",
    "ADANIPORTS.NS",
    "HDFCLIFE.NS",
    "BPCL.NS",
    "INFY.NS",
    "CIPLA.NS",
    "DRREDDY.NS",
    "TATACONSUM.NS",
    "AXISBANK.NS",
    "SBIN.NS",
    "JSWSTEEL.NS",
    "ICICIBANK.NS",
    "HINDALCO.NS",
    "DIVISLAB.NS",
    "GRASIM.NS",
    "SUNPHARMA.NS",
    "TATASTEEL.NS",
    "TECHM.NS"
]

def update_all_1m_data():

    os.makedirs(DATA_FOLDER, exist_ok=True)

    for symbol in SYMBOLS:

        try:

            print(f"Downloading {symbol}")

            df = yf.download(
                symbol,
                period="7d",
                interval="1m",
                progress=False,
                auto_adjust=False
            )

            if df.empty:
                continue

            if isinstance(df.columns, pd.MultiIndex):
                df.columns = [col[0] for col in df.columns]

            df = df.reset_index()
            df = normalize_datetime_column(df)

            csv_name = (
                symbol
                .replace("^", "")
                .replace(".", "_")
            ) + ".csv"

            csv_path = os.path.join(
                DATA_FOLDER,
                csv_name
            )

            if os.path.exists(csv_path):

                old_df = normalize_datetime_column(pd.read_csv(csv_path))
                df = pd.concat([old_df, df], ignore_index=True)
                df = normalize_datetime_column(df)

            df.to_csv(
                csv_path,
                index=False
            )

            print(f"Saved : {csv_name}")

        except Exception as e:

            print(symbol, e)