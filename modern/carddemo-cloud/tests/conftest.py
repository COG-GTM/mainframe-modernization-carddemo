# Synthetic data: no PHI
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "parity" / "oracle"))

BUILD_DIR = ROOT / ".parity-build"
_cobol = None


@pytest.fixture(scope="session")
def cobol():
    """GnuCOBOL oracle. Missing toolchain => the parity tests SKIP; they never pass."""
    from harness.cobol import Cobol, cobc_available

    if not cobc_available():
        if os.environ.get("CARDDEMO_REQUIRE_PARITY") == "1":
            pytest.fail("CARDDEMO_REQUIRE_PARITY=1 but GnuCOBOL (cobc) is not installed")
        pytest.skip("GnuCOBOL (cobc) not installed: parity NOT verified")
    global _cobol
    if _cobol is None:
        shutil.rmtree(BUILD_DIR, ignore_errors=True)
        _cobol = Cobol(BUILD_DIR)
    return _cobol
