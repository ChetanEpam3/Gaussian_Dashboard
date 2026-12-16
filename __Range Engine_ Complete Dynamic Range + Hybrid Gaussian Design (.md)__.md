# Range Engine: Dynamic Market-Structure Ranges and Hybrid Gaussian Envelope

**Version:** 2.0, expanded design document  
**Scope:** Range formation, upper/lower boundary accuracy, continuity, smoothness, regime adaptability, and evaluation.  
**Status:** Concept and research specification, not implemented or validated trading logic.

> **Preservation note:** The previous Markdown file is not mounted in this workspace. This edition reconstructs and retains its full conceptual scope, examples, candidate rules, pseudocode, configurations, development phases, and backtesting considerations from the conversation, then adds the complete hybrid-Gaussian discussion. It is not a byte-for-byte preservation of the earlier file. Numerical thresholds are hypotheses for testing, not proven NIFTY settings.

# Part I. Original Dynamic Range and Market-Structure Design

## 1. Objective and scope

The original objective is to identify meaningful price boundaries from previous highs, lows, lower highs, and higher lows, rather than forcing a fitted curve through every candle. The desired output is a range or a one-sided resistance/support boundary that can be extended to the latest completed candle. The initial conversation discussed body breakouts as a downstream use case. **The current phase is limited to range formation:** breakout detection is documented for completeness, but entries, buy/sell decisions, volume, RSI, and execution are deferred.

The central principles are:

1. Evaluate the market at each newly completed candle, but do **not** force a new curve on each candle.
2. Use a small recent window first; extend backward only while the same relevant regime persists.
3. Find structural swing highs/lows rather than treating all candle highs/lows as equally important.
4. Recognize horizontal saturation, descending resistance, and ascending support; allow optional genuine curved compression later.
5. Require evidence of repeatable structure, acceptable slope, touch spacing, and small fit error.
6. Reject steep, already-expanded, or irregular price sequences as range candidates.
7. Keep the latest boundary independent of the candle being evaluated, avoiding future leakage and self-adjusting fits.
8. Allow `NO_STRUCTURE` rather than fitting the least-bad line.

## 2. Why not use every candle as a curve anchor?

Every candle has a high and low, but consecutive candles from one swing are not independent tests of a boundary. Using every high can amplify noise, overweight a single run, create a mathematically excellent but meaningless fit, and allow one wick to bend the curve. **Inspect all candles for regime classification and violations; fit boundaries using selected, confirmed structural points.**

A simple pivot-high candidate at index `i` has a high above the two highs to its left and at least as high as the two to its right. A pivot low is the inverse. A two-right-candle confirmation means that the pivot at `i` becomes known only at `i+2`. Do not backdate its availability.

```python
pivot_high_i = (high[i] > high[i-1] and high[i] > high[i-2]
                and high[i] >= high[i+1] and high[i] >= high[i+2])
pivot_low_i  = (low[i] < low[i-1] and low[i] < low[i-2]
                and low[i] <= low[i+1] and low[i] <= low[i+2])
```

One-left/one-right pivots are faster but noisier. Two-left/two-right is an initial research setting, not a universal choice.

## 3. Three primary structure types

### 3.1 Horizontal choppy or saturated range

Example confirmed highs: **25,000, 25,010, 24,995, 25,005, 25,000**.  
Example confirmed lows: **24,880, 24,890, 24,885, 24,895, 24,880**.

The highs cluster near 25,000 and lows near 24,885. Both boundaries have approximately zero slope. Rather than draw a line through every candle, form an upper resistance zone and a lower support zone using robust pivot statistics such as the median and a volatility-scaled tolerance.

```text
Upper resistance zone: approximately 24,995 to 25,010
     Price oscillates inside the structure
Lower support zone:    approximately 24,880 to 24,895
```

A two-sided horizontal range should have independently validated upper and lower clusters, a meaningful width, and enough time between touches. One tight group of highs without meaningful lows may be a one-sided resistance level, not a confirmed full range.

### 3.2 Descending resistance, based on lower highs

Example pivot highs: **25,000 → 24,960 → 24,925 → 24,890**. Repeated rallies stop at progressively lower prices. Fit a modest negative-slope upper boundary through the confirmed highs, extending it only while it remains relevant. This is a valid directional-compression boundary, not necessarily a complete two-sided range.

### 3.3 Ascending support, based on higher lows

Example pivot lows: **24,800 → 24,840 → 24,875 → 24,910**. Repeated pullbacks stop at progressively higher prices. Fit a modest positive-slope lower boundary through confirmed lows. The upper side may be irregular and need not be invented.

### 3.4 Optional curved compression

A sequence such as **25,000 → 24,950 → 24,920 → 24,905 → 24,898** may have genuinely decelerating descent. A quadratic curve can sometimes describe this better than a straight line. But quadratic fitting is more prone to overfitting and unstable extrapolation. Require more pivots (e.g. five), a material improvement over a linear fit (e.g. 20–25% lower held-out or leave-one-out error), bounded curvature, and stability when one pivot is removed. **Start with lines and zones; do not start with polynomials.**

## 4. Slope: horizontal, directional compression, and expansion

Raw points per candle are instrument- and volatility-dependent. Normalize slope by contemporaneous ATR:

\[
s_{norm} = \frac{\text{fitted slope in points/candle}}{ATR(14)}
\]

Illustrative categories only:

| Normalized absolute slope | Candidate interpretation |
|---|---|
| ≤ 0.03 ATR/candle | Nearly horizontal |
| 0.03–0.12 ATR/candle | Moderate directional compression |
| > 0.12 ATR/candle | Steep, investigate expansion or reject |

A steep rising upper boundary built from rapidly increasing higher highs is not the desired long-side resistance range. A steep falling lower boundary built from rapidly decreasing lower lows is not the desired short-side support range. Importantly, slope alone cannot prove breakout: compare directional closes, displacement from the old boundary, candle overlap, and historical regime.

## 5. Candidate quality and rejection

A line through two points is trivial. Initial acceptance criteria:

- At least **three independent** pivot touches; four or five preferred.
- Pivots separated by at least three candles initially, to avoid counting one swing repeatedly.
- Small median and maximum absolute pivot-to-boundary error, normalized by ATR.
- Acceptable slope and duration; no extreme outlier controlling the fit.
- Prior candle bodies mostly on the expected side of the boundary.
- For a full range, sensible upper/lower ordering and width.
- No evidence the structure was decisively broken several candles ago.

Illustrative fit checks:

```python
median(abs(pivot_price - boundary_at_pivot) / atr_at_pivot) <= 0.15
max(abs(pivot_price - boundary_at_pivot) / atr_at_pivot) <= 0.35
```

`R²` can help with directional regression but is not sufficient for near-flat clusters. Use absolute fit error, independent touches, age, spacing, boundary violations, and width together.

Reject a candidate if it has too few touches, highly irregular pivots, extreme slope or curvature, repeated historical body crossings, excessive age, tiny noise-level width, excessive width, or a prior confirmed break. Do **not** choose the best bad candidate: return `NO_STRUCTURE`.

## 6. Two-sided range versus one-sided boundary

- **Horizontal range:** preferably requires both an upper resistance zone and a lower support zone.
- **Descending resistance:** upper-only structure is acceptable; do not fabricate lower support.
- **Ascending support:** lower-only structure is acceptable; do not fabricate upper resistance.

Range width = upper boundary minus lower boundary. A preliminary test interval might be 0.8–4.0 ATR for a full intraday range, subject to instrument and timeframe validation. One-sided structure quality and full-range quality must be reported separately.

## 7. The original body-break concept (retained, deferred)

The earlier design intended a breakout to be a **body crossing**, not a wick excursion. For an existing upper boundary `R_t`, a strict candidate was `open_t <= R_t` and `close_t > R_t + buffer`, with bullish body. For a lower boundary `S_t`, `open_t >= S_t` and `close_t < S_t - buffer`, with bearish body. A small example buffer was 0.05 ATR, potentially testing 0.03–0.15 ATR. A candle with high above resistance but close back below is not a confirmed body breakout.

This logic is retained to explain why structure boundaries must be fitted **before** the latest candle is tested. It is **not part of the current hybrid range-quality objective**, and no entry rules are being selected here.

## 8. Breakout already happened: do not retrofit an old range

If old resistance was around **25,000** and subsequent closes are **25,040 → 25,080 → 25,130 → 25,190 → 25,250**, connecting the advancing highs and calling the result a fresh saturated range is misleading. Likewise, falling closes **24,800 → 24,750 → 24,690 → 24,620 → 24,550** indicate downside expansion rather than a new stable lower boundary.

A useful conceptual state progression:

`COMPRESSION → VALID_STRUCTURE → BREAK/TRANSITION → EXPANSION → RE-COMPRESSION → NEW_STRUCTURE`

Expansion indicators (price-only): directional close sequences, higher highs or lower lows, increasing normalized slope, reduced overlap, and distance from the old boundary (e.g. 0.75–1.5 ATR as a candidate test band). None alone guarantees expansion. Suppress new structure-fitting during clear expansion, then resume only after genuine new compression develops.

## 9. Dynamic backward search: the three latest-candle cases

**Do not assume choppy or breakout regimes last a fixed number of candles.** Start with a short recent segment, then examine older segments until the current regime no longer applies. Use a maximum historical cap to prevent infinite searching.

### Case A: Recent candles are nearly horizontal

Recent 8–12 candles have low slope and high overlap. Older adjacent candles show the same behaviour. Expand backward while the pivots, dispersion, and slope remain compatible. When an older segment shows strong directional movement or different structure, stop. The current range begins near that transition; older data is out of scope.

### Case B: Recent candles show steep directional expansion

Recent 6–12 candles have high slope, repeated directional progress, and low overlap. An earlier adjacent segment has low slope and compression. This indicates the range likely ended before the latest candles. **Do not extend the old structural boundary as an active range** or create a new range through the expansion candles. The old boundary can remain a historical reference.

### Case C: Recent candles show moderate directional chop

Recent candles have a moderate rising/falling slope, neither horizontal nor strongly expanding. Expand backward and compare the same-side pivot slopes. Continue while a coherent descending resistance or ascending support persists. Stop when the slope changes sharply, pivots cease to align, or the older segment belongs to another regime. This may produce one valid side without a valid opposite side.

### Practical search procedure

1. Start from the latest **completed** candle; use data available at that time.
2. Test an initial window, e.g. 8–12 candles, for price-regime diagnostics.
3. Extend backward in blocks, e.g. 8–12 candles each, up to a capped lookback.
4. Compare normalized slopes, dispersion, directional progress, pivot consistency, and overlap across adjacent blocks.
5. Stop at a sustained regime change rather than at the first single noisy candle.
6. Within the resulting relevant region, fit only confirmed structural pivots.
7. Validate the candidate or return `NO_STRUCTURE`.

Overlapping and nonoverlapping windows can give different slopes; compare like with like. A simple doubling scheme (12, 24, 36, 48) is an initial alternative but can blur the exact change point. A more rigorous later option is online change-point detection with a minimum segment duration.

## 10. Initial lookback and configuration candidates

The prior design also considered fixed candidate windows for comparison:

| Timeframe | Short | Standard | Long |
|---|---:|---:|---:|
| 3-minute | 30 | 50 | 80 candles |
| 5-minute | 24 | 40 | 60 candles |

These are caps or candidate windows, not claims that a regime has that duration. An example first-pass configuration:

```python
CONFIG = {
    'timeframe': '5m', 'lookback': 40,
    'pivot_left': 2, 'pivot_right': 2,
    'minimum_touches': 3, 'preferred_touches': 4,
    'minimum_pivot_separation': 3,
    'atr_period': 14,
    'horizontal_slope_limit_atr_per_candle': 0.03,
    'directional_slope_limit_atr_per_candle': 0.12,
    'median_fit_error_limit_atr': 0.15,
    'max_fit_error_limit_atr': 0.35,
    'minimum_quality_score': 70,
    'allow_quadratic': False,
    'expansion_cooldown_candles': 6,
    # Original downstream breakout research, currently deferred:
    'breakout_buffer_atr': 0.05,
}
```

## 11. Candidate structure scoring

Illustrative 100-point structure score:

| Component | Points |
|---|---:|
| Independent touches | 30 |
| Fitting error | 25 |
| Pivot separation | 10 |
| Duration | 10 |
| Slope suitability | 15 |
| Prior boundary integrity | 10 |

A threshold such as 70/100 can be tested, not assumed optimal. Tie-break by fewer body violations, smaller normalized error, more independent touches, valid duration, and recency. Keep the full reason for acceptance/rejection for debugging.

## 12. Original state-machine design

- `SEARCHING`: find pivots and candidates; accept only validated structures.
- `STRUCTURE_ACTIVE`: hold a frozen model fitted from previously available points; project forward.
- `BREAKOUT_TRIGGERED`: downstream event, documented but deferred in the current phase.
- `EXPANSION`: suppress forced new structural ranges.
- `RESET`: retire stale structure and resume search after compression returns.

When an active boundary expires, invalidates, or becomes too distant, do not silently redraw its historical values. Record its validity interval and create a new version.

## 13. Original process pseudocode (conceptual)

```python
def update_structure(completed_history, state, config):
    if state.mode == 'EXPANSION':
        if new_compression_is_confirmed(completed_history, config):
            state = reset_to_searching(state)
        else:
            return state, None

    if state.mode == 'STRUCTURE_ACTIVE':
        if still_valid(state.structure, completed_history, config):
            return state, state.structure
        state = reset_to_searching(state)

    region = find_recent_relevant_regime(completed_history, config)
    pivots = detect_confirmed_pivots(region, config)
    candidates = (
        horizontal_ranges(region, pivots, config)
        + descending_resistance(region, pivots, config)
        + ascending_support(region, pivots, config)
    )
    if config['allow_quadratic']:
        candidates += stable_curved_candidates(region, pivots, config)
    valid = [c for c in candidates if validate(c, region, config)]
    if not valid:
        return state, None  # NO_STRUCTURE
    chosen = max(valid, key=lambda c: c.quality_score)
    return activate(chosen, state), chosen
```

For later breakout research, evaluate a newly completed candle against the **previously fitted** boundary, not a fit that includes the same candle. No retroactive pivot confirmation or historical boundary rewriting.

## 14. Worked original examples

### Horizontal range

Pivot highs: 25,000, 25,008, 24,996, 25,004.  
Pivot lows: 24,882, 24,890, 24,878, 24,886.  
ATR = 40.

Median high = 25,002; median low = 24,884; approximate range height = 118 points = 2.95 ATR. With illustrative ±6-point resistance tolerance, upper zone is 24,996–25,008. A candle opening 24,998 and closing 25,028 is above the buffered zone (25,008 + 2), whereas a candle whose high is 25,035 but close is 25,004 is only a wick excursion. These examples explain structural relevance; signal execution is deferred.

### Descending resistance

Confirmed highs at candles 8, 16, 25, 34: **25,020; 24,985; 24,950; 24,915**. If the projected resistance at candle 40 is 24,890, it remains a plausible upper boundary while fit quality is good. A wildly irregular sequence such as **25,020; 24,985; 25,040; 24,900** should be rejected, not smoothed into an arbitrary curve.

### Already-broken structure

Old resistance 25,000, first break around 25,045, then 25,082, 25,126, 25,174, 25,230. This is expansion, not evidence for a new rising resistance range. The historical range may be retained for analysis, but it is no longer the current structural envelope.

## 15. Range expiry and failure modes

Expire or invalidate on excessive age, repeated body crossings, extreme width changes, sharp slope changes, price far from the old boundary, or session discontinuities. Research caps might be 60–100 candles on 3-minute and 40–70 on 5-minute charts. Handle the NIFTY session boundary explicitly; overnight gaps should not be treated as ordinary continuous intraday candles.

Failure modes: fitting every candle, counting adjacent highs as independent touches, fitting a line from two points, extrapolating a quadratic too far, mistaking steep trend for compression, counting wick breaks as body breaks, and using the latest candle in its own model fit.

## 16. Original research and development sequence

1. Implement and visually audit pivot extraction.
2. Implement horizontal upper/lower zones.
3. Add descending resistance and ascending support.
4. Add adaptive backward search and regime segmentation.
5. Add state management, expiry, and rejection reasons.
6. Add candidate scoring and stability tests.
7. Optionally compare linear versus quadratic compression curves.
8. Backtest without look-ahead; later consider volume, RSI, entries, exits, and other trading decisions separately.

Measure structure coverage, `NO_STRUCTURE` rate, touches, age, fitting error, false classifications, late detection, and 3-minute versus 5-minute behaviour. A high rejection rate is not inherently bad when it prevents invented patterns.

---

# Part II. New Hybrid Gaussian + Market-Structure Range Design

## 17. New objective: one continuous, adaptive upper/lower envelope

The existing Gaussian Range Engine already produces **SMAX** (upper) and **SMIN** (lower), controlled by three inputs. The exact formula and parameter identities are not confirmed in this document; do not assume they are a standard Gaussian moving average, Gaussian filter, or a particular channel formula. Preserve the current implementation unchanged as a baseline until its source is inspected.

The proposed hybrid should output:

- `HYBRID_SMAX[t]`: one continuous upper boundary.
- `HYBRID_SMIN[t]`: one continuous lower boundary.
- Independent upper and lower structural confidence.
- Current regime and method-influence diagnostics.
- `NO_STRUCTURE` where the structural model has no defensible boundary, **without** leaving a gap in the displayed hybrid envelope.

**Current objective is only formation, geometric fidelity, smoothness, and adaptability.** Entry signals and buy/sell rules are not being designed in this phase.

## 18. Why the methods are complementary

| Dimension | Existing Gaussian | New structure model |
|---|---|---|
| Continuous per-candle output | Yes, by design | Not guaranteed |
| Smooth movement | Often an advantage | Requires careful transitions |
| Repeated swing-high/low alignment | Not guaranteed | Directly targeted |
| Horizontal saturation | May drift/oscillate | Strong candidate |
| Descending resistance | May lag pivot sequence | Strong candidate |
| Ascending support | May lag pivot sequence | Strong candidate |
| Steep expansion | Potential continuous tracking | Should avoid forced fitting |
| No coherent pivots | Still produces envelope | Returns `NO_STRUCTURE` |

**Do not hard-code “Gaussian for every breakout, structure for every choppy market.”** Both models must be evaluated against actual boundary quality. Gaussian may be excellent in some sideways markets and poor during some rapid expansions.

## 19. Crucial architecture choice: evaluate upper and lower independently

A market may have descending highs and flat lows, or flat highs and rising lows. One regime label for the entire range is insufficient.

Example:

- Highs: **25,100 → 25,075 → 25,045 → 25,020** (descending resistance).
- Lows: **24,900 → 24,905 → 24,895 → 24,910** (roughly horizontal support).

The structure model may be excellent for the upper boundary, while Gaussian may better represent the lower. Maintain independent confidence scores and weights:

- `Q_GU`, `Q_SU`: Gaussian-upper and structure-upper quality.
- `Q_GL`, `Q_SL`: Gaussian-lower and structure-lower quality.
- `w_U`, `w_L`: structure influence on upper and lower sides.

Do not require the two weights to be equal. Evaluate the joint envelope afterward to ensure a coherent width and ordering.

## 20. How to evaluate boundary quality

### 20.1 Structural alignment

Measure distance between confirmed swing highs and upper boundary, and confirmed swing lows and lower boundary. Normalize by ATR, use robust median error, and check outliers. Example repeated highs **25,000, 25,005, 24,995, 25,010** favour a stable resistance near 25,002 if Gaussian SMAX oscillates much farther away. Avoid scoring a model solely on the pivots used to fit it; use withheld pivots or forward observations.

### 20.2 Stability and unnecessary fluctuations

Measure first differences and second differences of the boundary. Penalize high-frequency direction reversals and curvature not supported by price structure. Do not reward a perfectly flat line that has drifted far away from meaningful price action.

### 20.3 Responsiveness and lag

After a real regime change, how quickly does the envelope adjust to the new region? Measure time-to-realignment and ATR-normalized displacement from relevant highs/lows. A slow, smooth envelope may be geometrically attractive but inaccurate.

### 20.4 Envelope integrity

Upper should normally be above meaningful body highs or selected swing highs; lower should normally be below meaningful body lows or selected swing lows, subject to clearly defined tolerances. Count unexpected crossings, but do not require containing every wick. Avoid an upper boundary through the middle of candles.

### 20.5 Width efficiency

A channel that contains every candle only because it is extremely wide is not accurate. Penalize excess width and noise-level narrowness. Normalize width by ATR and compare it with actual local price dispersion. Also evaluate whether width expands/contracts for legitimate reasons.

### 20.6 Structural confidence and coverage

Report whether each structural side exists and its confidence. Structure-only evaluation should include **coverage**: quality conditional on valid structure is not directly comparable with a continuous Gaussian envelope unless availability is reported.

### 20.7 Example quality score

Initial, unvalidated research weights:

| Metric | Weight |
|---|---:|
| Pivot/boundary alignment | 30% |
| Smoothness | 20% |
| Responsiveness | 20% |
| Envelope integrity | 20% |
| Width efficiency | 10% |

Calculate quality on past information only. Avoid using the future to decide which curve would have been best at the current candle.

## 21. Candidate blending formula

Let `G_U(t), G_L(t)` be Gaussian boundaries and `S_U(t), S_L(t)` the structure boundaries, when valid. Let `w_U(t), w_L(t)` be structure weights in `[0,1]`.

\[
U_{raw}(t)=w_U(t)S_U(t)+(1-w_U(t))G_U(t)
\]
\[
L_{raw}(t)=w_L(t)S_L(t)+(1-w_L(t))G_L(t)
\]

If a structural side is invalid, set its weight to zero rather than substituting a fake structure value. The formula is a candidate architecture, not a validated final model. Weighted averaging can place a boundary between two individually meaningful levels where neither model is actually correct, so every blended result must be quality-checked.

Illustrative influence values: `0` Gaussian only, `0.25` Gaussian-dominant, `0.5` equal, `0.75` structure-dominant, `1` structure only. **Do not use a fixed weight just because a regime has a particular label.** Quality and confidence determine target weights.

## 22. Smooth transitions without hiding real changes

Suppose Gaussian upper is **25,080** and validated structure resistance is **25,000**. A sudden switch produces an 80-point jump. A hypothetical gradual change of weight 0 → 0.2 → 0.4 → 0.6 → 0.8 → 1 yields upper values 25,080 → 25,064 → 25,048 → 25,032 → 25,016 → 25,000, **assuming the two candidate boundaries remain fixed**.

This is continuous but may be inaccurate during transition. Therefore use:

1. **Weight smoothing:** `w_t = (1-alpha) w_(t-1) + alpha w_target`, with `alpha` depending on confidence and regime.
2. **Hysteresis:** switch toward a challenger only when its advantage exceeds a threshold for multiple completed candles; use a different threshold for switching back.
3. **Minimum dwell time:** avoid flipping methods every candle.
4. **Volatility-aware movement cap:** constrain unjustified jumps, but relax the cap when a genuine structural break occurs.
5. **Boundary-level validation:** reject a smooth interpolation if it creates implausible crossings or distances.
6. **No historical rewriting:** the final boundary for candle `t` is fixed once published in live mode.

Illustrative hysteresis: require challenger quality to exceed incumbent by 10 score points for three candles before shifting strongly; test rather than assume this threshold. Example smoothing `alpha=0.15` in stable chop, `0.35` in transition, and `0.6` in expansion is only a research starting grid. A slower blend is not always better.

## 23. Preventing upper/lower inversion

Independent blending can yield `L_raw >= U_raw`. This is mathematically invalid for an envelope. Always enforce:

\[
U_{final}(t) > L_{final}(t),\qquad
U_{final}(t)-L_{final}(t)\ge W_{min}(t)
\]

A center/half-width representation can help:

\[
C=(U+L)/2,\quad W=(U-L)/2,\quad U=C+W,\quad L=C-W
\]

with `W > 0`. However, a center/width model alone can lose upper/lower asymmetry. Preferred design: **independently choose upper/lower candidates, then apply joint constraints**. A simple repair may widen around the current center to a minimum ATR-scaled width, but log how often repairs are needed; frequent repairs indicate a bad model, not successful adaptation.

## 24. When neither model is structurally reliable

The hybrid has two different obligations:

- **Continuous mathematical envelope:** always output upper/lower values if Gaussian is available and valid.
- **Validated market structure:** only claim a meaningful range when evidence exists.

If the structural model returns `NO_STRUCTURE`, fall back to Gaussian but mark confidence appropriately. If Gaussian is also lagging or poorly aligned, **do not label the output high-quality**. Record `LOW_CONFIDENCE` or `UNVALIDATED_ENVELOPE` while maintaining continuity.

This reconciles the original “no forced range” rule with the new “one continuous curve” objective.

## 25. Adaptive backward search inside the hybrid

Reuse the three cases from Part I, but now dynamic segmentation also controls model influence:

**A. Recent horizontal saturation:** expand backward until the older regime changes; use validated flat structural levels to stabilize upper/lower independently. Gaussian remains eligible if already accurate.

**B. Recent steep expansion:** inspect earlier blocks to identify whether compression preceded the move. Retire the old active structural envelope, preserve it as history, and initially favour Gaussian continuity. If Gaussian is lagging, lower confidence rather than forcing the old level forward. Do not mistake a steep Gaussian envelope for proof of accuracy.

**C. Moderate directional chop:** extend backward while lower highs or higher lows remain coherent. Use structure for the validated side and Gaussian for the irregular side when appropriate. Stop at a regime boundary rather than including unrelated older pivots.

The lookback and regime boundaries should be causal and capped. Strong evidence from a new regime can justify faster weight transitions; one noisy candle should not.

## 26. Why not just switch based on labels?

A hard rule like “sideways = structure, breakout = Gaussian” is brittle. A Gaussian boundary can align well in a sideways period; a structural boundary can remain useful during moderate directional movement; Gaussian can lag a sharp move. A more robust selection combines:

1. Regime context (horizontal, directional compression, expansion, irregular).
2. Side-specific structure confidence.
3. Gaussian quality in the same historical region.
4. Relative out-of-sample or rolling quality difference.
5. Transition cost and risk of discontinuity.
6. Joint envelope constraints.

If both candidates are similarly good, blend. If one is clearly superior, gradually favour it. If structure is invalid, use Gaussian with honest confidence. If both are poor, maintain continuity but mark uncertainty.

## 27. Proposed five-layer architecture

### Layer 1: Existing Gaussian engine

Compute original `SMAX`, `SMIN` using the existing three parameters, unchanged at first. Inspect its actual formula and causal behaviour before making assumptions.

### Layer 2: Market-structure engine

Run dynamic backward regime search, detect confirmed pivots, classify horizontal/directional structures, validate upper/lower candidates independently, and return `NO_STRUCTURE` when appropriate.

### Layer 3: Boundary-quality evaluator

Score Gaussian upper/lower and structural upper/lower using pivot alignment, stability, responsiveness, containment, width, and coverage. Compute only from information available at each candle.

### Layer 4: Adaptive controller

Compute target upper/lower structure weights based on comparative quality and confidence; apply hysteresis and state persistence. Avoid excessive model switching.

### Layer 5: Continuity/envelope controller

Smooth weights, limit unjustified jumps, preserve genuine adaptations, enforce `upper > lower` and minimum width, emit `HYBRID_SMAX`, `HYBRID_SMIN`, confidence, diagnostics, and reason codes.

## 28. Hybrid control pseudocode (conceptual)

```python
def update_hybrid(completed_df, gaussian_state, structure_state, hybrid_state, cfg):
    # Gaussian implementation is existing code, not redefined here.
    g_upper, g_lower = existing_gaussian(completed_df, gaussian_state)

    regime = detect_causal_regime(completed_df, cfg)
    s_upper, s_lower, conf_upper, conf_lower = update_structures(
        completed_df, structure_state, regime, cfg
    )

    q_gu, q_gl = score_gaussian_sides(completed_df, g_upper, g_lower, cfg)
    q_su = score_structure_side(completed_df, s_upper, cfg) if s_upper else None
    q_sl = score_structure_side(completed_df, s_lower, cfg) if s_lower else None

    target_u = choose_structure_weight(q_gu, q_su, conf_upper, regime, cfg)
    target_l = choose_structure_weight(q_gl, q_sl, conf_lower, regime, cfg)
    if s_upper is None: target_u = 0.0
    if s_lower is None: target_l = 0.0

    w_u = hysteretic_smooth(hybrid_state.w_u, target_u, regime, cfg)
    w_l = hysteretic_smooth(hybrid_state.w_l, target_l, regime, cfg)

    upper_raw = w_u * s_upper + (1 - w_u) * g_upper if s_upper is not None else g_upper
    lower_raw = w_l * s_lower + (1 - w_l) * g_lower if s_lower is not None else g_lower

    upper, lower, repairs = enforce_joint_envelope_constraints(
        upper_raw, lower_raw, completed_df, cfg
    )
    quality = evaluate_final_envelope(completed_df, upper, lower, repairs, cfg)
    return upper, lower, quality, {'w_upper': w_u, 'w_lower': w_l, 'regime': regime}
```

This omits implementation details deliberately; `score_*` must use **historical series**, not only one current point, and candidate validity must be evaluated causally. Weight smoothing should avoid stale invalid structural values: when a structure expires, transition to Gaussian from the last valid published hybrid value without continuing to extrapolate a knowingly invalid structure.

## 29. Detailed hybrid worked scenarios

### Scenario A: Gaussian drifts in sideways saturation

Repeated highs near 25,000; Gaussian upper oscillates **25,015 → 25,030 → 25,018 → 25,040**, while structural upper remains near 25,002–25,005. If validated touches and integrity support the structure, increase upper structural influence. Evaluate lower separately; do not automatically copy upper weight to lower.

### Scenario B: Descending highs, flat lows

Highs **25,100 → 25,075 → 25,045 → 25,020**; lows near **24,900**. Upper may become structure-dominant. Lower may stay Gaussian-dominant if its lower envelope is better aligned, or structure-dominant if the horizontal support is strongly validated.

### Scenario C: Strong upward expansion after a flat range

Original resistance near 25,000; price progresses **25,040 → 25,080 → 25,130 → 25,190**. Old structural resistance should expire as the current upper envelope. Gaussian provides a candidate continuous envelope. Reduce smoothing only to the extent necessary to follow genuine change. If Gaussian still lags, label quality low instead of calling the range accurate.

### Scenario D: Neither side has a reliable pivot structure

Irregular highs/lows with no independent touches or stable slope. Structural candidates are `None`. Hybrid outputs Gaussian upper/lower with `NO_STRUCTURE` and separate quality/confidence. No forced quadratic or invented support/resistance.

### Scenario E: Independent weights create inversion

Gaussian U/L = **25,100 / 24,900**; structure U/L = **25,000 / 25,050**. Inconsistent independently selected candidates could yield raw upper **25,025** and raw lower **25,030**. Reject or repair the joint envelope and log the inconsistency. Do not silently present an inverted channel.

### Scenario F: Smooth but inaccurate transition

Gaussian upper 25,080, structure upper 25,000; slow blending yields a neat declining line. If current meaningful highs remain at 25,000, the intermediate line may sit too far above resistance. The controller must evaluate geometric error during transition, not just smoothness.

## 30. Evaluation: Gaussian vs structure vs hybrid

Use the **same historical candles** and the same causal information cutoffs for three models:

- **A:** Existing Gaussian `SMAX/SMIN`.
- **B:** Structure-only boundaries, reported with coverage and `NO_STRUCTURE` periods.
- **C:** Hybrid `HYBRID_SMAX/HYBRID_SMIN`.

Report separately for upper and lower:

1. Median and 90th-percentile ATR-normalized distance to independent future-confirmed pivots (evaluate after the fact, never use future pivots to decide live weights).
2. Number and severity of unintended candle-body boundary crossings.
3. Mean absolute first difference and second difference of boundary values.
4. Time-to-realignment after objectively labelled regime changes.
5. Width/ATR distribution, width volatility, and inversion/repair counts.
6. Structure coverage, confidence calibration, and `NO_STRUCTURE` rate.
7. Number and amplitude of model-weight switches.
8. Performance stratified by horizontal chop, directional chop, expansion, and irregular regimes.

**Important:** An extremely wide envelope can maximize containment; a perfectly flat one can minimize roughness. Neither is necessarily accurate. Use a multi-objective score with explicit penalties for excess width and lag. Compare improvements and regressions, not just one aggregate score.

### Suggested validation design

- Start with historical 3-minute and 5-minute NIFTY candles.
- Separate training/tuning periods from later walk-forward evaluation periods.
- Recompute pivots, ATR, regime, candidate quality, and weights as each candle becomes available.
- Avoid tuning on the final holdout.
- Review examples around session open, lunchtime chop, directional afternoons, gaps, and volatility changes.
- Log every candidate, score, rejection, transition, and repair to explain the final envelope.
- If improvement is marginal or unstable, prefer the simpler model.

## 31. Technical risks and mitigations

| Risk | Mitigation |
|---|---|
| Switching creates jumps | Weight smoothing, hysteresis, transition quality checks |
| Smoothness adds excessive lag | Adaptive smoothing and response-delay metric |
| Both candidates are poor | Gaussian fallback with low confidence, not false structure |
| Overfit structure pivots | Independent pivots, leave-one-out tests, walk-forward holdout |
| Curve extrapolation bends wildly | Prefer lines; curvature cap and short extrapolation horizon |
| Upper/lower cross | Joint ordering and minimum-width constraints |
| One-side structure falsely applied to both | Separate upper/lower weights |
| Too-wide envelope scores well | Width-efficiency penalty |
| Regime switches on single noisy candle | Minimum duration and hysteresis |
| Retroactive historical redraw | Immutable published boundary values |
| Gaussian implementation assumptions wrong | Inspect actual existing source and three inputs |
| Look-ahead from pivot confirmation | Respect right-side confirmation delay |

## 32. Three meanings of range accuracy

1. **Structural accuracy:** upper/lower reflect meaningful historical resistance/support.
2. **Geometric accuracy:** continuous, smooth, appropriately close boundaries with sensible width.
3. **Adaptive accuracy:** timely adjustment when saturation turns into directional movement or expansion.

These compete. The hybrid should suppress *unnecessary* fluctuations without suppressing *necessary* changes. It should not be optimized for smoothness alone.

## 33. Development roadmap for the hybrid

**Phase H0: Baseline capture.** Inspect existing Gaussian code and three parameters. Export timestamped `SMAX`, `SMIN`, OHLC, ATR and timeframe; verify causality and session handling. Freeze this baseline.

**Phase H1: Independent structure sides.** Implement upper/lower candidate generation with confidence, validity windows, and `NO_STRUCTURE`; do not blend yet.

**Phase H2: Quality diagnostics.** Plot Gaussian and structure upper/lower separately, inspect boundary errors and failures across regimes. Determine whether they really complement each other.

**Phase H3: Simple hybrid.** Add independent weights, Gaussian fallback, and basic envelope constraints. Begin with interpretable quality rules rather than machine learning.

**Phase H4: Continuity controller.** Add hysteresis, adaptive weight smoothing, minimum dwell time, transition-quality checks, and non-repainting state.

**Phase H5: Walk-forward evaluation.** Compare A/B/C on unseen periods and diagnose where the hybrid helps or harms. Revisit thresholds only from training windows.

**Phase H6: Optional refinements.** Consider quadratic structural curves, adaptive parameter selection for the existing Gaussian, or ML-based weights only if the simpler model has proven value.

Volume, RSI, entry signals, buy/sell, stops, and execution remain outside this document's active scope.

## 34. Open design decisions to resolve before coding

1. **Exact Gaussian formula:** what do the three current inputs control, and does the code recalculate past values?
2. **Boundary target:** should upper/lower align primarily to pivot highs/lows, candle bodies, or a defined percentile envelope?
3. **Structural persistence:** how long may a validated level remain relevant when price moves away?
4. **Regime detection:** which slope, overlap, pivot, and displacement features are reliable on 3m/5m NIFTY?
5. **Quality scoring:** how to balance alignment, smoothness, responsiveness, containment, and width without leaking future information?
6. **Transition policy:** what maximum temporary error is acceptable while moving between Gaussian and structure?
7. **Side independence:** when upper and lower models disagree, which joint width constraints should dominate?
8. **Session handling:** should structure and blending weights reset at the next trading session?
9. **Confidence representation:** what should `NO_STRUCTURE` and low Gaussian quality look like on the chart?
10. **Success criterion:** what improvement over the current Gaussian baseline would justify hybrid complexity?

## 35. Final recommendation and conceptual conclusion

The hybrid idea is technically feasible and worth prototyping, but superiority is unproven. The strongest architecture is **Gaussian as a continuous baseline, structure as a selectively validated boundary-shaping signal, independent upper/lower quality and weights, and a final continuity/envelope controller**. Avoid a simplistic regime-only switch. The system should retain the right to say `NO_STRUCTURE` while still displaying a continuous, honestly scored mathematical envelope.

The hardest design problem is the balance between **structural persistence** (respecting historically defended levels) and **timely adaptation** (not clinging to old levels after the market changes). Solve this with causal quality evaluation, state persistence, controlled transitions, and walk-forward comparison rather than visual smoothness alone.

**Working principle:** *Do not force either model to explain every candle. Let validated structure improve the envelope where it adds evidence; let Gaussian maintain continuity where structure is absent; and mark uncertainty when neither is demonstrably accurate.*
