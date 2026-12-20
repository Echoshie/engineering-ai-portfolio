"""One test per false negative found in review. Profile and HEAD as in test_risks."""

import pytest

from interpreter import interpret
from risks import check_risks
from test_risks import FIRST, MACHINE, found, report
from test_server import data, examples, folder  # noqa: F401  (fixtures)

NO_TOOL = "G21 G90 G17\nS1000 M3\nF500\nG0 X-20 Y-20 Z50\n"  # no M6, no G43


def run(text):
    return check_risks(interpret(text), MACHINE)


def lines(result, code):
    return [r.line for r in result.risks if r.code == code]


# 1. Rapid Z after M6 without G43 (the old G43 H1 is still active).
def test_rapid_z_after_tool_change():
    assert found("T2 M6\nG0 Z20", "no_g43") == [FIRST + 1]
    assert found("T2 M6\nG0 X10", "no_g43") == []


# 2. G43 without H, or with H0, is not compensation.
@pytest.mark.parametrize("g43", ["G43", "G43 H0"])
def test_g43_without_offset(g43):
    body = f"T2 M6\nS1000 M3\nG0 {g43} Z50\nG1 X-10"
    assert found(body, "g43_no_h") == [FIRST + 2]
    assert found(body, "no_g43") == [FIRST + 2]
    assert found(body, "h_mismatch") == []


# 3. Block delete is checked both ways.
def test_block_delete_checks_both_ways():
    # Skipping the "/" retract drags the next rapid through the stock.
    result = run(NO_TOOL + "G0 Z-5\n/G0 Z50\nG0 X50 Y40\nM30")
    assert [r.block_delete for r in result.risks if r.code == "rapid_into_stock"] == [
        "only with / lines skipped"
    ]
    # Spindle restarts only on a "/" line: the cut is bad only if it is skipped.
    result = report("M5\n/M3\nG1 X-10")
    assert [(r.line, r.block_delete) for r in result.risks] == [
        (FIRST + 2, "only with / lines skipped")
    ]
    result = report("/G0 X10 Y10 Z-5")
    assert result.risks[0].block_delete == "only with / lines run"
    assert report("M5\nG1 X-10\n/M8").risks[0].block_delete is None


def test_block_delete_is_named_in_the_time_summary(folder):  # noqa: F811
    (folder / "bd.nc").write_text("G21 G90\nG0 X0 Y0 Z50\n/G0 X10\nM30\n")
    summary = data("analyze_program", file="bd.nc")["time"]["summary"]
    assert "lines run" in summary


# 4. The same mistake is reported again for a later tool or a changed state.
def test_repeated_mistake_is_reported_again():
    body = "M5\nG1 X-10\nT2 M6\nG0 G43 H2 Z50\nG1 X-12"
    assert found(body, "spindle_off") == [FIRST + 1, FIRST + 4]
    assert found("F1500\nG1 X-10\nF2000\nG1 X-12\nX-14", "feed_limit") == [FIRST + 1, FIRST + 3]
    assert found("G49\nG1 X-10\nG43 H0\nG1 X-12", "no_g43") == [FIRST + 1, FIRST + 3]


# 5. Explicit G49 before a cut; no M6 and no G43 at all.
def test_g49_and_missing_compensation_without_m6():
    assert lines(run(NO_TOOL + "G49\nG1 X-10\nM30"), "no_g43") == [6]
    result = run(NO_TOOL + "G1 X-10\nM30")
    assert lines(result, "no_g43") == [] and not result.complete
    assert [u.line for u in result.unchecked if u.check == "no_g43"] == [5]


# 6. Stock and travel limits are not applied to another work offset.
def test_other_work_offset_is_unchecked():
    result = run("G21 G90 G55\nG0 X0 Y0 Z50\nG0 Z-5\nG0 X500\nM30")
    assert result.risks == [] and not result.complete
    assert {(u.line, u.check) for u in result.unchecked} >= {
        (3, "rapid_into_stock"), (4, "travel_limit"),
    }
    assert not any(u.expected for u in result.unchecked)


# 7. No program end, or no moves, is never complete.
@pytest.mark.parametrize(
    "text", ["", "(only a comment)\nM30\n", "G21 G90\nT1 M6\nM30\n", "G21 G90\nG0 X0 Y0 Z50\n"]
)
def test_missing_end_or_moves_is_incomplete(folder, text):  # noqa: F811
    (folder / "a.nc").write_text(text)
    result = data("analyze_program", file="a.nc")
    assert not result["complete"] and not result["time"]["complete"]
    assert "not a clean result" in result["risks"]["summary"]
    assert not data("list_risks", file="a.nc")["complete"]
    assert not data("list_tool_changes", file="a.nc")["complete"]


# Expected gaps are listed apart from the others.
def test_expected_gaps_are_separate(examples):  # noqa: F811
    risks = data("analyze_program", file="clean_plate.nc")["risks"]
    assert risks["unchecked_expected"]["total"] == 2 and risks["unchecked_other"]["total"] == 0
    assert "not a clean result" in risks["summary"]


def test_gap_after_homing_is_not_expected():
    result = run("G21 G90\nG0 X0 Y0 Z50\nG91 G28 Z0\nG90 G0 X10\nM30")
    assert [u.expected for u in result.unchecked if u.line == 4] == [False, False]
