import os
from pathlib import Path
def pytest_runtest_logreport(report):
    if report.failed:
        destination = Path(os.environ["AUDIT_FAILURE_DIR"])
        destination.mkdir(exist_ok=True)
        worker = os.environ.get("PYTEST_XDIST_WORKER", "controller")
        with (destination / (worker + ".txt")).open("a") as output:
            output.write(report.nodeid + "\n" + str(report.longrepr) + "\n")
