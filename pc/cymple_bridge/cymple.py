# SPDX-License-Identifier: GPL-3.0-or-later
"""Heartbeat gate and V2 export. Never starts Cymple or changes firewall rules."""
import ipaddress
import socket
import struct
import time
from .codec import cymple_packets


def ipv4(value):
    ip = ipaddress.IPv4Address(value)
    if ip.is_multicast or ip.is_unspecified or int(ip) == 0xffffffff:
        raise ValueError('UNICAST_IPV4_REQUIRED')
    return str(ip)


class Heartbeat:
    """Portable conservative discovery: loopback + operator supplied local addresses.

    Hostname DNS is intentionally not treated as a complete interface inventory.
    Explicit local addresses are a user assertion, recorded as such, not discovery.
    """
    def __init__(self, local=(), remote=(), timeout=5, emit=None):
        self.local = frozenset(ipv4(v) for v in local)
        self.remote = frozenset(ipv4(v) for v in remote)
        self.timeout = timeout
        self.last = None
        self.emit = emit or (lambda event, **fields: None)
        self.refreshed = None

    def refresh(self, now):
        if self.refreshed is None or now >= self.refreshed+5:
            self.refreshed = now
            self.emit('LOCAL_ADDRESS_DISCOVERY_INCOMPLETE', complete=False, explicit_local=sorted(self.local), policy='local-only', remote=sorted(self.remote))
            if self.remote:
                self.emit('REMOTE_HEARTBEAT_ALLOWED', addresses=sorted(self.remote))

    def accept(self, data, source, now):
        self.refresh(now)
        valid = len(data) == 4 and struct.unpack('<HH', data)[0] in (0, 4) and struct.unpack('<HH', data)[1] in (0, 4)
        try:
            address = ipaddress.IPv4Address(source)
            allowed = address.is_loopback or source in self.local or source in self.remote
        except ipaddress.AddressValueError:
            allowed = False
        reason = 'ACCEPTED' if valid and allowed else ('INVALID_HEARTBEAT' if not valid else 'SOURCE_REJECTED')
        self.emit('HEARTBEAT', source=source, reason=reason, explicit_local=source in self.local, discovery_complete=False)
        if valid and allowed:
            self.last = now
            return True
        return False

    def open(self, now):
        return self.last is not None and now < self.last+self.timeout

    def status(self, now):
        return dict(discovery_complete=False, local_addresses=sorted(self.local), heartbeat_age_seconds=None if self.last is None else now-self.last, gate_open=self.open(now))


class Exporter:
    def __init__(self, sock, target, heartbeat, allow_no_heartbeat=False, emit=None):
        self.socket, self.target, self.heartbeat = sock, target, heartbeat
        self.bypass = allow_no_heartbeat
        self.index = [0, 0]
        self.emit = emit or (lambda event, **fields: None)

    def send_pair(self, pair, now):
        if not self.bypass and not self.heartbeat.open(now):
            self.emit('CYMPLE_HEARTBEAT_GATED', **self.heartbeat.status(now))
            return False
        if self.bypass:
            self.emit('ALLOW_NO_HEARTBEAT', target=self.target)
        for f in pair:
            index = self.index[f.eye]
            for packet in cymple_packets(f.jpeg, f.eye, index):
                self.socket.sendto(packet, self.target)
            self.index[f.eye] = (index+1) & 255
            self.emit('CYMPLE_FRAME_SENT', index=index, source=f.trace(), target=self.target,
                      cymple_type=5, cymple_flag=f.eye, cymple_index=index,
                      sync='ARRIVAL_ONLY', uncertainty='UNKNOWN', app_compatibility='NOT_VERIFIED')
        return True


def bind_udp(address):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind(address)
        sock.setblocking(False)
        return sock
    except OSError as ex:
        sock.close()
        raise OSError(f'UDP_BIND_FAILED {address[0]}:{address[1]}: {ex}') from ex
