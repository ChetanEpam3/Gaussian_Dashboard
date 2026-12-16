import json
import importlib
import logging
import os
import sqlite3
from contextlib import closing
import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import requests
import uuid
from streamlit.errors import StreamlitSecretNotFoundError
#import pandas_ta as ta
from streamlit_autorefresh import st_autorefresh
from scanner import load_indices
import gaussian as gaussian_module
# Cloud app updates can rerun this script while keeping local modules cached.
if not hasattr(gaussian_module, "mark_signal_skip_candidates"):
    gaussian_module = importlib.reload(gaussian_module)
from gaussian import gaussian_channel
from gaussian import (
    add_confirmed_signals,
    add_stock_confirmed_signals,
    add_5m_breakout_signals,
    mark_signal_skip_candidates,
)
from gaussian import apply_pivot_filter
from candle_patterns import detect_candle_patterns
from market_data_manager import update_all_1m_data


STOCK_LIST = [
    "BANKNIFTY",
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

logger = logging.getLogger(__name__)


def send_windows_notification(message):
    if os.name != "nt":
        return

    try:
        import winsound
        from plyer import notification

        winsound.Beep(1500, 1500)
        winsound.Beep(1500, 1500)
        notification.notify(
            title="🚨 Gaussian Signal",
            message=message,
            app_name="Gaussian Dashboard",
            timeout=10,
        )
    except Exception:
        logger.exception("Unable to send Windows notification")


def save_skipped_signal_notification_setting(enabled):
    database_path = os.getenv(
        "TELEGRAM_STATE_DB",
        os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            ".telegram_worker_state.sqlite3",
        ),
    )
    os.makedirs(os.path.dirname(database_path) or ".", exist_ok=True)
    with closing(sqlite3.connect(database_path, timeout=5)) as connection:
        with connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS app_settings "
                "(setting_key TEXT PRIMARY KEY, setting_value TEXT NOT NULL)"
            )
            connection.execute(
                "INSERT INTO app_settings (setting_key, setting_value) "
                "VALUES ('show_skipped_signal_notifications', ?) "
                "ON CONFLICT(setting_key) DO UPDATE SET "
                "setting_value = excluded.setting_value",
                ("1" if enabled else "0",),
            )


def claim_telegram_signal(signal_key):
    database_path = os.getenv(
        "TELEGRAM_STATE_DB",
        os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            ".telegram_worker_state.sqlite3",
        ),
    )
    os.makedirs(os.path.dirname(database_path) or ".", exist_ok=True)
    with closing(sqlite3.connect(database_path, timeout=5)) as connection:
        with connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS sent_signals ("
                "signal_key TEXT PRIMARY KEY, sent_at TEXT DEFAULT CURRENT_TIMESTAMP)"
            )
            cursor = connection.execute(
                "INSERT OR IGNORE INTO sent_signals (signal_key) VALUES (?)",
                (signal_key,),
            )
            return cursor.rowcount == 1


def release_telegram_signal(signal_key):
    database_path = os.getenv(
        "TELEGRAM_STATE_DB",
        os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            ".telegram_worker_state.sqlite3",
        ),
    )
    with closing(sqlite3.connect(database_path, timeout=5)) as connection:
        with connection:
            connection.execute(
                "DELETE FROM sent_signals WHERE signal_key = ?",
                (signal_key,),
            )


def get_telegram_setting(name):
    value = os.getenv(name, "").strip()
    if value:
        return value

    try:
        return str(st.secrets.get(name, "")).strip()
    except StreamlitSecretNotFoundError:
        return ""


def send_telegram_chart(figure, caption, signal_key):
    bot_token = get_telegram_setting("TELEGRAM_BOT_TOKEN")
    chat_id = get_telegram_setting("TELEGRAM_CHAT_ID")
    if not bot_token or not chat_id:
        return (
            "Configure TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in "
            "PowerShell environment variables or Streamlit secrets."
        )

    try:
        image = figure.to_image(format="png")
    except Exception as error:
        logger.exception("Unable to render Telegram chart image")
        error_details = str(error).strip() or "No additional details were returned."
        return (
            "Unable to render the chart image "
            f"({type(error).__name__}). Details: {error_details}"
        )

    if not claim_telegram_signal(signal_key):
        return None

    try:
        response = requests.post(
            f"https://api.telegram.org/bot{bot_token}/sendPhoto",
            params={"chat_id": chat_id},
            data={"caption": caption},
            files={"photo": ("nifty_signal.png", image, "image/png")},
            timeout=20,
        )
    except requests.RequestException as error:
        release_telegram_signal(signal_key)
        logger.error("Telegram image upload failed: %s", type(error).__name__)
        return "Telegram image upload failed. Check the connection and bot settings."

    try:
        result = response.json()
    except requests.exceptions.JSONDecodeError:
        result = {}

    if not response.ok or not isinstance(result, dict) or not result.get("ok"):
        release_telegram_signal(signal_key)
        description = (
            result.get("description", "No error details were returned.")
            if isinstance(result, dict)
            else "Telegram returned an unreadable error response."
        )
        logger.error(
            "Telegram rejected image upload (HTTP %s): %s",
            response.status_code,
            description,
        )
        return (
            f"Telegram rejected the image upload (HTTP {response.status_code}): "
            f"{description}"
        )

    return None


def get_market_holidays(df):

    all_days = pd.date_range(
        start=df.index.min().date(),
        end=df.index.max().date(),
        freq="D"
    )

    trading_days = set(
        pd.to_datetime(df.index.date)
    )

    holiday_days = [
        d.strftime("%Y-%m-%d")
        for d in all_days
        if (
            d.weekday() < 5
            and pd.Timestamp(d) not in trading_days
        )
    ]

    return holiday_days


def resample_ohlcv(df, interval):
    aggregation = {
        "Open": "first",
        "High": "max",
        "Low": "min",
        "Close": "last",
    }

    if "Volume" in df.columns:
        aggregation["Volume"] = "sum"

    return (
        df.resample(interval, closed="left", label="left")
        .agg(aggregation)
        .dropna(subset=["Open", "High", "Low", "Close"])
    )


def prepare_three_minute_data(df):
    data = resample_ohlcv(df, "3min")
    data = gaussian_channel(data)
    data = detect_candle_patterns(data)

    data["EMA15"] = data["Close"].ewm(
        span=15,
        adjust=False
    ).mean()
    data["EMA66"] = data["Close"].ewm(
        span=66,
        adjust=False
    ).mean()

    return data


def add_five_minute_channel_projection(data, five_minute_data):
    five_minute_curve = (
        five_minute_data[["SMAX", "SMIN"]]
        .resample("3min")
        .interpolate(method="linear")
    )

    data["SMAX_5M"] = (
        five_minute_curve["SMAX"]
        .reindex(data.index)
        .ffill()
    )
    data["SMIN_5M"] = (
        five_minute_curve["SMIN"]
        .reindex(data.index)
        .ffill()
    )

    return data


st.set_page_config(
    page_title="Gaussian Dashboard",
    layout="wide"
)

st.markdown("""
<style>
.block-container{
    padding-top:0rem;
    padding-left:1rem;
    padding-right:1rem;
    padding-bottom:0rem;
}
</style>
""", unsafe_allow_html=True)

if "today_mode" not in st.session_state:
    st.session_state.today_mode = True

if st.session_state.today_mode:

    refresh_count = st_autorefresh(
        interval= 10 * 1000,
        key="refresh"
    )

else:

    refresh_count = st_autorefresh(
        interval=3000 * 1000,
        key="history_refresh"
    )

head1, head2, head3, head4, head5, head6, head7, head8 = st.columns(
    [3, 1.3, 1, 1.5, 1.8, 1.7, 0.9, 1.3],
    vertical_alignment="center",
)

with head1:
    st.markdown(
        f"""
        <div style="
            font-size:22px;
            font-weight:600;
            padding-top:0px;
            white-space:nowrap;
        ">
        📈 Gaussian Index Dashboard |
        🔄 {refresh_count}
        </div>
        """,
        unsafe_allow_html=True
    )

with head2:
    sound_controls_placeholder = st.empty()

with head3:
    show_one_minute_chart = st.checkbox(
        "1 Min Chart",
        value=False,
        key="one_minute_chart_toggle"
    )

with head4:
    show_skipped_signals = st.checkbox(
        "Skipped Signals",
        value=False,
        key="show_skipped_signals",
    )
    save_skipped_signal_notification_setting(show_skipped_signals)

with head5:
    if st.button(
        "📥 Stock Market Data",
        use_container_width=False,
    ):

        with st.spinner(
            "Updating 1 Minute Database..."
        ):

            update_all_1m_data()

        st.success(
            "Database Updated Successfully"
        )

with head6:

    selected_stock = st.selectbox(
        "Stock",
        STOCK_LIST,
        index=0,
        label_visibility="collapsed"
    )


with head7:
    today = st.checkbox(
        "Today",
        value=st.session_state.today_mode,
        key="today_toggle"
    )
    st.session_state.today_mode = today

with head8:
    selected_date = st.date_input(
        "Select Date",
        value=pd.Timestamp.today(),
        label_visibility="collapsed"
    )

def normalize_datetime_index(df):
    df = df.copy()

    if "Datetime" in df.columns:
        df["Datetime"] = pd.to_datetime(df["Datetime"], errors="coerce")
        df.set_index("Datetime", inplace=True)

    index = pd.DatetimeIndex(pd.to_datetime(df.index, errors="coerce"))
    if index.tz is not None:
        index = index.tz_convert("Asia/Kolkata").tz_localize(None)
    else:
        index = index.tz_localize(None)

    df.index = index
    df = df.sort_index()
    df = df[~df.index.duplicated(keep="last")]
    return df


def load_stock_from_folder(stock_symbol):

    file_name = (
        stock_symbol
        .replace("^", "")
        .replace(".", "_")
    ) + ".csv"

    csv_path = os.path.join(
        "Stock_Market_Data",
        file_name
    )

    if not os.path.exists(csv_path):
        return None

    return normalize_datetime_index(pd.read_csv(csv_path))

if st.session_state.today_mode:
    data_period = "5d"
else:
    data_period = "60d"
nifty, banknifty = load_indices(data_period)

selected_stock_df = None

if (
    not st.session_state.today_mode
    and selected_stock != "BANKNIFTY"
):

    selected_stock_df = load_stock_from_folder(
        selected_stock
    )

    if selected_stock_df is None:

        st.error(
            f"{selected_stock} CSV not found"
        )

        st.stop()

if selected_stock_df is not None:

    stock_1m = selected_stock_df.copy()

    stock_5m = (
        stock_1m
        .resample("5min")
        .agg({
            "Open":"first",
            "High":"max",
            "Low":"min",
            "Close":"last",
            "Volume":"sum"
        })
        .dropna()
    )

def load_index_from_folder(symbol):

    file_name = (
        symbol
        .replace("^", "")
        .replace(".", "_")
    ) + ".csv"

    csv_path = os.path.join(
        "Stock_Market_Data",
        file_name
    )

    if not os.path.exists(csv_path):
        return None

    return normalize_datetime_index(pd.read_csv(csv_path))

if st.session_state.today_mode:

    nifty_1m, banknifty_1m = load_indices(
        period="7d",
        interval="1m"
    )

else:

    nifty_1m = load_index_from_folder("^NSEI")
    banknifty_1m = load_index_from_folder("^NSEBANK")

    if nifty_1m is None:
        st.error("NSEI.csv not found")
        st.stop()

    if banknifty_1m is None:
        st.error("NSEBANK.csv not found")
        st.stop()



nifty_1m = normalize_datetime_index(nifty_1m)
banknifty_1m = normalize_datetime_index(banknifty_1m)
nifty = normalize_datetime_index(nifty)
banknifty = normalize_datetime_index(banknifty)
if nifty is None:
    st.error("Nifty download failed")
    st.stop()

if banknifty is None:
    st.error("BankNifty download failed")
    st.stop()

nifty = gaussian_channel(nifty)
banknifty = gaussian_channel(banknifty)
nifty_1m = gaussian_channel(nifty_1m)
banknifty_1m = gaussian_channel(banknifty_1m)
nifty_1m = detect_candle_patterns(nifty_1m)
banknifty_1m = detect_candle_patterns(banknifty_1m)
# 1 Minute EMA
nifty_1m["EMA44"] = (
    nifty_1m["Close"]
    .ewm(span=44, adjust=False)
    .mean()
)
nifty_1m["EMA200"] = (
    nifty_1m["Close"]
    .ewm(span=200, adjust=False)
    .mean()
)

banknifty_1m["EMA44"] = (
    banknifty_1m["Close"]
    .ewm(span=44, adjust=False)
    .mean())
banknifty_1m["EMA200"] = (
    banknifty_1m["Close"]
    .ewm(span=200, adjust=False)
    .mean())

if selected_stock_df is not None:

    stock_5m = gaussian_channel(stock_5m)
    stock_1m = gaussian_channel(stock_1m)
    stock_1m = detect_candle_patterns(stock_1m)

    stock_1m["EMA44"] = (
        stock_1m["Close"]
    .ewm(span=44, adjust=False)
    .mean()
    )

    stock_1m["EMA200"] = (
        stock_1m["Close"]
    .ewm(span=200, adjust=False)
    .mean()
    )

    stock_5m["BUY"] = False
    stock_5m["SELL"] = False

    stock_1m["BUY"] = False
    stock_1m["SELL"] = False

    # ==========================================
    # STOCK : 5m -> 1m
    # ==========================================

    stock_5m_curve = (
        stock_5m[["SMAX", "SMIN"]]
        .resample("1min")
        .interpolate(method="linear")
    )

    stock_1m["SMAX_5M"] = (
        stock_5m_curve["SMAX"]
        .reindex(stock_1m.index)
        .ffill()
    )

    stock_1m["SMIN_5M"] = (
        stock_5m_curve["SMIN"]
        .reindex(stock_1m.index)
        .ffill()
    )

    stock_1m = add_5m_breakout_signals(
        stock_1m
    )


    # ==========================================
    # STOCK : 1m -> 5m
    # ==========================================

    stock_1m_curve = (
        stock_1m[["SMAX", "SMIN"]]
        .resample("5min")
        .last()
    )

    stock_5m["SMAX_1M"] = stock_1m_curve["SMAX"]

    stock_5m["SMIN_1M"] = stock_1m_curve["SMIN"]

    stock_5m[["SMAX_1M","SMIN_1M"]] = (
        stock_5m[["SMAX_1M","SMIN_1M"]]
        .interpolate(method="linear")
    )

# ==========================================
# NIFTY : 5m Channel -> 1m Smooth Projection
# ==========================================

nifty_5m_curve = (
    nifty[["SMAX", "SMIN"]]
    .resample("1min")
    .interpolate(method="linear")
)

nifty_1m["SMAX_5M"] = (
    nifty_5m_curve["SMAX"]
    .reindex(nifty_1m.index)
    .ffill()
)

nifty_1m["SMIN_5M"] = (
    nifty_5m_curve["SMIN"]
    .reindex(nifty_1m.index)
    .ffill()
)

nifty_1m = add_5m_breakout_signals(
    nifty_1m
)



# ==========================================
# NIFTY : 1m Channel -> 5m Smooth Projection
# ==========================================

nifty_1m_curve = (
    nifty_1m[["SMAX", "SMIN"]]
    .resample("5min")
    .last()
)

nifty["SMAX_1M"] = nifty_1m_curve["SMAX"]
nifty["SMIN_1M"] = nifty_1m_curve["SMIN"]

nifty[["SMAX_1M", "SMIN_1M"]] = (
    nifty[["SMAX_1M", "SMIN_1M"]]
    .interpolate(method="linear")
)


# ==========================================
# BANKNIFTY : 5m -> 1m
# ==========================================

bank_5m_curve = (
    banknifty[["SMAX", "SMIN"]]
    .resample("1min")
    .interpolate(method="linear")
)

banknifty_1m["SMAX_5M"] = (
    bank_5m_curve["SMAX"]
    .reindex(banknifty_1m.index)
    .ffill()
)

banknifty_1m["SMIN_5M"] = (
    bank_5m_curve["SMIN"]
    .reindex(banknifty_1m.index)
    .ffill()
)

banknifty_1m = add_5m_breakout_signals(
    banknifty_1m
)


# ==========================================
# BANKNIFTY : 1m -> 5m
# ==========================================

bank_1m_curve = (
    banknifty_1m[["SMAX", "SMIN"]]
    .resample("5min")
    .last()
)

banknifty["SMAX_1M"] = bank_1m_curve["SMAX"]
banknifty["SMIN_1M"] = bank_1m_curve["SMIN"]

banknifty[["SMAX_1M", "SMIN_1M"]] = (
    banknifty[["SMAX_1M", "SMIN_1M"]]
    .interpolate(method="linear")
)

nifty_1m, banknifty_1m = add_confirmed_signals(
    nifty_1m,
    banknifty_1m
)
nifty, banknifty = add_confirmed_signals(
    nifty,
    banknifty
)

if selected_stock_df is not None:

    stock_5m = add_stock_confirmed_signals(
        stock_5m,
        nifty
    )

    stock_1m = add_stock_confirmed_signals(
        stock_1m,
        nifty_1m
    )

nifty_3m = prepare_three_minute_data(nifty_1m)
banknifty_3m = prepare_three_minute_data(banknifty_1m)

nifty_3m = add_five_minute_channel_projection(
    nifty_3m,
    nifty
)
banknifty_3m = add_five_minute_channel_projection(
    banknifty_3m,
    banknifty
)
nifty_3m, banknifty_3m = add_confirmed_signals(
    nifty_3m,
    banknifty_3m
)

if selected_stock_df is not None:
    stock_3m = prepare_three_minute_data(selected_stock_df)
    stock_3m = add_five_minute_channel_projection(
        stock_3m,
        stock_5m
    )
    stock_3m = add_stock_confirmed_signals(
        stock_3m,
        nifty_3m
    )

signal_events = []
current_market_time = pd.Timestamp.now(tz="Asia/Kolkata")
is_last_minute_5m = current_market_time.minute % 5 == 4 and current_market_time.second >= 30
is_last_minute_3m = current_market_time.minute % 3 == 2 and current_market_time.second >= 30


def pivots_for_day(data, signal_date):
    daily = data.resample("D").agg(
        {"High": "max", "Low": "min", "Close": "last"}
    ).dropna()
    previous_days = daily[daily.index.date < signal_date]
    if previous_days.empty:
        return None

    previous = previous_days.iloc[-1]
    high = previous["High"]
    low = previous["Low"]
    close = previous["Close"]
    pivot = (high + low + close) / 3
    return (
        pivot,
        2 * pivot - low,
        2 * pivot - high,
        pivot + high - low,
        pivot - (high - low),
        high + 2 * (pivot - low),
        low - 2 * (high - pivot),
    )


for symbol, timeframe, allowed, signal_data in (
    ("NIFTY", "5M", is_last_minute_5m, nifty),
    ("BANKNIFTY", "5M", is_last_minute_5m, banknifty),
    ("NIFTY", "3M", is_last_minute_3m, nifty_3m),
    ("BANKNIFTY", "3M", is_last_minute_3m, banknifty_3m),
):
    if not allowed or signal_data.empty:
        continue

    if timeframe == "3M":
        signal_date = signal_data.index[-1].date()
        signal_data = signal_data[
            signal_data.index.date == signal_date
        ].copy()
        pivot_source = nifty if symbol == "NIFTY" else banknifty
        signal_data = mark_signal_skip_candidates(
            signal_data,
            pivots_for_day(pivot_source, signal_date),
            interval_minutes=3,
        )

    for direction in ("BUY", "SELL"):
        if bool(signal_data[direction].iloc[-1]):
            is_skipped_signal = False
            if timeframe == "3M":
                is_skipped_signal = bool(
                    signal_data[f"PREVIEW_{direction}"].iloc[-1]
                )
            if is_skipped_signal and not show_skipped_signals:
                continue

            signal = f"{symbol} {timeframe} {direction}"
            signal_events.append({
                "signal": signal,
                "timeframe": timeframe,
                "symbol": symbol,
                "skipped": is_skipped_signal,
                "key": f"{signal}:{signal_data.index[-1].isoformat()}",
            })

if "notified_signal_keys" not in st.session_state:
    st.session_state.notified_signal_keys = set()

for event in signal_events:
    if event["key"] in st.session_state.notified_signal_keys:
        continue

    st.session_state.notified_signal_keys.add(event["key"])
    st.session_state.sound_event_id = uuid.uuid4().hex
    st.toast(f"🔔 {event['signal']}", icon="🚀")
    send_windows_notification(event["signal"])

sound_event_id = st.session_state.get("sound_event_id", "")
sound_event_id_json = json.dumps(sound_event_id)

sound_controls_placeholder.html(
    f"""
    <div class="gaussian-sound-controls" style="
        display:flex;
        align-items:center;
        gap:10px;
        margin:0 0 8px;
    ">
        <button type="button" class="enable-sound" style="
            padding:8px 12px;
            border:0;
            border-radius:6px;
            background:#D32F2F;
            color:#FAFAFA;
            font-weight:600;
            cursor:pointer;
        ">Enable Sound</button>
    </div>
    <script>
    (() => {{
        const root = document.querySelector(".gaussian-sound-controls");
        const enableButton = root.querySelector(".enable-sound");
        const eventId = {sound_event_id_json};
        const enabledKey = "gaussian-dashboard-sound-enabled";
        const playedKey = "gaussian-dashboard-last-sound-event";

        function setSoundEnabled(enabled) {{
            enableButton.style.backgroundColor = enabled ? "#00C853" : "#D32F2F";
            enableButton.style.color = enabled ? "#0E1117" : "#FAFAFA";
            enableButton.setAttribute("aria-pressed", String(enabled));
        }}

        function getAudioContext() {{
            const AudioContextClass = window.AudioContext || window.webkitAudioContext;
            if (!AudioContextClass) {{
                throw new Error("Web Audio is not supported in this browser.");
            }}
            if (!window.__gaussianDashboardAudioContext) {{
                window.__gaussianDashboardAudioContext = new AudioContextClass();
            }}
            return window.__gaussianDashboardAudioContext;
        }}

        function playBeep(context) {{
            const startAt = context.currentTime;
            [880, 660].forEach((frequency, index) => {{
                const start = startAt + index * 0.42;
                const oscillator = context.createOscillator();
                const gain = context.createGain();
                oscillator.type = "sine";
                oscillator.frequency.setValueAtTime(frequency, start);
                gain.gain.setValueAtTime(0.0001, start);
                gain.gain.exponentialRampToValueAtTime(0.18, start + 0.02);
                gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.32);
                oscillator.connect(gain);
                gain.connect(context.destination);
                oscillator.start(start);
                oscillator.stop(start + 0.34);
            }});
        }}

        async function toggleSound() {{
            if (localStorage.getItem(enabledKey) === "true") {{
                localStorage.setItem(enabledKey, "false");
                setSoundEnabled(false);
                return;
            }}

            try {{
                const context = getAudioContext();
                await context.resume();
                if (context.state !== "running") {{
                    throw new Error("The browser did not allow audio playback.");
                }}
                localStorage.setItem(enabledKey, "true");
                if (eventId) {{
                    localStorage.setItem(playedKey, eventId);
                }}
                setSoundEnabled(true);
            }} catch (error) {{
                console.error("Unable to enable dashboard sound", error);
                setSoundEnabled(false);
            }}
        }}

        enableButton.addEventListener("click", toggleSound);

        const soundEnabled = localStorage.getItem(enabledKey) === "true";
        setSoundEnabled(soundEnabled);
        if (soundEnabled) {{
            const context = window.__gaussianDashboardAudioContext;
            if (
                eventId
                && context
                && context.state === "running"
                && localStorage.getItem(playedKey) !== eventId
            ) {{
                playBeep(context);
                localStorage.setItem(playedKey, eventId);
            }}
        }}
    }})();
    </script>
    """,
    unsafe_allow_javascript=True
)


def filter_day_data(df, selected_date):

    selected_date = pd.Timestamp(selected_date).date()

    df = df[df.index.date == selected_date]

    return df


# Full data used for pivots
nifty_full = nifty.copy()
banknifty_full = banknifty.copy()

if (
    not st.session_state.today_mode
    and selected_stock_df is not None
):

    stock_full = stock_5m.copy()

    stock_1m_full = stock_1m.copy()

if st.session_state.today_mode:

    # Today's latest view
    nifty = nifty.tail(75).copy()
    banknifty = banknifty.tail(75).copy()

else:

    nifty = filter_day_data(
        nifty_full,
        selected_date
    )

    if selected_stock_df is None:

        banknifty = filter_day_data(
            banknifty_full,
            selected_date
        )

    else:

        stock_5m = filter_day_data(
            stock_full,
            selected_date
        )

    if len(nifty) > 75:
        nifty = nifty.tail(75)

    if selected_stock_df is None:

        if len(banknifty) > 75:
            banknifty = banknifty.tail(75)

    else:

        if len(stock_5m) > 75:
            stock_5m = stock_5m.tail(75)

# Display chart only last 75 candles
nifty = nifty.tail(75).copy()
if selected_stock_df is None:

    banknifty = banknifty.tail(75).copy()

else:

    stock_5m = stock_5m.tail(75).copy()


def pivot_levels(df, selected_date=None):

    daily = df.resample("D").agg(
        {
            "High": "max",
            "Low": "min",
            "Close": "last"
        }
    ).dropna()

    if len(daily) < 2:
        return None

    if selected_date is None:

        prev = daily.iloc[-2]

    else:

        selected_date = pd.Timestamp(selected_date).date()

        daily_dates = [d.date() for d in daily.index]

        if selected_date not in daily_dates:

            return None

        current_idx = daily_dates.index(selected_date)

        if current_idx <= 0:
            return None

        prev = daily.iloc[current_idx - 1]

    h = prev["High"]
    l = prev["Low"]
    c = prev["Close"]

    pp = (h + l + c) / 3

    r1 = 2 * pp - l
    s1 = 2 * pp - h

    r2 = pp + (h - l)
    s2 = pp - (h - l)

    r3 = h + 2 * (pp - l)
    s3 = l - 2 * (h - pp)

    return pp, r1, r2, r3, s1, s2, s3

def mark_pivot_reversal_candles(
    df,
    all_pivots,
    pivot_distance_pct=0.0005
):

    df["PIVOT_REVERSAL"] = False

    bullish_1 = [
        "HAMMER",
        "INVERTED_HAMMER",
        "DRAGONFLY_DOJI"
    ]

    bearish_1 = [
        "SHOOTING_STAR",
        "HANGING_MAN",
        "GRAVESTONE_DOJI"
    ]

    bullish_2 = [
        "BULLISH_ENGULFING",
        "BULLISH_HARAMI",
        "PIERCING",
        "HOMING_PIGEON"
    ]

    bearish_2 = [
        "DARK_CLOUD",
        "BEARISH_HARAMI",
        "COUNTER_ATTACK"
    ]

    bullish_3 = [
        "MORNING_STAR",
        "MORNING_DOJI_STAR",
        "THREE_WHITE_SOLDIERS",
        "THREE_INSIDE",
        "THREE_OUTSIDE"
    ]

    bearish_3 = [
        "EVENING_STAR",
        "EVENING_DOJI_STAR",
        "THREE_BLACK_CROWS"
    ]

    for i in range(len(df)):

        #pattern = ""
        pattern = str(
            df.iloc[i]["PATTERN_NAME"]
        ).strip()

        current_low = df.iloc[i]["Low"]
        current_high = df.iloc[i]["High"]

        if pattern == "":

            body = abs(
                df.iloc[i]["Close"]
                - df.iloc[i]["Open"]
            )

            lower_wick = (
                min(
                    df.iloc[i]["Open"],
                    df.iloc[i]["Close"]
                )
                - df.iloc[i]["Low"]
            )

            upper_wick = (
                df.iloc[i]["High"]
                - max(
                    df.iloc[i]["Open"],
                    df.iloc[i]["Close"]
                )
            )

            for pivot in all_pivots:

                low_near = (
                    abs(current_low - pivot) / pivot
                ) <= pivot_distance_pct

                high_near = (
                    abs(current_high - pivot) / pivot
                ) <= pivot_distance_pct

                pivot_between_buy = (
                    current_low <= pivot <= df.iloc[i]["Close"]
                )

                pivot_between_sell = (
                    df.iloc[i]["Close"] <= pivot <= current_high
                )

                buy_level_valid = (
                    low_near
                    or pivot_between_buy
                )

                sell_level_valid = (
                    high_near
                    or pivot_between_sell
                )

                # BUY REVERSAL
                if (
                    buy_level_valid
                    and body > 0
                    and lower_wick >= body * 0.75
                ):
                    df.iloc[
                        i,
                        df.columns.get_loc(
                            "PIVOT_REVERSAL"
                        )
                    ] = True
                    break

                # SELL REVERSAL
                if (
                    sell_level_valid
                    and body > 0
                    and upper_wick >= body * 0.75
                ):
                    df.iloc[
                        i,
                        df.columns.get_loc(
                            "PIVOT_REVERSAL"
                        )
                    ] = True
                    break

            continue

        current_low = df.iloc[i]["Low"]
        current_high = df.iloc[i]["High"]

        for pivot in all_pivots:

            current_low_near = (
                abs(current_low - pivot) / pivot
            ) <= pivot_distance_pct

            current_high_near = (
                abs(current_high - pivot) / pivot
            ) <= pivot_distance_pct

            # =================================
            # 1 Candle Bullish
            # =================================

            if (
                pattern in bullish_1
                and current_low_near
            ):
                df.iloc[i, df.columns.get_loc(
                    "PIVOT_REVERSAL"
                )] = True
                break

            # =================================
            # 1 Candle Bearish
            # =================================

            if (
                pattern in bearish_1
                and current_high_near
            ):
                df.iloc[i, df.columns.get_loc(
                    "PIVOT_REVERSAL"
                )] = True
                break

            # =================================
            # 2 Candle Bullish
            # Both candle LOW near pivot
            # =================================

            if (
                pattern in bullish_2
                and i >= 1
            ):

                prev_low = df.iloc[i - 1]["Low"]

                prev_low_near = (
                    abs(prev_low - pivot) / pivot
                ) <= pivot_distance_pct

                if (
                    current_low_near
                    and prev_low_near
                ):
                    df.iloc[i, df.columns.get_loc(
                        "PIVOT_REVERSAL"
                    )] = True
                    break

            # =================================
            # 2 Candle Bearish
            # Both candle HIGH near pivot
            # =================================

            if (
                pattern in bearish_2
                and i >= 1
            ):

                prev_high = df.iloc[i - 1]["High"]

                prev_high_near = (
                    abs(prev_high - pivot) / pivot
                ) <= pivot_distance_pct

                if (
                    current_high_near
                    and prev_high_near
                ):
                    df.iloc[i, df.columns.get_loc(
                        "PIVOT_REVERSAL"
                    )] = True
                    break

            # =================================
            # 3 Candle Bullish
            # All 3 LOW near pivot
            # =================================

            if (
                pattern in bullish_3
                and i >= 2
            ):

                prev1_low = df.iloc[i - 1]["Low"]
                prev2_low = df.iloc[i - 2]["Low"]

                prev1_low_near = (
                    abs(prev1_low - pivot) / pivot
                ) <= pivot_distance_pct

                prev2_low_near = (
                    abs(prev2_low - pivot) / pivot
                ) <= pivot_distance_pct

                if (
                    current_low_near
                    and prev1_low_near
                    and prev2_low_near
                ):
                    df.iloc[i, df.columns.get_loc(
                        "PIVOT_REVERSAL"
                    )] = True
                    break

            # =================================
            # 3 Candle Bearish
            # All 3 HIGH near pivot
            # =================================

            if (
                pattern in bearish_3
                and i >= 2
            ):

                prev1_high = df.iloc[i - 1]["High"]
                prev2_high = df.iloc[i - 2]["High"]

                prev1_high_near = (
                    abs(prev1_high - pivot) / pivot
                ) <= pivot_distance_pct

                prev2_high_near = (
                    abs(prev2_high - pivot) / pivot
                ) <= pivot_distance_pct

                if (
                    current_high_near
                    and prev1_high_near
                    and prev2_high_near
                ):
                    df.iloc[i, df.columns.get_loc(
                        "PIVOT_REVERSAL"
                    )] = True
                    break

    return df

def mark_gaussian_reversal_candles(
    df,
    distance_pct=0.0005
):

    df["GAUSSIAN_REVERSAL"] = False

    bullish_1 = [
        "HAMMER",
        "INVERTED_HAMMER",
        "DRAGONFLY_DOJI"
    ]

    bearish_1 = [
        "SHOOTING_STAR",
        "HANGING_MAN",
        "GRAVESTONE_DOJI"
    ]

    bullish_2 = [
        "BULLISH_ENGULFING",
        "BULLISH_HARAMI",
        "PIERCING",
        "HOMING_PIGEON"
    ]

    bearish_2 = [
        "DARK_CLOUD",
        "BEARISH_HARAMI",
        "COUNTER_ATTACK"
    ]

    bullish_3 = [
        "MORNING_STAR",
        "MORNING_DOJI_STAR",
        "THREE_WHITE_SOLDIERS",
        "THREE_INSIDE",
        "THREE_OUTSIDE"
    ]

    bearish_3 = [
        "EVENING_STAR",
        "EVENING_DOJI_STAR",
        "THREE_BLACK_CROWS"
    ]

    for i in range(len(df)):

        #pattern = ""
        pattern = str(
            df.iloc[i]["PATTERN_NAME"]
        ).strip()

        if (
            "PIVOT_REVERSAL" in df.columns
            and df.iloc[i]["PIVOT_REVERSAL"]
        ):
            continue

        current_low = df.iloc[i]["Low"]
        current_high = df.iloc[i]["High"]

        smax = df.iloc[i]["SMAX_5M"]
        smin = df.iloc[i]["SMIN_5M"]

        current_low_near = (
            abs(current_low - smin) / smin
        ) <= distance_pct

        current_high_near = (
            abs(current_high - smax) / smax
        ) <= distance_pct

        smin_between_buy = (
            current_low <= smin <= df.iloc[i]["Close"]
        )

        smax_between_sell = (
            df.iloc[i]["Close"] <= smax <= current_high
        )

        buy_level_valid = (
            current_low_near
            or smin_between_buy
        )

        sell_level_valid = (
            current_high_near
            or smax_between_sell
        )

        if pattern == "":

            body = abs(
                df.iloc[i]["Close"]
                - df.iloc[i]["Open"]
            )

            lower_wick = (
                min(
                    df.iloc[i]["Open"],
                    df.iloc[i]["Close"]
                )
                - df.iloc[i]["Low"]
            )

            upper_wick = (
                df.iloc[i]["High"]
                - max(
                    df.iloc[i]["Open"],
                    df.iloc[i]["Close"]
                )
            )

            if (
                buy_level_valid
                and body > 0
                and lower_wick >= body * 0.75
            ):
                df.iloc[
                    i,
                    df.columns.get_loc(
                        "GAUSSIAN_REVERSAL"
                    )
                ] = True
                continue

            if (
                sell_level_valid
                and body > 0
                and upper_wick >= body * 0.75
            ):
                df.iloc[
                    i,
                    df.columns.get_loc(
                        "GAUSSIAN_REVERSAL"
                    )
                ] = True
                continue

        # 1 Candle Bullish
        if (
            pattern in bullish_1
            and current_low_near
        ):
            df.iloc[
                i,
                df.columns.get_loc(
                    "GAUSSIAN_REVERSAL"
                )
            ] = True
            continue

        # 1 Candle Bearish
        if (
            pattern in bearish_1
            and current_high_near
        ):
            df.iloc[
                i,
                df.columns.get_loc(
                    "GAUSSIAN_REVERSAL"
                )
            ] = True
            continue

        # 2 Candle Bullish
        if (
            pattern in bullish_2
            and i >= 1
        ):

            prev_low = df.iloc[i - 1]["Low"]

            prev_low_near = (
                abs(prev_low - smin) / smin
            ) <= distance_pct

            if (
                current_low_near
                and prev_low_near
            ):
                df.iloc[
                    i,
                    df.columns.get_loc(
                        "GAUSSIAN_REVERSAL"
                    )
                ] = True
                continue

        # 2 Candle Bearish
        if (
            pattern in bearish_2
            and i >= 1
        ):

            prev_high = df.iloc[i - 1]["High"]

            prev_high_near = (
                abs(prev_high - smax) / smax
            ) <= distance_pct

            if (
                current_high_near
                and prev_high_near
            ):
                df.iloc[
                    i,
                    df.columns.get_loc(
                        "GAUSSIAN_REVERSAL"
                    )
                ] = True
                continue

        # 3 Candle Bullish
        if (
            pattern in bullish_3
            and i >= 2
        ):

            prev1_low = df.iloc[i - 1]["Low"]
            prev2_low = df.iloc[i - 2]["Low"]

            prev1_low_near = (
                abs(prev1_low - smin) / smin
            ) <= distance_pct

            prev2_low_near = (
                abs(prev2_low - smin) / smin
            ) <= distance_pct

            if (
                current_low_near
                and prev1_low_near
                and prev2_low_near
            ):
                df.iloc[
                    i,
                    df.columns.get_loc(
                        "GAUSSIAN_REVERSAL"
                    )
                ] = True
                continue

        # 3 Candle Bearish
        if (
            pattern in bearish_3
            and i >= 2
        ):

            prev1_high = df.iloc[i - 1]["High"]
            prev2_high = df.iloc[i - 2]["High"]

            prev1_high_near = (
                abs(prev1_high - smax) / smax
            ) <= distance_pct

            prev2_high_near = (
                abs(prev2_high - smax) / smax
            ) <= distance_pct

            if (
                current_high_near
                and prev1_high_near
                and prev2_high_near
            ):
                df.iloc[
                    i,
                    df.columns.get_loc(
                        "GAUSSIAN_REVERSAL"
                    )
                ] = True

    return df

PIVOT_COLORS = {
    "PP": "yellow",
    "R1": "red",
    "R2": "darkred",
    "R3": "darkred",
    "S1": "green",
    "S2": "darkgreen",
    "S3": "darkgreen",
}

GAUSSIAN_LINES = [
    ("GMA", "blue", None, None, "Gaussian"),
    ("SMAX", "purple", None, None),
    ("SMIN", "purple", None, None),
]

INTRADAY_BASE_LINES = [
    ("GMA", "blue", None, None),
    ("SMAX", "purple", None, None),
    ("SMIN", "purple", None, None),
    ("SMAX_5M", "white", 2, "dot"),
    ("SMIN_5M", "white", 2, "dot"),
]

INTRADAY_LINES = INTRADAY_BASE_LINES + [
    ("EMA44", "orange", 4, None, "EMA 44"),
    ("EMA200", "cyan", 4, None, "EMA 200"),
]

THREE_MINUTE_LINES = INTRADAY_BASE_LINES + [
    ("EMA15", "orange", 4, None, "EMA 15"),
    ("EMA66", "cyan", 4, None, "EMA 66"),
]


def chart_pivots(pivot_source):
    if st.session_state.today_mode:
        return pivot_levels(pivot_source)
    return pivot_levels(pivot_source, selected_date)


def add_price_candles(fig, data, color="#00C853", opposite_color="#FF1744",
                      width=1.5, showlegend=True, name=None):
    fig.add_trace(go.Candlestick(
        x=data.index,
        open=data["Open"],
        high=data["High"],
        low=data["Low"],
        close=data["Close"],
        name=name,
        increasing=dict(line=dict(color=color, width=width), fillcolor=color),
        decreasing=dict(line=dict(color=opposite_color, width=width), fillcolor=opposite_color),
        showlegend=showlegend,
    ))


def add_chart_lines(fig, data, line_specs, show_column_names=False):
    for spec in line_specs:
        column, color, width, dash = spec[:4]
        name = spec[4] if len(spec) > 4 else None
        if show_column_names:
            name = column
        line = {"color": color}
        if width is not None:
            line["width"] = width
        if dash is not None:
            line["dash"] = dash
        fig.add_trace(go.Scatter(
            x=data.index,
            y=data[column],
            name=name,
            line=line,
        ))


def add_pivot_levels(fig, data, pivots, zero_range_fallback=False):
    if pivots is None:
        return

    chart_high = data["High"].max()
    chart_low = data["Low"].min()
    buffer = (chart_high - chart_low) * 0.10
    if zero_range_fallback and buffer == 0:
        buffer = abs(chart_high) * 0.001
    for level, name in zip(pivots, PIVOT_COLORS):
        if chart_low - buffer <= level <= chart_high + buffer:
            fig.add_hline(
                y=level,
                line_color=PIVOT_COLORS[name],
                opacity=0.8,
                annotation_text=name,
                annotation_position="right",
            )


def add_signal_markers(fig, data, show_names=True, show_skipped_signals=False):
    preview_buy = data.get("PREVIEW_BUY", pd.Series(False, index=data.index))
    preview_sell = data.get("PREVIEW_SELL", pd.Series(False, index=data.index))
    ema66_preview_buy = data.get(
        "EMA66_PREVIEW_BUY", pd.Series(False, index=data.index)
    )
    ema66_preview_sell = data.get(
        "EMA66_PREVIEW_SELL", pd.Series(False, index=data.index)
    )
    confirmed_buy = data.get("CONFIRMED_BUY", pd.Series(False, index=data.index))
    confirmed_sell = data.get("CONFIRMED_SELL", pd.Series(False, index=data.index))
    buy_mask = data["BUY"] & ~confirmed_buy
    sell_mask = data["SELL"] & ~confirmed_sell
    if not show_skipped_signals:
        buy_mask &= ~preview_buy
        sell_mask &= ~preview_sell
    buy_data = data[buy_mask]
    sell_data = data[sell_mask]
    fig.add_trace(go.Scatter(
        x=buy_data.index,
        y=buy_data["Low"] * 0.999,
        mode="markers",
        marker=dict(
            color=[
                "green" if confirmed_buy.loc[index]
                else "#2196F3" if ema66_preview_buy.loc[index]
                else "deeppink" if preview_buy.loc[index]
                else "green"
                for index in buy_data.index
            ],
            size=16,
            symbol="triangle-up",
        ),
        name="BUY" if show_names else None,
    ))
    fig.add_trace(go.Scatter(
        x=sell_data.index,
        y=sell_data["High"] * 1.001,
        mode="markers",
        marker=dict(
            color=[
                "red" if confirmed_sell.loc[index]
                else "#2196F3" if ema66_preview_sell.loc[index]
                else "deeppink" if preview_sell.loc[index]
                else "red"
                for index in sell_data.index
            ],
            size=16,
            symbol="triangle-down",
        ),
        name="SELL" if show_names else None,
    ))
    for direction, confirmed, price_column, symbol, color in (
        ("BUY", confirmed_buy, "Low", "triangle-up", "#00C853"),
        ("SELL", confirmed_sell, "High", "triangle-down", "#FF1744"),
    ):
        confirmed_data = data[confirmed]
        if confirmed_data.empty:
            continue
        marker_y = (
            confirmed_data[price_column] * 0.999
            if direction == "BUY"
            else confirmed_data[price_column] * 1.001
        )
        fig.add_trace(go.Scatter(
            x=confirmed_data.index,
            y=marker_y,
            mode="markers",
            marker=dict(
                color=color,
                size=16,
                symbol=symbol,
            ),
            text=[direction] * len(confirmed_data),
            textposition="bottom center" if direction == "BUY" else "top center",
            textfont=dict(color="white", size=12),
            name=f"Confirmed {direction}",
        ))


def add_reversal_candles(fig, data):
    for column, color in (
        ("PIVOT_REVERSAL", "yellow"),
        ("GAUSSIAN_REVERSAL", "deeppink"),
    ):
        pattern_data = data[data[column]]
        if pattern_data.empty:
            continue
        add_price_candles(
            fig,
            pattern_data,
            color=color,
            opposite_color=color,
            width=3,
            showlegend=False,
        )


def build_five_minute_chart(data, pivot_source):
    chart_data = data.copy()
    fig = go.Figure()
    add_price_candles(fig, chart_data, name="Price")
    add_chart_lines(fig, chart_data, GAUSSIAN_LINES)
    fig.update_yaxes(visible=False)

    pivots = chart_pivots(pivot_source)
    if pivots is not None:
        chart_data = apply_pivot_filter(
            chart_data,
            all_pivots=list(pivots),
            pivot_distance_pct=0.002,
            wait_candles=4,
        )

    add_signal_markers(fig, chart_data, show_names=True)
    add_pivot_levels(fig, chart_data, pivots)
    fig.update_layout(
        showlegend=False,
        height=500,
        bargap=0,
        margin=dict(l=2, r=2, t=1, b=10),
        xaxis_rangeslider_visible=False,
    )
    holiday_days = get_market_holidays(chart_data)
    fig.update_xaxes(
        rangebreaks=[
            dict(bounds=["sat", "mon"]),
            dict(values=holiday_days),
            dict(bounds=[15.5, 9.25], pattern="hour"),
        ],
        showgrid=False,
        tickformat="%H:%M",
    )
    return fig


def build_intraday_chart(data, pivot_source, show_column_names=False,
                         zero_range_pivot_fallback=False,
                         line_specs=INTRADAY_LINES,
                         signal_interval_minutes=1,
                         show_skipped_signals=False):
    chart_data = data.copy()
    fig = go.Figure()
    add_price_candles(fig, chart_data)
    add_chart_lines(
        fig,
        chart_data,
        line_specs,
        show_column_names=show_column_names,
    )

    pivots = chart_pivots(pivot_source)
    if pivots is not None:
        pivot_values = list(pivots)
        chart_data = mark_pivot_reversal_candles(
            chart_data,
            pivot_values,
            pivot_distance_pct=0.0005,
        )
        chart_data = mark_gaussian_reversal_candles(
            chart_data,
            distance_pct=0.0002,
        )
        add_reversal_candles(fig, chart_data)
    else:
        pivot_values = []

    add_pivot_levels(
        fig,
        chart_data,
        pivots,
        zero_range_fallback=zero_range_pivot_fallback,
    )
    chart_data = mark_signal_skip_candidates(
        chart_data,
        pivot_values,
        interval_minutes=signal_interval_minutes,
    )
    add_signal_markers(
        fig,
        chart_data,
        show_names=False,
        show_skipped_signals=show_skipped_signals,
    )

    chart_high = chart_data["High"].max()
    chart_low = chart_data["Low"].min()
    buffer = (chart_high - chart_low) * 0.10
    if buffer == 0:
        buffer = abs(chart_high) * 0.001

    start_x = (
        chart_data.index[-60]
        if len(chart_data) > 60
        else chart_data.index[0]
    )
    end_x = chart_data.index[-1] + pd.Timedelta(minutes=10)
    fig.update_layout(
        showlegend=False,
        height=750,
        bargap=0,
        margin=dict(l=2, r=2, t=1, b=5),
        xaxis_rangeslider_visible=True,
    )
    fig.update_xaxes(range=[start_x, end_x])
    fig.update_yaxes(range=[chart_low - buffer, chart_high + buffer])
    return fig


if nifty.empty:

    st.warning(
        f"No NIFTY data available for {selected_date}"
    )
    st.stop()

nifty = nifty.tail(75).copy()
nifty_fig = build_five_minute_chart(nifty, nifty_full)

banknifty = banknifty.tail(75).copy()

if (
    not st.session_state.today_mode
    and selected_stock_df is not None
):
    banknifty = stock_5m.copy()

bank_pivot_source = (
    stock_full
    if selected_stock_df is not None
    else banknifty_full
)
bank_fig = build_five_minute_chart(banknifty, bank_pivot_source)

col3, col4 = st.columns(2)

with col3:
    st.markdown(f"""
    <h2 style="
        margin-bottom:-10px;
        margin-top:0px;
        text-align:center;
    ">
    NIFTY {"1 MIN" if show_one_minute_chart else "3 MIN"}
    </h2>
    """, unsafe_allow_html=True)
    nifty_chart_slot = st.empty()

with col4:
    bank_minute_title = (
        f"BANKNIFTY {'1 MIN' if show_one_minute_chart else '3 MIN'}"
        if selected_stock_df is None
        else f"{selected_stock} {'1 MIN' if show_one_minute_chart else '3 MIN'}"
    )
    st.markdown(f"""
    <h2 style="
        margin-bottom:-10px;
        margin-top:0px;
        text-align:center;
    ">
    {bank_minute_title}
    </h2>
    """, unsafe_allow_html=True)
    bank_chart_slot = st.empty()

st.markdown("---")

col1, col2 = st.columns(2)

with col1:
    nifty_5m_chart_slot = st.empty()

with col2:
    bank_5m_title = (
        "BANKNIFTY"
        if selected_stock_df is None
        else selected_stock
    )
    bank_5m_chart_slot = st.empty()

with col3:
    if st.session_state.today_mode:
        today_date = pd.Timestamp.today().date()
        nifty_1m = nifty_1m[nifty_1m.index.date == today_date].copy()
    else:
        nifty_1m = filter_day_data(nifty_1m, selected_date)

    nifty_1m_fig = build_intraday_chart(
        nifty_1m,
        nifty_full,
        show_skipped_signals=show_skipped_signals,
    )

with col4:
    if (
        not st.session_state.today_mode
        and selected_stock_df is not None
    ):
        banknifty_1m = stock_1m.copy()

    if st.session_state.today_mode:
        today_date = pd.Timestamp.today().date()
        banknifty_1m = banknifty_1m[
            banknifty_1m.index.date == today_date
        ].copy()
    else:
        banknifty_1m = filter_day_data(banknifty_1m, selected_date)

    bank_1m_pivot_source = (
        stock_full
        if selected_stock_df is not None
        else banknifty_full
    )
    bank_1m_fig = build_intraday_chart(
        banknifty_1m,
        bank_1m_pivot_source,
        show_skipped_signals=show_skipped_signals,
    )

def build_three_minute_chart(data, pivot_source):
    if st.session_state.today_mode:
        today_date = pd.Timestamp.today().date()
        chart_data = data[data.index.date == today_date].copy()
    else:
        chart_data = filter_day_data(data, selected_date).copy()

    if chart_data.empty:
        return None

    return build_intraday_chart(
        chart_data,
        pivot_source,
        show_column_names=True,
        zero_range_pivot_fallback=True,
        line_specs=THREE_MINUTE_LINES,
        signal_interval_minutes=3,
        show_skipped_signals=show_skipped_signals,
    )


if selected_stock_df is None:
    bank_3m_data = banknifty_3m
    bank_3m_pivot_source = banknifty_full
    bank_3m_title = "BANKNIFTY 3 MIN"
else:
    bank_3m_data = stock_3m
    bank_3m_pivot_source = stock_full
    bank_3m_title = f"{selected_stock} 3 MIN"

needs_three_minute_chart = (
    not show_one_minute_chart
    or any(event["timeframe"] == "3M" for event in signal_events)
)
if needs_three_minute_chart:
    nifty_3m_fig = build_three_minute_chart(
        nifty_3m,
        nifty_full
    )
    bank_3m_fig = build_three_minute_chart(
        bank_3m_data,
        bank_3m_pivot_source
    )
else:
    nifty_3m_fig = None
    bank_3m_fig = None

for event in signal_events:
    if event["timeframe"] == "5M":
        if event["symbol"] == "NIFTY":
            telegram_figure = nifty_fig
        else:
            telegram_figure = bank_fig
    elif event["symbol"] == "NIFTY":
        telegram_figure = nifty_3m_fig
    else:
        telegram_figure = bank_3m_fig

    if telegram_figure is None:
        continue

    telegram_error = send_telegram_chart(
        telegram_figure,
        event["signal"],
        event["key"],
    )
    warning_key = f"{event['key']}:{telegram_error}"
    if (
        telegram_error
        and st.session_state.get("last_telegram_warning_key") != warning_key
    ):
        st.warning(telegram_error)
        st.session_state.last_telegram_warning_key = warning_key

if not show_one_minute_chart:
    if nifty_3m_fig is None:
        nifty_chart_slot.info(
            "No NIFTY 3-minute data is available for this date."
        )
    else:
        nifty_chart_slot.plotly_chart(
            nifty_3m_fig,
            width="stretch",
            config={"displayModeBar": False}
        )

    if bank_3m_fig is None:
        bank_chart_slot.info(
            f"No {bank_3m_title} data is available for this date."
        )
    else:
        bank_chart_slot.plotly_chart(
            bank_3m_fig,
            width="stretch",
            config={"displayModeBar": False}
        )
else:
    nifty_chart_slot.plotly_chart(
        nifty_1m_fig,
        width="stretch",
        config={"displayModeBar": False}
    )
    bank_chart_slot.plotly_chart(
        bank_1m_fig,
        width="stretch",
        config={"displayModeBar": False}
    )

with nifty_5m_chart_slot.container():
    if st.button("📨 Test Telegram with latest NIFTY chart"):
        test_error = send_telegram_chart(
            nifty_fig,
            "Telegram test: latest NIFTY 5-minute chart",
            f"manual-test:{uuid.uuid4().hex}",
        )
        if test_error:
            st.error(test_error)
        else:
            st.success("Latest NIFTY chart sent to Telegram.")

    st.markdown("""
    <h2 style="
        margin-bottom:-10px;
        margin-top:0px;
        text-align:center;
    ">
    NIFTY
    </h2>
    """, unsafe_allow_html=True)
    st.plotly_chart(
        nifty_fig,
        width="stretch",
        config={"displayModeBar": False}
    )

with bank_5m_chart_slot.container():
    st.markdown(f"""
    <h2 style="
        margin-bottom:-10px;
        margin-top:0px;
        text-align:center;
    ">
    {bank_5m_title}
    </h2>
    """, unsafe_allow_html=True)
    st.plotly_chart(
        bank_fig,
        width="stretch",
        config={"displayModeBar": False}
    )
