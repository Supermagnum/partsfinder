#!/usr/bin/env bash
# Build a KiCad PCM zip and refresh repository.json / packages.json for GitHub hosting.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PCM_META="${ROOT}/pcm/metadata.json"
PLUGIN_SRC="${ROOT}/kicad_plugin"
PKG_SRC="${ROOT}/src/partsfinder"
OUT_DIR="${ROOT}/dist"
PACKAGES_DIR="${ROOT}/pcm/packages"
GITHUB_RAW="https://raw.githubusercontent.com/Supermagnum/partsfinder/main"
STAGE="$(mktemp -d)"
trap 'rm -rf "${STAGE}"' EXIT

if [[ ! -f "${PCM_META}" ]]; then
  echo "Missing ${PCM_META}" >&2
  exit 1
fi

VERSION="$(python3 - <<'PY' "${PCM_META}"
import json, sys
meta = json.load(open(sys.argv[1], encoding="utf-8"))
print(meta["versions"][0]["version"])
PY
)"

IDENTIFIER="$(python3 - <<'PY' "${PCM_META}"
import json, sys
meta = json.load(open(sys.argv[1], encoding="utf-8"))
print(meta["identifier"])
PY
)"

ARCHIVE_NAME="partsfinder-${VERSION}-pcm.zip"
ARCHIVE_PATH="${OUT_DIR}/${ARCHIVE_NAME}"
PACKAGED_ZIP="${PACKAGES_DIR}/${ARCHIVE_NAME}"

mkdir -p "${STAGE}/plugins" "${STAGE}/resources" "${OUT_DIR}" "${PACKAGES_DIR}"

# metadata.json inside the archive must NOT include download_* fields.
python3 - <<'PY' "${PCM_META}" "${STAGE}/metadata.json"
import json, sys
meta = json.load(open(sys.argv[1], encoding="utf-8"))
for ver in meta.get("versions", []):
    for key in ("download_sha256", "download_url", "download_size", "install_size"):
        ver.pop(key, None)
json.dump(meta, open(sys.argv[2], "w", encoding="utf-8"), indent=2)
print("", file=open(sys.argv[2], "a", encoding="utf-8"))
PY

cp -a "${ROOT}/pcm/resources/icon.png" "${STAGE}/resources/icon.png"

cp -a "${PLUGIN_SRC}/__init__.py" "${STAGE}/plugins/__init__.py"
cp -a "${PLUGIN_SRC}/plugin.json" "${STAGE}/plugins/plugin.json"
cp -a "${PLUGIN_SRC}/requirements.txt" "${STAGE}/plugins/requirements.txt"
cp -a "${PLUGIN_SRC}/run_partsfinder.py" "${STAGE}/plugins/run_partsfinder.py"
cp -a "${PLUGIN_SRC}/icon.png" "${STAGE}/plugins/icon.png"
cp -a "${PKG_SRC}" "${STAGE}/plugins/partsfinder"

find "${STAGE}" -type d -name '__pycache__' -exec rm -rf {} + 2>/dev/null || true
find "${STAGE}" -type f \( -name '*.pyc' -o -name '*.pyo' \) -delete 2>/dev/null || true

rm -f "${ARCHIVE_PATH}"
(
  cd "${STAGE}"
  zip -qr "${ARCHIVE_PATH}" metadata.json plugins resources
)

cp -a "${ARCHIVE_PATH}" "${PACKAGED_ZIP}"

SHA256="$(sha256sum "${ARCHIVE_PATH}" | awk '{print $1}')"
DOWNLOAD_SIZE="$(wc -c < "${ARCHIVE_PATH}" | tr -d ' ')"
INSTALL_SIZE="$(python3 - <<'PY' "${STAGE}"
import os, sys
root = sys.argv[1]
total = 0
for dirpath, _, filenames in os.walk(root):
    for name in filenames:
        total += os.path.getsize(os.path.join(dirpath, name))
print(total)
PY
)"

DOWNLOAD_URL="${GITHUB_RAW}/pcm/packages/${ARCHIVE_NAME}"

# packages.json — PackageArray for the PCM repository index.
python3 - <<'PY' "${PCM_META}" "${ROOT}/packages.json" "${SHA256}" "${DOWNLOAD_SIZE}" "${INSTALL_SIZE}" "${DOWNLOAD_URL}"
import json, sys
meta = json.load(open(sys.argv[1], encoding="utf-8"))
sha, dsize, isize, url = sys.argv[3], int(sys.argv[4]), int(sys.argv[5]), sys.argv[6]
ver = meta["versions"][0]
ver["download_sha256"] = sha
ver["download_size"] = dsize
ver["install_size"] = isize
ver["download_url"] = url
payload = {"packages": [meta]}
with open(sys.argv[2], "w", encoding="utf-8") as fh:
    json.dump(payload, fh, indent=2)
    fh.write("\n")
PY

PACKAGES_SHA="$(sha256sum "${ROOT}/packages.json" | awk '{print $1}')"
NOW_TS="$(date -u +%s)"
NOW_UTC="$(date -u '+%Y-%m-%d %H:%M:%S')"

# repository.json — URL users add in PCM → Manage → Add Repository.
python3 - <<'PY' "${ROOT}/repository.json" "${GITHUB_RAW}" "${PACKAGES_SHA}" "${NOW_TS}" "${NOW_UTC}"
import json, sys
raw, packages_sha, ts, utc = sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5]
repo = {
    "$schema": "https://go.kicad.org/pcm/schemas/v2#/definitions/Repository",
    "schema_version": 2,
    "name": "Partsfinder repository",
    "maintainer": {
        "name": "Supermagnum",
        "contact": {
            "github": "https://github.com/Supermagnum/partsfinder",
        },
    },
    "packages": {
        "url": f"{raw}/packages.json",
        "sha256": packages_sha,
        "update_timestamp": ts,
        "update_time_utc": utc,
    },
}
with open(sys.argv[1], "w", encoding="utf-8") as fh:
    json.dump(repo, fh, indent=2)
    fh.write("\n")
PY

# Sidecar copy under dist/ for release workflows.
python3 - <<'PY' "${PCM_META}" "${OUT_DIR}/metadata.json" "${SHA256}" "${DOWNLOAD_SIZE}" "${INSTALL_SIZE}" "${DOWNLOAD_URL}"
import json, sys
meta = json.load(open(sys.argv[1], encoding="utf-8"))
sha, dsize, isize, url = sys.argv[3], int(sys.argv[4]), int(sys.argv[5]), sys.argv[6]
ver = meta["versions"][0]
ver["download_sha256"] = sha
ver["download_size"] = dsize
ver["install_size"] = isize
ver["download_url"] = url
with open(sys.argv[2], "w", encoding="utf-8") as fh:
    json.dump(meta, fh, indent=2)
    fh.write("\n")
PY

echo "Built PCM package:"
echo "  ${ARCHIVE_PATH}"
echo "  ${PACKAGED_ZIP}"
echo "  identifier: ${IDENTIFIER}"
echo "  sha256: ${SHA256}"
echo "  download_url: ${DOWNLOAD_URL}"
echo
echo "Repository index:"
echo "  ${ROOT}/repository.json"
echo "  ${ROOT}/packages.json  (sha256 ${PACKAGES_SHA})"
echo
echo "Add in KiCad Plugin and Content Manager → Manage → Add:"
echo "  Name: Partsfinder repository"
echo "  URL:  ${GITHUB_RAW}/repository.json"
echo
echo "Or Install from File… → ${ARCHIVE_PATH}"
