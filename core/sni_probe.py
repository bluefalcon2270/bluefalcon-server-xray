"""Parallel TLS 1.3 + ALPN h2 Reality SNI latency benchmark (Sanaei candidate pool)."""

from __future__ import annotations

import json
import os
import socket
import ssl
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

FALLBACK_SNI = "www.amazon.com:443"

SANAEI_SNI_CANDIDATES: list[str] = [
    "dl.google.com:443",
    "www.nvidia.com:443",
    "www.amd.com:443",
    "aws.amazon.com:443",
    "www.intel.com:443",
    "www.cloudflare.com:443",
    "www.amazon.com:443",
    "www.samsung.com:443",
    "www.microsoft.com:443",
    "www.sony.com:443",
]


def probe_single_sni(target: str, timeout: float = 2.2) -> dict[str, Any]:
    """Check whether `host:port` supports TLS 1.3 + HTTP/2 (ALPN h2) and measure handshake latency."""
    host, _, port_s = target.partition(":")
    port = int(port_s) if port_s.isdigit() else 443
    result: dict[str, Any] = {
        "target": f"{host}:{port}",
        "host": host,
        "feasible": False,
        "tls": "",
        "alpn": "",
        "latency_ms": None,
    }
    try:
        ctx = ssl.create_default_context()
        ctx.minimum_version = ssl.TLSVersion.TLSv1_3
        ctx.set_alpn_protocols(["h2", "http/1.1"])
        t0 = time.perf_counter()
        with socket.create_connection((host, port), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=host) as tls_sock:
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                tls_ver = tls_sock.version() or ""
                alpn = tls_sock.selected_alpn_protocol() or ""
                result["tls"] = tls_ver
                result["alpn"] = alpn
                result["latency_ms"] = elapsed_ms
                result["feasible"] = (tls_ver == "TLSv1.3" and alpn == "h2")
    except Exception:  # noqa: BLE001
        pass
    return result


def benchmark_snis(
    candidates: list[str] | None = None,
    timeout: float = 2.2,
) -> list[dict[str, Any]]:
    """Probe all candidate SNIs in parallel and return sorted results (fastest feasible first)."""
    if os.environ.get("BF_XRAY_DISABLE_PROBE") == "1":
        return [
            {
                "target": FALLBACK_SNI,
                "host": FALLBACK_SNI.split(":")[0],
                "feasible": True,
                "tls": "TLSv1.3",
                "alpn": "h2",
                "latency_ms": 50.0,
            }
        ]

    pool = candidates or SANAEI_SNI_CANDIDATES
    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=min(10, len(pool))) as ex:
        futs = [ex.submit(probe_single_sni, c, timeout) for c in pool]
        for fut in as_completed(futs):
            results.append(fut.result())

    results.sort(
        key=lambda r: (
            0 if r["feasible"] else 1,
            r["latency_ms"] if r["latency_ms"] is not None else 999999.0,
        )
    )
    return results


def pick_best_sni(timeout: float = 2.2) -> tuple[str, list[dict[str, Any]]]:
    """Return (best_target, all_results) choosing the lowest-latency feasible TLS 1.3 + h2 SNI."""
    results = benchmark_snis(timeout=timeout)
    for r in results:
        if r["feasible"]:
            return str(r["target"]), results
    return FALLBACK_SNI, results


def _cli_main(argv: list[str]) -> int:
    best, all_res = pick_best_sni()
    if "--json" in argv:
        print(json.dumps({"best": best, "results": all_res}, indent=2))
    else:
        print(best)
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli_main(sys.argv))
