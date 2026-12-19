# Changelog

All notable changes to **BlueFalcon Xray Server** are documented here.

## [v1.17] - 2026-12-19
### Changed
- **Unified Server Suite Compatibility:** Updated Web Panel DB port-conflict lookup (`install.sh`) and test imports to use the unified **BlueFalcon Server Suite v10.0** (`/opt/bluefalcon/suite`, with `/opt/bluefalcon/panel` fallback).

## [v1.16] - 2026-12-18
### Added
- **Smart Multi-Port & Multi-SNI Provisioning (`core/provision.py`, `panel_plugin/routes.py`, `panel_plugin/templates/xray.html`):** Added `parse_reality_ports()` and enhanced `_parse_custom_snis()` to accept comma, space, semicolon, pipe, or newline separators, strip accidental `http(s)://` prefixes and trailing paths, deduplicate entries, assign ports in order (falling back to random free ports for remaining or busy slots while avoiding the 3X-UI panel port), and auto-fill remaining SNIs from the scan pool when fewer SNIs than `Reality Count` are provided.
- **Unit Tests (`tests/test_xray_plugin.py`):** Added `test_smart_reality_ports_and_snis_parsers`.

## [v1.15] - 2026-12-17
### Changed
- **Local Workspace Layout:** Updated `.agents/AGENTS.md` and `tests/test_xray_plugin.py` sibling `Panel` path to match `d:\Dev\Github\BlueFalcon\10- Server Suite\`.

## [v1.14] - 2026-12-17
### Changed
- **Right-Aligned `ⓘ` Info Icon (`panel_plugin/templates/xray.html`):** Moved the desktop hero details `ⓘ` icon to the right side of the info chips (`lg:order-last`) for suite-wide consistency.
- **Project Rename:** Renamed project display name, repository slug, and links to **BlueFalcon Xray Server** (`bluefalcon-xray-server`).

## [v1.13] - 2026-12-17
### Changed
- **Consistent `Users` Terminology (`panel_plugin/templates/xray.html`):** Updated the top hero chip and info tooltips from `Clients` to `Users` to match OpenVPN, WireGuard, AmneziaWG, and BlueFalcon Server Panel.

## [v1.12] - 2026-12-17
### Changed
- **Unified Apple Liquid Glass Hero & Panel Access Cards (`panel_plugin/templates/xray.html`):** Replaced the legacy blue gradient box with the suite-wide clean hierarchy: Top Hero Card (`Port`, `Base Path`, `Inbounds`, `Clients` + `ⓘ` Engine/SSL Details popover → living green/red `Running`/`Stopped` hover-morphing toggle button + `⚙` Settings popup with `Update 3X-UI` and Danger Zone `Remove 3X-UI`), followed by a dedicated **3X-UI Panel** access card (`Access URL`, `Copy URL`, `Open 3X-UI Panel ↗`).
- **Redesigned SNI Tester Modal & Inline Test Trigger (`panel_plugin/templates/xray.html`):** Updated the installer view to match the new compact `SNI Tester` modal (Region & Accuracy dropdowns, living stoppable `Run Test` button, interactive per-SNI checkboxes with `Select Top`, `Clear`, and `Apply Selected (N)`) and placed the `Test SNI` button inside the Reality SNIs input box; routed status alerts through `window.bfToast`.

## [v1.11] - 2026-12-17
### Added
- **Hide/Show Password Eye Icon (`panel_plugin/templates/xray.html`):** Enabled the panel-wide inside-box hide/show password eye toggle on the 3X-UI password input.

## [v1.10] - 2026-12-17
### Changed
- **Short Header Title (`panel_plugin/templates/xray.html`):** Shortened panel header title from `Xray (3X-UI)` to `Xray` for consistency across the suite.

## [v1.9] - 2026-12-16
### Added
- **AmneziaWG UDP Port-Conflict Guard (`core/ports.py`):** Checks `/opt/bluefalcon/amneziawg/data/amneziawg.db` so UDP port checks never collide with BlueFalcon AmneziaWG Server.

## [v1.8] - 2026-12-16
### Added
- **Automatic VPS GeoIP Flag & City Remarks (`core/geoip.py`, `core/provision.py`):** Auto-detects the VPS public IP country and city (3-provider zero-key fallback: `ipwho.is` → `ipapi.co` → `ip-api.com`) and names every Reality inbound cleanly as `Flag City - Brand` (e.g., `🇱🇻 Riga - Google`, `🇩🇪 Frankfurt - Amazon`, `🇫🇮 Helsinki - Microsoft`).
- **57 Live-Verified Global & Regional Reality SNIs (`core/sni_probe.py`):** Expanded from 10 to **57 live-verified TLS 1.3 + HTTP/2 (`h2`) SNIs** across Global Anycast giants (Microsoft, Google, Amazon, Apple, Oracle, IBM, Nvidia, Samsung, Sony, Cloudflare, etc.) and top VPN hub countries (Germany, Finland, France, Netherlands, USA, UK, Switzerland, Sweden, Japan, Singapore, Taiwan), prioritizing the VPS's local country + diverse global networks during auto-scanning with exact on-wire ML-DSA-65 `>= 3500 B` handling.
- **Multi-Round Accurate Local-ISP Browser SNI Tester (`tools/sni-tester.html`, `panel_plugin/templates/xray.html`):** Upgraded to 57 verified SNIs with region filter pills, selectable `3x` / `5x` / `7x` measured rounds (+1 warmup, 6-way controlled concurrency), live progress bar, median ping + jitter + pass rate (`5/5`), and provider-diverse Top-N selection.

## [v1.7] - 2026-12-16
### Changed
- **Multi-SNI Reality Default Inbounds (`core/provision.py`, `core/sni_probe.py`, `core/setup_xui.sh`, `install.sh`):** Replaced default Hysteria2 provisioning with **Multi-SNI Reality** (default **`5`** diverse top SNIs, customizable `1–10` or custom CSV list): Inbound #1 binds TCP `443` and Inbounds #2..#N bind random free high TCP ports (`10000–60000`), automatically named with clean short brand names (`Google`, `Amazon`, `AWS`, `Microsoft`, `Nvidia`, `Samsung`, `Sony`, etc.), per-target ML-DSA-65 `>= 3500 B` safety guard, and all attached to unified clients (`User1..User5`, `100 GB`, `30d`, `xtls-rprx-vision`).

### Added
- **Zero-Install Local-ISP Browser SNI Tester (`tools/sni-tester.html` & `panel_plugin/templates/xray.html`):** Probes SNIs directly from the user's phone or PC browser over their local ISP (2 passes per SNI) and applies the fastest unblocked local SNIs with one click.

## [v1.6] - 2026-12-15
### Changed
- **Pinned Tested Upstream Release (`core/setup_xui.sh`):** Fresh installations now pin the verified `MHSanaei/3x-ui` release (`v3.12.0`, overridable via `BF_XUI_VERSION`) so initial deployment and template provisioning stay 100% predictable; **Update 3X-UI** continues to upgrade to upstream latest on demand.
- **Ultra-Clean Panel Launcher Tab (`panel_plugin/templates/xray.html` & `routes.py`):** Simplified the installed `Xray` tab in BlueFalcon Web Panel to a single clean **Status & Launcher Card** (Running/Stopped, Xray version, SSL badge, Port, Base Path, Inbounds & Clients counts, Access URL with Copy button, `Open 3X-UI Panel ↗`, `Start / Stop 3X-UI`, `Update 3X-UI`, `Remove 3X-UI`), leaving day-to-day Xray management to 3X-UI itself and SSH recovery to `bf-xray`.

### Added
- Added unique `client_count` summary reading from 3X-UI v3's `clients` table (`core/xui_db.py`).

## [v1.5] - 2026-12-15
### Fixed
- **3X-UI v3.12 Exact Schema Alignment (`core/xui_db.py`, `core/provision.py`):** Fixed remark template setting key to `remarkTemplate = {{INBOUND}}` (v3.12 renamed `remarkModel` to `remarkTemplate`), fixed `tgId: 0` (`int64`) in `model.Client` unified client payloads, and switched bulk creation to atomic `POST /panel/api/clients/bulkCreate` (with per-client `/panel/api/clients/add` fallback).

### Added
- **3X-UI Native Reality SNI Scanner + ML-DSA-65 Cert-Size Check:** Calls `POST /panel/api/server/scanRealityTargets` (showing TLS version, ALPN, `X25519MLKEM768` curve, certificate chain bytes, and latency in both CLI logs and Web Panel **Benchmark Reality SNIs**) and automatically selects the lowest-latency feasible target with `certChainBytes >= 3500` so post-quantum ML-DSA-65 (`pqv`) works reliably on every VPS.
- **Full Domain + SSL Mode:** Applies Let's Encrypt certificates to both 3X-UI Panel (`web*`) and Subscription Server (`sub*`), configures verified TLS (`allowInsecure: false`, `serverName`) on Hysteria2, and adds a **VLESS-TLS** (WS+TLS) inbound preset attached to the same unified clients.

## [v1.4] - 2026-12-15
### Changed
- **Unified Multi-Inbound Clients (`core/provision.py`):** Instead of creating duplicate `User1` + `User1_hy2` entries, creates **one** unified set of clients (`User1..UserN`) via 3X-UI v3's `POST /panel/api/clients/add` with `inboundIds` attaching each client to **both** `Reality` and `Hysteria2` under a single shared `100 GB` / `30d` quota (`xtls-rprx-vision`).
- **Accurate v3 Client Counts (`core/xui_db.py`):** Reads `client_inbounds` join counts when present so the Xray tab's **Clients** column reflects unified attached clients accurately.

### Added
- Added a 1-click **+ Create Both (Reality + Hysteria2) with Unified Users** button inside **+ Quick Preset Inbound** (`panel_plugin/templates/xray.html` & `routes.py`).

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
- Standalone `BlueFalcon Xray Server` module (`/opt/bluefalcon/xray`, shortcut `bf-xray`) wrapping official upstream **3X-UI (MHSanaei)**.
- Upfront one-time configuration in `install.sh` (Port `2053`, Username `admin`, Password `admin`, Base Path `bluefalcon`, optional Domain SSL, and optional Default Inbounds toggle OFF by default).
- Parallel TLS 1.3 + HTTP/2 latency benchmark (`core/sni_probe.py`) across the 10 Sanaei Reality SNI candidates with `www.amazon.com:443` fallback.
- Local 3X-UI API provisioner (`core/provision.py`) for pre-tuned **Reality** (`VLESS + xtls-rprx-vision`, `x25519` + `mldsa65`, TCP `443`) and **Hysteria2** (native `hysteria` v2 + Salamander obfs, random free UDP port), bulk initial users (`User1..User5`, `100 GB`, `30d`), and `{{INBOUND}}` remark template.
- Cross-tool TCP/UDP port-conflict checker & free port selector (`core/ports.py`) and read-only `/etc/x-ui/x-ui.db` inspector (`core/xui_db.py`).
- Interactive CLI (`bf-xray`) and drop-in BlueFalcon Web Panel plugin (`panel_plugin/`) with live Inbounds overview, SNI benchmark, Settings/SSL controls, and `Open 3X-UI Panel ↗` launcher.
- Automated unit & Web Panel integration test suite (`tests/test_xray_plugin.py`).

## [v1.0] - 2026-12-15
### Added
- Initial repository bootstrap for BlueFalcon Xray Server.
