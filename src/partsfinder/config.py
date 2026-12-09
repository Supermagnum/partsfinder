"""Load and save optional API keys from a config file outside the repo."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, replace
from pathlib import Path


DEFAULT_CONFIG_PATHS = (
    Path(os.path.expanduser("~/.config/partsfinder/config.json")),
    Path(os.path.expanduser("~/.partsfinder.json")),
)


@dataclass(frozen=True)
class ApiConfig:
    digikey_client_id: str | None = None
    digikey_client_secret: str | None = None
    digikey_sandbox: bool = False
    mouser_api_key: str | None = None
    cache_dir: Path = Path(os.path.expanduser("~/.cache/partsfinder"))

    @property
    def digikey_enabled(self) -> bool:
        return bool(self.digikey_client_id and self.digikey_client_secret)

    @property
    def mouser_enabled(self) -> bool:
        return bool(self.mouser_api_key)


def preferred_config_path() -> Path:
    """Path used when creating/updating config from the GUI."""
    for candidate in DEFAULT_CONFIG_PATHS:
        if candidate.is_file():
            return candidate
    return DEFAULT_CONFIG_PATHS[0]


def load_config(path: Path | None = None) -> ApiConfig:
    cfg_path = path
    if cfg_path is None:
        for candidate in DEFAULT_CONFIG_PATHS:
            if candidate.is_file():
                cfg_path = candidate
                break
    if cfg_path is None or not cfg_path.is_file():
        return ApiConfig()

    data = json.loads(cfg_path.read_text(encoding="utf-8"))
    cache = data.get("cache_dir")
    return ApiConfig(
        digikey_client_id=_nonempty(
            data.get("digikey_client_id") or data.get("digikey", {}).get("client_id")
        ),
        digikey_client_secret=_nonempty(
            data.get("digikey_client_secret") or data.get("digikey", {}).get("client_secret")
        ),
        digikey_sandbox=bool(data.get("digikey_sandbox") or data.get("digikey", {}).get("sandbox")),
        mouser_api_key=_nonempty(
            data.get("mouser_api_key") or data.get("mouser", {}).get("api_key")
        ),
        cache_dir=Path(os.path.expanduser(cache))
        if cache
        else Path(os.path.expanduser("~/.cache/partsfinder")),
    )


def save_config(config: ApiConfig, path: Path | None = None) -> Path:
    """
    Write API config as JSON. Creates parent directories as needed.
    Returns the path written.
    """
    cfg_path = path or preferred_config_path()
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "digikey_client_id": config.digikey_client_id or "",
        "digikey_client_secret": config.digikey_client_secret or "",
        "digikey_sandbox": bool(config.digikey_sandbox),
        "mouser_api_key": config.mouser_api_key or "",
        "cache_dir": str(config.cache_dir),
    }
    cfg_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(cfg_path, 0o600)
    except OSError:
        pass
    return cfg_path


def update_config(
    *,
    digikey_client_id: str | None = None,
    digikey_client_secret: str | None = None,
    digikey_sandbox: bool | None = None,
    mouser_api_key: str | None = None,
    cache_dir: Path | None = None,
    path: Path | None = None,
) -> ApiConfig:
    """Merge fields into the existing config file and save."""
    cfg_path = path or preferred_config_path()
    current = load_config(cfg_path if cfg_path.is_file() else None)
    updated = replace(
        current,
        digikey_client_id=_nonempty(digikey_client_id)
        if digikey_client_id is not None
        else current.digikey_client_id,
        digikey_client_secret=_nonempty(digikey_client_secret)
        if digikey_client_secret is not None
        else current.digikey_client_secret,
        digikey_sandbox=current.digikey_sandbox
        if digikey_sandbox is None
        else bool(digikey_sandbox),
        mouser_api_key=_nonempty(mouser_api_key)
        if mouser_api_key is not None
        else current.mouser_api_key,
        cache_dir=current.cache_dir if cache_dir is None else cache_dir,
    )
    save_config(updated, cfg_path)
    return updated


def _nonempty(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
