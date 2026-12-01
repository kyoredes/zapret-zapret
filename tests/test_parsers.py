"""Unit tests for protocol parsers, blocklist matching, and packet inspection."""

import struct
import unittest

from blocker import build_network_filter, build_proxy_filter, inspect_packet, parse_ports
from parsers import (
    Blocklist,
    extract_http_host,
    extract_socks5_target,
    extract_tls_sni,
)


def make_tls_client_hello(hostname: str) -> bytes:
    """Build a minimal valid TLS 1.2 ClientHello packet with an SNI extension."""
    host_bytes = hostname.encode("ascii")
    sni_entry = b"\x00" + struct.pack("!H", len(host_bytes)) + host_bytes
    sni_list = struct.pack("!H", len(sni_entry)) + sni_entry
    sni_ext = struct.pack("!HH", 0x0000, len(sni_list)) + sni_list
    # Add a dummy extension before SNI to verify extension iteration
    dummy_ext = struct.pack("!HH", 0x0017, 0)
    extensions = dummy_ext + sni_ext

    body = (
        b"\x03\x03"  # ClientVersion TLS 1.2
        + (b"\xaa" * 32)  # Random
        + b"\x00"  # SessionID len = 0
        + struct.pack("!HH", 2, 0x1301)  # CipherSuites (1 suite)
        + b"\x01\x00"  # CompressionMethods (null)
        + struct.pack("!H", len(extensions))
        + extensions
    )
    handshake = b"\x01" + len(body).to_bytes(3, "big") + body
    record = b"\x16\x03\x01" + struct.pack("!H", len(handshake)) + handshake
    return record


class TestParsers(unittest.TestCase):
    def test_tls_sni_extraction(self) -> None:
        pkt = make_tls_client_hello("ws.api.blocked.example")
        self.assertEqual(extract_tls_sni(pkt), "ws.api.blocked.example")

    def test_tls_sni_non_tls_returns_none(self) -> None:
        self.assertIsNone(extract_tls_sni(b"GET / HTTP/1.1\r\nHost: example.com\r\n\r\n"))
        self.assertIsNone(extract_tls_sni(b"\x16\x03\x01\x00\x05short"))

    def test_http_connect_extraction(self) -> None:
        req = b"CONNECT api.blocked.example:443 HTTP/1.1\r\nHost: api.blocked.example:443\r\n\r\n"
        self.assertEqual(extract_http_host(req), "api.blocked.example")

    def test_http_host_header_extraction(self) -> None:
        req = b"GET /check HTTP/1.1\r\nUser-Agent: test\r\nHost: Edge.Test.Example:80\r\n\r\n"
        self.assertEqual(extract_http_host(req), "edge.test.example")

    def test_socks5_domain_and_ipv4(self) -> None:
        host = b"node1.blocked.example"
        req_domain = b"\x05\x01\x00\x03" + bytes([len(host)]) + host + struct.pack("!H", 443)
        self.assertEqual(extract_socks5_target(req_domain), ("node1.blocked.example", None))

        req_ip = b"\x05\x01\x00\x01" + bytes([203, 0, 113, 10]) + struct.pack("!H", 9006)
        self.assertEqual(extract_socks5_target(req_ip), (None, "203.0.113.10"))


class TestBlocklistAndInspection(unittest.TestCase):
    def setUp(self) -> None:
        self.bl = Blocklist(
            [
                "# comment",
                "blocked.example",
                "*.other.example",
                "203.0.113.10",
                "198.51.100.0/24",
            ]
        )

    def test_domain_suffix_matching(self) -> None:
        self.assertEqual(self.bl.match_domain("blocked.example"), "blocked.example")
        self.assertEqual(self.bl.match_domain("ws.blocked.example"), "blocked.example")
        self.assertEqual(self.bl.match_domain("a.b.other.example"), "other.example")
        # Must not match partial label suffix
        self.assertIsNone(self.bl.match_domain("notblocked.example"))
        self.assertIsNone(self.bl.match_domain("allowed.example"))

    def test_ip_and_cidr_matching(self) -> None:
        self.assertEqual(self.bl.match_ip("203.0.113.10"), "203.0.113.10/32")
        self.assertEqual(self.bl.match_ip("198.51.100.42"), "198.51.100.0/24")
        self.assertIsNone(self.bl.match_ip("192.0.2.1"))

    def test_inspect_packet_tls_and_proxy(self) -> None:
        sni_pkt = make_tls_client_hello("ws.blocked.example")
        proto, target, rule = inspect_packet("192.0.2.50", 443, sni_pkt, self.bl, is_proxy=False)
        self.assertEqual((proto, target, rule), ("TLS", "ws.blocked.example", "blocked.example"))

        connect_pkt = b"CONNECT edge.other.example:443 HTTP/1.1\r\n\r\n"
        proto, target, rule = inspect_packet("127.0.0.1", 3067, connect_pkt, self.bl, is_proxy=True)
        self.assertEqual((proto, target, rule), ("PROXY-HTTP", "edge.other.example", "other.example"))

        proto, target, rule = inspect_packet("203.0.113.10", 9006, b"", self.bl, is_proxy=False)
        self.assertEqual((proto, target, rule), ("IP", "203.0.113.10:9006", "203.0.113.10/32"))

    def test_filter_builders(self) -> None:
        flt = build_network_filter(self.bl, [443, 80])
        self.assertIn("tcp.DstPort == 443", flt)
        self.assertIn("ip.DstAddr == 203.0.113.10", flt)
        self.assertEqual(
            build_proxy_filter([3067]),
            "loopback and outbound and tcp and (tcp.DstPort == 3067)",
        )
        self.assertEqual(parse_ports("none"), [])
        self.assertEqual(parse_ports("3067, 10808"), [3067, 10808])


if __name__ == "__main__":
    unittest.main()
