"""Plugin pytest chargé par run_tests (``-p server.pytest_plugin``).

Enregistre le marqueur ``req`` et ajoute les exigences couvertes dans les métadonnées du rapport JSON :
c'est la base de la traçabilité test -> exigence.
"""

from __future__ import annotations


def pytest_configure(config):
    config.addinivalue_line("markers", "req(id): exigence couverte par le test (traçabilité)")


def pytest_json_runtest_metadata(item, call):
    reqs: list[str] = []
    for m in item.iter_markers("req"):
        reqs.extend(str(a) for a in m.args)
    return {"req_ids": sorted(set(reqs))}
