## Summary
This report covers machine row 2 (test split), type L: air temperature 298.2 K, process temperature 308.7 K, rotational speed 1408 rpm, torque 46.3 Nm and tool wear 3.00 min. The model raised no alarm (`risk_score` 0.00, threshold 0.467). The data is synthetic.

## Likely cause
No check is violated, so no rule identifies a cause. The heat dissipation, power, overstrain and tool wear checks all have status "ok", with none "near" or "warning". The model and the rules agree.

The absence of an alarm does not mean the machine is healthy.

## Recommended actions
- No corrective action is indicated by the checks.
- Continue routine monitoring of the checked quantities.
- In the heat dissipation check, speed is 1408 rpm against a minimum limit of 1380 rpm, a `relative_margin` of 2.03%. The check remains "ok", with temperature difference at 10.5 K against a minimum of 8.60 K.

## Uncertainty
The data is synthetic, so these results do not show performance on a real machine. `risk_score` is a model score, not a calibrated probability of failure. The rule checks cover only the conditions listed above.
