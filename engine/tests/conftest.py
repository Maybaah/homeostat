import os
import shutil
import tempfile

_STATE_DIR = tempfile.mkdtemp(prefix="homeostat-tests-")


def pytest_configure(config):
    os.environ["HOMEOSTAT_HARDWARE_STATE"] = os.path.join(_STATE_DIR, "devices.json")


def pytest_unconfigure(config):
    shutil.rmtree(_STATE_DIR, ignore_errors=True)
