"""Converters and validators still produce the recorded golden outputs.

After a planned change in behaviour, run `python regenerate_golden.py` in
this directory. Review the diff of expected/golden, then commit it. Never
regenerate the goldens only to make a failing test pass: see README.md.
"""

import pytest

from golden_cases import (
    CONVERSIONS_JSON,
    GOLDEN_DIR,
    VALIDATIONS_JSON,
    conversion_cases,
    golden_output_name,
    load_json,
    read_output,
    run_conversion,
    run_validation,
    validation_cases,
)

CONVERSIONS = load_json(CONVERSIONS_JSON)
VALIDATIONS = load_json(VALIDATIONS_JSON)


def test_every_case_has_a_golden():
    """A new input file needs a new golden. The test must not skip it"""
    assert sorted(c[0] for c in conversion_cases()) == sorted(CONVERSIONS)
    assert sorted(c[0] for c in validation_cases()) == sorted(VALIDATIONS)


@pytest.mark.parametrize(
    "case_id, module, path, options",
    conversion_cases(),
    ids=[c[0] for c in conversion_cases()],
)
def test_conversion(case_id, module, path, options, tmp_path):
    output = tmp_path / "output"
    outcome = run_conversion(module, path, options, output)
    assert outcome == CONVERSIONS[case_id]
    if outcome["returncode"] == 0:
        # read_output changes CRLF to LF: git may check out the goldens with CRLF
        expected = read_output(GOLDEN_DIR / golden_output_name(case_id))
        assert read_output(output) == expected


@pytest.mark.parametrize(
    "case_id, interface, validator, path, all_errors",
    validation_cases(),
    ids=[c[0] for c in validation_cases()],
)
def test_validation(case_id, interface, validator, path, all_errors, tmp_path):
    outcome = run_validation(interface, validator, path, all_errors, tmp_path)
    assert outcome == VALIDATIONS[case_id]
