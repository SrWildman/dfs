"""Starting `dfs` stays quick: the heavy libraries load only when something uses them."""

from __future__ import annotations

import subprocess
import sys


def test_starting_dfs_does_not_load_the_model_libraries():
    """They took two of the three and a half seconds every command waited, and 70 MB of the page's server."""
    heavy = ("sklearn", "scipy.stats", "scipy.optimize", "joblib")
    code = f"import sys, dfs.cli; print([m for m in {heavy} if m in sys.modules])"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"
