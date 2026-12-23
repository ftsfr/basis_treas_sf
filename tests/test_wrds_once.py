"""The WRDS login happens at most once. No test connects to WRDS."""

import importlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


@pytest.fixture
def once(monkeypatch):
    monkeypatch.delenv("WRDS_OFFLINE", raising=False)
    return importlib.reload(importlib.import_module("wrds_once"))


def test_a_rejected_login_is_not_repeated(once, monkeypatch):
    calls = []

    def reject(**options):
        calls.append(options)
        raise once.psycopg2.OperationalError("rejected")

    monkeypatch.setattr(once.psycopg2, "connect", reject)
    for _ in range(3):
        with pytest.raises((once.sa.exc.OperationalError, RuntimeError)):
            once.connection("nobody")
    assert len(calls) == 1


def test_later_calls_share_the_connection(once, monkeypatch):
    shared = object()
    monkeypatch.setattr(once, "_connections", [shared])
    assert once.connection("nobody") is shared


def test_offline_forbids_the_login(once, monkeypatch):
    monkeypatch.setattr(once.psycopg2, "connect", lambda **options: pytest.fail("logged in"))
    monkeypatch.setenv("WRDS_OFFLINE", "1")
    with pytest.raises(RuntimeError, match="WRDS_OFFLINE"):
        once.connection("nobody")


def test_no_script_opens_its_own_connection():
    scripts = [p for p in (ROOT / "src").glob("*.py") if p.name != "wrds_once.py"]
    assert [p.name for p in scripts if "wrds.Connection(" in p.read_text(encoding="utf-8")] == []
