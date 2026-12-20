## Summary
This report covers machine row 77 (type L) from synthetic data. Inputs:
- Air temperature: 298.8 K
- Process temperature: 308.9 K
- Rotational speed: 1461 rpm
- Torque: 47.9 Nm
- Tool wear: 206 min

The model did **not** raise an alarm: its risk score of 0.05 is below the threshold of 0.467. No alarm does not mean the machine is healthy.

## Likely cause
No rule identifies a cause, because no check is violated. The model and the rules agree.

The tool wear check has status "warning". Tool wear of 206 min is past the warning level of 200 min. This is not a failure rule: tools are replaced or fail at a random time, nominally 200-240 min.

## Recommended actions
- Inspect the tool and plan its replacement, given the tool wear warning.
- Keep monitoring tool wear.
- When planning, note that the overstrain check is "ok", with wear-torque at 9867.4 min·Nm against a maximum of 11000 min·Nm. Tool wear contributes to this quantity.

## Uncertainty
The data is synthetic, so these results do not show performance on a real machine. The `risk_score` is a model score, not a calibrated probability of failure. This row is from the "test" split. The absence of an alarm does not rule out a failure, particularly with the tool wear warning active.
