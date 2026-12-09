from pathlib import Path

from partsfinder.kicad_ipc import (
    normalize_project_path,
    project_dir_from_board_project_path,
    resolve_project_dir_from_ipc,
)


def test_normalize_project_path_directory():
    assert normalize_project_path("/tmp/myboard") == Path("/tmp/myboard")


def test_normalize_project_path_kicad_pro_file():
    assert normalize_project_path("/tmp/proj/foo.kicad_pro") == Path("/tmp/proj")


def test_normalize_project_path_none_and_empty():
    assert normalize_project_path(None) is None
    assert normalize_project_path("") is None


def test_project_dir_from_board_project_path(tmp_path: Path):
    pro = tmp_path / "demo.kicad_pro"
    pro.write_text("{}\n", encoding="utf-8")
    assert project_dir_from_board_project_path(pro) == tmp_path
    assert project_dir_from_board_project_path(tmp_path) == tmp_path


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
