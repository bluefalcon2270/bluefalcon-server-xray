"""Parallel TLS 1.3 + ALPN h2 Reality SNI latency benchmark, diversity ranking & short brand naming."""

from __future__ import annotations

import json
import os
import re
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

SNI_SHORT_NAMES: dict[str, str] = {
    "dl.google.com": "Google",
    "www.nvidia.com": "Nvidia",
    "www.amd.com": "AMD",
    "aws.amazon.com": "AWS",
    "www.intel.com": "Intel",
    "www.cloudflare.com": "Cloudflare",
    "www.amazon.com": "Amazon",
    "www.samsung.com": "Samsung",
    "www.microsoft.com": "Microsoft",
    "www.sony.com": "Sony",
}

# Provider/ASN diversity groups so Top-N auto-selection prefers distinct networks first
SNI_PROVIDER_GROUP: dict[str, str] = {
    "dl.google.com": "google",
    "www.amazon.com": "amazon",
    "aws.amazon.com": "amazon",
    "www.microsoft.com": "microsoft",
    "www.nvidia.com": "nvidia",
    "www.samsung.com": "samsung",
    "www.sony.com": "sony",
    "www.cloudflare.com": "cloudflare",
    "www.intel.com": "intel",
    "www.amd.com": "amd",
}


def sni_short_name(target: str) -> str:
    """Convert a Reality SNI target (e.g. `dl.google.com:443`) into a crisp short brand name (`Google`)."""
    host = target.split(":")[0].strip().lower()
    if host in SNI_SHORT_NAMES:
        return SNI_SHORT_NAMES[host]
    cleaned = re.sub(r"^(www|dl|cdn|m|api|static|assets|p-nt-www)\.", "", host)
    label = cleaned.split(".")[0] if cleaned else "Reality"
    if not label:
        return "Reality"
    if len(label) <= 3 and label.isalpha():
        return label.upper()
    return label.capitalize()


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
                "target": c,
                "host": c.split(":")[0],
                "feasible": True,
                "tls": "TLSv1.3",
                "alpn": "h2",
                "latency_ms": 50.0 + idx * 10.0,
            }
            for idx, c in enumerate(candidates or SANAEI_SNI_CANDIDATES)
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


def select_top_diverse_snis(
    results: list[dict[str, Any]],
    count: int = 5,
    prefer_pq_cert_bytes: bool = True,
) -> list[dict[str, Any]]:
    """Select Top-N diverse feasible SNIs ranked by ML-DSA-65 cert readiness, PQ curve, diversity, and latency."""
    want = max(1, min(10, int(count)))
    feasible = [r for r in results if r.get("feasible")]
    if not feasible:
        return [
            {
                "target": c,
                "host": c.split(":")[0],
                "serverNames": [c.split(":")[0]],
                "certChainBytes": 4351,
                "feasible": True,
            }
            for c in SANAEI_SNI_CANDIDATES[:want]
        ]

    def _score(r: dict[str, Any]) -> tuple[int, int, float]:
        cbytes = int(r.get("certChainBytes") or r.get("cert_bytes") or 0)
        # If scanner provided certChainBytes, prefer >= 3500 B (ML-DSA-65 ready) first
        pq_cert_rank = 0 if (not prefer_pq_cert_bytes or cbytes == 0 or cbytes >= 3500) else 1
        curve = str(r.get("curveID") or r.get("curve") or "")
        pq_curve_rank = 0 if "MLKEM" in curve.upper() else 1
        lat_raw = r.get("latencyMs") if r.get("latencyMs") is not None else r.get("latency_ms")
        lat = float(lat_raw) if lat_raw is not None else 999999.0
        return (pq_cert_rank, pq_curve_rank, lat)

    ranked = sorted(feasible, key=_score)
    chosen: list[dict[str, Any]] = []
    seen_targets: set[str] = set()
    seen_groups: set[str] = set()

    # Pass 1: pick fastest from distinct provider/CDN groups first (max resilience)
    for r in ranked:
        t = str(r.get("target") or "").strip().lower()
        h = str(r.get("host") or t.split(":")[0]).strip().lower()
        grp = SNI_PROVIDER_GROUP.get(h, h)
        if t and t not in seen_targets and grp not in seen_groups:
            chosen.append(r)
            seen_targets.add(t)
            seen_groups.add(grp)
            if len(chosen) >= want:
                return chosen

    # Pass 2: fill any remaining slots from the remaining fastest feasible candidates
    for r in ranked:
        t = str(r.get("target") or "").strip().lower()
        if t and t not in seen_targets:
            chosen.append(r)
            seen_targets.add(t)
            if len(chosen) >= want:
                break

    return chosen


def _cli_main(argv: list[str]) -> int:
    best, all_res = pick_best_sni()
    if "--json" in argv:
        print(json.dumps({"best": best, "results": all_res}, indent=2))
    else:
        print(best)
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli_main(sys.argv))
