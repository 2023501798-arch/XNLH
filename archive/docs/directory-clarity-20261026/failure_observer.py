import os
from pathlib import Path
def pytest_runtest_logreport(report):
    if report.failed:
        root=Path(os.environ["AUDIT_FAILURE_DIR"])
        root.mkdir(exist_ok=True)
        with (root/(os.environ.get("PYTEST_XDIST_WORKER","controller")+".txt")).open("a") as output:
            output.write(report.nodeid+"\n"+str(report.longrepr)+"\n")
