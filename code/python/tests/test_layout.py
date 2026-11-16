"""Task 1.2: the package layout matches design §2.

These tests check structure only. They do not claim any module is implemented.
"""

import importlib
from pathlib import Path

import pytest

DESIGN_MODULES = [
    "curve",
    "bad_setup",
    "commitments",
    "tariff",
    "readings",
    "ampds2",
    "signing",
    "merkle",
    "baseline",
    "vectors",
    "anvil",
    "chain",
    "results",
    "experiments.e1",
    "experiments.e2",
    "experiments.e3",
]


def test_package_version_is_declared() -> None:
    import pbill

    assert pbill.__version__ == "0.1.0"


@pytest.mark.parametrize("name", DESIGN_MODULES)
def test_design_module_imports(name: str) -> None:
    module = importlib.import_module(f"pbill.{name}")
    assert module.__doc__, f"pbill.{name} must state its responsibility"


def test_fixture_directory_exists() -> None:
    assert (Path(__file__).parent / "fixtures").is_dir()
