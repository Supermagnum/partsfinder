#!/usr/bin/env bash
# Install Partsfinder as a KiCad IPC plugin (PCB + schematic action entries).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLUGIN_SRC="${ROOT}/kicad_plugin"
PKG_SRC="${ROOT}/src/partsfinder"
KICAD_VER="${KICAD_VERSION:-10.0}"
EDITABLE=0

# Linux installs commonly use ~/.local/share/kicad (lowercase). Prefer an
# existing documents tree; fall back to lowercase.
default_plugins_root() {
  local lower="${HOME}/.local/share/kicad/${KICAD_VER}/plugins"
  local upper="${HOME}/.local/share/KiCad/${KICAD_VER}/plugins"
  if [[ -d "${HOME}/.local/share/kicad/${KICAD_VER}" ]]; then
    echo "${lower}"
  elif [[ -d "${HOME}/.local/share/KiCad/${KICAD_VER}" ]]; then
    echo "${upper}"
  else
    echo "${lower}"
  fi
}

DEST_ROOT="${KICAD_PLUGINS_DIR:-$(default_plugins_root)}"
DEST="${DEST_ROOT}/com.github.Supermagnum.partsfinder"

usage() {
  cat <<EOF
Usage: $(basename "$0") [--editable]

  Install Partsfinder as a KiCad IPC plugin.

  Default: copy plugin files and the partsfinder package into:
    ${DEST}

  --editable   Symlink plugin files and the package (for development).

  KiCad 10: Partsfinder appears under PCB editor → Tools → External Plugins
            (and as a toolbar button). It does not appear in the schematic
            Tools menu or on component right-click.
  KiCad 11+: also registers a schematic-scoped action.

Environment:
  KICAD_VERSION      KiCad version folder (default: 10.0)
  KICAD_PLUGINS_DIR  Override plugins root
EOF
}

for arg in "$@"; do
  case "$arg" in
    -h|--help)
      usage
      exit 0
      ;;
    --editable)
      EDITABLE=1
      ;;
    *)
      echo "Unknown argument: $arg" >&2
      usage >&2
      exit 1
      ;;
  esac
done

if [[ ! -f "${PLUGIN_SRC}/plugin.json" ]]; then
  echo "Missing ${PLUGIN_SRC}/plugin.json" >&2
  exit 1
fi
if [[ ! -d "${PKG_SRC}" ]]; then
  echo "Missing package directory ${PKG_SRC}" >&2
  exit 1
fi

mkdir -p "${DEST_ROOT}"
rm -rf "${DEST}"
mkdir -p "${DEST}"

link_or_copy() {
  local src="$1"
  local dst="$2"
  if [[ "${EDITABLE}" -eq 1 ]]; then
    ln -sfn "${src}" "${dst}"
  else
    cp -a "${src}" "${dst}"
  fi
}

link_or_copy "${PLUGIN_SRC}/plugin.json" "${DEST}/plugin.json"
link_or_copy "${PLUGIN_SRC}/requirements.txt" "${DEST}/requirements.txt"
link_or_copy "${PLUGIN_SRC}/run_partsfinder.py" "${DEST}/run_partsfinder.py"
link_or_copy "${PLUGIN_SRC}/icon.png" "${DEST}/icon.png"
link_or_copy "${PLUGIN_SRC}/__init__.py" "${DEST}/__init__.py"
link_or_copy "${PKG_SRC}" "${DEST}/partsfinder"

# Also refresh a PCM-managed install if present (dots → underscores).
PCM_DEST="${HOME}/.local/share/kicad/${KICAD_VER}/3rdparty/plugins/com_github_Supermagnum_partsfinder"
if [[ -d "${HOME}/.local/share/kicad/${KICAD_VER}/3rdparty/plugins" ]]; then
  rm -rf "${PCM_DEST}"
  mkdir -p "${PCM_DEST}"
  if [[ "${EDITABLE}" -eq 1 ]]; then
    ln -sfn "${PLUGIN_SRC}/plugin.json" "${PCM_DEST}/plugin.json"
    ln -sfn "${PLUGIN_SRC}/requirements.txt" "${PCM_DEST}/requirements.txt"
    ln -sfn "${PLUGIN_SRC}/run_partsfinder.py" "${PCM_DEST}/run_partsfinder.py"
    ln -sfn "${PLUGIN_SRC}/icon.png" "${PCM_DEST}/icon.png"
    ln -sfn "${PLUGIN_SRC}/__init__.py" "${PCM_DEST}/__init__.py"
    ln -sfn "${PKG_SRC}" "${PCM_DEST}/partsfinder"
  else
    cp -a "${PLUGIN_SRC}/plugin.json" "${PLUGIN_SRC}/requirements.txt" \
      "${PLUGIN_SRC}/run_partsfinder.py" "${PLUGIN_SRC}/icon.png" \
      "${PLUGIN_SRC}/__init__.py" "${PCM_DEST}/"
    cp -a "${PKG_SRC}" "${PCM_DEST}/partsfinder"
  fi
  echo "Also refreshed PCM install:"
  echo "  ${PCM_DEST}"
fi

# Drop a broken/incomplete KiCad plugin venv so the next PCB open recreates it.
ENV_DIR="${HOME}/.cache/kicad/${KICAD_VER}/python-environments/com.github.Supermagnum.partsfinder"
if [[ -d "${ENV_DIR}" ]]; then
  rm -rf "${ENV_DIR}"
  echo "Removed old plugin venv (will recreate on next PCB editor open):"
  echo "  ${ENV_DIR}"
fi

# Remove stale capital-K manual install from earlier packaging.
STALE="${HOME}/.local/share/KiCad/${KICAD_VER}/plugins/com.supermagnum.partsfinder"
if [[ -d "${STALE}" ]]; then
  rm -rf "${STALE}"
  echo "Removed stale install: ${STALE}"
fi

echo "Installed Partsfinder plugin to:"
echo "  ${DEST}"
if [[ "${EDITABLE}" -eq 1 ]]; then
  echo "(editable: symlinks)"
fi
echo
echo "Next steps in KiCad 10:"
echo "  1. Preferences → Plugins → enable KiCad API (already on if other IPC plugins work)"
echo "  2. Open the PCB editor (not the schematic editor)"
echo "  3. Tools → External Plugins → Refresh Plugins"
echo "  4. Wait a few seconds for the plugin venv, then look for Partsfinder"
echo "     under Tools → External Plugins and on the PCB toolbar"
echo
echo "Not shown: schematic Tools menu, or component right-click (IPC plugins do not add those)."
echo "Workflow: schematic select C/R → Ctrl+C → PCB editor → Partsfinder → Accept → schematic File → Revert."
