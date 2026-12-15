# Changelog

All notable changes to **BlueFalcon Server Xray** are documented here.

## [v1.3] - 2026-12-15
### Fixed
- **3X-UI v3.x Bearer API Token Authentication (`core/provision.py`):** Added automatic `XUI_API_TOKEN` reading from `/etc/x-ui/install-result.env` (with `/usr/local/x-ui/x-ui setting -getApiToken` fallback and legacy `/login` fallback for 3X-UI v2.x) using `Authorization: Bearer <token>`, and matched the exact HTTP/HTTPS scheme so auto-provisioning Reality & Hysteria2 inbounds works cleanly on 3X-UI v3.12+.

### Changed
- Simplified **+ Quick Preset Inbound** in the Web Panel (`panel_plugin/templates/xray.html` & `routes.py`) to 1-click provisioning without asking for 3X-UI username/password.

## [v1.2] - 2026-12-15
### Fixed
- Fixed `core/setup_xui.sh` invoking `/usr/bin/x-ui` (the interactive bash wrapper script) instead of the actual Go binary `/usr/local/x-ui/x-ui`, which caused configured Port, Username, Password, Web Base Path, SSL certificates, and optional Default Inbounds to not be applied after 3X-UI installation.
- Stopped `x-ui` cleanly before modifying `/etc/x-ui/x-ui.db` via `/usr/local/x-ui/x-ui setting` / `cert`, passed normalized `/<path>/` to `-webBasePath`, exposed command output, and verified the written port & path before starting `x-ui`.

## [v1.1] - 2026-12-15
### Added
- Standalone `BlueFalcon Server Xray` module (`/opt/bluefalcon/xray`, shortcut `bf-xray`) wrapping official upstream **3X-UI (MHSanaei)**.
- Upfront one-time configuration in `install.sh` (Port `2053`, Username `admin`, Password `admin`, Base Path `bluefalcon`, optional Domain SSL, and optional Default Inbounds toggle OFF by default).
- Parallel TLS 1.3 + HTTP/2 latency benchmark (`core/sni_probe.py`) across the 10 Sanaei Reality SNI candidates with `www.amazon.com:443` fallback.
- Local 3X-UI API provisioner (`core/provision.py`) for pre-tuned **Reality** (`VLESS + xtls-rprx-vision`, `x25519` + `mldsa65`, TCP `443`) and **Hysteria2** (native `hysteria` v2 + Salamander obfs, random free UDP port), bulk initial users (`User1..User5`, `100 GB`, `30d`), and `{{INBOUND}}` remark template.
- Cross-tool TCP/UDP port-conflict checker & free port selector (`core/ports.py`) and read-only `/etc/x-ui/x-ui.db` inspector (`core/xui_db.py`).
- Interactive CLI (`bf-xray`) and drop-in BlueFalcon Web Panel plugin (`panel_plugin/`) with live Inbounds overview, SNI benchmark, Settings/SSL controls, and `Open 3X-UI Panel ↗` launcher.
- Automated unit & Web Panel integration test suite (`tests/test_xray_plugin.py`).

## [v1.0] - 2026-12-15
### Added
- Initial repository bootstrap for BlueFalcon Server Xray.
