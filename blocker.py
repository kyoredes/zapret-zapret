"""WinDivert outbound domain & IP blocker (zapret + local proxy compatible)."""

from __future__ import annotations

import argparse
import ctypes
import datetime
import ipaddress
import os
import signal
import sys
import threading
from pathlib import Path
from typing import Optional, TextIO

from windivert_hide import configure as configure_windivert_hide

from parsers import (
    Blocklist,
    extract_http_host,
    extract_socks5_target,
    extract_tls_sni,
)


def is_admin() -> bool:
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def disable_console_quick_edit() -> None:
    """Disable Windows cmd.exe QuickEdit mode so clicking the window never freezes packet forwarding."""
    if sys.platform != "win32":
        return
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-10)  # STD_INPUT_HANDLE
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            ENABLE_QUICK_EDIT_MODE = 0x0040
            ENABLE_EXTENDED_FLAGS = 0x0080
            new_mode = (mode.value & ~ENABLE_QUICK_EDIT_MODE) | ENABLE_EXTENDED_FLAGS
            kernel32.SetConsoleMode(handle, new_mode)
    except Exception:
        pass


def build_network_filter(blocklist: Blocklist, ports: list[int]) -> str:
    clauses: list[str] = []
    if ports:
        port_expr = " or ".join(f"tcp.DstPort == {p}" for p in ports)
        clauses.append(f"(tcp and ({port_expr}))")
    for net in blocklist.networks:
        if isinstance(net, ipaddress.IPv4Network):
            if net.prefixlen == 32:
                clauses.append(f"ip.DstAddr == {net.network_address}")
            else:
                clauses.append(
                    f"(ip.DstAddr >= {net.network_address} and ip.DstAddr <= {net.broadcast_address})"
                )
    if not clauses:
        return "outbound and tcp and (tcp.DstPort == 443 or tcp.DstPort == 80)"
    return "outbound and (" + " or ".join(clauses) + ")"


def build_proxy_filter(proxy_ports: list[int]) -> Optional[str]:
    if not proxy_ports:
        return None
    port_expr = " or ".join(f"tcp.DstPort == {p}" for p in proxy_ports)
    return f"loopback and outbound and tcp and ({port_expr})"


def _ts() -> str:
    return datetime.datetime.now().strftime("%H:%M:%S")


def inspect_packet(
    dst_addr: str,
    dst_port: int,
    payload: bytes,
    blocklist: Blocklist,
    is_proxy: bool = False,
) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """Return (proto, target, matched_rule) for a packet."""
    # 1. Direct IP check (skip loopback proxy itself)
    if not is_proxy:
        ip_rule = blocklist.match_ip(dst_addr)
        if ip_rule:
            return "IP", f"{dst_addr}:{dst_port}", ip_rule

    if not payload:
        return None, None, None

    # 2. TLS ClientHello SNI
    sni = extract_tls_sni(payload)
    if sni:
        return "TLS", sni, blocklist.match_domain(sni)

    # 3. HTTP Host / HTTP CONNECT (works for both port 80 and Karing HTTP proxy)
    http_host = extract_http_host(payload)
    if http_host:
        proto = "PROXY-HTTP" if is_proxy else "HTTP"
        return proto, http_host, blocklist.match_domain(http_host)

    # 4. SOCKS5 CONNECT (Karing SOCKS5 proxy)
    if is_proxy:
        domain, ip_str = extract_socks5_target(payload)
        if domain:
            return "PROXY-SOCKS5", domain, blocklist.match_domain(domain)
        if ip_str:
            return "PROXY-SOCKS5", ip_str, blocklist.match_ip(ip_str)

    return None, None, None


def _emit(msg: str, print_lock: threading.Lock, log_fp: Optional[TextIO]) -> None:
    with print_lock:
        if log_fp is not None:
            log_fp.write(msg + "\n")
            log_fp.flush()
        if sys.stdout is not None:
            try:
                print(msg, flush=True)
            except OSError:
                pass


def run_worker(
    name: str,
    flt: str,
    priority: int,
    blocklist: Blocklist,
    is_proxy: bool,
    dry_run: bool,
    log_all: bool,
    stop_event: threading.Event,
    print_lock: threading.Lock,
    log_fp: Optional[TextIO] = None,
) -> None:
    import pydivert  # Imported lazily so parsers & helpers work cross-platform

    try:
        w = pydivert.WinDivert(flt, priority=priority)
        w.open()
    except Exception as exc:
        _emit(f"[{_ts()}] [ERROR] {name}: failed to open WinDivert ({exc})", print_lock, log_fp)
        return

    _emit(f"[{_ts()}] [OK] {name} active (priority={priority})", print_lock, log_fp)

    try:
        while not stop_event.is_set():
            try:
                packet = w.recv()
            except OSError:
                break

            payload = bytes(packet.payload) if packet.payload else b""
            proto, target, rule = inspect_packet(
                str(packet.dst_addr),
                int(packet.dst_port or 0),
                payload,
                blocklist,
                is_proxy=is_proxy,
            )

            if rule:
                action = "DRY-DROP" if dry_run else "BLOCKED"
                _emit(f"[{_ts()}] [{action}] ({proto}) {target}  [rule: {rule}]", print_lock, log_fp)
                if dry_run:
                    w.send(packet)
                continue

            if log_all and target:
                _emit(f"[{_ts()}] [ALLOW]   ({proto}) {target}", print_lock, log_fp)

            w.send(packet)
    finally:
        try:
            w.close()
        except Exception:
            pass


def parse_ports(raw: str) -> list[int]:
    val = raw.strip().lower()
    if not val or val in ("none", "off", "0"):
        return []
    result: list[int] = []
    for part in val.split(","):
        part = part.strip()
        if not part:
            continue
        port = int(part)
        if not (1 <= port <= 65535):
            raise ValueError(f"Invalid port: {port}")
        result.append(port)
    return result


def default_blocklist_path() -> Path:
    here = Path(__file__).resolve().parent
    candidates = [
        Path.cwd() / "blocklist.txt",
        here / "blocklist.txt",
        here.parent / "blocklist.txt",
    ]
    for p in candidates:
        if p.exists():
            return p
    return candidates[1]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="WinDivert outbound domain & IP blocker (zapret + local proxy compatible)."
    )
    parser.add_argument(
        "--blocklist",
        default=str(default_blocklist_path()),
        help="Path to blocklist file (default: blocklist.txt)",
    )
    parser.add_argument(
        "--ports",
        default="443,80",
        help="Outbound TCP ports to inspect for TLS SNI / HTTP Host (default: 443,80)",
    )
    parser.add_argument(
        "--proxy-ports",
        default="3067",
        help="Local loopback proxy ports (e.g. Karing 3067) to inspect for HTTP CONNECT / SOCKS5, or 'none'",
    )
    parser.add_argument(
        "--priority",
        type=int,
        default=1000,
        help="WinDivert priority; use >0 so packets are filtered before zapret (default: 1000)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Log matches without dropping packets",
    )
    parser.add_argument(
        "--log-all",
        action="store_true",
        help="Print all observed SNI/HTTP/proxy domains",
    )
    parser.add_argument(
        "--log-file",
        default=None,
        help="Optional file path to append log output (useful in background mode)",
    )
    parser.add_argument(
        "--pid-file",
        default=None,
        help="Optional file path to write current PID (used by stop.bat)",
    )
    parser.add_argument(
        "--windivert-hide",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Use upstream Monkey driver (default: saved service.bat setting)",
    )
    args = parser.parse_args()

    if sys.platform != "win32":
        print("Error: blocker.py requires Windows with WinDivert (pydivert).")
        return 1

    if not is_admin():
        print("Error: please run as Administrator (required for WinDivert).")
        return 1

    disable_console_quick_edit()

    blocklist_path = Path(args.blocklist)
    if not blocklist_path.exists():
        print(f"Error: blocklist not found: {blocklist_path}")
        return 1

    blocklist = Blocklist.from_file(blocklist_path)
    ports = parse_ports(args.ports)
    proxy_ports = parse_ports(args.proxy_ports)

    stop_event = threading.Event()
    print_lock = threading.Lock()
    log_fp: Optional[TextIO] = (
        open(args.log_file, "a", encoding="utf-8") if args.log_file else None
    )
    try:
        hide_enabled = configure_windivert_hide(args.windivert_hide)
    except (OSError, ValueError, ImportError) as exc:
        _emit(f"[{_ts()}] [ERROR] WinDivert Hide: {exc}", print_lock, log_fp)
        if log_fp is not None:
            log_fp.close()
        return 1
    _emit(
        f"[{_ts()}] WinDivert Hide: {'ON (Monkey)' if hide_enabled else 'OFF (WinDivert)'}",
        print_lock,
        log_fp,
    )
    pid_path = Path(args.pid_file) if args.pid_file else None
    if pid_path:
        pid_path.write_text(str(os.getpid()), encoding="utf-8")

    _emit(
        f"[{_ts()}] Loaded {len(blocklist.domains)} domain rule(s) and "
        f"{len(blocklist.networks)} IP/CIDR rule(s) from {blocklist_path.name}",
        print_lock,
        log_fp,
    )
    if not blocklist.domains and not blocklist.networks:
        _emit(
            f"[{_ts()}] [WARN] {blocklist_path.name} has 0 active rules — nothing will be blocked! "
            f"Add domains or IPs to {blocklist_path}",
            print_lock,
            log_fp,
        )
    if args.dry_run:
        _emit(f"[{_ts()}] Mode: DRY-RUN (nothing will be dropped)", print_lock, log_fp)
    _emit(f"[{_ts()}] Press Ctrl+C to stop.", print_lock, log_fp)

    threads: list[threading.Thread] = []

    net_filter = build_network_filter(blocklist, ports)
    t_net = threading.Thread(
        target=run_worker,
        args=(
            "NETWORK (direct / zapret / TUN)",
            net_filter,
            args.priority,
            blocklist,
            False,
            args.dry_run,
            args.log_all,
            stop_event,
            print_lock,
            log_fp,
        ),
        daemon=True,
    )
    threads.append(t_net)

    proxy_filter = build_proxy_filter(proxy_ports)
    if proxy_filter:
        t_proxy = threading.Thread(
            target=run_worker,
            args=(
                f"LOOPBACK PROXY (ports {','.join(map(str, proxy_ports))})",
                proxy_filter,
                args.priority + 1,
                blocklist,
                True,
                args.dry_run,
                args.log_all,
                stop_event,
                print_lock,
                log_fp,
            ),
            daemon=True,
        )
        threads.append(t_proxy)

    def _handle_sig(_sig, _frame) -> None:
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_sig)
    signal.signal(signal.SIGTERM, _handle_sig)

    for t in threads:
        t.start()

    try:
        while not stop_event.is_set():
            stop_event.wait(0.5)
    except KeyboardInterrupt:
        stop_event.set()
    finally:
        _emit(f"[{_ts()}] Stopping...", print_lock, log_fp)
        if log_fp is not None:
            log_fp.close()
        if pid_path and pid_path.exists():
            try:
                pid_path.unlink()
            except OSError:
                pass

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
