from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.book import export
from app.rules import check, natural_key
from tests.expected import PROBLEMS, golden


@pytest.mark.parametrize("n", range(1, 13))
def test_reference(n):
    result = check(golden(n))
    assert [i["path"] for i in result["issues"]] == ([PROBLEMS[n]] if n in PROBLEMS else [])
    if n in (3, 5):
        assert result["issues"][0]["delta"] == 50000


def test_independent_checks():
    doc = golden(1)
    doc["total"]["value"] += 1
    assert check(doc)["issues"][0]["delta"] == 1
    doc["lines"][0]["amount"]["value"] += 1
    [issue] = check(doc)["issues"]
    assert issue["path"] == "lines.0.amount" and issue["delta"] == 1
    assert natural_key(golden(2)) == natural_key(golden(10)) != natural_key(golden(11))


def test_formula_text():
    doc = golden(1)
    doc["vendor"]["value"] = "=1+1"
    doc["lines"][0]["name"]["value"] = "=2+2"
    a, b = load_workbook(BytesIO(export([("test", doc, "R1")]))).worksheets
    assert a["B2"].value == "=1+1" and a["B2"].data_type == "s"
    assert b["C2"].value == "=2+2" and b["C2"].data_type == "s"
