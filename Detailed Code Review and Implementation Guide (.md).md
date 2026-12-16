# Dynamic-First Hybrid Range: Code Review and Implementation Guide

**Scope:** Range formation only. No entry, exit, RSI, or volume logic.  
**Deliverables:** `dynamic_dominant_range.py`, `test_dynamic_dominant_range.py`.  
**Status:** A working research prototype with a synthetic unit test; not validated on real NIFTY data.

## 1. Direct answer to your questions

**Your concern is correct.** The supplied implementation can be strongly Gaussian-dominated, even when the structure detector finds meaningful pivots. It also does **not** guarantee that the plotted final upper/lower boundaries touch actual pivot highs/lows.

You want the opposite priority:

1. Search for a real dynamic structure based on actual candle highs/lows.
2. If valid, use that dynamic boundary as the primary plotted curve.
3. If a side has no valid structure, let the existing Gaussian complete that side.
4. Do not force a curve during expansion or irregular structure.
5. Preserve a continuous upper/lower output, but mark when it is Gaussian fallback rather than validated structure.

This revised prototype follows that priority. **It does not guarantee a mathematically smooth curve across every transition or a complete dynamic structure in every market.** Such guarantees conflict with the rule against forced fitting.

## 2. Precise review of your existing code

### Issue A: `_structure_weight()` suppresses structural influence

Original logic:

```python
improvement = np.clip(
    (gaussian_error - boundary.fit_error)
    / max(gaussian_error, _MEDIAN_ERROR_LIMIT), 0.0, 1.0
)
return float(boundary.confidence * improvement)
```

If Gaussian error is equal to or less than structural fitting error, the structure weight is zero. Even if the structure is valid, Gaussian wins. If improvement is only 20% and confidence is 0.8, the weight is 0.16: the final boundary is **84% Gaussian**. This contradicts your desired hierarchy.

**Replacement:** A validated structure is primary by default (`structure_weight=1.0`); Gaussian is fallback when no valid structure exists. A configurable weight such as 0.95 is available if you later prefer 5% Gaussian influence, but then the plotted hybrid will not touch the pivot exactly.

### Issue B: Least-squares regression does not necessarily touch highs/lows

Original `_fit_boundary()` uses a median for horizontal pivots and a mean-derived intercept for directional pivots. Both minimize central error, not envelope contact. For upper highs `[100, 101, 99]`, the median is 100 and the upper boundary is **below** the high 101. A regression can likewise run through the middle of highs.

**Replacement:** Fit the permitted slope, then anchor its intercept to the extreme residual:

- Upper: `intercept = max(high_at_pivot - slope * x_at_pivot)`.
- Lower: `intercept = min(low_at_pivot - slope * x_at_pivot)`.

This guarantees at least one pivot **touch** of each accepted raw structural boundary, and no selected pivot high above the upper fitted line or selected pivot low below the lower fitted line at their pivot timestamps. It does not guarantee all pivots touch exactly; the remaining pivots must be within a configurable ATR tolerance. This is a realistic, non-forced definition of multi-touch structure.

### Issue C: Double smoothing pulls boundaries away from pivots

Original code first blends with Gaussian and then applies `_OUTPUT_ALPHA=0.35` to the result. Only 35% of the new target appears on the current candle; 65% comes from the previous output. The final line can remain far from the structural highs/lows even when the fit is good.

**Replacement:** When a valid structure exists, plot its current projected value directly (default 100% structural influence). Smooth only the Gaussian fallback side to reduce discontinuity. Note: this prioritizes pivot fidelity over perfectly smooth switching, and some transition jumps can remain.

### Issue D: Expanding market sets both weights to zero

The original `_is_expanding()` branch unconditionally uses Gaussian. This can be appropriate **if no fresh valid structure exists**, but it makes Gaussian the dominant method throughout all detected expansion, and may lag actual highs/lows.

**Replacement:** Expansion still suppresses forced structural fitting. Gaussian supplies the envelope for those periods. This is an intentional exception to dynamic dominance, not a defect: the dynamic model must not invent a structure after breakout.

### Issue E: The width check discards both structural boundaries

Original:

```python
if target_upper - target_lower < minimum_width:
    target_upper = current_upper
    target_lower = current_lower
    upper_weight = 0.0
    lower_weight = 0.0
```

Even one good structural side is discarded because the opposite side is incompatible. This unnecessarily restores Gaussian dominance.

**Replacement:** Preserve a valid structural side and adjust only the missing fallback side when possible. If **both** structural sides conflict, mark `CONFLICT` and repair the envelope. A conflict means that the two independently fitted sides are not jointly valid; it must be reviewed.

### Issue F: Quality and slope thresholds can reject valid structures

The original slope score penalizes any nonzero slope, while the regime logic may include irrelevant older candles. Touch counts, fit errors, and body violations can combine to reject a good directional structure. The revised prototype uses slightly more permissive *research defaults*, but still rejects invalid candidates.

**Caution:** Loosening every threshold would simply force more bad ranges. Review rejection reasons and historical charts before further changes.

### Issue G: Regime search is not a complete market-regime model

The supplied `_recent_regime_start()` compares slope and center; `_is_expanding()` checks directional closes and displacement. These are useful, but do not fully measure overlap, change-point persistence, or historical range validity. The revised prototype adds directional efficiency to expansion detection but retains a lightweight backward segmentation method. This is an area for a later, carefully tested improvement.

### Issue H: Supported timeframes

Original entry point allows only 1m and 3m. The revised code allows **1m, 3m, and 5m**, with separate maximum lookback settings. Confirm which timeframes your Streamlit chart actually uses before integration.

## 3. What the updated code actually changes

| Behaviour | Original | Revised |
|---|---|---|
| Priority | Gaussian unless structure wins comparison | Validated structure first |
| Default structural weight | Often small/zero | 1.0 when valid |
| Upper fitting | Median/least-squares middle | High-pivot envelope anchored |
| Lower fitting | Median/least-squares middle | Low-pivot envelope anchored |
| Multiple touches | Fit-error proximity | Explicit ATR touch count |
| Structural smoothing | Gaussian blend plus output EMA | No output EMA on valid structural side |
| Missing structure | Gaussian | Gaussian fallback |
| Width conflict | Reset both sides to Gaussian | Preserve one valid side; flag two-side conflict |
| Diagnostics | Final columns only | Raw structural sides, weights, scores, types, regime |
| Existing Gaussian | Preserved | Preserved |
| Trading signals | None | None |

## 4. High/low touch logic in detail

Suppose five upper pivots are `[25000, 25008, 24998, 25005, 25002]`. For a horizontal upper boundary, the revised engine anchors the line at **25008**, not the median 25002.6. Other highs are 0–10 points below the line. If ATR=40 and touch tolerance=0.15 ATR (6 points), only highs within 6 points of 25008 count as touches. At least three touches are required. The boundary will be rejected if the other pivot errors are too large.

For descending resistance, estimate a moderate negative slope from pivot highs. Shift the line vertically upward until it contacts the highest residual pivot. This gives a line above or touching all selected pivot highs. The inverse operation anchors ascending support to the lowest residual pivot.

**Critical distinction:** Touching one pivot exactly plus several within tolerance is not the same as passing through every high or low. Requiring exact interpolation through all pivots would overfit noise and violate the original design objective.

**Causality:** The latest completed candle is not used to fit the structural boundary displayed at that candle. Two-right-candle pivots are only used after confirmation. Therefore a line may touch a past high at the actual pivot timestamp but not have been available to display as a confirmed structure at that earlier timestamp. The plotted output is a real-time causal series, not a retrospectively drawn perfect line.

## 5. Gaussian fallback and continuity

When a valid upper structure exists, `DYNAMIC_HYBRID_SMAX` follows it. When the upper structure is missing, the Gaussian SMAX is used, optionally smoothed from the prior published upper value. Lower works independently. Thus one side can be structure-based while the other uses Gaussian.

When both structural sides are absent, the continuous Gaussian envelope remains. The status column is `WARMUP`, `STRUCTURE_SEARCH`, or `EXPANSION`, not a false claim of validated structure. When one or both sides exist, the status is `STRUCTURE_VALID`. When both conflict, status is `CONFLICT`.

There is a deliberate trade-off: default structure weight 1.0 makes accepted raw structural values geometrically faithful, but a change from Gaussian to a distant structural line may create a visible jump. The prototype does not solve the full transition optimization problem. A later controller can use a short transition with a maximum permitted error from structural pivots and explicit transition state.

## 6. Files and integration

Copy `dynamic_dominant_range.py` into your application, for example as `range_engine/dynamic_dominant_range.py`.

Use it after your existing Gaussian code has populated `SMAX` and `SMIN`:

```python
from range_engine.dynamic_dominant_range import (
    add_dynamic_hybrid_channel, RangeConfig
)

config = RangeConfig(structure_weight=1.0)
df = add_dynamic_hybrid_channel(df, timeframe_minutes=3, config=config)
```

The function **returns a new DataFrame**, unlike your original in-place mutating function. Assign the result back to `df` as above. The original `SMAX` and `SMIN` remain unchanged.

Plot `DYNAMIC_HYBRID_SMAX` and `DYNAMIC_HYBRID_SMIN` as the final envelope, and optionally plot `DYNAMIC_STRUCTURE_SMAX` / `DYNAMIC_STRUCTURE_SMIN` to inspect raw accepted structural values. Compare against existing `SMAX` / `SMIN` rather than removing them immediately.

## 7. Output columns

| Column | Meaning |
|---|---|
| `DYNAMIC_HYBRID_SMAX` | Final upper envelope |
| `DYNAMIC_HYBRID_SMIN` | Final lower envelope |
| `DYNAMIC_STRUCTURE_SMAX` | Accepted raw upper structure, NaN if none |
| `DYNAMIC_STRUCTURE_SMIN` | Accepted raw lower structure, NaN if none |
| `DYNAMIC_UPPER_WEIGHT` | 1.0 if upper structure used at default settings, else 0 |
| `DYNAMIC_LOWER_WEIGHT` | Same for lower |
| `DYNAMIC_UPPER_QUALITY` | Structure upper score, NaN if absent |
| `DYNAMIC_LOWER_QUALITY` | Structure lower score, NaN if absent |
| `DYNAMIC_UPPER_TYPE` | Horizontal resistance, descending resistance, or NONE |
| `DYNAMIC_LOWER_TYPE` | Horizontal support, ascending support, or NONE |
| `DYNAMIC_REGIME` | WARMUP, STRUCTURE_SEARCH, STRUCTURE_VALID, EXPANSION, CONFLICT |

## 8. Test performed

A controlled **synthetic** 45-candle dataset was created with repeated upper pivots at 100 and lower pivots at 90. Gaussian upper/lower were intentionally set to 110 and 80. With the test's permissive quality threshold, the structural upper and lower fitted exactly at 100 and 90, and both sides received structural influence. The test also checked positive envelope width and preservation of original Gaussian inputs.

The test uses `RangeConfig(minimum_quality=50)` to make the fixture deterministic. That is not a recommendation to reduce the production quality threshold.

Run:

```bash
python test_dynamic_dominant_range.py
```

**This does not establish market accuracy.** There is no real NIFTY historical data attached, so real-data alignment, transition smoothness, and regime robustness remain untested.

## 9. Known limitations of this revision

1. Only horizontal resistance/support and moderate descending-resistance/ascending-support are supported. Curved quadratic structures are not yet implemented.
2. Dynamic segmentation is heuristic, not a formally validated change-point detector.
3. Structural sides are recomputed from historical pivots each candle. The outputs are causal, but accepted lines can change between consecutive candles; there is not yet a persistent structure-ID state machine.
4. There is no explicit transition-quality optimization. Structural priority can cause jumps.
5. Conflict repair can move the final envelope away from one or both structural anchors. Inspect `CONFLICT` periods.
6. A pivot is known only after right-side confirmation, so historical live output cannot be expected to pass through every retrospectively identified pivot.
7. The code assumes the supplied Gaussian SMAX/SMIN are already causal and correctly aligned. That upstream implementation was not supplied.
8. The code resets its state at each calendar date and does not carry structures overnight.
9. The code uses session-local ATR and requires all supplied values finite. Warmup/NaN Gaussian data must be handled upstream or excluded.
10. Parameters are unoptimized. Do not infer financial performance from a visually attractive range.

## 10. Next implementation iteration after chart review

1. Compare original Gaussian, raw structure, and final hybrid on real 1m/3m/5m candles.
2. Log why each structural side was rejected: touches, fit error, slope, violations, expansion, age.
3. Add persistent structure IDs with confirmation, active, expired, and invalid states to prevent frequent boundary refits.
4. Add transition handling with an explicit geometric-error budget: prioritize pivot contact while controlling jumps.
5. Improve backward search with candle overlap, directional efficiency, and sustained change-point detection.
6. If necessary, support stable piecewise-curved boundaries only after lines and zones are proven insufficient.
7. Compare boundary alignment, roughness, lag, width efficiency, and structural coverage on walk-forward NIFTY history.

## 11. Final recommendation

**Your diagnosis is correct:** the old weighting and double smoothing favour Gaussian and undermine contact with real highs/lows. The revised design deliberately makes validated dynamic boundaries primary and uses Gaussian to fill missing sides/periods. The key compromise is that exact pivot anchoring, continuous fallback, and perfectly smooth transitions cannot all be guaranteed simultaneously. The next engineering priority is to make structure persistence and transition handling robust on real charts, without reintroducing forced fitting.
