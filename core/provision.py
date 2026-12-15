"""Auto-provision Reality (VLESS+Vision) & Hysteria2 (+Salamander) inbounds via 3X-UI's local API."""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import os
import re
import secrets
import shutil
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from .ports import check_port_conflict, pick_random_free_tcp_port, pick_random_free_udp_port
from .sni_probe import FALLBACK_SNI, pick_best_sni
from .xui_db import DEFAULT_XUI_DB, apply_remark_model_inbound_only, read_xui_settings

MODULE_DIR = Path(__file__).resolve().parent.parent
SELF_CERT_DIR = MODULE_DIR / "certs"
INSTALL_RESULT_ENV = Path("/etc/x-ui/install-result.env")
XUI_BIN = Path("/usr/local/x-ui/x-ui")


def read_xui_api_token(env_path: Path = INSTALL_RESULT_ENV) -> str:
    """Read `XUI_API_TOKEN` from 3X-UI's install-result.env, or mint one via `/usr/local/x-ui/x-ui setting -getApiToken`."""
    if env_path.is_file():
        try:
            for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip().removeprefix("export ").strip()
                if k in {"XUI_API_TOKEN", "API_TOKEN"}:
                    tok = v.strip().strip('"').strip("'")
                    if tok:
                        return tok
        except OSError:
            pass

    if XUI_BIN.is_file():
        try:
            res = subprocess.run(
                [str(XUI_BIN), "setting", "-getApiToken"],
                capture_output=True,
                text=True,
                timeout=8,
                check=False,
            )
            for line in (res.stdout or "").splitlines():
                m = re.search(r"(?:token|api\s*token)\s*[:=]\s*([A-Za-z0-9_\-\.]{16,})", line, re.IGNORECASE)
                if m:
                    return m.group(1).strip()
            for line in reversed((res.stdout or "").splitlines()):
                cand = line.strip()
                if re.fullmatch(r"[A-Za-z0-9_\-]{24,128}", cand):
                    return cand
        except Exception:  # noqa: BLE001
            pass

    return ""


def _find_xray_binary() -> str | None:
    bin_dir = Path("/usr/local/x-ui/bin")
    if bin_dir.is_dir():
        for cand in sorted(bin_dir.glob("xray-linux-*")):
            if os.access(cand, os.X_OK):
                return str(cand)
    return shutil.which("xray")


def _generate_reality_keys() -> dict[str, str]:
    """Generate fresh x25519 (and optional post-quantum mldsa65) keys via installed Xray binary."""
    xray_bin = _find_xray_binary()
    priv = ""
    pub = ""
    pq_seed = ""
    pq_verify = ""

    if xray_bin:
        try:
            res = subprocess.run(
                [xray_bin, "x25519"], capture_output=True, text=True, timeout=5, check=False
            )
            for line in (res.stdout or "").splitlines():
                low = line.lower()
                if "private" in low and ":" in line:
                    priv = line.split(":", 1)[1].strip()
                elif ("public" in low or "password" in low) and ":" in line:
                    pub = line.split(":", 1)[1].strip()
        except Exception:  # noqa: BLE001
            pass

        try:
            res_pq = subprocess.run(
                [xray_bin, "mldsa65"], capture_output=True, text=True, timeout=5, check=False
            )
            if res_pq.returncode == 0:
                for line in (res_pq.stdout or "").splitlines():
                    low = line.lower()
                    if "seed" in low and ":" in line:
                        pq_seed = line.split(":", 1)[1].strip()
                    elif "verify" in low and ":" in line:
                        pq_verify = line.split(":", 1)[1].strip()
        except Exception:  # noqa: BLE001
            pass

    return {
        "private_key": priv,
        "public_key": pub,
        "mldsa65_seed": pq_seed,
        "mldsa65_verify": pq_verify,
        "short_id": secrets.token_hex(4),
        "spider_x": "/" + secrets.token_hex(8),
    }


def _ensure_hysteria_certs(xui_settings: dict[str, Any]) -> tuple[str, str]:
    """Use 3X-UI's Let's Encrypt cert if configured; otherwise generate a clean self-signed TLS cert."""
    cert = xui_settings.get("cert_file") or ""
    key = xui_settings.get("key_file") or ""
    if cert and key and Path(cert).is_file() and Path(key).is_file():
        return cert, key

    SELF_CERT_DIR.mkdir(parents=True, exist_ok=True)
    self_crt = SELF_CERT_DIR / "hysteria-selfsigned.crt"
    self_key = SELF_CERT_DIR / "hysteria-selfsigned.key"
    if not (self_crt.is_file() and self_key.is_file()):
        subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "ec",
                "-pkeyopt",
                "ec_paramgen_curve:prime256v1",
                "-keyout",
                str(self_key),
                "-out",
                str(self_crt),
                "-days",
                "3650",
                "-nodes",
                "-subj",
                "/CN=bing.com",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        try:
            os.chmod(self_key, 0o600)
        except OSError:
            pass
    return str(self_crt), str(self_key)


def _build_clients_list(
    protocol: str,
    prefix: str,
    count: int,
    traffic_gb: int,
    exp_days: int,
    tag_suffix: str,
) -> list[dict[str, Any]]:
    now_ms = int(time.time() * 1000)
    expiry_ms = now_ms + (exp_days * 86400 * 1000) if exp_days > 0 else 0
    total_bytes = traffic_gb * 1024 * 1024 * 1024 if traffic_gb > 0 else 0
    clients: list[dict[str, Any]] = []
    for i in range(1, max(1, count) + 1):
        # 3X-UI requires client emails to be unique across all inbounds
        email = f"{prefix}{i}" if tag_suffix == "" else f"{prefix}{i}_{tag_suffix}"
        if protocol == "vless":
            clients.append(
                {
                    "id": str(uuid.uuid4()),
                    "flow": "xtls-rprx-vision",
                    "email": email,
                    "limitIp": 0,
                    "totalGB": total_bytes,
                    "expiryTime": expiry_ms,
                    "enable": True,
                    "tgId": "",
                    "subId": secrets.token_hex(8),
                    "comment": "",
                    "reset": 0,
                }
            )
        else:
            clients.append(
                {
                    "auth": secrets.token_hex(8),
                    "email": email,
                    "limitIp": 0,
                    "totalGB": total_bytes,
                    "expiryTime": expiry_ms,
                    "enable": True,
                    "tgId": "",
                    "subId": secrets.token_hex(8),
                    "comment": "",
                    "reset": 0,
                }
            )
    return clients


def build_unified_client_payload(
    email: str,
    inbound_ids: list[int],
    traffic_gb: int = 100,
    exp_days: int = 30,
) -> dict[str, Any]:
    """Build a 3X-UI v3.12 unified client payload (`model.Client` + `inboundIds`) with exact Go types."""
    now_ms = int(time.time() * 1000)
    expiry_ms = now_ms + (exp_days * 86400 * 1000) if exp_days > 0 else 0
    total_bytes = traffic_gb * 1024 * 1024 * 1024 if traffic_gb > 0 else 0
    client_uuid = str(uuid.uuid4())
    auth_secret = secrets.token_hex(8)
    return {
        "client": {
            "id": client_uuid,
            "security": "",
            "password": auth_secret,
            "auth": auth_secret,
            "flow": "xtls-rprx-vision",
            "email": email,
            "limitIp": 0,
            "totalGB": total_bytes,
            "expiryTime": expiry_ms,
            "enable": True,
            "tgId": 0,
            "subId": secrets.token_hex(8),
            "comment": "",
            "reset": 0,
        },
        "inboundIds": [int(i) for i in inbound_ids],
    }


def select_best_reality_candidate(
    results: list[dict[str, Any]],
    require_mldsa65: bool = True,
) -> tuple[str, list[str]]:
    """Pick the best Reality target from 3X-UI `scanRealityTargets` results.

    Xray-core ML-DSA-65 REALITY requires `certChainBytes >= 3500`. Prefers
    feasible + certChainBytes >= 3500 + X25519MLKEM768 + lowest latencyMs.
    """
    feasible = [r for r in results if r.get("feasible")]
    if not feasible:
        return FALLBACK_SNI, [FALLBACK_SNI.split(":")[0]]

    pool = feasible
    if require_mldsa65:
        pq_ready = [r for r in feasible if int(r.get("certChainBytes") or 0) >= 3500]
        if pq_ready:
            pool = pq_ready

    def _rank(r: dict[str, Any]) -> tuple[int, int]:
        curve = str(r.get("curveID") or "")
        pq_curve_rank = 0 if "MLKEM" in curve.upper() else 1
        lat = int(r.get("latencyMs") if r.get("latencyMs") is not None else 999999)
        return (pq_curve_rank, lat)

    pool.sort(key=_rank)
    winner = pool[0]
    target = str(winner.get("target") or FALLBACK_SNI)
    host = str(winner.get("host") or target.split(":")[0]).strip()
    snames = [s for s in (winner.get("serverNames") or []) if isinstance(s, str) and s.strip()]
    if host and host not in snames:
        snames = [host] + snames
    if not snames:
        snames = [target.split(":")[0]]
    return target, snames[:2]


def scan_reality_via_xui(
    opener: urllib.request.OpenerDirector,
    root: str,
    extra_headers: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Invoke 3X-UI v3.12's native `POST /panel/api/server/scanRealityTargets` scanner."""
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
    }
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(
        f"{root}/panel/api/server/scanRealityTargets",
        data=b"targets=",
        headers=headers,
        method="POST",
    )
    try:
        with opener.open(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            if data.get("success") and isinstance(data.get("obj"), list):
                return data["obj"]
    except Exception:  # noqa: BLE001
        pass
    return []


def build_reality_inbound_payload(
    port: int,
    sni_target: str,
    keys: dict[str, str],
    prefix: str = "User",
    count: int = 5,
    traffic_gb: int = 100,
    exp_days: int = 30,
    embed_clients: bool = False,
    server_names: list[str] | None = None,
) -> dict[str, Any]:
    sni_host = sni_target.split(":")[0].strip() or "www.amazon.com"
    dest = sni_target if ":" in sni_target else f"{sni_host}:443"
    snames = server_names if server_names else [sni_host]
    clients = _build_clients_list("vless", prefix, count, traffic_gb, exp_days, "") if embed_clients else []

    reality_settings: dict[str, Any] = {
        "show": False,
        "xver": 0,
        "dest": dest,
        "target": dest,
        "serverNames": snames,
        "privateKey": keys["private_key"],
        "minClientVer": "",
        "maxClientVer": "",
        "maxTimediff": 0,
        "shortIds": [keys["short_id"]],
        "settings": {
            "publicKey": keys["public_key"],
            "fingerprint": "chrome",
            "serverName": "",
            "spiderX": keys["spider_x"],
        },
    }
    if keys.get("mldsa65_seed") and keys.get("mldsa65_verify"):
        reality_settings["mldsa65Seed"] = keys["mldsa65_seed"]
        reality_settings["settings"]["mldsa65Verify"] = keys["mldsa65_verify"]

    return {
        "up": 0,
        "down": 0,
        "total": 0,
        "remark": "Reality",
        "enable": True,
        "expiryTime": 0,
        "listen": "",
        "port": int(port),
        "protocol": "vless",
        "settings": json.dumps(
            {
                "clients": clients,
                "decryption": "none",
                "fallbacks": [],
            }
        ),
        "streamSettings": json.dumps(
            {
                "network": "tcp",
                "security": "reality",
                "externalProxy": [],
                "realitySettings": reality_settings,
                "tcpSettings": {
                    "acceptProxyProtocol": False,
                    "header": {"type": "none"},
                },
            }
        ),
        "sniffing": json.dumps(
            {
                "enabled": True,
                "destOverride": ["http", "tls", "quic", "fakedns"],
                "metadataOnly": False,
                "routeOnly": False,
            }
        ),
    }


def build_hysteria2_inbound_payload(
    port: int,
    cert_file: str,
    key_file: str,
    prefix: str = "User",
    count: int = 5,
    traffic_gb: int = 100,
    exp_days: int = 30,
    embed_clients: bool = False,
    domain: str = "",
) -> dict[str, Any]:
    clients = _build_clients_list("hysteria", prefix, count, traffic_gb, exp_days, "hy2") if embed_clients else []
    obfs_pw = secrets.token_hex(8)
    has_real_cert = bool(domain and "selfsigned" not in cert_file)
    return {
        "up": 0,
        "down": 0,
        "total": 0,
        "remark": "Hysteria2",
        "enable": True,
        "expiryTime": 0,
        "listen": "",
        "port": int(port),
        "protocol": "hysteria",
        "settings": json.dumps(
            {
                "version": 2,
                "clients": clients,
            }
        ),
        "streamSettings": json.dumps(
            {
                "network": "hysteria",
                "security": "tls",
                "externalProxy": [],
                "tlsSettings": {
                    "serverName": domain if has_real_cert else "",
                    "minVersion": "1.2",
                    "maxVersion": "1.3",
                    "cipherSuites": "",
                    "rejectUnknownSni": False,
                    "verifyPeerCertInNames": [],
                    "disableSystemRoot": False,
                    "enableSessionResumption": False,
                    "certificates": [
                        {
                            "certificateFile": cert_file,
                            "keyFile": key_file,
                            "ocspStapling": 3600,
                            "oneTimeLoading": False,
                            "usage": "encipherment",
                            "buildChain": False,
                        }
                    ],
                    "alpn": ["h3"],
                    "settings": {
                        "allowInsecure": not has_real_cert,
                        "fingerprint": "",
                        "echConfigList": "",
                    },
                },
                "hysteriaSettings": {
                    "version": 2,
                    "udpIdleTimeout": 60,
                },
                "finalmask": {
                    "udp": [
                        {
                            "type": "salamander",
                            "settings": {"password": obfs_pw},
                        }
                    ]
                },
            }
        ),
        "sniffing": json.dumps(
            {
                "enabled": True,
                "destOverride": ["http", "tls", "quic", "fakedns"],
                "metadataOnly": False,
                "routeOnly": False,
            }
        ),
    }


def build_vless_ws_tls_inbound_payload(
    port: int,
    domain: str,
    cert_file: str,
    key_file: str,
    ws_path: str = "",
) -> dict[str, Any]:
    """Build a Domain + Let's Encrypt VLESS + WebSocket + TLS inbound (works direct or behind CDN)."""
    path = ws_path if ws_path.startswith("/") else f"/{ws_path or secrets.token_hex(6)}"
    return {
        "up": 0,
        "down": 0,
        "total": 0,
        "remark": "VLESS-TLS",
        "enable": True,
        "expiryTime": 0,
        "listen": "",
        "port": int(port),
        "protocol": "vless",
        "settings": json.dumps(
            {
                "clients": [],
                "decryption": "none",
                "fallbacks": [],
            }
        ),
        "streamSettings": json.dumps(
            {
                "network": "ws",
                "security": "tls",
                "externalProxy": [],
                "tlsSettings": {
                    "serverName": domain,
                    "minVersion": "1.2",
                    "maxVersion": "1.3",
                    "cipherSuites": "",
                    "rejectUnknownSni": False,
                    "verifyPeerCertInNames": [],
                    "disableSystemRoot": False,
                    "enableSessionResumption": False,
                    "certificates": [
                        {
                            "certificateFile": cert_file,
                            "keyFile": key_file,
                            "ocspStapling": 3600,
                            "oneTimeLoading": False,
                            "usage": "encipherment",
                            "buildChain": False,
                        }
                    ],
                    "alpn": ["h2", "http/1.1"],
                    "settings": {
                        "allowInsecure": False,
                        "fingerprint": "chrome",
                        "echConfigList": "",
                    },
                },
                "wsSettings": {
                    "acceptProxyProtocol": False,
                    "path": path,
                    "host": domain,
                    "headers": {},
                    "heartbeatPeriod": 0,
                },
            }
        ),
        "sniffing": json.dumps(
            {
                "enabled": True,
                "destOverride": ["http", "tls", "quic", "fakedns"],
                "metadataOnly": False,
                "routeOnly": False,
            }
        ),
    }


def _open_xui_session(
    port: int, base_path: str, username: str, password: str, use_https: bool
) -> tuple[urllib.request.OpenerDirector, str, dict[str, str]]:
    cj = http.cookiejar.CookieJar()
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPCookieProcessor(cj),
        urllib.request.HTTPSHandler(context=ctx),
    )

    clean_path = base_path.strip("/")
    prefix_path = f"/{clean_path}" if clean_path else ""
    scheme = "https" if use_https else "http"
    root = f"{scheme}://127.0.0.1:{port}{prefix_path}"
    api_token = read_xui_api_token()

    last_err = ""
    for _ in range(10):
        # 1. Preferred (3X-UI v3.x): Bearer API Token authentication
        if api_token:
            headers = {
                "Authorization": f"Bearer {api_token}",
                "Accept": "application/json",
            }
            try:
                req = urllib.request.Request(
                    f"{root}/panel/api/inbounds/list", headers=headers, method="GET"
                )
                with opener.open(req, timeout=5) as resp:
                    payload = json.loads(resp.read().decode("utf-8", errors="ignore"))
                    if payload.get("success") is True:
                        return opener, root, {"Authorization": f"Bearer {api_token}"}
                    last_err = str(payload.get("msg") or "API token rejected")
            except urllib.error.HTTPError as exc:
                last_err = f"HTTP {exc.code} (Bearer): {exc.read().decode('utf-8', errors='ignore')[:160]}"
            except Exception as exc:  # noqa: BLE001
                last_err = str(exc)

        # 2. Legacy fallback (3X-UI v2.x): session cookie via /login
        if username and password:
            try:
                body = urllib.parse.urlencode(
                    {"username": username, "password": password}
                ).encode("utf-8")
                req = urllib.request.Request(
                    f"{root}/login",
                    data=body,
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
                with opener.open(req, timeout=5) as resp:
                    payload = json.loads(resp.read().decode("utf-8", errors="ignore"))
                    if payload.get("success"):
                        return opener, root, {}
                    last_err = str(payload.get("msg") or "Login rejected")
            except urllib.error.HTTPError as exc:
                last_err = f"HTTP {exc.code} (/login): {exc.read().decode('utf-8', errors='ignore')[:160]}"
            except Exception as exc:  # noqa: BLE001
                last_err = str(exc)

        time.sleep(1.0)
    raise RuntimeError(f"Could not authenticate with local 3X-UI API ({root}): {last_err}")


def _post_add_inbound(
    opener: urllib.request.OpenerDirector,
    root: str,
    payload: dict[str, Any],
    extra_headers: dict[str, str] | None = None,
) -> tuple[bool, str, int | None]:
    body = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(
        f"{root}/panel/api/inbounds/add",
        data=body,
        headers=headers,
    )
    try:
        with opener.open(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            if data.get("success"):
                obj = data.get("obj")
                inb_id = int(obj["id"]) if isinstance(obj, dict) and str(obj.get("id", "")).isdigit() else None
                return True, str(data.get("msg") or "Created"), inb_id
            return False, str(data.get("msg") or "3X-UI rejected inbound"), None
    except urllib.error.HTTPError as exc:
        return False, f"HTTP {exc.code}: {exc.read().decode('utf-8', errors='ignore')}", None
    except Exception as exc:  # noqa: BLE001
        return False, str(exc), None


def _post_bulk_create_clients(
    opener: urllib.request.OpenerDirector,
    root: str,
    payloads: list[dict[str, Any]],
    extra_headers: dict[str, str] | None = None,
) -> tuple[bool, str]:
    """Use 3X-UI v3.12 atomic `POST /panel/api/clients/bulkCreate` to attach all unified clients in one call."""
    body = json.dumps(payloads).encode("utf-8")
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(f"{root}/panel/api/clients/bulkCreate", data=body, headers=headers)
    try:
        with opener.open(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            if data.get("success"):
                return True, str(data.get("msg") or "Created")
            return False, str(data.get("msg") or "bulkCreate rejected")
    except urllib.error.HTTPError as exc:
        return False, f"HTTP {exc.code}: {exc.read().decode('utf-8', errors='ignore')[:180]}"
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


def _post_add_unified_client(
    opener: urllib.request.OpenerDirector,
    root: str,
    payload: dict[str, Any],
    extra_headers: dict[str, str] | None = None,
) -> tuple[bool, str]:
    body = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if extra_headers:
        headers.update(extra_headers)

    last_err = ""
    for path in ("/panel/api/clients/add", "/panel/api/clients"):
        req = urllib.request.Request(f"{root}{path}", data=body, headers=headers)
        try:
            with opener.open(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
                if data.get("success"):
                    return True, str(data.get("msg") or "Created")
                last_err = str(data.get("msg") or "3X-UI rejected client")
                return False, last_err
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="ignore")[:180]
            last_err = f"HTTP {exc.code}: {err_body}"
            if exc.code == 404:
                continue
            return False, last_err
        except Exception as exc:  # noqa: BLE001
            return False, str(exc)
    return False, last_err or "Unified client endpoint unavailable"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Provision default 3X-UI Reality & Hysteria2 inbounds.")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", default="admin")
    parser.add_argument("--reality", action="store_true")
    parser.add_argument("--reality-port", type=int, default=443)
    parser.add_argument("--reality-sni", default="auto")
    parser.add_argument("--hysteria2", action="store_true")
    parser.add_argument("--hy2-port", default="random")
    parser.add_argument("--vless-tls", action="store_true")
    parser.add_argument("--vless-tls-port", default="random")
    parser.add_argument("--domain", default="")
    parser.add_argument("--prefix", default="User")
    parser.add_argument("--count", type=int, default=5)
    parser.add_argument("--traffic-gb", type=int, default=100)
    parser.add_argument("--exp-days", type=int, default=30)
    args = parser.parse_args(argv)

    xui_st = read_xui_settings(DEFAULT_XUI_DB)
    if not xui_st["is_installed"]:
        print("[✖] 3X-UI database not found at /etc/x-ui/x-ui.db.")
        return 1

    # Always apply clean inbound-only remark template (`remarkTemplate = {{INBOUND}}`)
    applied_rm = apply_remark_model_inbound_only(DEFAULT_XUI_DB)
    print(f"[✔] Set 3X-UI remarkTemplate to '{applied_rm}'.")

    if not args.reality and not args.hysteria2 and not args.vless_tls:
        return 0

    domain = (args.domain or xui_st.get("web_domain") or "").strip()
    use_https = bool(xui_st["cert_file"] and xui_st["key_file"] and Path(xui_st["cert_file"]).is_file())
    try:
        opener, root, auth_headers = _open_xui_session(
            xui_st["port"], xui_st["web_base_path"], args.username, args.password, use_https
        )
    except RuntimeError as exc:
        print(f"[✖] {exc}")
        return 1

    created_inbound_ids: list[int] = []
    created_labels: list[str] = []

    if args.reality:
        keys = _generate_reality_keys()
        has_pq = bool(keys.get("mldsa65_seed") and keys.get("mldsa65_verify"))
        sni_target = (args.reality_sni or "auto").strip()
        chosen_snames: list[str] | None = None

        if sni_target.lower() in {"", "auto"}:
            print("[*] Scanning 10 Sanaei Reality SNIs via 3X-UI built-in scanner (TLS 1.3 + h2 + PQ + Cert Size)...")
            xui_scan = scan_reality_via_xui(opener, root, auth_headers)
            if xui_scan:
                for idx, row in enumerate(xui_scan, 1):
                    st = "OK" if row.get("feasible") else "NO"
                    curve = str(row.get("curveID") or "-")
                    cbytes = int(row.get("certChainBytes") or 0)
                    lat = row.get("latencyMs")
                    lat_s = f"{lat} ms" if lat is not None else "timeout"
                    print(f"    {idx:2d}. [{st}] {str(row.get('target') or ''):<24} TLS {row.get('tlsVersion') or '-':<3} {str(row.get('alpn') or '-'):<4} {curve:<15} {cbytes:>5} B  {lat_s}")
                sni_target, chosen_snames = select_best_reality_candidate(xui_scan, require_mldsa65=has_pq)
                print(f"[✔] Selected best ML-DSA-65 ready SNI: {sni_target} (serverNames={chosen_snames})")
            else:
                print("[*] Falling back to parallel TLS 1.3 + h2 latency probe...")
                sni_target, _ = pick_best_sni()
                print(f"[✔] Selected fastest feasible SNI: {sni_target}")
        elif ":" not in sni_target:
            sni_target = f"{sni_target}:443"

        r_port = args.reality_port
        if check_port_conflict("tcp", r_port) is not None:
            print(f"[!] TCP port {r_port} is busy — picking a free high TCP port for Reality.")
            r_port = pick_random_free_tcp_port()

        if not keys["private_key"] or not keys["public_key"]:
            print("[✖] Could not generate x25519 keys from Xray binary.")
        else:
            payload = build_reality_inbound_payload(
                port=r_port,
                sni_target=sni_target,
                keys=keys,
                prefix=args.prefix,
                count=args.count,
                traffic_gb=args.traffic_gb,
                exp_days=args.exp_days,
                embed_clients=False,
                server_names=chosen_snames,
            )
            ok, msg, inb_id = _post_add_inbound(opener, root, payload, auth_headers)
            if ok:
                print(f"[✔] Created inbound 'Reality' (VLESS+Vision, TCP :{r_port}, SNI {sni_target}).")
                if inb_id is not None:
                    created_inbound_ids.append(inb_id)
                    created_labels.append("Reality")
                if shutil.which("ufw"):
                    subprocess.run(["ufw", "allow", f"{r_port}/tcp"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            else:
                print(f"[✖] Failed to create Reality inbound: {msg}")

    if args.hysteria2:
        hy_raw = str(args.hy2_port or "random").strip().lower()
        if hy_raw in {"", "random", "auto", "0"}:
            hy_port = pick_random_free_udp_port()
        else:
            hy_port = int(hy_raw) if hy_raw.isdigit() else pick_random_free_udp_port()
            if check_port_conflict("udp", hy_port) is not None:
                print(f"[!] UDP port {hy_port} is busy — choosing a random free UDP port.")
                hy_port = pick_random_free_udp_port()

        cert_file, key_file = _ensure_hysteria_certs(xui_st)
        payload = build_hysteria2_inbound_payload(
            port=hy_port,
            cert_file=cert_file,
            key_file=key_file,
            prefix=args.prefix,
            count=args.count,
            traffic_gb=args.traffic_gb,
            exp_days=args.exp_days,
            embed_clients=False,
            domain=domain,
        )
        ok, msg, inb_id = _post_add_inbound(opener, root, payload, auth_headers)
        if ok:
            tls_note = f"Let's Encrypt ({domain})" if (domain and "selfsigned" not in cert_file) else "self-signed TLS"
            print(f"[✔] Created inbound 'Hysteria2' (UDP :{hy_port}, Salamander obfs, {tls_note}).")
            if inb_id is not None:
                created_inbound_ids.append(inb_id)
                created_labels.append("Hysteria2")
            if shutil.which("ufw"):
                subprocess.run(["ufw", "allow", f"{hy_port}/udp"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        else:
            print(f"[✖] Failed to create Hysteria2 inbound: {msg}")

    if args.vless_tls:
        if not (domain and use_https):
            print("[!] Skipping VLESS-TLS inbound: requires a configured Domain with Let's Encrypt SSL.")
        else:
            vt_raw = str(args.vless_tls_port or "random").strip().lower()
            if vt_raw in {"", "random", "auto", "0"}:
                vt_port = pick_random_free_tcp_port()
            else:
                vt_port = int(vt_raw) if vt_raw.isdigit() else pick_random_free_tcp_port()
                if check_port_conflict("tcp", vt_port) is not None:
                    print(f"[!] TCP port {vt_port} is busy — picking a random free TCP port for VLESS-TLS.")
                    vt_port = pick_random_free_tcp_port()
            payload = build_vless_ws_tls_inbound_payload(
                port=vt_port,
                domain=domain,
                cert_file=xui_st["cert_file"],
                key_file=xui_st["key_file"],
            )
            ok, msg, inb_id = _post_add_inbound(opener, root, payload, auth_headers)
            if ok:
                print(f"[✔] Created inbound 'VLESS-TLS' (WS+TLS, TCP :{vt_port}, Domain {domain}).")
                if inb_id is not None:
                    created_inbound_ids.append(inb_id)
                    created_labels.append("VLESS-TLS")
                if shutil.which("ufw"):
                    subprocess.run(["ufw", "allow", f"{vt_port}/tcp"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            else:
                print(f"[✖] Failed to create VLESS-TLS inbound: {msg}")

    # Create ONE unified set of clients attached to all newly created inbounds via atomic bulkCreate
    if created_inbound_ids and args.count > 0:
        attached_str = " + ".join(created_labels)
        print(f"[*] Creating {args.count} unified client(s) ({args.prefix}1..{args.prefix}{args.count}) attached to [{attached_str}]...")
        payloads = [
            build_unified_client_payload(
                email=f"{args.prefix}{idx}",
                inbound_ids=created_inbound_ids,
                traffic_gb=args.traffic_gb,
                exp_days=args.exp_days,
            )
            for idx in range(1, max(1, args.count) + 1)
        ]
        gb_txt = f"{args.traffic_gb} GB" if args.traffic_gb > 0 else "Unlimited"
        d_txt = f"{args.exp_days}d" if args.exp_days > 0 else "Unlimited"

        b_ok, b_msg = _post_bulk_create_clients(opener, root, payloads, auth_headers)
        if b_ok:
            print(f"[✔] Created {len(payloads)} unified client(s) attached to [{attached_str}] ({gb_txt}, {d_txt}, xtls-rprx-vision).")
        else:
            print(f"[!] bulkCreate fallback ({b_msg}) — creating clients individually...")
            created_users = 0
            for c_payload in payloads:
                c_ok, c_msg = _post_add_unified_client(opener, root, c_payload, auth_headers)
                if c_ok:
                    created_users += 1
                else:
                    print(f"  [!] Could not create unified client '{c_payload['client']['email']}': {c_msg}")
            if created_users > 0:
                print(f"[✔] Created {created_users} unified client(s) attached to [{attached_str}] ({gb_txt}, {d_txt}, xtls-rprx-vision).")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
