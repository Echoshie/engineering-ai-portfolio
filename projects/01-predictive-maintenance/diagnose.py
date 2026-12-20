"""Physical margin checks from the published AI4I 2020 failure rules; no ML."""

import pandas as pd

import train

# Rules: UCI dataset page, https://doi.org/10.24432/C5HS5C
HDF_TEMP_DIFF = 8.6  # K
HDF_SPEED = 1380.0  # rpm
PWF_POWER = (3500.0, 9000.0)  # W
OSF_WEAR_TORQUE = {"L": 11000.0, "M": 12000.0, "H": 13000.0}  # min*Nm
WEAR_ZONE = (200.0, 240.0)  # min, nominal window of the random tool replacement/failure

# "near" = within 5 % of the limit. This is our own choice, not part of the dataset.
NEAR_FRACTION = 0.05

DECIMALS = 6  # for output only; see measure()


def measure(quantity: str, value: float, unit: str, limit: float, side: str) -> dict:
    """Compare a value with a "min" or "max" limit; a negative margin is past the limit.

    past_limit uses the unrounded value, because the dataset labels do: 12 HDF rows have
    a nominal temp_diff of 8.6 K that is stored as 8.59999... and counts as below 8.6.
    """
    margin = float(value - limit if side == "min" else limit - value)
    return {
        "quantity": quantity,
        "value": round(float(value), DECIMALS),
        "unit": unit,
        "limit": limit,
        "limit_type": side,
        "margin": round(margin, DECIMALS) + 0.0,  # + 0.0 turns -0.0 into 0.0
        "relative_margin": round(margin / limit, DECIMALS) + 0.0,
        "past_limit": margin < 0,
    }


def rule_check(name: str, rule: str, measurements: list[dict], needs_all: bool = False) -> dict:
    # If all conditions are needed (HDF), one safe condition is enough to prevent the
    # failure, so the safest one sets the margin. Otherwise the worst one does.
    # Units differ between conditions, so they are compared by relative margin.
    pick = max if needs_all else min
    deciding = pick(measurements, key=lambda m: m["relative_margin"])
    past_limit = [m["past_limit"] for m in measurements]
    if all(past_limit) if needs_all else any(past_limit):
        status = "violated"
    elif deciding["relative_margin"] <= NEAR_FRACTION:
        status = "near"
    else:
        status = "ok"
    return {
        "check": name,
        "rule": rule,
        "status": status,
        "relative_margin": deciding["relative_margin"],
        "measurements": measurements,
    }


def check_heat_dissipation(row: dict) -> dict:
    return rule_check(
        "heat_dissipation",
        f"fails if temp_diff < {HDF_TEMP_DIFF} K and speed < {HDF_SPEED:.0f} rpm",
        [
            measure("temp_diff", row["temp_diff"], "K", HDF_TEMP_DIFF, "min"),
            measure("speed", row[train.SPEED], "rpm", HDF_SPEED, "min"),
        ],
        needs_all=True,
    )


def check_power(row: dict) -> dict:
    low, high = PWF_POWER
    return rule_check(
        "power",
        f"fails if power < {low:.0f} W or power > {high:.0f} W",
        [
            measure("power", row["power"], "W", low, "min"),
            measure("power", row["power"], "W", high, "max"),
        ],
    )


def check_overstrain(row: dict) -> dict:
    limit = OSF_WEAR_TORQUE[row["Type"]]
    return rule_check(
        "overstrain",
        f"fails if wear_torque > {limit:.0f} min*Nm for type {row['Type']}",
        [measure("wear_torque", row["wear_torque"], "min*Nm", limit, "max")],
    )


def check_tool_wear(row: dict) -> dict:
    """Tool failure time is random, so this is only a warning and never a violated rule."""
    start, end = WEAR_ZONE
    wear = measure("tool_wear", row[train.WEAR], "min", start, "max")
    return {
        "check": "tool_wear",
        "rule": f"warning from {start:.0f} min, not a failure rule: tools are replaced or fail at a random time, "
        f"nominally {start:.0f}-{end:.0f} min",
        "status": "warning" if wear["margin"] <= 0 else "ok",
        "relative_margin": wear["relative_margin"],
        "measurements": [wear],
    }


CHECKS = [check_heat_dissipation, check_power, check_overstrain, check_tool_wear]


def diagnose(X: pd.DataFrame) -> list[list[dict]]:
    """Return the list of checks for every row of X."""
    rows = train.add_engineered(X[train.FEATURES]).to_dict("records")
    return [[check(row) for check in CHECKS] for row in rows]
