import logging
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import requests
import yfinance as yf

from gaussian import (
    add_confirmed_signals,
    gaussian_channel,
    mark_signal_skip_candidates,
)


ROOT = Path(__file__).resolve().parent
STATE_DB = Path(
    os.getenv(
        "TELEGRAM_STATE_DB",
        str(ROOT / ".telegram_worker_state.sqlite3"),
    )
)
POLL_SECONDS = int(os.getenv("SIGNAL_POLL_SECONDS", "15"))
LOGGER = logging.getLogger("gaussian_signal_worker")


def download_market_data(symbol: str, period: str, interval: str) -> pd.DataFrame:
    data = yf.download(
        symbol,
        period=period,
        interval=interval,
        progress=False,
        auto_adjust=False,
    )
    if isinstance(data.columns, pd.MultiIndex):
        data.columns = data.columns.get_level_values(0)
    if not data.empty:
        index = pd.DatetimeIndex(pd.to_datetime(data.index, errors="coerce"))
        if index.tz is not None:
            index = index.tz_convert("Asia/Kolkata").tz_localize(None)
        else:
            index = index.tz_localize(None)
        data.index = index
        data.sort_index(inplace=True)
    return data


def resample_ohlcv(data: pd.DataFrame, interval: str) -> pd.DataFrame:
    return (
        data.resample(interval, closed="left", label="left")
        .agg({
            "Open": "first",
            "High": "max",
            "Low": "min",
            "Close": "last",
            **({"Volume": "sum"} if "Volume" in data.columns else {}),
        })
        .dropna(subset=["Open", "High", "Low", "Close"])
    )


def pivot_levels_for_day(data: pd.DataFrame, signal_date) -> list[float]:
    daily = data.resample("D").agg(
        {"High": "max", "Low": "min", "Close": "last"}
    ).dropna()
    previous_days = daily[daily.index.date < signal_date]
    if previous_days.empty:
        return []

    previous = previous_days.iloc[-1]
    high = float(previous["High"])
    low = float(previous["Low"])
    close = float(previous["Close"])
    pivot = (high + low + close) / 3
    return [
        pivot,
        2 * pivot - low,
        2 * pivot - high,
        pivot + high - low,
        pivot - (high - low),
        high + 2 * (pivot - low),
        low - 2 * (high - pivot),
    ]


def evaluate_signals(
    nifty_5m: pd.DataFrame,
    banknifty_5m: pd.DataFrame,
    nifty_1m: pd.DataFrame,
    banknifty_1m: pd.DataFrame,
    now: pd.Timestamp | None = None,
) -> list[dict[str, Any]]:
    now = now or pd.Timestamp.now(tz="Asia/Kolkata")
    is_last_minute_5m = (
        now.minute % 5 == 4
        and now.second >= 30
    )

    is_last_minute_3m = (
        now.minute % 3 == 2
        and now.second >= 30
    )
    events: list[dict[str, Any]] = []

    frames = (
        ("5M", is_last_minute_5m, nifty_5m, banknifty_5m, None, None),
        (
            "3M",
            is_last_minute_3m,
            resample_ohlcv(nifty_1m, "3min"),
            resample_ohlcv(banknifty_1m, "3min"),
            nifty_5m,
            banknifty_5m,
        ),
    )

    for timeframe, allowed, nifty, banknifty, nifty_pivots, banknifty_pivots in frames:
        if not allowed or nifty.empty or banknifty.empty:
            continue

        nifty = gaussian_channel(nifty.copy())
        banknifty = gaussian_channel(banknifty.copy())
        nifty, banknifty = add_confirmed_signals(nifty, banknifty)

        for symbol, data, pivot_source in (
            ("NIFTY", nifty, nifty_pivots),
            ("BANKNIFTY", banknifty, banknifty_pivots),
        ):
            if timeframe == "3M" and not data.empty:
                data["EMA66"] = data["Close"].ewm(
                    span=66,
                    adjust=False,
                ).mean()
                signal_date = data.index[-1].date()
                data = mark_signal_skip_candidates(
                    data.copy(),
                    pivot_levels_for_day(pivot_source, signal_date),
                    interval_minutes=3,
                )

            for direction in ("BUY", "SELL"):
                if bool(data[direction].iloc[-1]):
                    is_skipped_signal = False
                    if timeframe == "3M":
                        is_skipped_signal = bool(
                            data[f"PREVIEW_{direction}"].iloc[-1]
                        )
                    signal = f"{symbol} {timeframe} {direction}"
                    candle_time = data.index[-1]
                    events.append({
                        "signal": signal,
                        "key": f"{signal}:{candle_time.isoformat()}",
                        "data": data,
                        "skipped": is_skipped_signal,
                    })

    return events


def fetch_signal_events() -> list[dict[str, Any]]:
    nifty_5m = download_market_data("^NSEI", period="5d", interval="5m")
    banknifty_5m = download_market_data("^NSEBANK", period="5d", interval="5m")
    nifty_1m = download_market_data("^NSEI", period="7d", interval="1m")
    banknifty_1m = download_market_data("^NSEBANK", period="7d", interval="1m")

    missing = [
        name
        for name, frame in (
            ("NIFTY 5m", nifty_5m),
            ("BANKNIFTY 5m", banknifty_5m),
            ("NIFTY 1m", nifty_1m),
            ("BANKNIFTY 1m", banknifty_1m),
        )
        if frame is None or frame.empty
    ]
    if missing:
        raise RuntimeError(f"No market data returned for: {', '.join(missing)}")

    return evaluate_signals(
        nifty_5m,
        banknifty_5m,
        nifty_1m,
        banknifty_1m,
    )


def make_chart(data: pd.DataFrame, signal: str) -> go.Figure:
    chart_data = data.tail(60)
    figure = go.Figure()
    figure.add_trace(go.Candlestick(
        x=chart_data.index,
        open=chart_data["Open"],
        high=chart_data["High"],
        low=chart_data["Low"],
        close=chart_data["Close"],
        name="Price",
        increasing_line_color="#00C853",
        decreasing_line_color="#FF1744",
    ))
    for column, color, label in (
        ("GMA", "#2196F3", "Gaussian"),
        ("SMAX", "#9C27B0", "SMax"),
        ("SMIN", "#9C27B0", "SMin"),
    ):
        figure.add_trace(go.Scatter(
            x=chart_data.index,
            y=chart_data[column],
            name=label,
            line={"color": color, "width": 2},
        ))

    is_buy = signal.endswith("BUY")
    direction = "BUY" if is_buy else "SELL"
    is_ema66_preview = bool(
        data.get(
            f"EMA66_PREVIEW_{direction}",
            pd.Series(False, index=data.index),
        ).iloc[-1]
    )
    is_skipped_preview = bool(
        data.get(
            f"PREVIEW_{direction}",
            pd.Series(False, index=data.index),
        ).iloc[-1]
    )
    figure.add_trace(go.Scatter(
        x=[chart_data.index[-1]],
        y=[chart_data["Low"].iloc[-1] if is_buy else chart_data["High"].iloc[-1]],
        mode="markers",
        name=signal,
        marker={
            "color": (
                "#2196F3" if is_ema66_preview
                else "deeppink" if is_skipped_preview
                else "#00C853" if is_buy
                else "#FF1744"
            ),
            "size": 15,
            "symbol": "triangle-up" if is_buy else "triangle-down",
        },
    ))
    figure.update_layout(
        title=signal,
        template="plotly_dark",
        height=800,
        width=1400,
        xaxis_rangeslider_visible=False,
        margin={"l": 30, "r": 30, "t": 55, "b": 30},
    )
    return figure


def is_market_session(now: pd.Timestamp | None = None) -> bool:
    now = now or pd.Timestamp.now(tz="Asia/Kolkata")
    return (
        now.weekday() < 5
        and (now.hour, now.minute) >= (9, 15)
        and (now.hour, now.minute) < (15, 30)
    )


def telegram_credentials() -> tuple[str, str]:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if token and chat_id:
        return token, chat_id

    secrets_path = ROOT / ".streamlit" / "secrets.toml"
    if secrets_path.exists():
        try:
            import tomllib
        except ImportError as error:
            raise RuntimeError(
                "The worker needs Python 3.11+ to read .streamlit/secrets.toml. "
                "Set Telegram credentials as environment variables instead."
            ) from error

        with secrets_path.open("rb") as secrets_file:
            secrets = tomllib.load(secrets_file)
        token = token or str(secrets.get("TELEGRAM_BOT_TOKEN", "")).strip()
        chat_id = chat_id or str(secrets.get("TELEGRAM_CHAT_ID", "")).strip()

    if not token or not chat_id:
        raise RuntimeError(
            "Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID for the worker."
        )
    return token, chat_id


def signal_was_sent(signal_key: str) -> bool:
    STATE_DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(STATE_DB, timeout=10)) as connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS sent_signals "
            "(signal_key TEXT PRIMARY KEY, sent_at TEXT DEFAULT CURRENT_TIMESTAMP)"
        )
        return connection.execute(
            "SELECT 1 FROM sent_signals WHERE signal_key = ?",
            (signal_key,),
        ).fetchone() is not None


def skipped_signal_notifications_enabled() -> bool:
    if not STATE_DB.exists():
        return False
    with closing(sqlite3.connect(STATE_DB, timeout=10)) as connection:
        settings_table = connection.execute(
            "SELECT 1 FROM sqlite_master "
            "WHERE type = 'table' AND name = 'app_settings'"
        ).fetchone()
        if settings_table is None:
            return False
        setting = connection.execute(
            "SELECT setting_value FROM app_settings "
            "WHERE setting_key = 'show_skipped_signal_notifications'"
        ).fetchone()
    return setting is not None and setting[0] == "1"


def mark_signal_sent(signal_key: str) -> None:
    with closing(sqlite3.connect(STATE_DB, timeout=10)) as connection:
        with connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS sent_signals "
                "(signal_key TEXT PRIMARY KEY, sent_at TEXT DEFAULT CURRENT_TIMESTAMP)"
            )
            connection.execute(
                "INSERT OR IGNORE INTO sent_signals (signal_key) VALUES (?)",
                (signal_key,),
            )


def send_signal_image(event: dict[str, Any]) -> None:
    token, chat_id = telegram_credentials()
    image = make_chart(event["data"], event["signal"]).to_image(
        format="png",
        width=1400,
        height=800,
    )
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/sendPhoto",
            params={"chat_id": chat_id},
            data={"caption": event["signal"]},
            files={"photo": ("gaussian_signal.png", image, "image/png")},
            timeout=30,
        )
    except requests.RequestException as error:
        raise RuntimeError(
            f"Telegram request failed ({type(error).__name__})."
        ) from None
    try:
        result = response.json()
    except requests.exceptions.JSONDecodeError:
        result = {}

    if not response.ok or not isinstance(result, dict) or not result.get("ok"):
        description = (
            result.get("description", "Telegram returned an unknown error.")
            if isinstance(result, dict)
            else "Telegram returned an unreadable error response."
        )
        raise RuntimeError(
            f"Telegram rejected {event['signal']} (HTTP {response.status_code}): "
            f"{description}"
        )
    mark_signal_sent(event["key"])

def run_worker() -> None:
    if POLL_SECONDS < 5:
        raise ValueError("SIGNAL_POLL_SECONDS must be at least 5 seconds.")

    telegram_credentials()
    LOGGER.info("Signal worker started; polling every %s seconds.", POLL_SECONDS)
    while True:
        if not is_market_session():
            time.sleep(60)
            continue

        try:
            allow_skipped_signals = skipped_signal_notifications_enabled()
            for event in fetch_signal_events():
                if event.get("skipped", False) and not allow_skipped_signals:
                    continue
                if signal_was_sent(event["key"]):
                    continue
                send_signal_image(event)
                LOGGER.info("Sent Telegram image for %s", event["signal"])
        except Exception:
            LOGGER.exception("Signal worker polling cycle failed.")
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    run_worker()
