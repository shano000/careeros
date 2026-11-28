"""Every test runs against a throwaway profile folder, never the real ./profile."""
import pytest


@pytest.fixture(autouse=True)
def _isolated_profile(tmp_path, monkeypatch):
    monkeypatch.setenv('CAREEROS_HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('CAREEROS_OUTPUT', str(tmp_path / 'output'))
    monkeypatch.setenv('CAREEROS_NO_NOTIFY', '1')
