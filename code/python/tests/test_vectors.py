"""Cross-language vectors are deterministic and match the tracked copy (R2.6, BC1)."""

import json
from pathlib import Path

from pbill import vectors

TRACKED = Path(__file__).resolve().parents[2] / "contracts" / "test" / "vectors" / "period_n4.json"


def test_regenerated_vectors_equal_tracked_file() -> None:
    assert json.dumps(vectors.build(4), indent=2) + "\n" == TRACKED.read_text()


def test_cli_writes_identical_file(tmp_path: Path) -> None:
    assert vectors.main(["--out", str(tmp_path)]) == 0
    assert (tmp_path / "period_n4.json").read_text() == TRACKED.read_text()
