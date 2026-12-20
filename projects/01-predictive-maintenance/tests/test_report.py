import subprocess

import pytest

import report

DATA = {
    "source": {"kind": "dataset", "udi": 4852, "split": "test"},
    "risk_score": 0.996667,
    "alarm": True,
    "diagnosis": [
        {
            "check": "overstrain",
            "rule": "fails if wear_torque > 11000 min*Nm; nominally 200-240 min",
            "relative_margin": -0.140791,
            "measurements": [{"value": 12548.7, "margin": -1548.7}],
        }
    ],
}
GOOD = """## Summary
Row 4852 of the synthetic AI4I data raised an alarm (risk score 1.00).

## Likely cause
Overstrain: 12,549 min*Nm is past 11000 by 14.1% (margin -1548.7).

## Recommended actions
1. Replace the tool; the nominal window is 200-240 min.

## Uncertainty
The data is synthetic.
"""


def test_accepts_grounded_numbers():
    assert report.check_report(GOOD, DATA) == []
    assert report.unsupported_numbers("\u22120.14, 1549, 0.997, -14 percent", DATA) == []


@pytest.mark.parametrize(
    "number",
    [
        "0.5",
        "12600",
        "99.7%",  # risk_score must not become a percentage
        "14.1",  # relative_margin without % is 0.14
        "-12548.7",  # sign that is not in the JSON
        "5%",
        "1000 rpm",
        ".5 K",
        "12548.7,999",
        "\n150) rpm",
        "\n999. Replace",
    ],
)
def test_rejects_invented_numbers(number):
    assert report.unsupported_numbers(f"value {number}", DATA)


def test_section_check():
    assert report.check_report(GOOD.replace("## Uncertainty", "## Notes"), DATA)
    assert report.check_report(GOOD.replace("The data is synthetic.\n", ""), DATA)
    assert report.check_report(GOOD + "\n## Extra\ntext\n", DATA)


def test_rejects_text_before_first_heading():
    assert report.check_report("# Title\n" + GOOD, DATA)


def test_retries_once(capsys):
    answers = iter(["invented 42", GOOD])
    assert report.write_report(DATA, "sonnet", lambda *_: next(answers)) == GOOD
    assert "42" in capsys.readouterr().err


def test_failure_writes_nothing(monkeypatch, capsys, tmp_path):
    calls = []
    monkeypatch.setattr(report.predict, "predict_args", lambda values: DATA)
    monkeypatch.setattr(report, "call_claude", lambda *args: calls.append(args) or "bad 42")
    out = tmp_path / "report.md"
    with pytest.raises(SystemExit) as stopped:
        report.main(["--udi", "4852", "--out", str(out)])
    assert stopped.value.code != 0
    assert len(calls) == 2
    assert not out.exists()
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "42" in captured.err


def test_call_is_isolated(monkeypatch):
    seen = {}

    def fake_run(command, **options):
        seen.update(options, command=command)
        return subprocess.CompletedProcess(command, 0, stdout=GOOD, stderr="")

    monkeypatch.setattr(report.shutil, "which", lambda name: "claude")
    monkeypatch.setattr(report.subprocess, "run", fake_run)
    report.call_claude("the prompt", "sonnet")
    command = seen["command"]
    for flag in ["--print", "--safe-mode", "--strict-mcp-config", "--no-session-persistence"]:
        assert flag in command
    for flag, value in [("--tools", ""), ("--setting-sources", ""), ("--max-turns", "1"), ("--model", "sonnet")]:
        assert command[command.index(flag) + 1] == value
    assert "--mcp-config" not in command
    assert seen["input"] == "the prompt" and "the prompt" not in command
    assert seen["timeout"] == report.TIMEOUT
    assert seen["cwd"]
