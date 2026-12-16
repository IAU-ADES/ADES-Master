#!/usr/bin/env python3
"""Rewrite the golden outputs in expected/golden from the installed package.

Run this only after a deliberate change in behaviour, then review the diff
of expected/golden before committing it:

    cd tests && python regenerate_golden.py
"""

import shutil
import tempfile
from pathlib import Path

from golden_cases import (
    CONVERSIONS_JSON,
    GOLDEN_DIR,
    VALIDATIONS_JSON,
    conversion_cases,
    dump_json,
    golden_output_name,
    read_output,
    run_conversion,
    run_validation,
    validation_cases,
)


def main():
    if GOLDEN_DIR.exists():
        shutil.rmtree(GOLDEN_DIR)
    GOLDEN_DIR.mkdir(parents=True)

    conversions = {}
    validations = {}
    with tempfile.TemporaryDirectory() as tmp:
        for case_id, module, path, options in conversion_cases():
            output = Path(tmp) / "output"
            outcome = run_conversion(module, path, options, output)
            if outcome["returncode"] == 0:
                (GOLDEN_DIR / golden_output_name(case_id)).write_bytes(read_output(output))
            conversions[case_id] = outcome
            print(case_id, outcome)

        for case_id, validator, path, all_errors in validation_cases():
            validations[case_id] = run_validation(validator, path, all_errors, tmp)
            print(case_id)

    dump_json(conversions, CONVERSIONS_JSON)
    dump_json(validations, VALIDATIONS_JSON)


if __name__ == "__main__":
    main()
