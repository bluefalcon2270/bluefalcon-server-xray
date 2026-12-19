# 🦅 BlueFalcon Xray Server

![Version](https://img.shields.io/badge/Version-v1.17-007AFF?style=flat-square)
![Platform](https://img.shields.io/badge/Platform-Ubuntu%20%7C%20Debian-orange?style=flat-square)
![Engine](https://img.shields.io/badge/Engine-3X--UI%20(MHSanaei)-34A853?style=flat-square)
[![Part of BlueFalcon Server Suite](https://img.shields.io/badge/Part%20of-BlueFalcon%20Server%20Suite-1A2B4C?style=flat-square)](https://github.com/bluefalcon2270/bluefalcon-server-suite)
![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)

Standalone **3X-UI (MHSanaei)** Xray Core installer, CLI controller (`bf-xray`), and drop-in Web Panel plugin for **BlueFalcon Server Suite** — with automatic **VPS GeoIP flag & city naming** (`🇩🇪 Frankfurt - Google`, `🇱🇻 Riga - Microsoft`), **Multi-SNI VLESS + Reality (Vision)** across **57 live-verified global & regional SNIs**, a zero-install multi-round **Local-ISP Browser SNI Tester**, **Unified Bulk Users**, and **Let's Encrypt Domain SSL**.

---

## ⚡ Quick Install

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/bluefalcon2270/bluefalcon-xray-server/main/install.sh)
```

After installation, manage 3X-UI anytime via:

```bash
bf-xray
```

Or install directly from the **BlueFalcon Web Panel** (`+ Add Module` → **Xray Server**) or **BlueFalcon Server Suite Hub** (`bf`).

---

## ✨ Features

- **Official 3X-UI (MHSanaei) Engine** — Wraps upstream `MHSanaei/3x-ui` cleanly without forking or breaking native `x-ui` commands.
- **Upfront One-Time Configuration** — Configure Port (default `2053`), Username (`admin`), Password (`admin`), Web Base Path (`bluefalcon`), optional Domain SSL, and optional Default Inbounds once before installation begins.
- **Optional Pre-Tuned Default Inbounds** (OFF by default):
  - **Reality (`VLESS + xtls-rprx-vision`)** — TCP `443`, fresh `x25519` + post-quantum `mldsa65` (`pqv`), random `sid` & `spx`, `fp=chrome`, and parallel TLS 1.3 + HTTP/2 latency benchmark across the 10 Sanaei Reality SNI candidates (fallback `www.amazon.com:443`).
  - **Hysteria2 (`hysteria` v2 + Salamander Obfs)** — Random free UDP port (`10000–60000`) verified against WireGuard, OpenVPN & live sockets, `alpn=h3`, using your Let's Encrypt cert or an auto-generated self-signed EC certificate.
  - **Bulk Initial Users** — Creates `User1..User5` (customizable prefix, count, `100 GB` traffic, `30d` expiry) across enabled inbounds with clean `{{INBOUND}}` remark template (`Reality` / `Hysteria2`).
- **Isolated Domain SSL** — Optional Let's Encrypt certificate via `acme.sh` applied strictly to **3X-UI Panel + Hysteria2** (keeps BlueFalcon Panel and sibling modules isolated).
- **Drop-In Web Panel Plugin** — Mounts a native **Xray** tab in BlueFalcon Server Suite Web Panel with live status, WARP-safe Access URL, `Open 3X-UI Panel ↗`, read-only Inbounds table from `/etc/x-ui/x-ui.db`, Port/Path/Credentials/SSL controls, Live SNI Benchmark, and 1-click preset inbound creation.
- **Cross-Tool Port & UFW Protection** — Verifies ports against SSH, BlueFalcon Web Panel, OpenVPN, WireGuard, and active sockets.

---

## 📁 Architecture

- **Install Path:** `/opt/bluefalcon/xray`
- **Global CLI Shortcut:** `/usr/local/bin/bf-xray`
- **Upstream Service & DB:** `x-ui.service`, `/etc/x-ui/x-ui.db`
- **Module Metadata:** `/opt/bluefalcon/xray/data/meta.json`

---

## 📄 License

MIT License — see [LICENSE](LICENSE).
