#!/usr/bin/env bash
# ==============================================================================
# BlueFalcon Xray Server — Unified Installer (3X-UI / MHSanaei)
# Version: v1.17
# Install Path: /opt/bluefalcon/xray
# Global Shortcut: bf-xray
# ==============================================================================

set -uo pipefail

readonly XRAY_REPO="https://github.com/bluefalcon2270/bluefalcon-xray-server.git"
readonly XRAY_VERSION_URL="https://raw.githubusercontent.com/bluefalcon2270/bluefalcon-xray-server/main/VERSION"
readonly INSTALL_DIR="/opt/bluefalcon/xray"
readonly BIN_CMD="/usr/local/bin/bf-xray"
readonly PANEL_SERVICE="bluefalcon-panel"
readonly FALLBACK_VERSION="v1.17"

readonly GREEN='\033[0;32m'
readonly RED='\033[0;31m'
readonly YELLOW='\033[1;33m'
readonly BOLD_BLUE='\033[1;34m'
readonly CYAN='\033[0;36m'
readonly DIM='\033[2m'
readonly BOLD='\033[1m'
readonly NC='\033[0m'

has_tty() {
    ( exec 3<>/dev/tty ) 2>/dev/null
}

restore_tty() {
    tput cnorm 2>/dev/null || true
    { stty sane </dev/tty; } 2>/dev/null || true
}
trap restore_tty EXIT
trap 'restore_tty; echo -e "\n${YELLOW}[!] Cancelled.${NC}"; exit 130' INT TERM

if [[ "${EUID}" -ne 0 ]]; then
    echo -e "${RED}[✖] This installer must be run as root (use sudo or log in as root).${NC}"
    exit 1
fi

read_tty() {
    local prompt="$1"
    local __var="$2"
    local input=""
    if has_tty; then
        read -rp "${prompt}" input </dev/tty || true
    else
        read -rp "${prompt}" input || true
    fi
    printf -v "${__var}" '%s' "${input}"
}

fetch_latest_version() {
    local remote=""
    if command -v curl >/dev/null 2>&1; then
        remote="$(curl -fsSL --max-time 6 "${XRAY_VERSION_URL}" 2>/dev/null | tr -d '[:space:]' || true)"
    fi
    echo "${remote:-${FALLBACK_VERSION}}"
}

get_local_version() {
    if [[ -f "${INSTALL_DIR}/VERSION" ]]; then
        tr -d '[:space:]' < "${INSTALL_DIR}/VERSION"
    else
        echo ""
    fi
}

check_tcp_port_conflict_pre() {
    local port="$1"
    local panel_db=""
    [[ -f /opt/bluefalcon/suite/data/panel.db ]] && panel_db="/opt/bluefalcon/suite/data/panel.db"
    [[ -z "${panel_db}" && -f /opt/bluefalcon/panel/data/panel.db ]] && panel_db="/opt/bluefalcon/panel/data/panel.db"
    if [[ -n "${panel_db}" ]] && command -v python3 >/dev/null 2>&1; then
        local p_match
        p_match="$(python3 -c "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); r=c.execute(\"SELECT value FROM settings WHERE key='panel_port'\").fetchone(); print('1' if (r and str(r[0])==sys.argv[2]) else '0')" "${panel_db}" "${port}" 2>/dev/null || echo '0')"
        if [[ "${p_match}" == "1" ]]; then
            echo "Port ${port}/tcp is already in use by BlueFalcon Web Panel."
            return 1
        fi
    fi
    if [[ -f /opt/bluefalcon/openvpn/data/openvpn.db ]] && command -v python3 >/dev/null 2>&1; then
        local o_match
        o_match="$(python3 -c "import sqlite3,sys; c=sqlite3.connect('/opt/bluefalcon/openvpn/data/openvpn.db'); r=c.execute('SELECT protocol,port,is_installed FROM settings WHERE id=1').fetchone(); print('1' if (r and r[2]==1 and str(r[0]).lower()=='tcp' and str(r[1])==sys.argv[1]) else '0')" "${port}" 2>/dev/null || echo '0')"
        if [[ "${o_match}" == "1" ]]; then
            echo "Port ${port}/tcp is already in use by BlueFalcon OpenVPN Server."
            return 1
        fi
    fi
    if command -v ss >/dev/null 2>&1 && ss -tlnH 2>/dev/null | awk '{print $4}' | grep -qE ":${port}$"; then
        echo "Port ${port}/tcp is already in use by another running service."
        return 1
    fi
    return 0
}

check_os() {
    if [[ ! -f /etc/os-release ]]; then
        echo -e "${RED}[✖] Cannot detect OS (/etc/os-release missing).${NC}"
        exit 1
    fi
    # shellcheck disable=SC1091
    . /etc/os-release
    if [[ "${ID:-}" == "ubuntu" && ("${VERSION_ID:-}" == "22.04" || "${VERSION_ID:-}" == "24.04") ]] || \
       [[ "${ID:-}" == "debian" && ("${VERSION_ID:-}" == "11" || "${VERSION_ID:-}" == "12" || "${VERSION_ID:-}" == "13") ]]; then
        echo -e "${GREEN}[✔]${NC} ${PRETTY_NAME:-${ID} ${VERSION_ID}}"
    else
        echo -e "${YELLOW}[!] Officially supported: Ubuntu 22.04/24.04 & Debian 11/12/13. Continuing...${NC}"
    fi
}

install_deps() {
    local missing=()
    command -v git >/dev/null 2>&1 || missing+=("git")
    command -v curl >/dev/null 2>&1 || missing+=("curl")
    command -v python3 >/dev/null 2>&1 || missing+=("python3")
    if (( ${#missing[@]} > 0 )); then
        echo -e "${CYAN}[*]${NC} Installing dependencies (${missing[*]})..."
        export DEBIAN_FRONTEND=noninteractive
        apt-get update -y
        apt-get install -y "${missing[@]}"
    else
        echo -e "${GREEN}[✔]${NC} Core dependencies ready (git, curl, python3)."
    fi
}

sync_repo() {
    mkdir -p /opt/bluefalcon
    if [[ -d "${INSTALL_DIR}/.git" ]]; then
        echo -e "${CYAN}[*]${NC} Updating ${INSTALL_DIR}..."
        git -C "${INSTALL_DIR}" remote set-url origin "${XRAY_REPO}" 2>/dev/null || true
        git -C "${INSTALL_DIR}" fetch --all --prune
        git -C "${INSTALL_DIR}" reset --hard origin/main
    else
        [[ -d "${INSTALL_DIR}" ]] && rm -rf "${INSTALL_DIR}"
        echo -e "${CYAN}[*]${NC} Installing to ${INSTALL_DIR}..."
        git clone "${XRAY_REPO}" "${INSTALL_DIR}"
    fi
    mkdir -p "${INSTALL_DIR}/data"
}

configure_shortcuts_and_panel() {
    chmod +x "${INSTALL_DIR}/install.sh" "${INSTALL_DIR}/cli.sh" "${INSTALL_DIR}/uninstall.sh" \
        "${INSTALL_DIR}/core/setup_xui.sh"
    ln -sf "${INSTALL_DIR}/cli.sh" "${BIN_CMD}"

    # Rule 9: Reload unified Web Panel when installed from CLI (Panel Core handles its own reload when BF_FROM_PANEL=1)
    if [[ "${BF_FROM_PANEL:-0}" != "1" ]] && command -v systemctl >/dev/null 2>&1 && systemctl is-active --quiet "${PANEL_SERVICE}" 2>/dev/null; then
        echo -e "${CYAN}[*]${NC} Active BlueFalcon Web Panel detected — reloading to mount Xray tab..."
        systemctl restart "${PANEL_SERVICE}" 2>/dev/null || true
    fi
}

launch_cli() {
    if [[ "${BF_NO_LAUNCH:-0}" == "1" || "${BF_NON_INTERACTIVE:-0}" == "1" ]]; then
        return 0
    fi
    if has_tty; then
        exec "${BIN_CMD}" </dev/tty
    fi
}

collect_xray_config() {
    local ver="$1"
    clear
    echo -e "${BOLD_BLUE}==================================================${NC}"
    echo -e "${BOLD_BLUE}         🦅 BlueFalcon Xray Server (${ver})         ${NC}"
    echo -e "${BOLD_BLUE}==================================================${NC}"
    echo ""
    echo -e "  ${DIM}Configure 3X-UI once — installation runs automatically after.${NC}"
    echo ""

    local p_in="" p_err=""
    while true; do
        read_tty "3X-UI Panel Port [default: 2053]: " p_in
        p_in="${p_in:-2053}"
        if [[ "${p_in}" =~ ^[0-9]+$ ]] && (( p_in >= 1024 && p_in <= 65535 )); then
            if ! p_err="$(check_tcp_port_conflict_pre "${p_in}")"; then
                echo -e "${RED}[✖] ${p_err} Choose another port.${NC}"
                continue
            fi
            CFG_PORT="${p_in}"
            break
        fi
        echo -e "${RED}[✖] Invalid port. Must be between 1024 and 65535.${NC}"
    done

    local u_in="" pw_in="" bp_in="" dom_in=""
    read_tty "3X-UI Username [default: admin]: " u_in
    CFG_USER="${u_in:-admin}"

    read_tty "3X-UI Password [default: admin]: " pw_in
    CFG_PASS="${pw_in:-admin}"

    while true; do
        read_tty "Web Base Path [default: bluefalcon]: " bp_in
        bp_in="${bp_in:-bluefalcon}"
        bp_in="$(printf '%s' "${bp_in}" | sed 's|^/||;s|/$||')"
        if [[ "${bp_in}" =~ ^[A-Za-z0-9_-]{1,64}$ ]]; then
            CFG_PATH="${bp_in}"
            break
        fi
        echo -e "${RED}[✖] Use only letters, numbers, '-' or '_' for Base Path.${NC}"
    done

    read_tty "Domain for SSL (Optional) [Enter to skip]: " dom_in
    CFG_DOMAIN="$(printf '%s' "${dom_in}" | tr -d '[:space:]')"

    echo ""
    local inb_ans=""
    read_tty "Create Default Multi-SNI Reality Inbounds? [y/N]: " inb_ans
    case "${inb_ans}" in
        [Yy]|[Yy][Ee][Ss])
            CFG_INBOUNDS="1"
            echo ""
            local rc_in="" rp_in="" rsni_in="" pref_in="" cnt_in="" gb_in="" days_in=""
            while true; do
                read_tty "Number of Reality Inbounds (1-10) [default: 5]: " rc_in
                rc_in="${rc_in:-5}"
                if [[ "${rc_in}" =~ ^[0-9]+$ ]] && (( rc_in >= 1 && rc_in <= 10 )); then
                    CFG_REALITY_COUNT="${rc_in}"
                    break
                fi
                echo -e "${RED}[✖] Must be between 1 and 10.${NC}"
            done

            while true; do
                read_tty "Primary Reality TCP Port (#1) [default: 443]: " rp_in
                rp_in="${rp_in:-443}"
                if [[ "${rp_in}" =~ ^[0-9]+$ ]] && (( rp_in >= 1 && rp_in <= 65535 )); then
                    CFG_REALITY_PORT="${rp_in}"
                    break
                fi
                echo -e "${RED}[✖] Port must be between 1 and 65535.${NC}"
            done

            read_tty "Reality SNIs [default: auto (Top ${CFG_REALITY_COUNT} diverse Sanaei SNIs), or comma-separated]: " rsni_in
            CFG_REALITY_SNIS="${rsni_in:-auto}"

            read_tty "Initial Users Prefix [default: User]: " pref_in
            CFG_PREFIX="${pref_in:-User}"
            [[ ! "${CFG_PREFIX}" =~ ^[A-Za-z0-9][A-Za-z0-9_-]{0,20}$ ]] && CFG_PREFIX="User"

            while true; do
                read_tty "Number of Users [default: 5]: " cnt_in
                cnt_in="${cnt_in:-5}"
                if [[ "${cnt_in}" =~ ^[0-9]+$ ]] && (( cnt_in >= 1 && cnt_in <= 100 )); then
                    CFG_COUNT="${cnt_in}"
                    break
                fi
                echo -e "${RED}[✖] Must be between 1 and 100.${NC}"
            done

            while true; do
                read_tty "Traffic Limit per User in GB (0=Unlimited) [default: 100]: " gb_in
                gb_in="${gb_in:-100}"
                if [[ "${gb_in}" =~ ^[0-9]+$ ]]; then
                    CFG_GB="${gb_in}"
                    break
                fi
                echo -e "${RED}[✖] Enter a whole number (0 or higher).${NC}"
            done

            while true; do
                read_tty "Expiry Days (0=Unlimited) [default: 30]: " days_in
                days_in="${days_in:-30}"
                if [[ "${days_in}" =~ ^[0-9]+$ ]]; then
                    CFG_DAYS="${days_in}"
                    break
                fi
                echo -e "${RED}[✖] Enter a whole number (0 or higher).${NC}"
            done
            ;;
        *)
            CFG_INBOUNDS="0"
            ;;
    esac
}

main() {
    local latest_ver local_ver is_installed=0
    CFG_PORT="" CFG_USER="admin" CFG_PASS="admin" CFG_PATH="bluefalcon" CFG_DOMAIN=""
    CFG_INBOUNDS="0" CFG_REALITY_COUNT="5" CFG_REALITY_PORT="443" CFG_REALITY_SNIS="auto"
    CFG_PREFIX="User" CFG_COUNT="5" CFG_GB="100" CFG_DAYS="30"

    latest_ver="$(fetch_latest_version)"
    local_ver="$(get_local_version)"
    if [[ -d "${INSTALL_DIR}/.git" && -x "${INSTALL_DIR}/cli.sh" ]]; then
        is_installed=1
    fi

    # Non-interactive path (Web Panel + Add Module / Update Components)
    if [[ "${BF_NON_INTERACTIVE:-0}" == "1" ]] || ! has_tty; then
        check_os
        install_deps
        sync_repo
        configure_shortcuts_and_panel
        if [[ "${BF_AUTO_SETUP:-0}" == "1" ]]; then
            echo ""
            bash "${INSTALL_DIR}/core/setup_xui.sh" install \
                "${BF_XRAY_PORT:-2053}" \
                "${BF_XRAY_USER:-admin}" \
                "${BF_XRAY_PASS:-admin}" \
                "${BF_XRAY_PATH:-bluefalcon}" \
                "${BF_XRAY_DOMAIN:-}" \
                "${BF_XRAY_INBOUNDS:-0}" \
                "${BF_XRAY_REALITY_COUNT:-5}" \
                "${BF_XRAY_REALITY_PORT:-443}" \
                "${BF_XRAY_REALITY_SNIS:-auto}" \
                "${BF_XRAY_PREFIX:-User}" \
                "${BF_XRAY_COUNT:-5}" \
                "${BF_XRAY_GB:-100}" \
                "${BF_XRAY_DAYS:-30}" || return $?
        fi
        echo -e "${GREEN}[✔]${NC} BlueFalcon Xray Server ($(get_local_version)) ready. Command: ${CYAN}bf-xray${NC}"
        return 0
    fi

    if [[ "${is_installed}" -eq 1 ]]; then
        # Case 1C: Already on latest version -> open Main Menu directly
        if [[ -n "${local_ver}" && "${local_ver}" == "${latest_ver}" ]]; then
            configure_shortcuts_and_panel
            launch_cli
            return 0
        fi

        # Case 1B: Newer version available
        clear
        echo -e "${BOLD_BLUE}==================================================${NC}"
        echo -e "${BOLD_BLUE}         🦅 BlueFalcon Xray Server (${local_ver:-unknown})         ${NC}"
        echo -e "${BOLD_BLUE}==================================================${NC}"
        echo ""
        echo -e "  Status          : ${GREEN}Already installed${NC}"
        echo -e "  Current Version : ${BOLD}${local_ver:-unknown}${NC}"
        echo -e "  Latest Version  : ${CYAN}${BOLD}${latest_ver}${NC}"
        echo ""

        local upd=""
        read_tty "Update BlueFalcon Xray Server to ${latest_ver}? [Y/n]: " upd
        case "${upd:-Y}" in
            [Nn]*)
                launch_cli
                return 0
                ;;
        esac
    else
        # Case 1A: Fresh unified install (module + 3X-UI engine)
        clear
        echo -e "${BOLD_BLUE}==================================================${NC}"
        echo -e "${BOLD_BLUE}         🦅 BlueFalcon Xray Server (${latest_ver})         ${NC}"
        echo -e "${BOLD_BLUE}==================================================${NC}"
        echo ""
        echo -e "  3X-UI (MHSanaei) Xray Core Manager (Reality & Hysteria2)"
        echo -e "  Command : ${CYAN}bf-xray${NC}"
        echo -e "  Path    : ${INSTALL_DIR}"
        echo ""

        local ans=""
        read_tty "Install BlueFalcon Xray Server (${latest_ver})? [Y/n]: " ans
        case "${ans:-Y}" in
            [Nn]*)
                echo -e "\nCancelled."
                exit 0
                ;;
        esac

        collect_xray_config "${latest_ver}"
    fi

    echo ""
    check_os
    install_deps
    sync_repo
    configure_shortcuts_and_panel

    # Fresh interactive install deploys 3X-UI immediately using upfront choices
    if [[ "${is_installed}" -eq 0 && -n "${CFG_PORT}" ]]; then
        echo ""
        bash "${INSTALL_DIR}/core/setup_xui.sh" install \
            "${CFG_PORT}" "${CFG_USER}" "${CFG_PASS}" "${CFG_PATH}" "${CFG_DOMAIN}" \
            "${CFG_INBOUNDS}" "${CFG_REALITY_COUNT}" "${CFG_REALITY_PORT}" "${CFG_REALITY_SNIS}" \
            "${CFG_PREFIX}" "${CFG_COUNT}" "${CFG_GB}" "${CFG_DAYS}" || true
    fi

    echo -e "\n${GREEN}[✔]${NC} BlueFalcon Xray Server ($(get_local_version)) ready! Use '${CYAN}bf-xray${NC}' anytime."
    sleep 1
    launch_cli
}

main "$@"
