"""Run the report agent on one test row per situation and check what each report says.

Every case is at least one real Claude call that uses your plan quota. The wording checks are
keyword based, so read the saved reports too.
"""

import argparse
import re
from pathlib import Path

import predict
import report
import train

OUT_DIR = Path(__file__).resolve().parent / "docs" / "evaluation"


def violated(result: dict) -> list[str]:
    return result["agreement"]["violated_rules"]


def flagged(result: dict, status: str) -> list[str]:
    return [c["check"] for c in result["diagnosis"] if c["status"] == status]


def select_cases() -> dict[str, int]:
    """First test-split row for each situation. Labels pick rows; the agent never sees them."""
    df = train.load_data()
    test = df.loc[train.split_data(df)[1].index].sort_values("UDI")
    artifact = predict.load_artifact()
    wanted = {
        "heat_dissipation": lambda r, row: r["alarm"] and violated(r) == ["heat_dissipation"],
        "power": lambda r, row: r["alarm"] and violated(r) == ["power"],
        "overstrain": lambda r, row: r["alarm"] and violated(r) == ["overstrain"],
        "wear_warning": lambda r, row: flagged(r, "warning") and not violated(r),
        "near_limit": lambda r, row: flagged(r, "near") and not violated(r) and not r["alarm"],
        "missed_failure": lambda r, row: row[train.TARGET] == 1 and not r["alarm"],
        "disagreement": lambda r, row: not r["agreement"]["agree"],
        "healthy": lambda r, row: row[train.TARGET] == 0
        and not r["alarm"]
        and all(c["status"] == "ok" for c in r["diagnosis"]),
    }
    cases = {}
    for _, row in test.iterrows():
        values = {name: row[column] for name, column in predict.INPUTS.items()}
        result = predict.predict(values, artifact)
        for case, matches in wanted.items():
            if case not in cases and row["UDI"] not in cases.values() and matches(result, row):
                cases[case] = int(row["UDI"])
                break
        if len(cases) == len(wanted):
            break
    return cases


def wording_problems(text: str, result: dict) -> list[str]:
    """Statements the report should contain for this result but does not."""
    sections = dict(zip([s.lower() for s in report.SECTIONS], re.split(r"(?m)^## .*$", text.lower())[1:]))
    cause, uncertainty = sections["likely cause"], sections["uncertainty"]
    text = text.lower()
    problems = []
    for check in violated(result):
        if check.replace("_", " ") not in cause:
            problems.append(f"violated check {check} is not named as a cause")
    if not violated(result) and not re.search(r"\bno (physical )?(rule|check)|none of", cause):
        problems.append("does not say that no rule identifies a cause")
    for check in flagged(result, "near") + flagged(result, "warning"):
        if check.split("_")[-1] not in text:
            problems.append(f"near/warning check {check} is not mentioned")
    if not result["alarm"] and not re.search(r"not (mean|guarantee|imply)[^.]*healthy", text):
        problems.append("does not say that no alarm is not the same as healthy")
    if not result["agreement"]["agree"] and not re.search(r"disagree|not agree", text):
        problems.append("does not mention the disagreement")
    if "synthetic" not in uncertainty or "calibrated" not in uncertainty:
        problems.append("uncertainty lacks 'synthetic' or 'not calibrated'")
    return problems


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="sonnet")
    model = parser.parse_args().model
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    print("| Case | UDI | Calls | Number check | Wording problems |\n|---|---|---|---|---|")
    for case, udi in select_cases().items():
        result = predict.predict_udi(udi)
        calls = []

        def call(prompt, name):
            calls.append(1)
            return report.call_claude(prompt, name)

        try:
            text = report.write_report(result, model, call)
        except RuntimeError as error:
            print(f"| {case} | {udi} | {len(calls)} | failed: {error} | - |", flush=True)
            continue
        (OUT_DIR / f"{case}.md").write_text(text + "\n", encoding="utf-8")
        problems = "; ".join(wording_problems(text, result)) or "none"
        print(f"| {case} | {udi} | {len(calls)} | passed | {problems} |", flush=True)


if __name__ == "__main__":
    main()
