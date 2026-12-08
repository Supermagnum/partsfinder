"""Load optional API keys from a config file outside the repo."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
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
        digikey_client_id=data.get("digikey_client_id") or data.get("digikey", {}).get("client_id"),
        digikey_client_secret=data.get("digikey_client_secret")
        or data.get("digikey", {}).get("client_secret"),
        digikey_sandbox=bool(data.get("digikey_sandbox") or data.get("digikey", {}).get("sandbox")),
        mouser_api_key=data.get("mouser_api_key") or data.get("mouser", {}).get("api_key"),
        cache_dir=Path(os.path.expanduser(cache)) if cache else Path(os.path.expanduser("~/.cache/partsfinder")),
    )
