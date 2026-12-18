# Synthetic data: no PHI
"""Without GnuCOBOL the parity gate must SKIP: never report a pass it did not earn."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_parity_skips_without_cobc(tmp_path):
    env = {k: v for k, v in os.environ.items() if k not in ("PATH", "CARDDEMO_REQUIRE_PARITY")}
    env["PATH"] = str(tmp_path)  # an empty directory: no cobc on PATH
    res = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-rs",
            "-p",
            "no:cacheprovider",
            "tests/test_parity_batch.py",
            "tests/test_parity_users.py",
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    summary = res.stdout.strip().splitlines()[-1]
    assert res.returncode == 0, res.stdout[-2000:]
    assert "skipped" in summary and "passed" not in summary, summary
    assert "parity NOT verified" in res.stdout
