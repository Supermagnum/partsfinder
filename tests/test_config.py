import json
from pathlib import Path

from partsfinder.config import ApiConfig, load_config, preferred_config_path, save_config


def test_save_and_load_config_roundtrip(tmp_path: Path):
    path = tmp_path / "config.json"
    cfg = ApiConfig(
        digikey_client_id="dk-id",
        digikey_client_secret="dk-secret",
        digikey_sandbox=True,
        mouser_api_key="mouser-key",
        cache_dir=tmp_path / "cache",
    )
    written = save_config(cfg, path)
    assert written == path
    assert path.is_file()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["digikey_client_id"] == "dk-id"
    assert data["digikey_client_secret"] == "dk-secret"
    assert data["digikey_sandbox"] is True
    assert data["mouser_api_key"] == "mouser-key"

    loaded = load_config(path)
    assert loaded.digikey_enabled
    assert loaded.mouser_enabled
    assert loaded.digikey_client_id == "dk-id"
    assert loaded.digikey_sandbox is True
    assert loaded.mouser_api_key == "mouser-key"


def test_empty_strings_disable_sources(tmp_path: Path):
    path = tmp_path / "config.json"
    save_config(
        ApiConfig(
            digikey_client_id="",
            digikey_client_secret="",
            mouser_api_key="  ",
        ),
        path,
    )
    loaded = load_config(path)
    assert not loaded.digikey_enabled
    assert not loaded.mouser_enabled


def test_preferred_config_path_default():
    path = preferred_config_path()
    assert path.name in {"config.json", ".partsfinder.json"}
