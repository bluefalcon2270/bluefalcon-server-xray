"""Unit and BlueFalcon Web Panel integration tests for BlueFalcon Server Xray."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path

import pytest

XRAY_REPO = Path(__file__).resolve().parent.parent
PANEL_REPO = XRAY_REPO.parent / "15- BlueFalcon Server Panel"

sys.path.insert(0, str(XRAY_REPO))

from core.ports import check_port_conflict, pick_random_free_tcp_port, pick_random_free_udp_port
from core.provision import (
    build_hysteria2_inbound_payload,
    build_reality_inbound_payload,
    build_unified_client_payload,
    read_xui_api_token,
)
from core.sni_probe import FALLBACK_SNI, SANAEI_SNI_CANDIDATES, pick_best_sni
from core.xui_db import (
    apply_remark_model_inbound_only,
    get_active_ports,
    get_service_state,
    list_inbounds,
    read_xui_settings,
)


def _create_mock_xui_db(db_path: Path, port: int = 2053, base_path: str = "/bluefalcon/") -> Path:
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE settings (id INTEGER PRIMARY KEY, key TEXT, value TEXT)")
    conn.execute(
        """
        CREATE TABLE inbounds (
            id INTEGER PRIMARY KEY,
            remark TEXT,
            protocol TEXT,
            port INTEGER,
            enable INTEGER,
            up INTEGER,
            down INTEGER,
            settings TEXT,
            stream_settings TEXT
        )
        """
    )
    conn.execute("INSERT INTO settings (key, value) VALUES ('webPort', ?)", (str(port),))
    conn.execute("INSERT INTO settings (key, value) VALUES ('webBasePath', ?)", (base_path,))
    conn.execute("INSERT INTO settings (key, value) VALUES ('remarkModel', '-ieo')")
    conn.execute(
        """
        INSERT INTO inbounds (remark, protocol, port, enable, up, down, settings, stream_settings)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "Reality",
            "vless",
            443,
            1,
            1024,
            2048,
            json.dumps({"clients": [{"email": "User1"}, {"email": "User2"}]}),
            json.dumps({"network": "tcp", "security": "reality"}),
        ),
    )
    conn.execute(
        """
        INSERT INTO inbounds (remark, protocol, port, enable, up, down, settings, stream_settings)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "Hysteria2",
            "hysteria",
            45123,
            1,
            512,
            512,
            json.dumps({"version": 2, "clients": [{"email": "User1_hy2"}]}),
            json.dumps({"network": "hysteria", "security": "tls"}),
        ),
    )
    conn.commit()
    conn.close()
    return db_path


def test_xui_db_inspector_and_remark_model(tmp_path: Path):
    db = _create_mock_xui_db(tmp_path / "x-ui.db")
    meta = tmp_path / "meta.json"
    meta.write_text(json.dumps({"public_ip": "1.2.3.4", "username": "admin"}), encoding="utf-8")

    st = read_xui_settings(db)
    assert st["is_installed"] is True
    assert st["port"] == 2053
    assert st["web_base_path"] == "/bluefalcon/"

    inbounds = list_inbounds(db)
    assert len(inbounds) == 2
    assert inbounds[0]["remark"] == "Reality"
    assert inbounds[0]["client_count"] == 2
    assert inbounds[1]["remark"] == "Hysteria2"

    ports = get_active_ports(db)
    assert ports["tcp"] == [443, 2053]
    assert ports["udp"] == [45123]

    # Legacy '-ieo' -> '-i'
    assert apply_remark_model_inbound_only(db) == "-i"

    # Fresh / template style -> '{{INBOUND}}'
    db2 = tmp_path / "x-ui-new.db"
    conn = sqlite3.connect(str(db2))
    conn.execute("CREATE TABLE settings (id INTEGER PRIMARY KEY, key TEXT, value TEXT)")
    conn.commit()
    conn.close()
    assert apply_remark_model_inbound_only(db2) == "{{INBOUND}}"

    # Also verify 3X-UI v3 `client_inbounds` join table count takes precedence
    conn = sqlite3.connect(str(db))
    conn.execute("CREATE TABLE client_inbounds (client_id INTEGER, inbound_id INTEGER)")
    for cid in range(1, 6):
        conn.execute("INSERT INTO client_inbounds (client_id, inbound_id) VALUES (?, 1)", (cid,))
        conn.execute("INSERT INTO client_inbounds (client_id, inbound_id) VALUES (?, 2)", (cid,))
    conn.commit()
    conn.close()
    v3_inbounds = list_inbounds(db)
    assert v3_inbounds[0]["client_count"] == 5
    assert v3_inbounds[1]["client_count"] == 5

    svc = get_service_state(db_path=db, meta_path=meta)
    assert svc["access_url"] == "http://1.2.3.4:2053/bluefalcon/"
    assert svc["inbound_count"] == 2


def test_ports_conflict_detection(tmp_path: Path):
    xui_db = _create_mock_xui_db(tmp_path / "x-ui.db", port=2053)
    panel_db_dir = tmp_path / "panel" / "data"
    panel_db_dir.mkdir(parents=True)
    conn = sqlite3.connect(str(panel_db_dir / "panel.db"))
    conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
    conn.execute("INSERT INTO settings (key, value) VALUES ('panel_port', '2020')")
    conn.commit()
    conn.close()

    wg_db_dir = tmp_path / "wireguard" / "data"
    wg_db_dir.mkdir(parents=True)
    conn = sqlite3.connect(str(wg_db_dir / "wireguard.db"))
    conn.execute("CREATE TABLE settings (id INTEGER PRIMARY KEY, port INTEGER, is_installed INTEGER)")
    conn.execute("INSERT INTO settings (id, port, is_installed) VALUES (1, 51820, 1)")
    conn.commit()
    conn.close()

    assert "BlueFalcon Web Panel" in (check_port_conflict("tcp", 2020, modules_root=tmp_path, xui_db=xui_db) or "")
    assert "3X-UI Panel" in (check_port_conflict("tcp", 2053, modules_root=tmp_path, xui_db=xui_db) or "")
    assert check_port_conflict("tcp", 2053, modules_root=tmp_path, xui_db=xui_db, ignore_current_port=2053) is None
    assert "WireGuard" in (check_port_conflict("udp", 51820, modules_root=tmp_path, xui_db=xui_db) or "")
    assert "Hysteria2" in (check_port_conflict("udp", 45123, modules_root=tmp_path, xui_db=xui_db) or "")

    r_udp = pick_random_free_udp_port(modules_root=tmp_path, xui_db=xui_db)
    r_tcp = pick_random_free_tcp_port(modules_root=tmp_path, xui_db=xui_db)
    assert 10000 <= r_udp <= 60000
    assert 10000 <= r_tcp <= 60000


def test_sni_probe_offline_mode(monkeypatch):
    assert len(SANAEI_SNI_CANDIDATES) == 10
    assert FALLBACK_SNI in SANAEI_SNI_CANDIDATES
    monkeypatch.setenv("BF_XRAY_DISABLE_PROBE", "1")
    best, results = pick_best_sni()
    assert best == FALLBACK_SNI
    assert results[0]["feasible"] is True


def test_read_xui_api_token(tmp_path: Path):
    env_file = tmp_path / "install-result.env"
    env_file.write_text(
        'XUI_USERNAME="admin"\nXUI_API_TOKEN="tok_abc123XYZ987654321"\n',
        encoding="utf-8",
    )
    assert read_xui_api_token(env_file) == "tok_abc123XYZ987654321"


def test_inbound_payload_builders():
    keys = {
        "private_key": "priv_key_demo",
        "public_key": "pub_key_demo",
        "mldsa65_seed": "seed_demo",
        "mldsa65_verify": "verify_demo",
        "short_id": "a1b2c3d4",
        "spider_x": "/abcd1234",
    }
    r_payload = build_reality_inbound_payload(
        port=443,
        sni_target="dl.google.com:443",
        keys=keys,
        prefix="User",
        count=5,
        traffic_gb=100,
        exp_days=30,
    )
    assert r_payload["remark"] == "Reality"
    assert r_payload["protocol"] == "vless"
    assert r_payload["port"] == 443
    r_settings = json.loads(r_payload["settings"])
    assert r_settings["clients"] == []
    r_stream = json.loads(r_payload["streamSettings"])
    assert r_stream["security"] == "reality"
    assert r_stream["realitySettings"]["dest"] == "dl.google.com:443"
    assert r_stream["realitySettings"]["mldsa65Seed"] == "seed_demo"

    h_payload = build_hysteria2_inbound_payload(
        port=34567,
        cert_file="/root/cert/example.com/fullchain.pem",
        key_file="/root/cert/example.com/privkey.pem",
        prefix="User",
        count=5,
        traffic_gb=100,
        exp_days=30,
    )
    assert h_payload["remark"] == "Hysteria2"
    assert h_payload["protocol"] == "hysteria"
    assert h_payload["port"] == 34567
    h_settings = json.loads(h_payload["settings"])
    assert h_settings["version"] == 2
    assert h_settings["clients"] == []
    h_stream = json.loads(h_payload["streamSettings"])
    assert h_stream["network"] == "hysteria"
    assert h_stream["tlsSettings"]["alpn"] == ["h3"]
    assert h_stream["finalmask"]["udp"][0]["type"] == "salamander"

    # Unified client attaches ONE user to BOTH Reality (id=1) and Hysteria2 (id=2)
    uc = build_unified_client_payload("User1", [1, 2], traffic_gb=100, exp_days=30)
    assert uc["inboundIds"] == [1, 2]
    assert uc["client"]["email"] == "User1"
    assert uc["client"]["flow"] == "xtls-rprx-vision"
    assert uc["client"]["totalGB"] == 100 * 1024**3
    assert uc["client"]["expiryTime"] > 0
    assert uc["client"]["uuid"] == uc["client"]["id"]
    assert len(uc["client"]["password"]) == 16


def test_manifest_and_panel_mount(tmp_path: Path, monkeypatch):
    manifest = json.loads((XRAY_REPO / "panel_plugin" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["id"] == "xray"
    assert manifest["url_prefix"] == "/xray"
    assert manifest["icon"] == "globe"

    if not PANEL_REPO.is_dir():
        pytest.skip("Sibling 15- BlueFalcon Server Panel repo not found.")

    monkeypatch.setenv("BF_XRAY_DISABLE_PROBE", "1")
    sys.path.insert(0, str(PANEL_REPO))
    from app import create_app

    # Create mock panel_plugin mount directory pointing to XRAY_REPO
    modules_dir = tmp_path / "modules"
    xray_mod = modules_dir / "xray"
    xray_mod.mkdir(parents=True)
    # Symlink / junction or copy panel_plugin + core into modules_dir/xray is avoided on Windows;
    # instead point plugin discovery directly via a junction-free approach: test with XRAY_REPO's parent?
    # Better: copy manifest+routes+templates+core into tmp_path/modules/xray or create symlink
    import shutil

    shutil.copytree(XRAY_REPO / "panel_plugin", xray_mod / "panel_plugin")
    shutil.copytree(XRAY_REPO / "core", xray_mod / "core")

    xui_db = _create_mock_xui_db(tmp_path / "x-ui.db", port=2053)
    meta = tmp_path / "meta.json"
    meta.write_text(json.dumps({"public_ip": "1.2.3.4", "username": "admin"}), encoding="utf-8")

    # Seed panel.db with panel_port=2020 to test 409 port conflict
    panel_data = modules_dir / "panel" / "data"
    panel_data.mkdir(parents=True)
    p_conn = sqlite3.connect(str(panel_data / "panel.db"))
    p_conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
    p_conn.execute("INSERT INTO settings (key, value) VALUES ('panel_port', '2020')")
    p_conn.commit()
    p_conn.close()

    app = create_app(
        {
            "TESTING": True,
            "BF_DATA_DIR": tmp_path / "panel_data",
            "BF_MODULES_ROOT": modules_dir,
            "BF_BIN_DIR": tmp_path / "bin",
            "BF_CATALOG_FETCH_ENABLED": False,
            "BF_XUI_DB_PATH": xui_db,
            "BF_XRAY_META_PATH": meta,
        }
    )

    client = app.test_client()
    assert client.get("/xray/api/status").status_code == 401

    resp = client.post(
        "/setup",
        data={"username": "admin", "password": "a", "confirm_password": "a"},
    )
    assert resp.status_code in (200, 302)

    page = client.get("/xray/")
    assert page.status_code == 200
    assert b"3X-UI (MHSanaei)" in page.data
    assert b"Reality" in page.data
    assert b"Hysteria2" in page.data

    st_resp = client.get("/xray/api/status")
    assert st_resp.status_code == 200
    assert st_resp.get_json()["port"] == 2053

    sni_resp = client.get("/xray/api/sni-probe")
    assert sni_resp.status_code == 200
    assert sni_resp.get_json()["best"] == FALLBACK_SNI

    # Port conflict against BlueFalcon Web Panel port 2020 returns 409
    bad_port = client.post("/xray/api/action", json={"action": "set_port", "port": 2020, "base_path": "bluefalcon"})
    assert bad_port.status_code == 409
    assert "BlueFalcon Web Panel" in bad_port.get_json()["error"]
