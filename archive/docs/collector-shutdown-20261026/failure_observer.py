import os
from pathlib import Path
def pytest_runtest_logreport(report):
    if report.failed:
        root=Path(os.environ["AUDIT_FAILURE_DIR"])
        root.mkdir(exist_ok=True)
        with (root/(os.environ.get("PYTEST_XDIST_WORKER","controller")+".txt")).open("a") as output:
            output.write(report.nodeid+"\n"+str(report.longrepr)+"\n")

def pytest_exception_interact(node, call, report):
    import json
    for item in call.excinfo.traceback:
        value=item.frame.f_locals.get('comp')
        if isinstance(value,dict):
            root=Path(os.environ["AUDIT_FAILURE_DIR"])
            root.mkdir(exist_ok=True)
            (root/("comparison-"+os.environ.get("PYTEST_XDIST_WORKER","controller")+".json")).write_text(json.dumps(value,default=str,indent=2))
