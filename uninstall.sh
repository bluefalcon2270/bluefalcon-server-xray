#!/usr/bin/env bash
# ==============================================================================
# BlueFalcon Server Xray — Unified Uninstaller
# Version: v1.10
# Removes 3X-UI (x-ui), /opt/bluefalcon/xray & bf-xray without touching
# any other BlueFalcon tools.
# ==============================================================================

set -uo pipefail

readonly INSTALL_DIR="/opt/bluefalcon/xray"
readonly BIN_CMD="/usr/local/bin/bf-xray"
readonly PANEL_SERVICE="bluefalcon-panel"

readonly GREEN='\033[0;32m'
readonly RED='\033[0;31m'
readonly BOLD_BLUE='\033[1;34m'
readonly NC='\033[0m'

XRAY_VERSION="v1.10"
[[ -f "${INSTALL_DIR}/VERSION" ]] && XRAY_VERSION="$(tr -d '[:space:]' < "${INSTALL_DIR}/VERSION")"

has_tty() {
    ( exec 3<>/dev/tty ) 2>/dev/null
}

restore_tty() {
    tput cnorm 2>/dev/null || true
    { stty sane </dev/tty; } 2>/dev/null || true
}
trap restore_tty EXIT

if [[ "${EUID}" -ne 0 ]]; then
    echo -e "${RED}[✖] Uninstaller must be run as root.${NC}"
    exit 1
fi

if [[ "${BF_NON_INTERACTIVE:-0}" != "1" ]] && has_tty; then
    clear
    echo -e "${BOLD_BLUE}==================================================${NC}"
    echo -e "${BOLD_BLUE}          Uninstall Server Xray (${XRAY_VERSION})          ${NC}"
    echo -e "${BOLD_BLUE}==================================================${NC}"
    echo ""
    echo -e "  Removes : 3X-UI (x-ui service & database),"
    echo -e "            ${INSTALL_DIR} & bf-xray"
    echo -e "  Keeps   : All other BlueFalcon modules & SSL certs"
    echo ""
    ans=""
    read -rp "Uninstall BlueFalcon Server Xray? [y/N]: " ans </dev/tty || true
    case "${ans}" in
        [Yy]|[Yy][Ee][Ss]) ;;
        *) exit 0 ;;
    esac
fi

if [[ -x "${INSTALL_DIR}/core/setup_xui.sh" ]]; then
    bash "${INSTALL_DIR}/core/setup_xui.sh" purge || true
fi

rm -f "${BIN_CMD}"
rm -rf "${INSTALL_DIR}"

if [[ "${BF_FROM_PANEL:-0}" != "1" ]] && command -v systemctl >/dev/null 2>&1 && systemctl is-active --quiet "${PANEL_SERVICE}" 2>/dev/null; then
    systemctl restart "${PANEL_SERVICE}" 2>/dev/null || true
fi

echo -e "\n${GREEN}[✔] BlueFalcon Server Xray uninstalled.${NC}\n"
