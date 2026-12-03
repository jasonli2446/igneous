"""Where the Igneous checkout is, for the figure scripts that run its code or read its files.

IGNEOUS_REPO names it; otherwise it is the checkout this poster folder sits in (poster/build/lib → the repo), and
failing that /home/user/igneous, where the poster was built."""
import os
from pathlib import Path

_HERE = Path(__file__).resolve()
REPO = Path(os.environ.get("IGNEOUS_REPO") or next(
    (p for p in _HERE.parents if (p / "api" / "igneous").is_dir()), Path("/home/user/igneous")))
API = REPO / "api"
