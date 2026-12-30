import copy
import os
os.environ.setdefault("IITM_WATCH", "0")
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.access import AUTHORISED  # noqa: E402
from backend.dataset import Dataset  # noqa: E402
from backend.engine import execute  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "mini"
REAL = ROOT / "tests" / "fixtures" / "baseline" / "data"
S = "subject"


@pytest.fixture(scope="session")
def mini():
    return Dataset(FIXTURE)


@pytest.fixture(scope="session")
def real():
    return Dataset(REAL)


@pytest.fixture(scope="session")
def raw():
    """Raw source JSON of the REAL dataset - for independent oracle calculations."""
    d = {n: json.loads((REAL / f"{n}.json").read_text()) for n in
         ["person", "machine", "rac", "pdu", "socket", "ups", "mcb", "db", "power", "edges"]}
    return d


def run(ds, spec, access=AUTHORISED, **kw):
    return execute(ds, copy.deepcopy(spec), access, **kw)


def col(result, key):
    return [r[key] for r in result["rows"]]


def by(result, keycol, valcol):
    return {r[keycol]: r[valcol] for r in result["rows"]}


def calc(result, name):
    return next(c for c in result["calculations"] if c["name"] == name)


def strip_meta(result):
    r = copy.deepcopy(result)
    r.pop("meta", None)
    return r


def step(relation, to, direction="forward", alias=None, **kw):
    d = dict(relation=relation, direction=direction, to=to, **kw)
    if alias:
        d["alias"] = alias
    return d


MACHINES_OF_PERSON = step("ASSOCIATED_WITH", "MACHINE", alias="machine")
MACHINES_IN_RAC = step("INSTALLED_IN", "MACHINE", "reverse", alias="machine")
RAC_OF_MACHINE = step("INSTALLED_IN", "RAC", alias="rac", **{"from": "machine"})
PDU_OF_MACHINE = step("CONNECTED_TO_PDU", "PDU", alias="pdu", **{"from": "machine"})
