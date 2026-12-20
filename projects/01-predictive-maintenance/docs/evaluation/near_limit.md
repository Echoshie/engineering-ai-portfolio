## Summary
This report covers dataset row 406 (test split), type L: air temperature 297.3 K, process temperature 308.5 K, rotational speed 1350 rpm, torque 57.6 Nm and tool wear 186 min. The model did **not** raise an alarm (`risk_score` 0.0100, threshold 0.467). This does not mean the machine is healthy. The data is synthetic.

## Likely cause
No rule is violated, so no rule identifies a cause. The model and the rules agree.

The overstrain check is **near** its limit: wear_torque is 10714 min*Nm against a maximum of 11000 min*Nm for type L, a relative margin of 2.60%. This is not a violation.

## Recommended actions
- Monitor tool wear and torque closely, as overstrain is near its limit. Consider planning a tool replacement or reducing torque before wear_torque reaches the limit.
- Keep watching rotational speed. At 1350 rpm it is below the 1380 rpm condition of the heat dissipation rule. The check remains ok because temp_diff, at 11.2 K, is not below 8.60 K.
- Track tool wear, currently 186 min, against the 200 min warning level.

## Uncertainty
The data is synthetic, so these results do not show performance on a real machine. `risk_score` is a model score, not a calibrated probability of failure. A low score does not rule out failure, particularly with overstrain near its limit.
