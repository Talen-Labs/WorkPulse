#!/usr/bin/env bash
set -euo pipefail

SERVER_URL=""
INVITE_CODE=""
ACCEPT_FLAG=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --server) SERVER_URL="${2:-}"; shift 2 ;;
    --code) INVITE_CODE="${2:-}"; shift 2 ;;
    --accept-disclosure) ACCEPT_FLAG="--accept-disclosure"; shift 1 ;;
    *) echo "Unknown argument: $1"; exit 1 ;;
  esac
done

if [[ -z "$SERVER_URL" || -z "$INVITE_CODE" ]]; then
  echo "用法: curl -fsSL <server>/install.sh | bash -s -- --server http://host:8787 --code WP-XXXX-XXXX"
  exit 1
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "未检测到 python3，请先安装 Python 3.10+"
  exit 1
fi
if ! command -v swiftc >/dev/null 2>&1; then
  echo "未检测到 swiftc，请先运行 xcode-select --install 安装命令行工具"
  exit 1
fi

TMP_DIR="$(mktemp -d /tmp/workpulse-install-XXXXXX)"
trap 'rm -rf "$TMP_DIR"' EXIT

echo "正在从 ${SERVER_URL%/}/download/agent.tar.gz 下载 WorkPulse macOS 客户端…"
curl -fsSL "${SERVER_URL%/}/download/agent.tar.gz" -o "$TMP_DIR/agent.tar.gz"
tar -xzf "$TMP_DIR/agent.tar.gz" -C "$TMP_DIR"

python3 "$TMP_DIR/agent/macos/install_mac.py" \
  --server "${SERVER_URL%/}" \
  --code "$INVITE_CODE" \
  $ACCEPT_FLAG

echo ""
echo "WorkPulse macOS 员工端已安装并启动，菜单栏右上角会出现「脉」图标。"
echo "请在弹出的系统提示（或系统设置 -> 隐私与安全性）中允许「辅助功能」和「屏幕录制」权限。"
