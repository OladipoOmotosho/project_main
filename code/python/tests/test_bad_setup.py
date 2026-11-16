"""Bad setup and the honest-path import boundary (R2.4, R6.3; P6, A10)."""

import ast
import hashlib
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from pbill import bad_setup, commitments
from pbill.curve import G, N, mul

PKG = Path(commitments.__file__).parent
HONEST_MODULES = ["curve", "commitments", "tariff", "readings", "signing", "merkle", "baseline", "chain", "anvil"]


def test_s_bad_derivation_is_published_constant() -> None:
    expected = int.from_bytes(hashlib.sha256(b"INSE6615-bad-setup-v1").digest(), "big") % N
    assert expected == bad_setup.S_BAD
    assert mul(G, bad_setup.S_BAD) == bad_setup.H_BAD


def test_e2b_household_forges_lower_bill() -> None:
    m, r = 43_539, 123_456_789
    c = commitments.commit(m, r, bad_setup.H_BAD)
    forged_r = bad_setup.forge_opening(m, r, 10_000)
    assert commitments.verify(c, 10_000, forged_r, bad_setup.H_BAD)


def test_e2b_forgery_fails_under_honest_h() -> None:
    m, r = 43_539, 123_456_789
    c = commitments.commit(m, r)
    forged_r = bad_setup.forge_opening(m, r, 10_000)
    assert not commitments.verify(c, 10_000, forged_r)


@given(st.integers(0, 10**9), st.integers(0, N - 1), st.integers(0, 10**9))
def test_p6_any_target_accepted_under_bad_setup(m: int, r: int, target: int) -> None:
    c = commitments.commit(m, r, bad_setup.H_BAD)
    assert commitments.verify(c, target, bad_setup.forge_opening(m, r, target), bad_setup.H_BAD)


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text())
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.add(node.module or "")
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
    return names


def test_a10_honest_modules_never_import_bad_setup() -> None:
    offenders = [m for m in HONEST_MODULES if any("bad_setup" in n for n in _imports(PKG / f"{m}.py"))]
    assert offenders == []


def test_a10_boundary_check_detects_an_offender(tmp_path: Path) -> None:
    sample = tmp_path / "x.py"
    sample.write_text("from pbill.bad_setup import H_BAD\n")
    assert any("bad_setup" in n for n in _imports(sample))
