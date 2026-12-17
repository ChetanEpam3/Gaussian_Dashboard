# Signal and Skipped-Signal Rules

**Purpose:** A quick reference for how BUY/SELL signals, skipped-signal previews, confirmations, colors, and notifications are intended to work.

**Validation result:** The main pivot-body exception and the three-candle close confirmation are present in the current Python dashboard and Pine indicator. The overall behavior is **not fully aligned** with every requested condition: the recent-signal lookback differs between Python and Pine, the proximity defaults differ, end-of-day signals are previewed rather than removed from signal generation, and Pine alerts do not follow the skipped-signal checkbox. See [Items to confirm or align](#items-to-confirm-or-align).

## At-a-glance flow

| Step | What happens |
|---|---|
| 1. Generate signal | The Gaussian/peer logic produces a regular BUY or SELL candidate. |
| 2. Check preview rules | On 1-minute and 3-minute chart data, the candidate is checked against pivot, EMA66, recent-same-direction, and end-of-day rules. |
| 3. Apply body-pivot exception | If any daily pivot lies inclusively between the candle's open and close, the candidate is not classified as a skipped preview by those rules. Keep its normal BUY/SELL color. |
| 4. Show or hide preview | In the dashboard, the **Skipped Signals** checkbox controls whether preview markers are shown and whether preview notifications are sent. Pine uses its **Show skipped signal previews** checkbox for marker visibility; see the alert caveat below. |
| 5. Promote confirmations | A close across the pivot within the next three candles, or an EMA66 close-cross within the next five candles, can produce a regular directional signal on the confirming candle. |

## 1. Regular BUY/SELL signal generation

| Component | Python dashboard calculation |
|---|---|
| Gaussian source | `(High + Low + Close) / 3`; GMA is an EMA with span 20, restarted each trading day. |
| Signal line | EMA span 9 of GMA, restarted each day; displayed as a reference and not used by the BUY/SELL conditions below. |
| Bands | `SMAX = GMA + 0.9 × rolling-14 average(High - Low)`; `SMIN = GMA - 0.9 × rolling-14 average(High - Low)`. |

| Market | BUY condition in the Python dashboard | SELL condition in the Python dashboard |
|---|---|---|
| NIFTY | NIFTY closes above its upper Gaussian band (`SMAX`), the prior close was at or below the prior `SMAX`, and BANKNIFTY closes at or above its lower band (`SMIN`). | NIFTY closes below its lower Gaussian band (`SMIN`), the prior close was at or above the prior `SMIN`, and BANKNIFTY closes at or below its upper band (`SMAX`). |
| BANKNIFTY | BANKNIFTY closes above its `SMAX`, the prior close was at or below the prior `SMAX`, and NIFTY closes at or above its `SMIN`. | BANKNIFTY closes below its `SMIN`, the prior close was at or above the prior `SMIN`, and NIFTY closes at or below its `SMAX`. |

The TradingView Pine indicator has a selectable **Signal logic** setting. Its default is **Peer-confirmed band cross**, which follows the same general cross-and-peer-confirmation pattern, but it also offers **Band cross only**, **5m band breakout (1m use)**, and **Legacy wick touch**. Thus, TradingView and the dashboard only use equivalent base signal logic when the Pine mode is set appropriately.

## 2. Skipped-signal preview rules

These are preview classifications; a pink or blue marker identifies a candidate, not an instruction to permanently remove the base signal from the data.

| Rule | BUY | SELL | Window / scope | Preview color |
|---|---|---|---|---|
| Near a daily pivot | The nearest pivot above the candle high is within the configured percentage of the high. | The nearest pivot below the candle low is within the configured percentage of the low. | 1m and 3m. Pivot proximity is measured from the wick extreme in the trade direction, not from close. | Pink |
| Pivot lies inside candle body | If any pivot is between `min(Open, Close)` and `max(Open, Close)`, do not apply the skipped-preview classifications to this candle. Keep the underlying BUY/SELL regular. | Same rule. | 1m and 3m; inclusive of the open and close. | Regular green/red |
| Near a recent same-direction signal | Current signal close is higher than the previous BUY signal close. | Current signal close is lower than the previous SELL signal close. | Same-direction signals only; same trading day. Intended lookback: 4 candles. Current implementation differs by platform; see below. | Pink |
| Final four candles of session | Signal candidates in the last four candle slots of the session are marked as previews. | Same rule. | 1m and 3m. | Pink |
| Near EMA66 | EMA66 is above the signal candle high and within the configured percentage of that high. | EMA66 is below the signal candle low and within the configured percentage of that low. | 3m only. The percentage is calculated against the relevant high/low. | Blue |

**Daily pivots** are based on the previous completed day's high, low, and close: PP, R1/R2/R3, and S1/S2/S3.

**Body-pivot exception:** This takes precedence over pivot-near, EMA66-near, recent-signal, and last-four preview classification for that candle. It does not erase an already-pending confirmation from an earlier candle.

## 3. Confirmation and promotion

| Original preview | Confirmation test | Confirmation window | Result |
|---|---|---|---|
| Pink BUY near pivot | A later candle **closes above the stored pivot level**. A wick-only break does not count. | First matching close among the next 3 candles; same trading day. | Make that confirming candle a regular BUY (green), not a pivot-preview signal. |
| Pink SELL near pivot | A later candle **closes below the stored pivot level**. A wick-only break does not count. | First matching close among the next 3 candles; same trading day. | Make that confirming candle a regular SELL (red), not a pivot-preview signal. |
| Blue BUY near EMA66 | The prior close is below the prior EMA66 and the current close is above the current EMA66. | First matching EMA66 close-cross within the next 5 candles; pending candidates reset on a new day. | Promote the crossing candle to a regular BUY. Then apply the normal pivot-proximity rules to that signal. |
| Blue SELL near EMA66 | The prior close is above the prior EMA66 and the current close is below the current EMA66. | First matching EMA66 close-cross within the next 5 candles; pending candidates reset on a new day. | Promote the crossing candle to a regular SELL. Then apply the normal pivot-proximity rules to that signal. |

For pivot confirmation, the test is against the **pivot level**, not the original signal candle's high/low. If no qualifying close occurs in the allowed window, there is no promoted signal from that preview.

## 4. Display and notifications

Notification scope is limited to **NIFTY signals on 3-minute and 5-minute intervals**. BANKNIFTY remains part of peer confirmation but does not produce desktop or Telegram notifications. Other chart timeframes and individual-stock signals do not produce these notifications.

| Dashboard state | Preview marker on chart | Desktop notification | Telegram notification |
|---|---|---|---|
| **Skipped Signals** unchecked (default) | Pink/blue preview markers are hidden; regular signals remain visible. | Preview signals are suppressed. | Preview signals are suppressed. |
| **Skipped Signals** checked | Pink/blue preview markers are shown. | Preview notifications are allowed. | Preview notifications are allowed. |
| Confirmed pivot signal | Displayed as regular green/red. | Treated as a regular signal. | Treated as a regular signal. |

The TradingView Pine checkbox controls preview-marker visibility. Its BUY/SELL `alertcondition`s currently do **not** check that checkbox, so TradingView alerts can still fire for preview signals even while previews are hidden. This is a difference from the dashboard's notification behavior.

## 5. Separate 5-minute pivot filter

The dashboard's 5-minute chart and Pine's optional 5-minute pivot filter have a separate rule. They delay a BUY when the nearest pivot above the signal close is within 0.2%; a later candle's **high** must break above that pivot within four candles. A SELL is delayed when the nearest pivot below the signal close is within 0.2%; a later candle's **low** must break below it within four candles. This 5-minute filter is distinct from the 1m/3m pink-preview rule, which confirms on a **close** and uses a three-candle window.

## Items to confirm or align

| Item | Requested behavior | Current implementation | Validation |
|---|---|---|---|
| Same-direction lookback | Compare same-type signals within 4 candles. | Python's default is 6 candles; Pine uses 4. Both compare signal **close** to prior signal **close**. | **Mismatch:** Python differs from the stated 4-candle window. If “higher/lower signal candle” means high/low rather than close, both implementations also need clarification/update. |
| Pivot / EMA66 preview distance | One consistent configured proximity percentage. | Python preview classifier defaults to 0.1%; Pine preview input defaults to 0.2%. | **Mismatch:** Identical candles may be pink/blue in one platform and regular in the other. |
| Last four session candles | Do not generate or display new signals in the final four candles. | Current preview logic flags these signals as pink; it does not remove their underlying BUY/SELL flags. Dashboard hides/suppresses them when the checkbox is off, but checking it reveals them. | **Mismatch with literal “do not generate”:** this is a display/notification preview, not signal-generation suppression. |
| TradingView alert toggle | Preview notifications should follow the skipped-signal checkbox. | Pine alert conditions are not gated by `showSkippedSignals`. | **Mismatch:** TradingView alerts can fire while preview markers are hidden. |
| Pivot confirmation | Next three candles, close beyond pivot, directional regular signal. | Python and Pine both check the next three candles, use close beyond pivot, and promote directionally. | **Aligned** with the latest requested rule. |
| Pivot inside candle body | Keep the signal regular; do not let EMA66 turn it blue. | Python and Pine exclude the signal from all skipped-preview classifications when any daily pivot is inside the candle body. | **Aligned** with the December 3, 13:03 example. |
| EMA66 follow-through | Check next five candles for a close-cross in the original direction. | Python and Pine use prior-close/prior-EMA to current-close/current-EMA crossing and promote the first matching candle. | **Aligned** with the requested EMA66 direction/window. |

### Practical takeaway

The intended color key is **green = regular BUY**, **red = regular SELL**, **pink = pivot/other skipped preview**, and **blue = EMA66 skipped preview**. A pivot within the candle body overrides preview coloring and leaves the original signal green/red. The four items explicitly marked **Mismatch** should be settled before treating Python, dashboard notifications, and TradingView alerts as fully equivalent.
