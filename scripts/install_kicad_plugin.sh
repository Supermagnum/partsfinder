#!/usr/bin/env bash
# Install Partsfinder as a KiCad IPC plugin (schematic + PCB scopes).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLUGIN_SRC="${ROOT}/kicad_plugin"
PKG_SRC="${ROOT}/src/partsfinder"
KICAD_VER="${KICAD_VERSION:-10.0}"
DEST_ROOT="${KICAD_PLUGINS_DIR:-${HOME}/.local/share/KiCad/${KICAD_VER}/plugins}"
DEST="${DEST_ROOT}/com.github.Supermagnum.partsfinder"
EDITABLE=0

usage() {
  cat <<EOF
Usage: $(basename "$0") [--editable]

  Install Partsfinder as a KiCad IPC plugin (scopes: schematic, pcb).

  Default: copy plugin files and the partsfinder package into:
    ${DEST}

  --editable   Symlink plugin files and the package (for development).

  KiCad 10: toolbar button appears in the PCB editor.
  KiCad 11+: also appears in the schematic editor.

Environment:
  KICAD_VERSION      KiCad version folder (default: 10.0)
  KICAD_PLUGINS_DIR  Override plugins root (default: ~/.local/share/KiCad/\$KICAD_VERSION/plugins)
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

echo "Installed Partsfinder plugin to:"
echo "  ${DEST}"
if [[ "${EDITABLE}" -eq 1 ]]; then
  echo "(editable: symlinks)"
fi
echo
echo "Next steps in KiCad:"
echo "  1. Preferences → Plugins → enable KiCad API"
echo "  2. KiCad 10: open the PCB editor"
echo "     KiCad 11+: open the schematic editor (or PCB)"
echo "  3. Tools → External Plugins → Refresh Plugins"
echo "  4. Wait for the plugin venv to finish, then use the Partsfinder toolbar button"
echo
echo "Workflow: select one C/R in the schematic, Ctrl+C, run Partsfinder, Accept, then File → Revert."
