"""Los créditos de Acerca de coinciden con los paquetes realmente instalados."""
import importlib.metadata as md

import pytest

from app.credits import VERIFY


@pytest.mark.parametrize("dist,version,keyword", VERIFY)
def test_credit_matches_installed_metadata(dist, version, keyword):
    meta = md.metadata(dist)
    assert md.version(dist) == version
    declared = " ".join(filter(None, [meta.get("License-Expression"), meta.get("License"),
                                      *(meta.get_all("Classifier") or [])]))
    assert keyword.lower() in declared.lower()
