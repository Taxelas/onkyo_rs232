#!/usr/bin/env bash
set -euo pipefail

SOURCE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
TARGET_DIR="/home/pi/onkyo2mqtt"
SCRIPT="${TARGET_DIR}/onkyo2mqtt.py"

if [[ "$(id -un)" != "pi" ]]; then
    echo "Run this script as pi (not root)." >&2
    exit 1
fi

if [[ ! -f "${TARGET_DIR}/credentials.ini" ]]; then
    echo "Missing ${TARGET_DIR}/credentials.ini. Create it from credentials.ini.example first." >&2
    exit 1
fi

if [[ ! -x "${TARGET_DIR}/venv/bin/python" ]]; then
    echo "Missing existing Python virtualenv. Not replacing it automatically." >&2
    exit 1
fi

"${TARGET_DIR}/venv/bin/python" -m py_compile "${SOURCE_DIR}/onkyo2mqtt.py"
BACKUP="${SCRIPT}.bak.$(date -u +%Y%m%dT%H%M%SZ)"
cp -p "${SCRIPT}" "${BACKUP}"
install -m 0644 "${SOURCE_DIR}/onkyo2mqtt.py" "${SCRIPT}"
echo "Backup: ${BACKUP}"
echo "Installed source. Restart when ready:"
echo "  sudo supervisorctl restart onkyo2mqtt"
echo "  sudo supervisorctl status onkyo2mqtt"
