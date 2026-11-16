"""Independent derivation of H (design §4, version 1). Standard library only.

This script must never import pbill: it is the oracle that tests/test_curve.py
compares pbill.curve against. Run from code/python:

    .venv/bin/python tests/fixtures/derive_h_independent.py > tests/fixtures/h_vector.json
"""

import hashlib
import json

P = 21888242871839275222246405745257275088696311157297823662689037894645226208583
SEED = b"INSE6615-Pedersen-H-v1"

ctr = 0
while True:
    x = int.from_bytes(hashlib.sha256(SEED + ctr.to_bytes(4, "big")).digest(), "big") % P
    a = (x * x * x + 3) % P
    y = pow(a, (P + 1) // 4, P)
    if y * y % P == a:
        if y % 2 == 1:
            y = P - y
        break
    ctr += 1

print(json.dumps({"seed": SEED.decode(), "version": 1, "counter": ctr, "x": str(x), "y": str(y)}, indent=2))
