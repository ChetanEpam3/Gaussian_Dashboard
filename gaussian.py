import pandas as pd

def calculate_gaussian(df, period=20):

    src = (df["High"] + df["Low"] + df["Close"]) / 3

    # -------------------------
    # CURRENT LOGIC
    # (Less overnight influence)
    # -------------------------

    trade_date = pd.to_datetime(df.index).date

    gma = pd.Series(index=df.index, dtype=float)

    for _, idx in df.groupby(trade_date).groups.items():

        day_src = src.loc[idx]

        base = day_src.iloc[0]

        movement = day_src - base

        day_gma = movement.ewm(
            span=period,
            adjust=False
        ).mean()

        gma.loc[idx] = day_gma + base

    signal = gma.groupby(trade_date).transform(
        lambda x: x.ewm(span=9, adjust=False).mean()
    )

    # -------------------------
    # OLD LOGIC
    # (Yesterday affects today)
    # -------------------------

    # gma = src.ewm(
    #     span=period,
    #     adjust=False
    # ).mean()

    # signal = gma.ewm(
    #     span=9,
    #     adjust=False
    # ).mean()

    return gma, signal

def gaussian_channel(df):

    gma, signal = calculate_gaussian(df)

    mult = 0.9

    atr = (
        df["High"] - df["Low"]
    ).rolling(14).mean()

    smax = gma + (atr * mult)
    smin = gma - (atr * mult)

    df["GMA"] = gma
    df["GSIGNAL"] = signal
    df["SMAX"] = smax
    df["SMIN"] = smin

    return df

def add_signals(df):

    buy = (
        (df["Close"] > df["SMAX"])
        &
        (df["Low"] < df["SMAX"])
    )

    sell = (
        (df["Close"] < df["SMIN"])
        &
        (df["High"] > df["SMIN"])
    )

    df["BUY"] = buy
    df["SELL"] = sell
    return df

def add_confirmed_signals(
    nifty,
    banknifty
):

    # -----------------
    # NIFTY SIGNALS
    # -----------------

    nifty_buy = (
        (nifty["Close"] > nifty["SMAX"])
        &
        (nifty["Close"].shift(1) <= nifty["SMAX"].shift(1))
        &
        (banknifty["Close"] >= banknifty["SMIN"])
    )

    nifty_sell = (
        (nifty["Close"] < nifty["SMIN"])
        &
        (nifty["Close"].shift(1) >= nifty["SMIN"].shift(1))
        &
        (banknifty["Close"] <= banknifty["SMAX"])
    )

    nifty["BUY"] = nifty_buy
    nifty["SELL"] = nifty_sell

    # -----------------
    # BANKNIFTY SIGNALS
    # -----------------

    bank_buy = (
        (banknifty["Close"] > banknifty["SMAX"])
        &
        (banknifty["Close"].shift(1) <= banknifty["SMAX"].shift(1))
        &
        (nifty["Close"] >= nifty["SMIN"])
    )

    bank_sell = (
        (banknifty["Close"] < banknifty["SMIN"])
        &
        (banknifty["Close"].shift(1) >= banknifty["SMIN"].shift(1))
        &
        (nifty["Close"] <= nifty["SMAX"])
    )

    banknifty["BUY"] = bank_buy
    banknifty["SELL"] = bank_sell

    return nifty, banknifty

def apply_pivot_filter(
    df,
    all_pivots,
    pivot_distance_pct=0.00010,
    wait_candles=4
):

    buy_final = pd.Series(False, index=df.index)
    sell_final = pd.Series(False, index=df.index)

    # ------------------
    # BUY FILTER
    # ------------------

    buy_idx = df.index[df["BUY"]]

    for idx in buy_idx:

        pos = df.index.get_loc(idx)

        close_price = df.loc[idx, "Close"]

        future_pivots = sorted([
            p for p in all_pivots
            if p > close_price
        ])

        if not future_pivots:
            buy_final.loc[idx] = True
            continue

        nearest_pivot = future_pivots[0]

        distance_pct = (
            nearest_pivot - close_price
        ) / close_price

        if distance_pct > pivot_distance_pct:

            buy_final.loc[idx] = True
            continue

        for j in range(
            pos + 1,
            min(pos + wait_candles + 1, len(df))
        ):

            if df.iloc[j]["High"] > nearest_pivot:

                buy_final.iloc[j] = True
                break

    # ------------------
    # SELL FILTER
    # ------------------

    sell_idx = df.index[df["SELL"]]

    for idx in sell_idx:

        pos = df.index.get_loc(idx)

        close_price = df.loc[idx, "Close"]

        lower_pivots = sorted([
            p for p in all_pivots
            if p < close_price
        ])

        if not lower_pivots:

            sell_final.loc[idx] = True
            continue

        nearest_pivot = lower_pivots[-1]

        distance_pct = (
            close_price - nearest_pivot
        ) / close_price

        if distance_pct > pivot_distance_pct:

            sell_final.loc[idx] = True
            continue

        for j in range(
            pos + 1,
            min(pos + wait_candles + 1, len(df))
        ):

            if df.iloc[j]["Low"] < nearest_pivot:

                sell_final.iloc[j] = True
                break

    df["BUY"] = buy_final
    df["SELL"] = sell_final

    return df


def mark_signal_skip_candidates(
    df,
    all_pivots,
    interval_minutes,
    pivot_distance_pct=0.001,
    lookback_candles=6,
):
    """Mark signals that would be skipped, without changing signal generation."""
    df["PREVIEW_BUY"] = False
    df["PREVIEW_SELL"] = False
    df["PIVOT_PREVIEW_BUY"] = False
    df["PIVOT_PREVIEW_SELL"] = False
    df["EMA66_PREVIEW_BUY"] = False
    df["EMA66_PREVIEW_SELL"] = False
    df["CONFIRMED_BUY"] = False
    df["CONFIRMED_SELL"] = False
    if interval_minutes not in (1, 3):
        return df

    original_signals = {
        "BUY": df["BUY"].copy(),
        "SELL": df["SELL"].copy(),
    }
    pivot_levels = [] if all_pivots is None else [float(level) for level in all_pivots]
    latest_signal = {"BUY": None, "SELL": None}
    pending_ema66_signals = {"BUY": [], "SELL": []}
    current_date = None
    final_candle_start = 15 * 60 + 30 - 4 * interval_minutes

    for position, timestamp in enumerate(df.index):
        if timestamp.date() != current_date:
            current_date = timestamp.date()
            latest_signal = {"BUY": None, "SELL": None}
            pending_ema66_signals = {"BUY": [], "SELL": []}

        close = float(df["Close"].iloc[position])
        candle_open = float(df["Open"].iloc[position])
        candle_high = float(df["High"].iloc[position])
        candle_low = float(df["Low"].iloc[position])
        body_low = min(candle_open, close)
        body_high = max(candle_open, close)
        pivot_in_candle_body = any(
            body_low <= level <= body_high for level in pivot_levels
        )
        promoted_directions = set()
        if (
            interval_minutes == 3
            and "EMA66" in df.columns
            and position > 0
            and df.index[position - 1].date() == timestamp.date()
        ):
            previous_close = float(df["Close"].iloc[position - 1])
            previous_ema66 = df["EMA66"].iloc[position - 1]
            current_ema66 = df["EMA66"].iloc[position]
            if pd.notna(previous_ema66) and pd.notna(current_ema66):
                for direction in ("BUY", "SELL"):
                    pending = pending_ema66_signals[direction]
                    pending[:] = [
                        candidate_position
                        for candidate_position in pending
                        if position - candidate_position <= 5
                    ]
                    crossed_ema66 = (
                        previous_close < previous_ema66 and close > current_ema66
                        if direction == "BUY"
                        else previous_close > previous_ema66 and close < current_ema66
                    )
                    if pending and crossed_ema66:
                        promoted_directions.add(direction)
                        pending.clear()
                        df.iat[
                            position,
                            df.columns.get_loc(direction),
                        ] = True
                        df.iat[
                            position,
                            df.columns.get_loc(f"PREVIEW_{direction}"),
                        ] = False
                        df.iat[
                            position,
                            df.columns.get_loc(f"EMA66_PREVIEW_{direction}"),
                        ] = False
                        df.iat[
                            position,
                            df.columns.get_loc(f"PIVOT_PREVIEW_{direction}"),
                        ] = False

        minute_of_day = timestamp.hour * 60 + timestamp.minute
        is_final_candle = (
            final_candle_start <= minute_of_day < 15 * 60 + 30
        )

        for direction in ("BUY", "SELL"):
            is_signal = (
                bool(original_signals[direction].iloc[position])
                or direction in promoted_directions
            )
            if not is_signal:
                continue

            if direction == "BUY" and not pivot_in_candle_body:
                pivot_candidates = [
                    level for level in pivot_levels if level > candle_high
                ]
                pivot_level = min(pivot_candidates) if pivot_candidates else None
                near_pivot = (
                    pivot_level is not None
                    and candle_high != 0
                    and (pivot_level - candle_high) / abs(candle_high)
                    <= pivot_distance_pct
                )
            elif direction == "SELL" and not pivot_in_candle_body:
                pivot_candidates = [
                    level for level in pivot_levels if level < candle_low
                ]
                pivot_level = max(pivot_candidates) if pivot_candidates else None
                near_pivot = (
                    pivot_level is not None
                    and candle_low != 0
                    and (candle_low - pivot_level) / abs(candle_low)
                    <= pivot_distance_pct
                )
            else:
                pivot_level = None
                near_pivot = False

            ema66_nearby = False
            if (
                not pivot_in_candle_body
                and interval_minutes == 3
                and "EMA66" in df.columns
            ):
                ema66 = df["EMA66"].iloc[position]
                if pd.notna(ema66):
                    if direction == "BUY":
                        ema66_nearby = (
                            ema66 > candle_high
                            and candle_high != 0
                            and (ema66 - candle_high) / abs(candle_high)
                            <= pivot_distance_pct
                        )
                    else:
                        ema66_nearby = (
                            ema66 < candle_low
                            and candle_low != 0
                            and (candle_low - ema66) / abs(candle_low)
                            <= pivot_distance_pct
                        )

            previous = latest_signal[direction]
            near_previous_signal = (
                previous is not None
                and position - previous[0] <= lookback_candles
                and (
                    close > previous[1]
                    if direction == "BUY"
                    else close < previous[1]
                )
            )

            if (
                not pivot_in_candle_body
                and (
                    is_final_candle
                    or near_pivot
                    or ema66_nearby
                    or near_previous_signal
                )
            ):
                df.iat[
                    position,
                    df.columns.get_loc(f"PREVIEW_{direction}"),
                ] = True
            if ema66_nearby:
                df.iat[
                    position,
                    df.columns.get_loc(f"EMA66_PREVIEW_{direction}"),
                ] = True
                pending_ema66_signals[direction].append(position)

            if near_pivot:
                df.iat[
                    position,
                    df.columns.get_loc(f"PIVOT_PREVIEW_{direction}"),
                ] = True
                if not is_final_candle:
                    for next_position in range(
                        position + 1,
                        min(position + 4, len(df)),
                    ):
                        if df.index[next_position].date() != timestamp.date():
                            break
                        if direction == "BUY":
                            confirmed = (
                                df["Close"].iloc[next_position] > pivot_level
                            )
                        else:
                            confirmed = (
                                df["Close"].iloc[next_position] < pivot_level
                            )
                        if not confirmed:
                            continue

                        df.iat[
                            next_position,
                            df.columns.get_loc(f"CONFIRMED_{direction}"),
                        ] = True
                        df.iat[
                            next_position,
                            df.columns.get_loc(direction),
                        ] = True
                        df.iat[
                            next_position,
                            df.columns.get_loc(f"PREVIEW_{direction}"),
                        ] = False
                        break

            latest_signal[direction] = (position, close)

    return df


def add_stock_confirmed_signals(
    stock,
    nifty
):
    nifty = nifty.reindex(
        stock.index,
        method="ffill"
    )

    stock_buy = (
        (stock["Close"] > stock["SMAX"])
        &
        (stock["Close"].shift(1) <= stock["SMAX"].shift(1))
        &
        (nifty["Close"] >= nifty["SMIN"])
    )

    stock_sell = (
        (stock["Close"] < stock["SMIN"])
        &
        (stock["Close"].shift(1) >= stock["SMIN"].shift(1))
        &
        (nifty["Close"] <= nifty["SMAX"])
    )

    stock["BUY"] = stock_buy
    stock["SELL"] = stock_sell

    return stock

def add_5m_breakout_signals(
    df,
    cooldown=3
):

    buy_cross = (
        (df["Close"] > df["SMAX_5M"])
        &
        (
            df["Close"].shift(1)
            <=
            df["SMAX_5M"].shift(1)
        )
    )

    sell_cross = (
        (df["Close"] < df["SMIN_5M"])
        &
        (
            df["Close"].shift(1)
            >=
            df["SMIN_5M"].shift(1)
        )
    )

    buy_final = pd.Series(
        False,
        index=df.index
    )

    sell_final = pd.Series(
        False,
        index=df.index
    )

    last_buy = -999
    last_sell = -999

    for i in range(len(df)):

        if buy_cross.iloc[i]:

            if (i - last_buy) > cooldown:

                buy_final.iloc[i] = True
                last_buy = i

        if sell_cross.iloc[i]:

            if (i - last_sell) > cooldown:

                sell_final.iloc[i] = True
                last_sell = i

    df["BUY_5M_BREAK"] = buy_final
    df["SELL_5M_BREAK"] = sell_final

    return df
