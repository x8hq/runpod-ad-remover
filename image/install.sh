#!/bin/bash
set -euo pipefail

PROPAINTER_COMMIT=326782529a63d997cab80ab21439b92ed422b3d3
PROPAINTER_DIR="${PROPAINTER:-/opt/ProPainter}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

_00001_log() {
  printf '%-6s %-7s %s\n' "$1" install "$2"
}

_00002_require_tools() {
  local tool
  for tool in git python3 ffmpeg ffprobe; do
    command -v "$tool" >/dev/null && continue
    _00001_log ERROR "$tool is missing"
    exit 1
  done
  python3 -c 'import torch, torchvision' || {
    _00001_log ERROR "PyTorch is missing, use a PyTorch template"
    exit 1
  }
}

_00003_install_packages() {
  _00001_log INFO "python packages"
  python3 -m pip install --quiet --no-cache-dir --break-system-packages -r "$HERE/requirements.txt"
}

_00004_install_propainter() {
  _00001_log INFO "ProPainter ${PROPAINTER_COMMIT:0:7}"
  git init --quiet "$PROPAINTER_DIR"
  git -C "$PROPAINTER_DIR" fetch --quiet --depth 1 https://github.com/sczhou/ProPainter.git "$PROPAINTER_COMMIT"
  git -C "$PROPAINTER_DIR" -c advice.detachedHead=false checkout --quiet --force FETCH_HEAD
}

_00005_install_commands() {
  install -m 755 "$HERE/ad_tool.py" /usr/local/bin/ad_tool
  install -m 755 "$HERE/server.py" /usr/local/bin/ad_marker
  install -m 644 "$HERE/../web/ad_marker.html" /opt/ad_marker.html
}

_00002_require_tools
_00003_install_packages
_00004_install_propainter
_00005_install_commands
_00001_log READY "run: ad_marker (web page) or ad_tool (command line)"
