## Summary
This report covers dataset row 3795 (test split), type M: air temperature 302.2 K, process temperature 310.8 K, rotational speed 1356 rpm, torque 48.3 Nm, tool wear 36 min. The model raised an alarm, with a `risk_score` of 0.703 against a `threshold` of 0.467. The data is synthetic.

## Likely cause
No rule identifies a cause, because no check is violated. The model and the rules disagree: the alarm is raised, but there are no violated rules.

The heat dissipation check has status "near". It fails only if temperature difference is below 8.6 K and speed is below 1380 rpm. The temperature difference is 8.6 K, at the limit but not past it. The speed, 1356 rpm, is past its limit. This is not a violation.

The power, overstrain and tool wear checks are "ok".

## Recommended actions
- Verify the process and air temperature readings, since the temperature difference sits at the heat dissipation limit.
- Monitor temperature difference and rotational speed together. A temperature difference below 8.6 K while speed stays below 1380 rpm would fail the check.
- Review the machine's heat dissipation in light of the alarm and this "near" status.

## Uncertainty
The data is synthetic, so these results do not show performance on a real machine. `risk_score` is a model score, not a calibrated probability of failure. The rules do not confirm the alarm.
