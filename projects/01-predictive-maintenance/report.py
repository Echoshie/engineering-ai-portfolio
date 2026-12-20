"""Write a short Markdown maintenance report for one machine state with headless Claude Code."""

import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import predict

PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "report_system.md"
SECTIONS = ["Summary", "Likely cause", "Recommended actions", "Uncertainty"]
TIMEOUT = 120  # seconds per call
ATTEMPTS = 2
TOLERANCE = 0.01  # largest relative rounding error of a number in the report

# Not preceded by a letter (AI4I); a "-" after a digit is a range (200-240), not a sign.
NUMBER = re.compile(r"(?<![A-Za-z\d])(-?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+))(\s*(?:%|percent))?")


def claude_command(model: str) -> list[str]:
    """A text-only, one-turn call that loads no CLAUDE.md, settings, hooks or MCP servers."""
    executable = shutil.which("claude")
    if executable is None:
        raise RuntimeError("claude not found on PATH; install Claude Code")
    return [
        executable,
        "--print",
        "--safe-mode",  # no CLAUDE.md, memory, hooks, plugins, skills or MCP servers
        "--setting-sources", "",  # no user, project or local settings
        "--strict-mcp-config",  # no MCP servers, as no --mcp-config is given
        "--tools", "",
        "--disable-slash-commands",
        "--max-turns", "1",
        "--no-session-persistence",
        "--system-prompt-file", str(PROMPT_PATH),  # replaces the default system prompt
        "--model", model,
        "--effort", "low",
        "--output-format", "text",
    ]


def call_claude(prompt: str, model: str) -> str:
    # An empty working directory, so there is no project context to discover.
    with tempfile.TemporaryDirectory() as empty:
        try:
            done = subprocess.run(
                claude_command(model),
                input=prompt,
                capture_output=True,
                encoding="utf-8",
                timeout=TIMEOUT,
                cwd=empty,
            )
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"claude did not answer within {TIMEOUT} s") from None
    if done.returncode != 0:
        detail = (done.stderr or done.stdout).strip()
        raise RuntimeError(f"claude failed with exit code {done.returncode}: {detail}")
    return done.stdout.strip()


def grounded_values(data, key: str = "") -> list[tuple[float, bool]]:
    """Every number in the JSON, including those inside strings, with "may be a percentage"."""
    if isinstance(data, dict):
        return [v for name, item in data.items() for v in grounded_values(item, name)]
    if isinstance(data, list):
        return [v for item in data for v in grounded_values(item, key)]
    if isinstance(data, str):
        return [(float(m[1].replace(",", "")), False) for m in NUMBER.finditer(data)]
    if isinstance(data, (int, float)) and not isinstance(data, bool):
        return [(float(data), key == "relative_margin")]
    return []


def unsupported_numbers(report: str, data: dict) -> list[str]:
    """Numbers in the report that are not a rounding of a number in the JSON.

    Accepted: a JSON value or its absolute value, and 100 x relative_margin if written
    with % or "percent". The value must round to the written digits, within TOLERANCE.
    """
    values = grounded_values(data)
    plain = [x for value, _ in values for x in (value, abs(value))]
    percent = [100 * x for value, ok in values if ok for x in (value, abs(value))]
    text = re.sub(r"(?m)^\s*\d{1,2}[.)]\s", "", report.replace("\u2212", "-"))  # list markers
    failed = []
    for match in NUMBER.finditer(text):
        digits = match[1].replace(",", "")
        number = float(digits)
        half_step = 0.5 * 10 ** -len(digits.partition(".")[2])
        if not any(
            abs(number - x) <= half_step + 1e-9 and math.isclose(number, x, rel_tol=TOLERANCE)
            for x in (percent if match[2] else plain)
        ):
            failed.append(match[0])
    return failed


def check_report(report: str, data: dict) -> list[str]:
    """Return the failed checks; an empty list means the report passed."""
    failures = []
    parts = re.split(r"(?m)^## +(.*?)\s*$", report)
    if parts[0].strip():
        failures.append("text before the first heading")
    if parts[1::2] != SECTIONS:
        failures.append(f"sections must be {SECTIONS}, got {parts[1::2]}")
    elif not all(body.strip() for body in parts[2::2]):
        failures.append("a section is empty")
    if numbers := unsupported_numbers(report, data):
        failures.append(f"numbers not found in the JSON: {', '.join(numbers)}")
    return failures


def write_report(data: dict, model: str, call=None) -> str:
    """Return a report that passed the checks, or raise RuntimeError."""
    call = call or call_claude
    prompt = json.dumps(data, indent=2, allow_nan=False)
    for attempt in range(1, ATTEMPTS + 1):
        report = call(prompt, model)
        failures = check_report(report, data)
        if not failures:
            return report
        for failure in failures:
            print(f"check failed (attempt {attempt}/{ATTEMPTS}): {failure}", file=sys.stderr)
    raise RuntimeError("no report passed the checks; nothing was written")


def main(argv: list[str] | None = None) -> None:
    parser = predict.build_parser(__doc__)
    parser.add_argument("--model", default="sonnet", help="Claude model (default: sonnet)")
    parser.add_argument("--out", type=Path, help="also write the report to this file")
    values = vars(parser.parse_args(argv))
    model, out = values.pop("model"), values.pop("out")
    try:
        data = predict.predict_args(values)
    except (ValueError, FileNotFoundError) as error:
        parser.error(str(error))
    try:
        report = write_report(data, model)
    except RuntimeError as error:
        sys.exit(f"error: {error}")
    sys.stdout.reconfigure(encoding="utf-8")
    print(report)
    if out:
        out.write_text(report + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
