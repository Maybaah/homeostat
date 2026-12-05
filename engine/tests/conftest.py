import os
import shutil
import tempfile

import pytest

_STATE_DIR = tempfile.mkdtemp(prefix="homeostat-tests-")


def pytest_configure(config):
    os.environ["HOMEOSTAT_HARDWARE_STATE"] = os.path.join(_STATE_DIR, "devices.json")
    os.environ["HOMEOSTAT_LLM"] = "local"


def pytest_unconfigure(config):
    shutil.rmtree(_STATE_DIR, ignore_errors=True)


@pytest.fixture(autouse=True)
def _fresh_worker_health():
    from homeostat import worker

    worker.forget()
    yield
    worker.forget()
