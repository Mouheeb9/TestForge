import pytest


@pytest.fixture(autouse=True)
def _isolated_artifacts(tmp_path, monkeypatch):
    """Chaque test écrit ses artefacts dans un répertoire temporaire."""
    monkeypatch.setenv("TF_ARTIFACTS", str(tmp_path / "artifacts"))
