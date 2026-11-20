import os

import pytest


@pytest.fixture(autouse=True)
def isolated_environment(tmp_path, monkeypatch):
    """Run every test in an empty folder with no KA_ environment variables.

    Settings are read from `config.toml` in the current folder, so an empty
    folder means "no config file". This keeps tests independent of the real
    config.toml in the project and of the shell they run in.
    """
    monkeypatch.chdir(tmp_path)
    for name in list(os.environ):
        if name.startswith("KA_"):
            monkeypatch.delenv(name)
