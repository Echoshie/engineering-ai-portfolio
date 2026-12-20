## Summary
Dataset row 3807 (test split), type M: air temperature 302.3 K, process temperature 310.9 K, rotational speed 1360 rpm, torque 44.0 Nm, tool wear 67.0 min. The model **raised an alarm**: `risk_score` 0.543 against a `threshold` of 0.467. The data is synthetic.

## Likely cause
The heat dissipation check is **violated**. It fails when temperature difference and speed are both below their limits:

- **Temperature difference:** 8.6 K against a minimum of 8.6 K. The displayed margin is 0, but the unrounded value is past the limit.
- **Speed:** 1360 rpm against a minimum of 1380 rpm (relative margin -1.45%).

The model and the rules agree. The power, overstrain and tool wear checks are ok, and no check is near or in warning.

## Recommended actions
- Inspect the cooling and heat dissipation conditions for this machine state.
- Review the speed setting, which is below the 1380 rpm limit in the heat dissipation rule.
- Check the temperature readings, since the temperature difference sits right at its limit.
- Recheck the heat dissipation rule after any change.

## Uncertainty
The data is synthetic, so these results do not show performance on a real machine. `risk_score` is a model score, not a calibrated probability of failure. The temperature condition is borderline, so a small measurement change could alter the rule result.
