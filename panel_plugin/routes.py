"""Drop-in Flask Blueprint for BlueFalcon Server Xray (3X-UI / MHSanaei)."""

from __future__ import annotations

import importlib
import re
import sys
import types
from pathlib import Path

from flask import Blueprint, Flask, current_app, jsonify, render_template, request

PLUGIN_DIR = Path(__file__).resolve().parent
MODULE_DIR = PLUGIN_DIR.parent
SETUP_SCRIPT = MODULE_DIR / "core" / "setup_xui.sh"

_PATH_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_DOMAIN_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,}$")
_PREFIX_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,20}$")


def _import_isolated_core():
    """Load this module's core/ package under a unique namespace (zero cross-plugin collisions)."""
    pkg_name = "bf_xray_core"
    if pkg_name not in sys.modules:
        pkg = types.ModuleType(pkg_name)
        pkg.__path__ = [str(MODULE_DIR / "core")]  # type: ignore[attr-defined]
        sys.modules[pkg_name] = pkg
    xui_db = importlib.import_module(f"{pkg_name}.xui_db")
    ports = importlib.import_module(f"{pkg_name}.ports")
    sni_probe = importlib.import_module(f"{pkg_name}.sni_probe")
    provision = importlib.import_module(f"{pkg_name}.provision")
    return xui_db, ports, sni_probe, provision


def _format_bytes(num: int | float) -> str:
    val = float(num or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024 or unit == "TB":
            return f"{val:.0f} {unit}" if unit == "B" else f"{val:.2f} {unit}"
        val /= 1024
    return "0 B"


def create_blueprint(app: Flask) -> Blueprint:
    bf_ext = app.extensions["bluefalcon"]
    login_required = bf_ext["login_required"]
    xui_db, ports_mod, sni_probe, provision_mod = _import_isolated_core()

    bp = Blueprint(
        "bf_xray",
        __name__,
        template_folder="templates",
    )

    @bp.app_template_filter("xray_bytes")
    def _xray_bytes_filter(val: int | float) -> str:
        return _format_bytes(val)

    def _db_and_meta_paths() -> tuple[Path, Path, Path]:
        xui_path = Path(app.config.get("BF_XUI_DB_PATH") or xui_db.DEFAULT_XUI_DB)
        meta_path = Path(app.config.get("BF_XRAY_META_PATH") or xui_db.META_FILE)
        modules_root = Path(app.config.get("BF_MODULES_ROOT") or "/opt/bluefalcon")
        return xui_path, meta_path, modules_root

    @bp.route("/")
    @login_required
    def index():
        xui_path, meta_path, _ = _db_and_meta_paths()
        state = xui_db.get_service_state(db_path=xui_path, meta_path=meta_path)
        meta = xui_db.load_meta(meta_path)
        return render_template(
            "xray.html",
            xray=state,
            saved_username=meta.get("username") or "admin",
            sni_candidates=sni_probe.SANAEI_SNI_CANDIDATES,
        )

    @bp.route("/api/status")
    @login_required
    def api_status():
        xui_path, meta_path, _ = _db_and_meta_paths()
        return jsonify(xui_db.get_service_state(db_path=xui_path, meta_path=meta_path))

    @bp.route("/api/sni-probe")
    @login_required
    def api_sni_probe():
        xui_path, meta_path, _ = _db_and_meta_paths()
        st = xui_db.get_service_state(db_path=xui_path, meta_path=meta_path)
        if st.get("running") and st.get("is_installed"):
            try:
                opener, root, auth_headers = provision_mod._open_xui_session(
                    st["port"], st["web_base_path"], "", "", bool(st.get("ssl_enabled"))
                )
                raw = provision_mod.scan_reality_via_xui(opener, root, auth_headers)
                if raw:
                    best, _ = provision_mod.select_best_reality_candidate(raw, require_mldsa65=True)
                    norm = [
                        {
                            "target": r.get("target", ""),
                            "host": r.get("host", ""),
                            "feasible": bool(r.get("feasible")),
                            "tls": f"TLS {r.get('tlsVersion', '')}".strip(),
                            "alpn": r.get("alpn", ""),
                            "curve": r.get("curveID", ""),
                            "cert_bytes": int(r.get("certChainBytes") or 0),
                            "latency_ms": r.get("latencyMs"),
                        }
                        for r in raw
                    ]
                    return jsonify({"ok": True, "source": "3x-ui", "best": best, "results": norm})
            except Exception:  # noqa: BLE001
                pass

        best, results = sni_probe.pick_best_sni(timeout=2.2)
        return jsonify({"ok": True, "source": "python", "best": best, "results": results})

    @bp.route("/api/action", methods=["POST"])
    @login_required
    def api_action():
        payload = request.get_json(silent=True) or request.form
        action = str(payload.get("action") or "").strip().lower()
        xui_path, meta_path, modules_root = _db_and_meta_paths()
        runner = current_app.extensions["bluefalcon"]["runner"]

        if action == "install":
            port_raw = str(payload.get("port") or "2053").strip()
            user = str(payload.get("username") or "admin").strip() or "admin"
            password = str(payload.get("password") or "admin").strip() or "admin"
            base_path = str(payload.get("base_path") or "bluefalcon").strip().strip("/")
            domain = str(payload.get("domain") or "").strip()

            try:
                port = int(port_raw)
                if not (1024 <= port <= 65535):
                    raise ValueError
            except ValueError:
                return jsonify({"ok": False, "error": "3X-UI panel port must be between 1024 and 65535."}), 400

            if not _PATH_RE.match(base_path):
                return jsonify({"ok": False, "error": "Base Path may only contain letters, numbers, '-' and '_'."}), 400

            if domain and not _DOMAIN_RE.match(domain):
                return jsonify({"ok": False, "error": "Invalid domain name."}), 400

            st = xui_db.read_xui_settings(xui_path)
            ign = st["port"] if st["is_installed"] else None
            conflict = ports_mod.check_port_conflict(
                "tcp", port, modules_root=modules_root, xui_db=xui_path, ignore_current_port=ign
            )
            if conflict:
                return jsonify({"ok": False, "error": conflict}), 409

            create_inb = "1" if str(payload.get("create_inbounds") or "").lower() in {"1", "true", "yes", "on"} else "0"
            en_reality = "1" if str(payload.get("enable_reality", "1")).lower() in {"1", "true", "yes", "on"} else "0"
            en_hy2 = "1" if str(payload.get("enable_hy2", "1")).lower() in {"1", "true", "yes", "on"} else "0"

            r_port_raw = str(payload.get("reality_port") or "443").strip()
            try:
                r_port = int(r_port_raw)
                if not (1 <= r_port <= 65535):
                    raise ValueError
            except ValueError:
                r_port = 443
            r_sni = str(payload.get("reality_sni") or "auto").strip() or "auto"

            hy_port_raw = str(payload.get("hy2_port") or "random").strip().lower() or "random"
            if hy_port_raw not in {"random", "auto", "0"}:
                if not (hy_port_raw.isdigit() and 1 <= int(hy_port_raw) <= 65535):
                    return jsonify({"ok": False, "error": "Hysteria2 port must be 'random' or 1–65535."}), 400

            prefix = str(payload.get("prefix") or "User").strip() or "User"
            if not _PREFIX_RE.match(prefix):
                return jsonify({"ok": False, "error": "Invalid user prefix."}), 400
            try:
                count = max(1, min(100, int(payload.get("count") or 5)))
                traffic_gb = max(0, int(payload.get("traffic_gb") if payload.get("traffic_gb") not in (None, "") else 100))
                exp_days = max(0, int(payload.get("exp_days") if payload.get("exp_days") not in (None, "") else 30))
            except ValueError:
                return jsonify({"ok": False, "error": "Invalid numeric client limit values."}), 400

            ok, msg = runner.start_command(
                title=f"Install & Configure 3X-UI (:{port}/{base_path})",
                cmd=[
                    "bash",
                    str(SETUP_SCRIPT),
                    "install",
                    str(port),
                    user,
                    password,
                    base_path,
                    domain,
                    create_inb,
                    en_reality,
                    str(r_port),
                    r_sni,
                    en_hy2,
                    hy_port_raw,
                    prefix,
                    str(count),
                    str(traffic_gb),
                    str(exp_days),
                ],
                reload_panel_on_success=False,
            )
            return jsonify({"ok": ok, "message": msg}), (200 if ok else 409)

        if action == "toggle":
            ok, msg = runner.start_command(
                title="Start / Stop 3X-UI Service",
                cmd=["bash", str(SETUP_SCRIPT), "toggle"],
                reload_panel_on_success=False,
            )
            return jsonify({"ok": ok, "message": msg}), (200 if ok else 409)

        if action == "set_port":
            port_raw = str(payload.get("port") or "").strip()
            base_path = str(payload.get("base_path") or "").strip().strip("/")
            try:
                port = int(port_raw)
                if not (1024 <= port <= 65535):
                    raise ValueError
            except ValueError:
                return jsonify({"ok": False, "error": "Port must be between 1024 and 65535."}), 400
            if base_path and not _PATH_RE.match(base_path):
                return jsonify({"ok": False, "error": "Base Path may only contain letters, numbers, '-' and '_'."}), 400
            st = xui_db.read_xui_settings(xui_path)
            conflict = ports_mod.check_port_conflict(
                "tcp", port, modules_root=modules_root, xui_db=xui_path, ignore_current_port=st["port"]
            )
            if conflict:
                return jsonify({"ok": False, "error": conflict}), 409
            ok, msg = runner.start_command(
                title=f"Update 3X-UI Port (:{port})",
                cmd=["bash", str(SETUP_SCRIPT), "set_port", str(port), base_path],
                reload_panel_on_success=False,
            )
            return jsonify({"ok": ok, "message": msg}), (200 if ok else 409)

        if action == "set_credentials":
            user = str(payload.get("username") or "").strip()
            password = str(payload.get("password") or "").strip()
            if not user or not password:
                return jsonify({"ok": False, "error": "Username and password are required."}), 400
            ok, msg = runner.start_command(
                title=f"Update 3X-UI Credentials ({user})",
                cmd=["bash", str(SETUP_SCRIPT), "set_credentials", user, password],
                reload_panel_on_success=False,
            )
            return jsonify({"ok": ok, "message": msg}), (200 if ok else 409)

        if action == "set_ssl":
            domain = str(payload.get("domain") or "").strip()
            if not domain or not _DOMAIN_RE.match(domain):
                return jsonify({"ok": False, "error": "Enter a valid domain name (e.g. xray.example.com)."}), 400
            ok, msg = runner.start_command(
                title=f"Issue Domain SSL ({domain}) for 3X-UI",
                cmd=["bash", str(SETUP_SCRIPT), "set_ssl", domain],
                reload_panel_on_success=False,
            )
            return jsonify({"ok": ok, "message": msg}), (200 if ok else 409)

        if action in {"add_reality", "add_hysteria2", "add_vless_tls", "add_both"}:
            user = str(payload.get("username") or "").strip()
            password = str(payload.get("password") or "").strip()

            prefix = str(payload.get("prefix") or "User").strip() or "User"
            if not _PREFIX_RE.match(prefix):
                return jsonify({"ok": False, "error": "Invalid user prefix."}), 400
            try:
                count = max(1, min(100, int(payload.get("count") or 5)))
                traffic_gb = max(0, int(payload.get("traffic_gb") if payload.get("traffic_gb") not in (None, "") else 100))
                exp_days = max(0, int(payload.get("exp_days") if payload.get("exp_days") not in (None, "") else 30))
            except ValueError:
                return jsonify({"ok": False, "error": "Invalid numeric client limit values."}), 400

            cmd = [
                sys.executable,
                "-m",
                "core.provision",
                "--username",
                user,
                "--password",
                password,
                "--prefix",
                prefix,
                "--count",
                str(count),
                "--traffic-gb",
                str(traffic_gb),
                "--exp-days",
                str(exp_days),
            ]
            if action in {"add_reality", "add_both"}:
                try:
                    r_port = int(payload.get("reality_port") or 443)
                    if not (1 <= r_port <= 65535):
                        raise ValueError
                except ValueError:
                    return jsonify({"ok": False, "error": "Reality port must be between 1 and 65535."}), 400
                r_sni = str(payload.get("reality_sni") or "auto").strip() or "auto"
                cmd += ["--reality", "--reality-port", str(r_port), "--reality-sni", r_sni]
            if action in {"add_hysteria2", "add_both"}:
                hy_port = str(payload.get("hy2_port") or "random").strip().lower() or "random"
                if hy_port not in {"random", "auto", "0"} and not (hy_port.isdigit() and 1 <= int(hy_port) <= 65535):
                    return jsonify({"ok": False, "error": "Hysteria2 port must be 'random' or 1–65535."}), 400
                cmd += ["--hysteria2", "--hy2-port", hy_port]

            st_now = xui_db.get_service_state(db_path=xui_path, meta_path=meta_path)
            if action == "add_vless_tls" or (action == "add_both" and st_now.get("ssl_enabled") and st_now.get("domain")):
                if action == "add_vless_tls" and not (st_now.get("ssl_enabled") and st_now.get("domain")):
                    return jsonify({"ok": False, "error": "VLESS-TLS requires a configured Domain SSL first (Settings & SSL)."}), 400
                cmd += ["--vless-tls", "--domain", str(st_now.get("domain") or "")]

            if action == "add_both":
                title = f"Create Default Inbounds with Unified Users ({prefix}1..{prefix}{count})"
            elif action == "add_reality":
                title = f"Create Reality Inbound (TCP :{r_port}, SNI {r_sni})"
            elif action == "add_vless_tls":
                title = f"Create VLESS-TLS Inbound ({st_now.get('domain')})"
            else:
                title = f"Create Hysteria2 Inbound (UDP :{hy_port})"

            ok, msg = runner.start_command(
                title=title,
                cmd=cmd,
                cwd=str(MODULE_DIR),
                reload_panel_on_success=False,
            )
            return jsonify({"ok": ok, "message": msg}), (200 if ok else 409)

        if action == "update_xui":
            ok, msg = runner.start_command(
                title="Update Upstream 3X-UI (MHSanaei)",
                cmd=["bash", str(SETUP_SCRIPT), "update_xui"],
                reload_panel_on_success=False,
            )
            return jsonify({"ok": ok, "message": msg}), (200 if ok else 409)

        if action == "purge":
            ok, msg = runner.start_command(
                title="Remove 3X-UI (Xray) Engine",
                cmd=["bash", str(SETUP_SCRIPT), "purge"],
                reload_panel_on_success=False,
            )
            return jsonify({"ok": ok, "message": msg}), (200 if ok else 409)

        return jsonify({"ok": False, "error": f"Unknown Xray action: {action}"}), 400

    return bp
