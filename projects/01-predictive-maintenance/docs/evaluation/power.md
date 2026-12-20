## Summary
This report covers dataset row 381 (test split): type L, air temperature 297.5 K, process temperature 308.3 K, rotational speed 2564 rpm, torque 12.8 Nm and tool wear 127 min. The model raised an alarm, with a `risk_score` of 0.943 against a `threshold` of 0.467. The data is synthetic.

## Likely cause
The power check is violated. Power is 3437 W, below the minimum limit of 3500 W (relative margin -1.81%). The model alarm and the rules agree.

The heat dissipation, overstrain and tool wear checks have status "ok". No check is "near" or "warning".

## Recommended actions
- Review the operating point, since rotational speed (2564 rpm) and torque (12.8 Nm) give power below the 3500 W minimum.
- Adjust the settings so that power stays between 3500 W and 9000 W, then run the checks again.

## Uncertainty
The data is synthetic, so these results do not show performance on a real machine. `risk_score` is a model score, not a calibrated probability of failure. The rule checks indicate a likely cause but do not confirm that a failure has occurred or will occur.
