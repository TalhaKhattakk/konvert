import sys

import pytest

if sys.platform != "win32":
    pytest.skip("the app is Windows only", allow_module_level=True)

from konvert.app import formats


def test_every_format_is_described():
    from konvert import engine

    for source in ("png", "pdf", "docx", "xlsx"):
        for target in engine.targets_for(f"a.{source}"):
            assert formats.describe(target, {source}), f"{source} to {target}"
