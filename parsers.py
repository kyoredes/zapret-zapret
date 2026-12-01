"""Pure-Python protocol parsers and blocklist matcher for zapret-zapret."""

from __future__ import annotations

import ipaddress
from pathlib import Path
from typing import Iterable, Optional, Tuple

HTTP_METHODS = (
    b"CONNECT ",
    b"GET ",
    b"POST ",
    b"PUT ",
    b"DELETE ",
    b"HEAD ",
    b"OPTIONS ",
    b"PATCH ",
)


def _clean_host(raw: str) -> Optional[str]:
    host = raw.strip().lower()
    if not host:
        return None
    if host.startswith("["):
        # IPv6 literal like [::1]:443
        end = host.find("]")
        if end == -1:
            return None
        host = host[1:end]
    elif ":" in host:
        host = host.split(":", 1)[0]
    host = host.rstrip(".")
    return host or None


def extract_tls_sni(payload: bytes) -> Optional[str]:
    """Extract Server Name Indication (SNI) from a TLS ClientHello payload."""
    n = len(payload)
    # 5-byte TLS record header + 4-byte handshake header + 2-byte version + 32-byte random = 43
    if n < 43:
        return None
    # ContentType: Handshake (0x16), LegacyVersion: 0x03 0x00..0x04
    if payload[0] != 0x16 or payload[1] != 0x03 or payload[2] > 0x04:
        return None
    # HandshakeType: ClientHello (0x01)
    if payload[5] != 0x01:
        return None

    pos = 43
    # Session ID
    if pos + 1 > n:
        return None
    sid_len = payload[pos]
    pos += 1 + sid_len

    # Cipher Suites
    if pos + 2 > n:
        return None
    cs_len = int.from_bytes(payload[pos : pos + 2], "big")
    pos += 2 + cs_len

    # Compression Methods
    if pos + 1 > n:
        return None
    cm_len = payload[pos]
    pos += 1 + cm_len

    # Extensions
    if pos + 2 > n:
        return None
    ext_total = int.from_bytes(payload[pos : pos + 2], "big")
    pos += 2
    ext_end = min(n, pos + ext_total)

    while pos + 4 <= ext_end:
        ext_type = int.from_bytes(payload[pos : pos + 2], "big")
        ext_len = int.from_bytes(payload[pos + 2 : pos + 4], "big")
        pos += 4
        if pos + ext_len > ext_end:
            break
        if ext_type == 0x0000:  # server_name
            if ext_len < 2:
                return None
            sni_list_len = int.from_bytes(payload[pos : pos + 2], "big")
            sni_pos = pos + 2
            sni_end = min(pos + ext_len, sni_pos + sni_list_len)
            while sni_pos + 3 <= sni_end:
                name_type = payload[sni_pos]
                name_len = int.from_bytes(payload[sni_pos + 1 : sni_pos + 3], "big")
                sni_pos += 3
                if sni_pos + name_len > sni_end:
                    return None
                if name_type == 0x00:  # host_name
                    try:
                        host = payload[sni_pos : sni_pos + name_len].decode("ascii")
                    except UnicodeDecodeError:
                        return None
                    return _clean_host(host)
                sni_pos += name_len
            return None
        pos += ext_len

    return None


def extract_http_host(payload: bytes) -> Optional[str]:
    """Extract target host from an HTTP request or HTTP CONNECT proxy request."""
    if not payload or not payload.startswith(HTTP_METHODS):
        return None

    # Only inspect the header portion
    header_end = payload.find(b"\r\n\r\n")
    head = payload[:header_end] if header_end != -1 else payload[:2048]
    try:
        text = head.decode("latin-1")
    except Exception:
        return None

    lines = text.splitlines()
    if not lines:
        return None

    first_line = lines[0]
    if first_line.startswith("CONNECT "):
        parts = first_line.split()
        if len(parts) >= 2:
            return _clean_host(parts[1])

    for line in lines[1:]:
        if line.lower().startswith("host:"):
            return _clean_host(line[5:])

    return None


def extract_socks5_target(payload: bytes) -> Tuple[Optional[str], Optional[str]]:
    """Extract (domain, ip) from a SOCKS5 CONNECT request."""
    n = len(payload)
    if n < 7:
        return None, None
    # VER=5, CMD=1 (CONNECT), RSV=0
    if payload[0] != 0x05 or payload[1] != 0x01 or payload[2] != 0x00:
        return None, None

    atyp = payload[3]
    if atyp == 0x03:  # DOMAINNAME
        dlen = payload[4]
        if dlen == 0 or n < 5 + dlen + 2:
            return None, None
        try:
            domain = payload[5 : 5 + dlen].decode("ascii")
        except UnicodeDecodeError:
            return None, None
        return _clean_host(domain), None

    if atyp == 0x01:  # IPv4
        if n < 10:
            return None, None
        return None, str(ipaddress.IPv4Address(payload[4:8]))

    if atyp == 0x04:  # IPv6
        if n < 22:
            return None, None
        return None, str(ipaddress.IPv6Address(payload[4:20]))

    return None, None


class Blocklist:
    """Matches domains (exact + subdomain suffixes) and IP addresses / CIDRs."""

    def __init__(self, entries: Iterable[str] = ()) -> None:
        self.domains: set[str] = set()
        self.networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
        for raw in entries:
            self.add(raw)

    def add(self, raw: str) -> None:
        line = raw.split("#", 1)[0].strip()
        if not line:
            return
        # Try IP or CIDR first
        try:
            net = ipaddress.ip_network(line, strict=False)
            self.networks.append(net)
            return
        except ValueError:
            pass

        domain = line.lower()
        if domain.startswith("*."):
            domain = domain[2:]
        domain = domain.strip(".")
        if domain:
            self.domains.add(domain)

    @classmethod
    def from_file(cls, path: str | Path) -> "Blocklist":
        text = Path(path).read_text(encoding="utf-8")
        return cls(text.splitlines())

    def match_domain(self, host: Optional[str]) -> Optional[str]:
        if not host:
            return None
        cleaned = _clean_host(host)
        if not cleaned:
            return None
        # Check if host itself is an IP literal
        ip_hit = self.match_ip(cleaned)
        if ip_hit:
            return ip_hit
        parts = cleaned.split(".")
        for i in range(len(parts)):
            candidate = ".".join(parts[i:])
            if candidate in self.domains:
                return candidate
        return None

    def match_ip(self, ip_str: Optional[str]) -> Optional[str]:
        if not ip_str or not self.networks:
            return None
        try:
            addr = ipaddress.ip_address(ip_str)
        except ValueError:
            return None
        for net in self.networks:
            if addr.version == net.version and addr in net:
                return str(net)
        return None
