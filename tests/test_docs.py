"""Every exported dataframe has its own documentation file, which says how it is built."""

import re
import tomllib
from pathlib import Path

import pyarrow.parquet as pq
import pytest

ROOT = Path(__file__).resolve().parents[1]
DATAFRAMES = tomllib.loads((ROOT / "chartbook.toml").read_text(encoding="utf-8"))["dataframes"]


def read_doc(name):
    return (ROOT / DATAFRAMES[name]["docs_path"]).read_text(encoding="utf-8")


@pytest.mark.parametrize("name", DATAFRAMES)
def test_dataframe_has_its_own_file(name):
    path = ROOT / DATAFRAMES[name].get("docs_path", "missing")
    assert path.resolve() == ROOT / "docs_src" / "dataframes" / f"{name}.md"
    assert path.is_file()


@pytest.mark.parametrize("name", DATAFRAMES)
def test_doc_says_how_the_data_are_built(name):
    doc = read_doc(name)
    assert "\n## Columns\n" in doc
    assert "\n## How it is built\n" in doc
    formulas = re.findall(r"^\$\$\n.+?\n\$\$$", doc, flags=re.MULTILINE | re.DOTALL)
    assert formulas, "no formula"
    assert len(re.findall(r"^\$\$$", doc, flags=re.MULTILINE)) == 2 * len(formulas)


@pytest.mark.parametrize("name", DATAFRAMES)
def test_doc_lists_every_column(name):
    data = ROOT / DATAFRAMES[name]["path"]
    if not data.exists():
        pytest.skip("the data are not built")
    columns = [c for c in pq.read_schema(data).names if not c.startswith("__index_level_")]
    section = read_doc(name).split("\n## Columns\n")[1].split("\n## ")[0]
    documented = re.findall(r"^\| `([^`]+)`", section, flags=re.MULTILINE)
    assert sorted(documented) == sorted(columns)
