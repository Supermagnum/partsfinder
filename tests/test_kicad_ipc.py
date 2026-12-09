from pathlib import Path

from partsfinder.kicad_ipc import (
    normalize_project_path,
    project_dir_from_document_project_path,
    resolve_project_dir_from_ipc,
)


def test_normalize_project_path_directory():
    assert normalize_project_path("/tmp/myboard") == Path("/tmp/myboard")


def test_normalize_project_path_kicad_pro_file():
    assert normalize_project_path("/tmp/proj/foo.kicad_pro") == Path("/tmp/proj")


def test_normalize_project_path_none_and_empty():
    assert normalize_project_path(None) is None
    assert normalize_project_path("") is None


def test_project_dir_from_document_project_path(tmp_path: Path):
    pro = tmp_path / "demo.kicad_pro"
    pro.write_text("{}\n", encoding="utf-8")
    assert project_dir_from_document_project_path(pro) == tmp_path
    assert project_dir_from_document_project_path(tmp_path) == tmp_path


def test_plugin_json_has_separate_pcb_and_schematic_actions():
    import json

    root = Path(__file__).resolve().parents[1]
    data = json.loads((root / "kicad_plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert data["identifier"] == "com.github.Supermagnum.partsfinder"
    by_id = {a["identifier"]: a for a in data["actions"]}
    assert by_id["partsfinder"]["scopes"] == ["pcb"]
    assert by_id["partsfinder_schematic"]["scopes"] == ["schematic"]
    assert by_id["partsfinder"]["entrypoint"] == "run_partsfinder.py"


def test_pcm_metadata_json():
    import json

    root = Path(__file__).resolve().parents[1]
    meta = json.loads((root / "pcm" / "metadata.json").read_text(encoding="utf-8"))
    assert meta["type"] == "plugin"
    assert meta["identifier"] == "com.github.Supermagnum.partsfinder"
    assert meta["license"]
    assert meta["author"]["name"]
    assert meta["author"]["contact"]
    assert meta["resources"]["homepage"]
    ver = meta["versions"][0]
    assert ver["runtime"] == "ipc"
    assert ver["kicad_version"] == "10.0"
    # Archive copy must not embed download_* (those go only in repo metadata).
    for key in ("download_sha256", "download_url", "download_size", "install_size"):
        assert key not in ver


def test_pcm_repository_json_points_at_github():
    import json

    root = Path(__file__).resolve().parents[1]
    repo = json.loads((root / "repository.json").read_text(encoding="utf-8"))
    packages = json.loads((root / "packages.json").read_text(encoding="utf-8"))
    assert repo["name"] == "Partsfinder repository"
    assert repo["schema_version"] == 2
    assert repo["packages"]["url"] == (
        "https://raw.githubusercontent.com/Supermagnum/partsfinder/main/packages.json"
    )
    assert repo["packages"]["sha256"]
    assert repo["packages"]["update_timestamp"]
    assert packages["packages"]
    pkg = packages["packages"][0]
    assert pkg["identifier"] == "com.github.Supermagnum.partsfinder"
    ver = pkg["versions"][0]
    assert ver["download_url"].startswith(
        "https://raw.githubusercontent.com/Supermagnum/partsfinder/main/pcm/packages/"
    )
    assert ver["download_sha256"]
    assert ver["download_size"] > 0
    zip_name = ver["download_url"].rsplit("/", 1)[-1]
    assert (root / "pcm" / "packages" / zip_name).is_file()


def test_resolve_project_dir_from_ipc_soft_fails_without_kicad():
    # Without a live KiCad API (or when kipy is absent), must return None, not raise.
    result = resolve_project_dir_from_ipc()
    assert result is None


def test_run_partsfinder_entrypoint_path_setup():
    import importlib.util
    import sys

    root = Path(__file__).resolve().parents[1]
    entry = root / "kicad_plugin" / "run_partsfinder.py"
    plugin_dir = str(entry.parent.resolve())
    spec = importlib.util.spec_from_file_location("run_partsfinder", entry)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    had = plugin_dir in sys.path
    mod._ensure_package_on_path()
    assert plugin_dir in sys.path
    if not had:
        sys.path.remove(plugin_dir)
