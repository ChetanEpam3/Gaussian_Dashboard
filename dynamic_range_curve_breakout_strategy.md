# Dynamic Range, Curve, and Breakout Detection Strategy

## 1. Purpose of This Document

This document consolidates the complete strategy discussion about detecting meaningful market ranges, dynamic resistance/support boundaries, valid breakouts, and situations where the algorithm should avoid creating a curve.

The central idea is:

> Do not force a curve, range, or trendline on every candle. First confirm that a valid market structure exists. Only then monitor the latest candle for a body breakout.

The method is intended primarily for 3-minute and 5-minute index candles, such as NIFTY 50, but the same structure can be tested on other instruments and timeframes.

This version intentionally excludes volume and RSI. Those filters can be evaluated later. The current requirement is purely price-structure based.

---

## 2. Original Trading Objective

The objective is to identify a market area where price is repeatedly constrained by previous highs, previous lows, lower highs, or higher lows.

The algorithm should:

1. Inspect a definite historical candle window.
2. Detect meaningful swing highs and swing lows.
3. Determine whether those pivots form a recognizable boundary.
4. Classify that boundary into one of the accepted structure types.
5. Reject the structure if its slope, touches, consistency, or shape is invalid.
6. Extend the accepted boundary to the latest candle.
7. Check whether the latest candle body has broken the boundary.
8. Generate a long or short signal only when a valid structure has been broken.
9. Stop searching for a fresh range while the market is already in strong expansion.

The purpose is not to draw a visually attractive curve. The purpose is to detect repeated buyer or seller behaviour that can produce a meaningful breakout.

---

## 3. Core Principle: Structure First, Breakout Second

The system must not begin with the question:

> What curve can be fitted to these candles?

It should begin with:

> Is the market currently showing a repeated and valid price structure?

A mathematical line or polynomial can fit almost any set of data. That does not make the fitted shape tradable. If random candles are forced into a curve, the system will overfit market noise and generate false breakouts.

Therefore, the decision sequence should always be:

```text
Historical candles
    -> Detect pivots
    -> Test candidate structures
    -> Validate structure
    -> No valid structure? Skip
    -> Valid structure? Extend boundary
    -> Test latest candle body
    -> Breakout or no breakout
```

The most important rule is:

> No valid structure means no curve, no range, and no trade.

---

## 4. Why Every Candle Should Not Be Used as a Boundary Point

Every candle contains a high and a low, but every high and low is not structurally important.

Using every candle creates several problems:

- Ordinary candle noise distorts the slope.
- A single large wick can move the entire boundary.
- Consecutive candles from the same small move are counted as separate confirmations.
- The algorithm can produce a line even when no repeated rejection or defence exists.
- Breakout signals become too frequent and unstable.

The historical window may contain every candle, but only selected structural points should be used to construct the boundary.

### Recommended points

Use confirmed pivot highs for resistance and confirmed pivot lows for support.

A simple five-candle swing definition is:

```python
pivot_high[i] = (
    high[i] > high[i - 1]
    and high[i] > high[i - 2]
    and high[i] >= high[i + 1]
    and high[i] >= high[i + 2]
)

pivot_low[i] = (
    low[i] < low[i - 1]
    and low[i] < low[i - 2]
    and low[i] <= low[i + 1]
    and low[i] <= low[i + 2]
)
```

This requires two candles on the right, so a pivot is confirmed two candles late. That delay is a trade-off for avoiding unstable points.

For faster detection, one candle on each side can be used, but it will create more noisy pivots. For 3-minute and 5-minute candles, a two-left/two-right pivot is a sensible initial backtest setting.

---

## 5. Rolling Evaluation at Every Latest Candle

The strategy should evaluate every newly completed candle, but this does not mean constructing a new curve from every candle.

At candle `t`, the algorithm should:

1. Use only data available up to `t`.
2. Check whether an already active structure existed before the current candle.
3. If an active structure exists, test whether candle `t` breaks it.
4. If it does not break, determine whether the structure is still valid.
5. If the structure expires or becomes invalid, search the defined historical window for a new valid structure.
6. If no valid candidate exists, return `NO_STRUCTURE`.

This avoids look-ahead bias and prevents the breakout candle from being used to redraw the same boundary it is supposed to break.

### Important anti-look-ahead rule

When checking whether candle `t` breaks a boundary, fit the boundary only from pivot points confirmed before candle `t`.

Incorrect:

```text
Include the latest breakout candle in curve fitting
-> curve shifts upward/downward
-> breakout disappears or becomes misleading
```

Correct:

```text
Freeze the previously validated boundary
-> project it to candle t
-> compare candle t with that projected value
```

---

## 6. The Three Primary Structure Types

The initial implementation should focus on three practical structure types.

### Type 1: Horizontal Choppy Range

This represents a saturated or sideways market where the upper and lower boundaries have little slope.

Example swing highs:

| Swing | Price |
|---|---:|
| H1 | 25,000 |
| H2 | 25,010 |
| H3 | 24,995 |
| H4 | 25,005 |
| H5 | 25,000 |

Example swing lows:

| Swing | Price |
|---|---:|
| L1 | 24,880 |
| L2 | 24,890 |
| L3 | 24,885 |
| L4 | 24,895 |
| L5 | 24,880 |

The upper pivots remain close to 25,000 and the lower pivots remain close to 24,880. Their fitted slopes are near zero.

```text
25,010  Upper resistance zone
25,000  =====================

         Sideways price movement

24,890  =====================
24,880  Lower support zone
```

A long setup occurs when a bullish candle body breaks and closes above the upper zone. A short setup occurs when a bearish candle body breaks and closes below the lower zone.

A horizontal structure should usually be represented as a zone rather than one exact price because rejection normally occurs across a price band.

Possible construction:

```python
resistance_center = median(recent_pivot_high_prices)
support_center = median(recent_pivot_low_prices)
```

The zone width can initially be based on pivot dispersion or ATR:

```python
resistance_upper = resistance_center + tolerance
resistance_lower = resistance_center - tolerance
```

A starting tolerance for testing could be `0.10 to 0.20 * ATR(14)`. It must be backtested rather than hard-coded as a universal NIFTY point value.

### Type 2: Descending Resistance for a Long Breakout

This structure is created from meaningful lower swing highs.

Example:

| Swing | Price |
|---|---:|
| H1 | 25,000 |
| H2 | 24,960 |
| H3 | 24,925 |
| H4 | 24,890 |

```text
H1
  \
   H2
     \
      H3
        \
         H4
```

Sellers are repeatedly stopping upward movement at progressively lower prices. A descending resistance boundary is fitted through these pivot highs and extended to the latest candle.

A long breakout is considered when the latest bullish body crosses from below the projected boundary and closes above it.

```python
long_body_break = (
    latest_open <= projected_resistance
    and latest_close > projected_resistance + breakout_buffer
)
```

A close-only alternative is less strict:

```python
long_close_break = latest_close > projected_resistance + breakout_buffer
```

The first rule confirms that the current candle itself crossed the line. The second allows a candle that opened above the line to count, which may represent a gap or a breakout that actually happened before the current candle. For the intended strategy, the body-crossing rule is more precise.

### Type 3: Ascending Support for a Short Breakdown

This is the opposite structure and is built from higher swing lows.

Example:

| Swing | Price |
|---|---:|
| L1 | 24,800 |
| L2 | 24,840 |
| L3 | 24,875 |
| L4 | 24,910 |

```text
         L4
        /
      L3
     /
   L2
  /
L1
```

Buyers repeatedly defend progressively higher prices. A short signal occurs when a bearish candle body crosses below the projected support boundary and closes below it.

```python
short_body_break = (
    latest_open >= projected_support
    and latest_close < projected_support - breakout_buffer
)
```

---

## 7. Optional Fourth Structure: Genuine Curved Compression

A quadratic curve should not be the default. A straight line is more stable, easier to validate, and less likely to overfit.

A curve may be considered only when the pivot sequence clearly changes slope in a consistent way. For example, descending highs may initially fall quickly and then flatten:

```text
25,000
24,950
24,920
24,905
24,898
```

This could represent decelerating descending resistance. However, fitting a quadratic curve is justified only if it materially improves the fit compared with a line and remains stable when one point is removed.

Possible model comparison:

```python
linear_error = mean_absolute_error(y, linear_prediction)
curve_error = mean_absolute_error(y, quadratic_prediction)

use_curve = (
    enough_pivots
    and curve_error < linear_error * 0.75
    and curvature_is_within_limit
    and leave_one_out_fit_is_stable
)
```

Suggested minimums for initial testing:

- Linear boundary: at least 3 pivot touches.
- Quadratic boundary: preferably at least 5 pivot touches.
- Curve improvement: at least 20%-25% lower normalized error than the line.
- Reject extreme curvature that turns sharply outside the pivot window.

The exact thresholds are research parameters and must be tested on historical data.

---

## 8. Required Slope Behaviour

Slope is not just a drawing measurement. It determines whether the structure represents compression, an acceptable directional boundary, or an already expanding market.

### Acceptable slopes

For long setups:

- Horizontal or nearly horizontal resistance.
- Moderately descending resistance created by lower highs.

For short setups:

- Horizontal or nearly horizontal support.
- Moderately ascending support created by higher lows.

### Unacceptable slopes

For range creation, reject:

- Steeply rising highs on the long side.
- Steeply falling lows on the short side.
- Boundaries whose slope changes violently.
- A fitted curve that bends mainly because of one outlier.

### Normalize slope

Raw points per candle are not portable across instruments or volatility conditions. Normalize slope using ATR:

```python
normalized_slope = slope_points_per_candle / atr_14
```

Illustrative starting categories, not final trading thresholds:

```text
abs(normalized_slope) <= 0.03 ATR/candle -> nearly horizontal
0.03 to 0.12 ATR/candle             -> moderate directional boundary
above 0.12 ATR/candle               -> potentially steep/expanding
```

These values should be optimized separately for 3-minute and 5-minute data while controlling overfitting.

---

## 9. Touches and Boundary Quality

Two points can always create a line, so two touches are insufficient evidence of a stable structure.

Suggested validation:

- Minimum: 3 distinct pivot touches.
- Better: 4 or 5 touches.
- Pivots must be separated by a minimum number of candles.
- Several pivots from one compact candle cluster should not be treated as independent confirmations.

Example separation rule:

```python
minimum_pivot_separation = 3  # candles, initial test value
```

For a 5-minute chart, this means touches should be separated by at least 15 minutes. This can later be adjusted.

### Distance from the fitted boundary

For each pivot, measure the absolute fitting error:

```python
error_i = abs(actual_pivot_price - fitted_boundary_price)
normalized_error_i = error_i / atr_at_pivot
```

Possible initial quality rule:

```python
median_normalized_error <= 0.15
max_normalized_error <= 0.35
```

This means most pivot points should remain close to the boundary, with no major outlier controlling the fit.

### Fit quality

`R-squared` may be used for directional lines, but it should not be the only test. A nearly horizontal range can have an unhelpful `R-squared` even if all highs are tightly clustered.

Use a combination of:

- Minimum touches.
- Pivot separation.
- Normalized fitting error.
- Allowed slope.
- No dominant outlier.
- Structure width and duration.

---

## 10. Building a Full Range Versus a Single-Side Boundary

The system may support both models.

### Full two-sided range

Requires valid upper resistance and lower support.

Advantages:

- Confirms price containment.
- Helps measure the range height.
- Makes horizontal choppy-market detection stronger.
- Allows symmetrical long and short breakout monitoring.

Possible validation:

```python
range_height = resistance_value - support_value
```

Reject a range if it is too narrow relative to transaction costs/noise or too wide to represent compression.

Illustrative test window:

```text
0.8 ATR <= range height <= 4.0 ATR
```

This is a research range, not a guaranteed setting.

### One-sided boundary

A valid descending resistance can exist without a clean lower support. A valid ascending support can exist without a clean upper resistance.

Advantages:

- Captures directional compression.
- Does not reject a useful resistance/support sequence simply because the opposite side is irregular.

Recommended approach:

- Require both sides for a `HORIZONTAL_RANGE` classification.
- Allow one side for `DESCENDING_RESISTANCE` and `ASCENDING_SUPPORT` classifications.

---

## 11. Candle-Body Breakout Definition

The strategy specifically aims to use the candle body rather than a wick-only break.

### Long breakout

Preferred strict condition:

```python
open_t <= resistance_t
close_t > resistance_t + buffer
close_t > open_t
```

This shows that the candle started at or below resistance and closed bullish above it.

### Short breakdown

```python
open_t >= support_t
close_t < support_t - buffer
close_t < open_t
```

### Why not use the wick alone?

A wick above resistance can indicate rejection rather than acceptance. Likewise, a wick below support can be a liquidity sweep followed by recovery.

Therefore:

```text
High above resistance but close below -> no confirmed long breakout
Low below support but close above     -> no confirmed short breakdown
```

### Breakout buffer

A small buffer prevents tiny marginal closes from being classified as breaks.

ATR-based example:

```python
breakout_buffer = 0.05 * atr_14
```

Possible backtest range: `0.03 to 0.15 * ATR(14)`.

A second optional requirement is minimum body penetration:

```python
penetration = close_t - resistance_t
body_size = abs(close_t - open_t)
valid_long = penetration >= 0.25 * body_size
```

This avoids counting candles that close only slightly outside the structure while most of the body remains inside.

---

## 12. Do Not Create a Range After the Breakout Has Already Happened

This is one of the most important refinements.

Suppose resistance around 25,000 is broken and price progresses:

```text
25,040
25,080
25,130
25,190
25,250
```

The algorithm should not connect these new higher highs, call them a fresh range, and wait for another breakout. This sequence represents expansion after the original breakout.

Similarly, after a downside break:

```text
24,800
24,750
24,690
24,620
24,550
```

The market is expanding downward. The breakdown has already happened.

### Regime sequence

```text
COMPRESSION
    -> VALID_STRUCTURE
    -> BREAKOUT
    -> EXPANSION
    -> RE-COMPRESSION
    -> NEW_VALID_STRUCTURE
```

New range creation should be disabled during the expansion state. It should restart only after price begins compressing again.

---

## 13. Detecting Expansion and an Already-Completed Breakout

Expansion can be detected through price action alone, without volume or RSI.

Possible conditions include:

### A. Consecutive directional closes

```python
bullish_expansion = consecutive_higher_closes >= 3
bearish_expansion = consecutive_lower_closes >= 3
```

### B. Increasing structural slope

Compare recent regression slope with the earlier boundary slope:

```python
slope_acceleration = abs(recent_price_slope) / max(abs(structure_slope), epsilon)
```

If a near-flat range changes to a strong directional slope, expansion is likely.

### C. Distance from broken boundary

```python
distance_from_boundary = abs(close_t - projected_boundary_t) / atr_14
```

If price is already, for example, more than `0.75 to 1.5 ATR` beyond the broken boundary, a fresh entry may be late and new range fitting should be suppressed.

### D. Higher-high/lower-low sequence

Long expansion characteristics:

- Repeated higher highs.
- Repeated higher lows or shallow pullbacks.
- Price remains above old resistance.

Short expansion characteristics:

- Repeated lower lows.
- Repeated lower highs or shallow pullbacks.
- Price remains below old support.

### Practical expansion lock

After a breakout, set the state to `EXPANSION` and prevent new structure creation for either:

- A fixed cooldown, such as 5-10 completed candles, or
- Until normalized slope falls below the expansion threshold and pivots begin clustering again.

The condition-based method is more adaptive. A fixed cooldown is simpler for the first implementation.

---

## 14. When a Structure Must Be Rejected

A candidate should be rejected if any of the following occurs:

1. Fewer than three independent touches.
2. Touches are too close in time to be meaningful.
3. Fitting error is too large.
4. One pivot dominates the fitted boundary.
5. Slope is outside the allowed category.
6. A quadratic curve is unstable or bends sharply.
7. Price has repeatedly crossed both sides of the boundary before the latest candle.
8. The supposed resistance sits below too many candle bodies.
9. The supposed support sits above too many candle bodies.
10. The boundary was already broken several candles ago.
11. The market is in expansion rather than compression.
12. The range is too short-lived.
13. The range width is too small relative to normal candle noise.
14. The range width is too large to represent saturation.
15. No accepted structure type matches the pivots.

Output:

```text
NO_STRUCTURE
```

The system should not select the best bad curve. It should reject all candidates when none meet the minimum standard.

---

## 15. Preventing Repeated Historical Crossings

A valid resistance boundary should generally remain above candle bodies before the breakout. A valid support boundary should remain below candle bodies.

For resistance:

```python
prebreak_close_violations = count(close_i > resistance_i + tolerance)
```

For support:

```python
prebreak_close_violations = count(close_i < support_i - tolerance)
```

Suggested starting rule:

- Zero major body violations.
- At most one minor tolerance violation, depending on boundary age.

If price repeatedly closes through a candidate boundary, that line is not acting as meaningful resistance or support.

---

## 16. Dynamic Lookback Windows

A fixed historical window is needed to prevent the algorithm from using irrelevant old structure.

Possible starting windows:

| Timeframe | Short window | Standard window | Longer window |
|---|---:|---:|---:|
| 3-minute | 30 candles | 50 candles | 80 candles |
| 5-minute | 24 candles | 40 candles | 60 candles |

For a 5-minute chart, 40 candles represent approximately 200 minutes. This is a practical intraday starting point, not a final optimized value.

A stronger implementation can test several predefined windows, such as 24, 40, and 60 candles, then accept the highest-quality valid structure. However, testing too many windows creates overfitting and duplicate structures.

Recommended first version:

- Use one standard lookback.
- Use one pivot sensitivity.
- Support the three primary structure types.
- Add complexity only after backtesting.

---

## 17. Candidate Structure Scoring

When multiple valid structures exist, use a transparent quality score rather than choosing arbitrarily.

Example score components:

```text
Touch count score              0-30
Fit error score                0-25
Pivot separation score         0-10
Boundary age/duration score    0-10
Slope suitability score        0-15
Pre-break integrity score      0-10
Total                          0-100
```

Example acceptance:

```python
if score >= 70:
    accept_structure()
else:
    reject_structure()
```

Do not let touch count alone dominate. Ten noisy touches around a poor boundary should not beat four well-separated, tightly fitted touches.

A possible tie-breaking order is:

1. Fewer historical body violations.
2. Lower normalized fitting error.
3. More independent touches.
4. Longer valid duration.
5. More recent final touch.

---

## 18. Suggested State Machine

A state machine prevents repeated signals and avoids fitting new ranges during expansion.

### State 1: `SEARCHING`

No valid structure currently exists.

Actions:

- Detect pivots.
- Test horizontal range.
- Test descending resistance.
- Test ascending support.
- Optionally test a stable curved boundary.
- If nothing qualifies, remain in `SEARCHING`.

### State 2: `STRUCTURE_ACTIVE`

A valid boundary has been accepted.

Actions:

- Freeze its defining pivots and model parameters.
- Project it to each new completed candle.
- Check whether it remains valid.
- Monitor for body breakout.

### State 3: `BREAKOUT_TRIGGERED`

The latest completed candle has crossed and closed outside the structure.

Actions:

- Emit one signal.
- Record direction, boundary value, breakout candle, structure type, quality score, and age.
- Do not emit the same breakout on every following candle.

### State 4: `EXPANSION`

Price is moving away from the broken boundary.

Actions:

- Do not create a new range from the expanding highs/lows.
- Wait for a cooldown or compression criteria.

### State 5: `RESET`

Expansion has weakened and price is beginning to form a new structure.

Actions:

- Clear the old boundary.
- Return to `SEARCHING`.

---

## 19. Detailed Long-Side Process

### Horizontal resistance breakout

1. Search the historical window for at least three separated pivot highs.
2. Confirm that their prices cluster within the allowed ATR-normalized tolerance.
3. Confirm that the fitted slope is nearly zero.
4. Prefer a valid lower support cluster for a full horizontal range.
5. Confirm that candle bodies have not repeatedly closed above resistance.
6. Freeze the resistance zone.
7. Project the zone to the latest candle.
8. Require the latest bullish body to cross and close above the zone plus buffer.
9. Generate one long signal.
10. Enter expansion state and stop constructing new ranges temporarily.

### Descending resistance breakout

1. Detect at least three meaningful lower pivot highs.
2. Fit a robust linear regression through those highs.
3. Confirm a moderate negative slope.
4. Confirm low normalized fitting error.
5. Confirm that resistance remained above most previous bodies.
6. Extend resistance to the latest completed candle.
7. Require the latest bullish body to cross from below and close above it.
8. Generate one long signal.
9. Mark the original resistance as broken.
10. Suppress new range creation during upward expansion.

---

## 20. Detailed Short-Side Process

### Horizontal support breakdown

1. Search for at least three separated pivot lows.
2. Confirm that their prices cluster within tolerance.
3. Confirm near-zero slope.
4. Prefer a valid upper resistance cluster for a full range.
5. Confirm that candle bodies have not repeatedly closed below support.
6. Freeze the support zone.
7. Require the latest bearish body to cross and close below the zone minus buffer.
8. Generate one short signal.
9. Switch to expansion state.

### Ascending support breakdown

1. Detect at least three meaningful higher pivot lows.
2. Fit a robust linear boundary.
3. Confirm a moderate positive slope.
4. Confirm low normalized fitting error.
5. Confirm support remained under most previous bodies.
6. Extend support to the latest completed candle.
7. Require the latest bearish body to cross from above and close below it.
8. Generate one short signal.
9. Stop constructing fresh support curves while downside expansion continues.

---

## 21. Pseudocode for the Complete Decision Process

```python
def process_completed_candle(df, state, config):
    t = len(df) - 1

    # 1. Manage an already-triggered breakout/expansion.
    if state.mode == "EXPANSION":
        if expansion_has_ended(df, state, config):
            return reset_to_searching(state)
        return state, None

    # 2. Test an existing structure before finding a new one.
    if state.mode == "STRUCTURE_ACTIVE":
        structure = state.structure
        boundary_t = project_boundary(structure, t)

        if long_body_break(df.iloc[t], boundary_t, structure, config):
            signal = build_long_signal(df, t, structure, boundary_t)
            state.mode = "EXPANSION"
            state.breakout = signal
            return state, signal

        if short_body_break(df.iloc[t], boundary_t, structure, config):
            signal = build_short_signal(df, t, structure, boundary_t)
            state.mode = "EXPANSION"
            state.breakout = signal
            return state, signal

        if structure_is_still_valid(df, structure, t, config):
            return state, None

        state = reset_to_searching(state)

    # 3. Search for structure using only information confirmed before t.
    historical = df.iloc[:-1]
    window = historical.tail(config.lookback)
    pivots = detect_confirmed_pivots(window, config)

    candidates = []
    candidates += find_horizontal_ranges(window, pivots, config)
    candidates += find_descending_resistance(window, pivots, config)
    candidates += find_ascending_support(window, pivots, config)

    if config.allow_quadratic:
        candidates += find_stable_curved_boundaries(window, pivots, config)

    valid_candidates = [
        c for c in candidates
        if validate_structure(window, c, config)
    ]

    if not valid_candidates:
        state.mode = "SEARCHING"
        state.structure = None
        return state, None

    best = max(valid_candidates, key=lambda c: c.quality_score)
    state.mode = "STRUCTURE_ACTIVE"
    state.structure = best

    # Optional: evaluate the latest candle against the newly found structure,
    # provided the structure was fully defined before candle t.
    boundary_t = project_boundary(best, t)

    if long_body_break(df.iloc[t], boundary_t, best, config):
        signal = build_long_signal(df, t, best, boundary_t)
        state.mode = "EXPANSION"
        state.breakout = signal
        return state, signal

    if short_body_break(df.iloc[t], boundary_t, best, config):
        signal = build_short_signal(df, t, best, boundary_t)
        state.mode = "EXPANSION"
        state.breakout = signal
        return state, signal

    return state, None
```

---

## 22. Example Configuration for Initial Backtesting

These are starting values, not production recommendations.

```python
CONFIG = {
    "timeframe": "5m",
    "lookback": 40,
    "pivot_left": 2,
    "pivot_right": 2,
    "minimum_touches": 3,
    "preferred_touches": 4,
    "minimum_pivot_separation": 3,
    "atr_period": 14,
    "horizontal_slope_limit": 0.03,
    "directional_slope_limit": 0.12,
    "median_fit_error_limit_atr": 0.15,
    "max_fit_error_limit_atr": 0.35,
    "breakout_buffer_atr": 0.05,
    "maximum_prebreak_body_violations": 0,
    "minimum_quality_score": 70,
    "allow_quadratic": False,
    "expansion_cooldown_candles": 6,
}
```

After the linear version is stable, quadratic boundaries can be enabled behind strict validation.

---

## 23. Worked Choppy-Market Example

Assume a 5-minute NIFTY series produces these confirmed pivots:

```text
Pivot highs: 25,000, 25,008, 24,996, 25,004
Pivot lows:  24,882, 24,890, 24,878, 24,886
ATR(14):     40 points
```

### Upper boundary

```text
Median high = 25,002
High spread = 12 points = 0.30 ATR
```

### Lower boundary

```text
Median low = 24,884
Low spread = 12 points = 0.30 ATR
```

### Range height

```text
25,002 - 24,884 = 118 points = 2.95 ATR
```

If both fitted slopes are near zero, the system classifies this as a horizontal range.

Suppose the resistance tolerance is 6 points:

```text
Resistance zone: 24,996 to 25,008
```

Latest candle:

```text
Open  = 24,998
High  = 25,035
Low   = 24,994
Close = 25,028
```

If ATR is 40 and breakout buffer is `0.05 ATR`, the buffer is 2 points.

Required close:

```text
25,008 + 2 = 25,010
```

Actual close is 25,028, the body started inside/below the zone, and it closed bullish above the buffered upper boundary. This is a valid long body breakout.

If the candle instead had:

```text
High  = 25,035
Close = 25,004
```

it would be only a wick break and no long signal would be generated.

---

## 24. Worked Descending-Resistance Example

Confirmed swing highs:

```text
Candle 8:  25,020
Candle 16: 24,985
Candle 25: 24,950
Candle 34: 24,915
```

The points form a steady descending boundary. Assume the projected resistance at candle 40 is 24,890.

Latest candle:

```text
Open  = 24,878
Close = 24,912
```

With a 3-point buffer:

```text
Required close = 24,893
```

The body moved from below the resistance to above the buffered resistance. This creates a long breakout signal.

If the recent highs had instead been:

```text
25,020, 24,985, 25,040, 24,900
```

the sequence would be irregular, error would be high, and the candidate should be rejected rather than forcing a curve.

---

## 25. Worked Already-Broken Example

Assume the original resistance was 25,000 and the first valid breakout candle closed at 25,045.

Following closes:

```text
25,045
25,082
25,126
25,174
25,230
```

The strategy should remain in `EXPANSION`.

It must not:

- Fit an upward curve through these closes.
- Call the progressing highs a saturated range.
- Wait for another break above the newly fitted curve.
- Generate a late duplicate long entry.

Range searching should resume only when slope reduces, candle overlap increases, and new pivot highs/lows begin forming a separate compressed structure.

---

## 26. Range Expiry and Invalidations

An active structure cannot remain valid indefinitely.

Invalidate or expire it when:

- Maximum age is exceeded.
- Price closes through the opposite side before the intended breakout.
- Too many body violations occur.
- New pivots materially change the slope.
- The current boundary is too far from price to remain relevant.
- The range width expands beyond the allowed limit.
- The range contracts below tradable noise.
- The model changes classification, such as horizontal to steeply trending.

Suggested initial maximum age:

```text
3-minute chart: 60-100 candles
5-minute chart: 40-70 candles
```

This should be adjusted according to intraday session behaviour and whether structures are allowed to cross sessions.

For an intraday NIFTY strategy, it is generally cleaner to reset or specially handle boundaries at the start of a new trading session because overnight gaps can invalidate projected intraday structures.

---

## 27. Recommended Development Order

### Phase 1: Pivot extraction

- Implement confirmed pivot highs and lows.
- Plot them on historical candles.
- Verify that they identify meaningful swings without excessive noise.

### Phase 2: Horizontal range

- Cluster pivot highs and lows.
- Validate slope, dispersion, touches, separation, width, and age.
- Add body breakouts above/below zones.

### Phase 3: Directional boundaries

- Add descending resistance for long entries.
- Add ascending support for short entries.
- Normalize slope and distance using ATR.

### Phase 4: State management

- Add `SEARCHING`, `STRUCTURE_ACTIVE`, and `EXPANSION` states.
- Prevent repeated and late breakout signals.

### Phase 5: Robust scoring

- Add quality scores.
- Store rejection reasons for debugging.
- Compare accepted and rejected candidates visually.

### Phase 6: Optional curves

- Only after straight lines have been tested.
- Compare linear and quadratic fitting error.
- Reject unstable curvature.

### Phase 7: Later filters

Only after the price-structure model is reliable, consider:

- Volume confirmation.
- RSI regime/filter.
- Time-of-day filters.
- Retest entries.
- Stop-loss and exit logic.

---

## 28. Backtesting Requirements

A valid backtest must avoid future leakage.

### Required safeguards

1. Confirm pivots only after the required right-side candles exist.
2. Form a structure only from points available at that time.
3. Freeze the model before evaluating a breakout candle.
4. Generate the signal at candle close if candle-close confirmation is required.
5. Enter no earlier than the next executable price unless the system models close execution accurately.
6. Include slippage and costs.
7. Record missed breakouts, false breakouts, duplicate breakouts, and late signals separately.

### Metrics to record

- Number of valid structures.
- Percentage of windows returning `NO_STRUCTURE`.
- Breakouts per structure type.
- False-break rate.
- Maximum favourable excursion after breakout.
- Maximum adverse excursion after breakout.
- Number of late signals blocked by expansion logic.
- Average structure age and touches.
- Performance by 3-minute versus 5-minute timeframe.
- Performance by time of day.

A high `NO_STRUCTURE` percentage is not necessarily a failure. It can indicate that the algorithm is correctly refusing to force patterns.

---

## 29. Common Failure Modes

### Overfitting every window

A line or curve is always returned, even when the data is random.

**Fix:** Minimum quality thresholds and an explicit `NO_STRUCTURE` output.

### Using breakout candles in the fit

The boundary moves because the breakout candle changes the model.

**Fix:** Fit from data confirmed before the latest candle.

### Using every candle high/low

Normal noise creates unstable boundaries.

**Fix:** Use separated pivots or robust clustering.

### Accepting two-touch lines

Any two points create a perfect line.

**Fix:** Require at least three independent touches.

### Treating steep trend as a range

The market has already moved into expansion.

**Fix:** Apply normalized slope and expansion-state filters.

### Counting wick breaks as body breakouts

Temporary rejection is incorrectly treated as acceptance.

**Fix:** Require a close outside and preferably a body crossing.

### Repeated signals after one breakout

Each continuation candle triggers another entry.

**Fix:** Use a state machine and emit only one event per structure.

### Using one universal NIFTY point threshold

Market volatility changes across days.

**Fix:** Normalize slope, error, zone width, and breakout buffer using ATR.

---

## 30. Final Consolidated Rules

The complete strategy can be summarized as follows:

1. Evaluate on every newly completed candle.
2. Do not construct boundaries from every candle.
3. Detect confirmed, separated swing highs and lows.
4. Search only within a defined historical window.
5. Accept horizontal ranges, descending resistance, or ascending support.
6. Use a mathematical curve only when it is demonstrably more stable and accurate than a line.
7. Require at least three independent touches; prefer four or more.
8. Validate slope, fitting error, duration, spacing, and historical body integrity.
9. Represent horizontal boundaries as zones rather than exact prices.
10. Freeze the validated structure before testing the latest candle.
11. Require a candle-body close beyond the boundary plus a small normalized buffer.
12. Ignore wick-only breaks.
13. Emit only one breakout signal per structure.
14. After breakout, classify the market as expansion.
15. Do not fit a new range through rapidly increasing higher highs or decreasing lower lows.
16. Resume structure detection only after a new compression begins.
17. If no accepted pattern exists, return `NO_STRUCTURE` and skip the trade.
18. Add volume and RSI only after the price-structure logic is proven.

---

## 31. Final Opinion

The proposed thought process is sound: the system should not search for a curve merely because a new candle has arrived. It should continuously ask whether a recognizable and statistically controlled structure exists.

For choppy markets, use low-slope horizontal resistance and support zones. For directional compression, use descending resistance for potential long breakouts and ascending support for potential short breakdowns. If price begins creating aggressive higher highs or lower lows, treat that as expansion and assume the original breakout has already happened.

The strongest design decision is not the curve formula. It is the permission to say:

> There is no valid structure here, so no range will be created and no trade will be taken.

That rule prevents forced patterns, late entries, duplicate breakouts, and much of the overfitting that would otherwise affect this strategy.
