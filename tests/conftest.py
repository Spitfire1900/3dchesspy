import pytest


@pytest.fixture(autouse=True)
def private_config_dir(tmp_path, monkeypatch):
    """Tests never read or write the player's saved display choice."""
    monkeypatch.setenv('CHESS3D_CONFIG_DIR', str(tmp_path))
