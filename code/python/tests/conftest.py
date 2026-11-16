"""Shared pytest configuration.

Hypothesis profiles: `ci` runs 200 examples per property (design §11) and is the
default; `dev` runs 50 for quick local iteration. Select with
HYPOTHESIS_PROFILE=dev. Tests never read a .env file.
"""

import os

from hypothesis import settings

settings.register_profile("ci", max_examples=200, deadline=None)
settings.register_profile("dev", max_examples=50, deadline=None)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "ci"))
