"""The full gate fails on a failing Rust test and does not hand tests the gate's market data."""
import importlib.util
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('gate_under_test', ROOT / 'quant/scripts/code_check.py')
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)
PASS = 'test result: ok. 98 passed; 0 failed\ntest result: ok. 14 passed; 0 failed\n'


@pytest.fixture
def recorded(monkeypatch):
    calls = []
    monkeypatch.setattr(gate, 'record', lambda name, ok, detail, elapsed=None: calls.append((name, ok, detail)))
    return calls


def fake_cargo(monkeypatch, returncode, stdout, seen=None):
    def run(command, **kwargs):
        if seen is not None:
            seen.update(command=command, **kwargs)
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr='')
    monkeypatch.setattr(subprocess, 'run', run)


def test_passing_tests_are_counted(monkeypatch, recorded):
    fake_cargo(monkeypatch, 0, PASS)
    gate.check_rust_tests(full=True)
    assert recorded == [('RUST_TESTS', True, '112 passed')]


def test_a_failing_test_fails_the_gate_and_is_named(monkeypatch, recorded):
    fake_cargo(monkeypatch, 101, PASS + 'test rotation_preview ... FAILED\ntest result: FAILED. 5 passed; 1 failed\n')
    gate.check_rust_tests(full=True)
    name, ok, detail = recorded[0]
    assert name == 'RUST_TESTS' and ok is False and 'rotation_preview' in detail


@pytest.mark.parametrize('returncode,stdout', [(101, 'error: could not compile'), (0, ''), (127, 'cargo: not found')])
def test_nothing_run_is_not_a_pass(monkeypatch, recorded, returncode, stdout):
    fake_cargo(monkeypatch, returncode, stdout)
    gate.check_rust_tests(full=True)
    assert recorded[0][1] is False


def test_fast_mode_skips_without_running(monkeypatch, recorded):
    def forbidden(*args, **kwargs):
        raise AssertionError('ran cargo in fast mode')
    monkeypatch.setattr(subprocess, 'run', forbidden)
    gate.check_rust_tests(full=False)
    assert recorded[0][:2] == ('RUST_TESTS', 'SKIP')


def test_gate_data_is_withheld_and_the_workspace_is_tested(monkeypatch, recorded):
    monkeypatch.setenv('XNLH_DATA_DIR', '/gate/live')
    monkeypatch.setenv('BASELINE_DATA_DIR', '/gate/base')
    monkeypatch.setenv('KEEP_ME', '1')
    seen = {}
    fake_cargo(monkeypatch, 0, PASS, seen)
    gate.check_rust_tests(full=True)
    assert '--workspace' in seen['command'] and str(seen['cwd']).endswith('quant-rs')
    assert 'XNLH_DATA_DIR' not in seen['env'] and 'BASELINE_DATA_DIR' not in seen['env'] and seen['env']['KEEP_ME'] == '1'
