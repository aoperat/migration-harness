import os

import pytest


def pytest_collection_modifyitems(config, items):
    if os.environ.get("ORCH_LIVE") == "1":
        return
    skip = pytest.mark.skip(reason="ORCH_LIVE=1 일 때만 실행")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)
