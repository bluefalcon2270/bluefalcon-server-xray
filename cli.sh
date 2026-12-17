#!/usr/bin/env bash
# ==============================================================================
# BlueFalcon Server Xray — Standalone CLI (bf-xray)
# Version: v1.12
# Install Path: /opt/bluefalcon/xray
# Global Shortcut: bf-xray
# ==============================================================================

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
readonly SCRIPT_DIR
readonly INSTALL_DIR="/opt/bluefalcon/xray"
readonly XRAY_VERSION_URL="https://raw.githubusercontent.com/bluefalcon2270/bluefalcon-server-xray/main/VERSION"

if [[ -f "${SCRIPT_DIR}/VERSION" ]]; then
    XRAY_VERSION="$(tr -d '[:space:]' < "${SCRIPT_DIR}/VERSION")"
else
    XRAY_VERSION="v1.12"
fi
readonly XRAY_VERSION

readonly GREEN='\033[0;32m'
readonly RED='\033[0;31m'
readonly YELLOW='\033[1;33m'
readonly BOLD_BLUE='\033[1;34m'
readonly CYAN='\033[0;36m'
readonly DIM='\033[2m'
readonly BOLD='\033[1m'
readonly NC='\033[0m'

# --- TTY Safety & Context-Aware Ctrl+C Handling (Rule 11) ---
IN_ACTION=0
ACTION_CANCELLED=0

has_tty() {
    ( exec 3<>/dev/tty ) 2>/dev/null
}

restore_tty() {
    tput cnorm 2>/dev/null || true
    { stty sane </dev/tty; } 2>/dev/null || true
}

handle_sigint() {
    restore_tty
    if [[ "${IN_ACTION}" -eq 1 ]]; then
        ACTION_CANCELLED=1
        echo ""
    else
        echo -e "\n${YELLOW}[!] Cancelled.${NC}\n"
        exit 130
    fi
}

trap restore_tty EXIT
trap handle_sigint INT
trap 'restore_tty; exit 143' TERM

require_root() {
    if [[ "${EUID}" -ne 0 ]]; then
        echo -e "${RED}[✖] Error: bf-xray requires root privileges. Run with sudo or as root.${NC}"
        exit 1
    fi
}

read_tty() {
    local prompt="$1"
    local __var="$2"
    local input=""
    local rc=0
    ACTION_CANCELLED=0
    if has_tty; then
        read -rp "${prompt}" input </dev/tty || rc=$?
    else
        read -rp "${prompt}" input || rc=$?
    fi
    if [[ "${ACTION_CANCELLED}" -eq 1 || "${rc}" -ge 128 ]]; then
        ACTION_CANCELLED=1
        return 130
    fi
    printf -v "${__var}" '%s' "${input}"
    return 0
}

pause_prompt() {
    restore_tty
    echo ""
    if has_tty; then
        read -n 1 -s -r -p "Press any key to continue..." </dev/tty || true
    else
        read -n 1 -s -r -p "Press any key to continue..." || true
    fi
    echo ""
}

xui_get() {
    local key="$1"
    (cd "${SCRIPT_DIR}" && python3 -m core.xui_db get "${key}" 2>/dev/null) || echo ""
}

is_xui_installed() {
    [[ -f /etc/x-ui/x-ui.db ]]
}

print_status_block() {
    if is_xui_installed; then
        local running port url inb_count st_badge
        running="$(xui_get running)"
        port="$(xui_get port)"
        url="$(xui_get access_url)"
        inb_count="$(xui_get inbound_count)"
        if [[ "${running}" == "True" ]]; then
            st_badge="${GREEN}[Running]${NC}"
        else
            st_badge="${RED}[Stopped]${NC}"
        fi
        echo -e "  Status   : ${st_badge}"
        echo -e "  Engine   : ${BOLD}3X-UI (MHSanaei)${NC}"
        echo -e "  URL      : ${CYAN}${url:-http://127.0.0.1:${port:-2053}/bluefalcon/}${NC}"
        echo -e "  Port     : ${BOLD}${port:-2053}${NC}"
        echo -e "  Inbounds : ${BOLD}${inb_count:-0}${NC}"
    else
        echo -e "  Status   : ${RED}[Not Installed]${NC}"
        echo -e "  Engine   : ${DIM}3X-UI (MHSanaei)${NC}"
    fi
}

menu_change_port_path() {
    if ! is_xui_installed; then
        echo -e "\n${YELLOW}[!] 3X-UI is not installed yet.${NC}"
        pause_prompt
        return 0
    fi
    IN_ACTION=1
    clear
    local cur_port cur_path
    cur_port="$(xui_get port)"
    cur_port="${cur_port:-2053}"
    cur_path="$(xui_get web_base_path | sed 's|^/||;s|/$||')"
    cur_path="${cur_path:-bluefalcon}"

    echo -e "${BOLD_BLUE}==================================================${NC}"
    echo -e "${BOLD_BLUE}           Change 3X-UI Port & Base Path          ${NC}"
    echo -e "${BOLD_BLUE}==================================================${NC}"
    echo ""
    echo -e "  ${DIM}(Press Ctrl+C anytime to cancel)${NC}"
    echo ""

    local new_port="" port_err=""
    while true; do
        read_tty "Enter New Port (Current: ${cur_port}): " new_port || { IN_ACTION=0; return 0; }
        new_port="${new_port:-${cur_port}}"
        if [[ "${new_port}" =~ ^[0-9]+$ ]] && (( new_port >= 1024 && new_port <= 65535 )); then
            if ! port_err="$(cd "${SCRIPT_DIR}" && python3 -m core.ports check tcp "${new_port}" "${cur_port}" 2>&1)"; then
                echo -e "${RED}[✖] ${port_err} Choose another port.${NC}"
                continue
            fi
            break
        fi
        echo -e "${RED}[✖] Invalid port. Must be between 1024 and 65535.${NC}"
    done

    local new_path=""
    while true; do
        read_tty "Enter Base Path [Current: ${cur_path}]: " new_path || { IN_ACTION=0; return 0; }
        new_path="${new_path:-${cur_path}}"
        new_path="$(printf '%s' "${new_path}" | sed 's|^/||;s|/$||')"
        if [[ "${new_path}" =~ ^[A-Za-z0-9_-]{1,64}$ ]]; then
            break
        fi
        echo -e "${RED}[✖] Use only letters, numbers, '-' or '_' for Base Path.${NC}"
    done

    IN_ACTION=0
    echo ""
    bash "${SCRIPT_DIR}/core/setup_xui.sh" set_port "${new_port}" "${new_path}"
    pause_prompt
}

menu_change_credentials() {
    if ! is_xui_installed; then
        echo -e "\n${YELLOW}[!] 3X-UI is not installed yet.${NC}"
        pause_prompt
        return 0
    fi
    IN_ACTION=1
    clear
    echo -e "${BOLD_BLUE}==================================================${NC}"
    echo -e "${BOLD_BLUE}           Change Username & Password             ${NC}"
    echo -e "${BOLD_BLUE}==================================================${NC}"
    echo ""
    echo -e "  ${DIM}(Press Ctrl+C anytime to cancel)${NC}"
    echo ""

    local u_in="" p_in=""
    read_tty "Enter New Username [default: admin]: " u_in || { IN_ACTION=0; return 0; }
    u_in="${u_in:-admin}"
    read_tty "Enter New Password [default: admin]: " p_in || { IN_ACTION=0; return 0; }
    p_in="${p_in:-admin}"

    IN_ACTION=0
    echo ""
    bash "${SCRIPT_DIR}/core/setup_xui.sh" set_credentials "${u_in}" "${p_in}"
    pause_prompt
}

menu_domain_ssl() {
    if ! is_xui_installed; then
        echo -e "\n${YELLOW}[!] 3X-UI is not installed yet.${NC}"
        pause_prompt
        return 0
    fi
    IN_ACTION=1
    clear
    local cur_dom
    cur_dom="$(xui_get domain)"
    echo -e "${BOLD_BLUE}==================================================${NC}"
    echo -e "${BOLD_BLUE}             Set / Renew Domain SSL               ${NC}"
    echo -e "${BOLD_BLUE}==================================================${NC}"
    echo ""
    echo -e "  Applies Let's Encrypt HTTPS certificate to 3X-UI Panel & Hysteria2."
    [[ -n "${cur_dom}" ]] && echo -e "  Current Domain : ${CYAN}${cur_dom}${NC}"
    echo -e "  ${DIM}(Press Ctrl+C anytime to cancel)${NC}"
    echo ""

    local dom=""
    while true; do
        if [[ -n "${cur_dom}" ]]; then
            read_tty "Enter Domain [default: ${cur_dom}]: " dom || { IN_ACTION=0; return 0; }
            dom="${dom:-${cur_dom}}"
        else
            read_tty "Enter Domain (e.g. xray.example.com): " dom || { IN_ACTION=0; return 0; }
        fi
        dom="$(printf '%s' "${dom}" | tr -d '[:space:]')"
        if [[ "${dom}" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,}$ ]]; then
            break
        fi
        echo -e "${RED}[✖] Invalid domain name.${NC}"
    done

    IN_ACTION=0
    echo ""
    bash "${SCRIPT_DIR}/core/setup_xui.sh" set_ssl "${dom}"
    pause_prompt
}

menu_update_xray() {
    clear
    local latest_ver=""
    latest_ver="$(curl -fsSL --max-time 6 "${XRAY_VERSION_URL}" 2>/dev/null | tr -d '[:space:]' || true)"
    latest_ver="${latest_ver:-${XRAY_VERSION}}"

    echo -e "${BOLD_BLUE}==================================================${NC}"
    echo -e "${BOLD_BLUE}         🦅 BlueFalcon Server Xray (${XRAY_VERSION})         ${NC}"
    echo -e "${BOLD_BLUE}==================================================${NC}"
    echo ""
    echo -e "  Module Version  : ${BOLD}${XRAY_VERSION}${NC} (Latest: ${CYAN}${latest_ver}${NC})"
    echo ""
    echo -e "  ${CYAN}1.${NC} Update BlueFalcon Xray Module (${latest_ver})"
    echo -e "  ${CYAN}2.${NC} Update Upstream 3X-UI (MHSanaei)"
    echo -e "  ${CYAN}0.${NC} Back"
    echo ""

    local sel=""
    read_tty "Select option [0-2]: " sel || return 0
    case "${sel}" in
        1)
            echo ""
            BF_NO_LAUNCH=1 BF_NON_INTERACTIVE=1 bash "${INSTALL_DIR}/install.sh"
            pause_prompt
            if has_tty; then
                exec "${INSTALL_DIR}/cli.sh" </dev/tty
            else
                exec "${INSTALL_DIR}/cli.sh"
            fi
            ;;
        2)
            echo ""
            bash "${SCRIPT_DIR}/core/setup_xui.sh" update_xui
            pause_prompt
            ;;
        0|"") return 0 ;;
    esac
}

show_help() {
    echo "BlueFalcon Server Xray (${XRAY_VERSION})"
    echo ""
    echo "Usage: bf-xray [command]"
    echo ""
    echo "Commands:"
    echo "  (no args)   Open interactive Xray / 3X-UI menu"
    echo "  status      Show 3X-UI status, URL & inbound count"
    echo "  version     Show installed version"
    echo "  help        Show this help message"
}

show_main_menu() {
    clear
    echo -e "${BOLD_BLUE}==================================================${NC}"
    echo -e "${BOLD_BLUE}         🦅 BlueFalcon Server Xray (${XRAY_VERSION})         ${NC}"
    echo -e "${BOLD_BLUE}==================================================${NC}"
    echo ""
    print_status_block
    echo ""
    echo -e "${DIM}--------------------------------------------------${NC}"
    echo ""
    echo -e "  ${CYAN}1.${NC} Start / Stop 3X-UI"
    echo -e "  ${CYAN}2.${NC} Change Panel Port & Path"
    echo -e "  ${CYAN}3.${NC} Change Username & Password"
    echo -e "  ${CYAN}4.${NC} Set / Renew Domain SSL"
    echo -e "  ${CYAN}5.${NC} Open Native 3X-UI Menu (x-ui)"
    echo -e "  ${CYAN}6.${NC} View Service Logs"
    echo -e "  ${CYAN}7.${NC} Update Xray / 3X-UI"
    echo -e "  ${CYAN}8.${NC} Uninstall Server Xray"
    echo -e "  ${CYAN}0.${NC} Exit"
    echo ""
}

main() {
    case "${1:-}" in
        version|-v|--version)
            echo "BlueFalcon Server Xray ${XRAY_VERSION}"
            exit 0
            ;;
        help|-h|--help)
            show_help
            exit 0
            ;;
        status)
            echo ""
            echo -e "${BOLD_BLUE}==================================================${NC}"
            echo -e "${BOLD_BLUE}         🦅 BlueFalcon Server Xray (${XRAY_VERSION})         ${NC}"
            echo -e "${BOLD_BLUE}==================================================${NC}"
            echo ""
            print_status_block
            echo ""
            exit 0
            ;;
        "") ;;
        *)
            echo -e "${RED}[✖] Unknown command: $1${NC}"
            show_help
            exit 1
            ;;
    esac

    require_root

    while true; do
        IN_ACTION=0
        show_main_menu
        local choice=""
        read_tty "Select option [0-8]: " choice || exit 130
        case "${choice}" in
            1)
                echo ""
                bash "${SCRIPT_DIR}/core/setup_xui.sh" toggle
                pause_prompt
                ;;
            2) menu_change_port_path ;;
            3) menu_change_credentials ;;
            4) menu_domain_ssl ;;
            5)
                if command -v x-ui >/dev/null 2>&1; then
                    if has_tty; then
                        x-ui </dev/tty || true
                    else
                        x-ui || true
                    fi
                else
                    echo -e "\n${RED}[✖] x-ui command not found.${NC}"
                    pause_prompt
                fi
                ;;
            6)
                clear
                echo -e "${BOLD_BLUE}==================================================${NC}"
                echo -e "${BOLD_BLUE}                3X-UI Service Logs                ${NC}"
                echo -e "${BOLD_BLUE}==================================================${NC}"
                echo ""
                journalctl -u x-ui -n 40 --no-pager 2>/dev/null || echo "No systemd logs found for x-ui."
                pause_prompt
                ;;
            7) menu_update_xray ;;
            8)
                if [[ -x "${INSTALL_DIR}/uninstall.sh" ]]; then
                    if has_tty; then
                        bash "${INSTALL_DIR}/uninstall.sh" </dev/tty
                    else
                        bash "${INSTALL_DIR}/uninstall.sh"
                    fi
                    [[ ! -d "${INSTALL_DIR}" ]] && exit 0
                else
                    echo -e "${RED}[✖] Uninstaller not found.${NC}"
                    pause_prompt
                fi
                ;;
            0)
                echo -e "\nBye! Run '${CYAN}bf-xray${NC}' anytime.\n"
                exit 0
                ;;
            *)
                echo -e "\n${RED}[✖] Invalid option.${NC}"
                sleep 1
                ;;
        esac
    done
}

main "$@"
