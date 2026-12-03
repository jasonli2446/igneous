"""The scale test's first input: the person with the most mail (scale_eval.inputs), for the explorer's centre."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path("eval").resolve()))
import scale_eval

from igneous.db import SessionLocal

with SessionLocal() as s:
    got = scale_eval.inputs(s)
print(got["people"][0], got["names"][0], "| next:", list(zip(got["people"][1:4], got["names"][1:4], strict=True)))
