"""
The downloads of the pipeline: they are the first steps, their names say so, and one that
fails stops only the steps that need it.

These tests read dodo.py and the scripts. They run no task, so they download nothing.
"""

import ast
import os
import re
import runpy
import sys
import tomllib
from itertools import combinations
from pathlib import Path

import pytest
from doit.control import TaskControl
from doit.loader import load_tasks

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
DATAFRAMES = tomllib.loads((ROOT / "chartbook.toml").read_text(encoding="utf-8"))["dataframes"]
# Every script but the pull files, and the one WRDS connection that they share
SCRIPTS = sorted(
    path
    for path in SRC.glob("*.py")
    if not path.name.startswith("pull_") and path.name != "wrds_once.py"
)

WRDS = {"wrds", "wrds_once", "psycopg2"}
BLOOMBERG = {"xbbg", "blpapi"}
WEB = {"requests", "urllib", "urllib3", "httpx", "http", "pandas_datareader"}


def load_dodo(monkeypatch, bloomberg):
    """The settings and the tasks of dodo.py, in the order of the file."""
    monkeypatch.chdir(ROOT)
    monkeypatch.setattr(sys, "path", list(sys.path))
    for name in ("BASE_DIR", "SKIP_BLOOMBERG"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("BLOOMBERG_TERMINAL_OPEN", bloomberg)
    dodo = runpy.run_path(str(ROOT / "dodo.py"))
    # TaskControl also adds the dependencies that follow from the files
    return dodo, TaskControl(load_tasks(dodo)).tasks


@pytest.fixture
def dodo(monkeypatch):
    return load_dodo(monkeypatch, bloomberg="1")[0]


@pytest.fixture
def tasks(monkeypatch):
    return load_dodo(monkeypatch, bloomberg="1")[1]


def pulls(tasks):
    return [name for name in tasks if name.startswith("pull_")]


def scripts(task):
    """The files in src/ that a task runs, without .py."""
    return re.findall(r"src/(\w+)\.py", " ".join(str(action) for action in task.actions))


def needs(tasks, name):
    """Every task that must succeed before this one, directly or through others."""
    found, todo = set(), [name]
    while todo:
        task = tasks[todo.pop()]
        new = {*task.task_dep, *task.setup_tasks} - found
        found |= new
        todo += new
    return found


def imports(path):
    """The first part of the name of every module that a file imports, at the top or in a function."""
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    return names


def all_imports(script):
    """The same, with the imports of the files in src/ that it imports."""
    found, todo = set(), [script]
    while todo:
        path = SRC / f"{todo.pop()}.py"
        if path.exists():
            new = imports(path) - found
            found |= new
            todo += new
    return found


def web_reads(path):
    """Calls such as pd.read_csv("https://...") and pull_x(), which download without an import."""
    tree = ast.parse(path.read_text(encoding="utf-8"))

    def has_url(node):
        texts = (n.value for n in ast.walk(node) if isinstance(n, ast.Constant))
        return any(isinstance(text, str) and re.search(r"https?://|ftp://", text) for text in texts)

    urls = {
        target.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign) and has_url(node.value)
        for target in node.targets
        if isinstance(target, ast.Name)
    }
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        function = getattr(node.func, "attr", getattr(node.func, "id", ""))
        arguments = [*node.args, *(keyword.value for keyword in node.keywords)]
        names = {n.id for a in arguments for n in ast.walk(a) if isinstance(n, ast.Name)}
        reads_url = names & urls or any(has_url(argument) for argument in arguments)
        if function.startswith("pull_") or (function.startswith(("read_", "scan_")) and reads_url):
            found.append(f"{path.name}:{node.lineno} {function}")
    return found


@pytest.mark.parametrize("bloomberg", ["1", "0"])
def test_pulls_come_first(monkeypatch, bloomberg):
    names = list(load_dodo(monkeypatch, bloomberg)[1])
    count = len(pulls(names))
    assert count > 0
    assert names[0] == "config"
    assert names[1 : count + 1] == pulls(names), "a pull task comes after another task"


def test_pull_tasks_run_pull_files_and_no_others_do(tasks):
    for name, task in tasks.items():
        if name.startswith("pull_"):
            assert task.actions, name
            for action in task.actions:
                assert re.fullmatch(r"Cmd: python (\./)?src/pull_\w+\.py", str(action)), name
        else:
            assert name != "pull" and not name.startswith("pull:"), "say what it pulls: pull_<source>"
            assert not [s for s in scripts(task) if s.startswith("pull_")], name
            assert not re.search(r"\b(curl|wget)\b|https?://", " ".join(map(str, task.actions))), name


def test_name_and_description_give_the_source(tasks):
    for name in pulls(tasks):
        used = set().union(*(all_imports(script) for script in scripts(tasks[name])))
        doc = tasks[name].doc
        if used & WRDS:
            assert name.startswith("pull_wrds") and "WRDS login" in doc, name
        elif used & BLOOMBERG:
            assert name.startswith("pull_bbg") and "Bloomberg Terminal" in doc, name
        else:
            assert not name.startswith(("pull_wrds", "pull_bbg")) and "public" in doc, name


@pytest.mark.parametrize("path", [ROOT / "dodo.py", *SCRIPTS], ids=lambda path: path.name)
def test_only_pull_files_download(path):
    assert not imports(path) & (WRDS | BLOOMBERG | WEB)
    assert not web_reads(path)


def test_a_failed_pull_does_not_stop_the_rest(dodo):
    assert dodo["DOIT_CONFIG"]["continue"] is True


def test_no_second_wrds_login_after_a_failed_one(tasks):
    """WRDS locks the account after a few failed logins."""
    logins = [
        name for name in pulls(tasks) if any(all_imports(s) & WRDS for s in scripts(tasks[name]))
    ]
    for earlier, later in combinations(logins, 2):
        assert earlier in needs(tasks, later), f"{later} needs a task_dep on {earlier}"


def test_datasets_do_not_need_the_pulls_for_comparisons(tasks):
    """
    A pull with "for the comparison" in its description is one that no dataset needs. If the
    website of a paper's author is down, our datasets are still built.
    """
    makers = {
        os.path.normpath(ROOT / target): name
        for name, task in tasks.items()
        for target in task.targets
    }
    needed = set()
    for name, dataframe in DATAFRAMES.items():
        path = os.path.normpath(ROOT / dataframe["path"])
        assert path in makers, f"no task makes {name}"
        needed |= needs(tasks, makers[path])
    used = set().union(*(needs(tasks, name) for name in tasks))
    for name in pulls(tasks):
        if "for the comparison" in tasks[name].doc:
            assert name not in needed, f"a dataset needs {name}"
        else:
            assert name in needed or name not in used, f'{name} is only "for the comparison"'
