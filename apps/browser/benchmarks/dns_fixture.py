"""Loopback-only DNS fixture; no forwarding and no host resolver changes."""
import socket
import socketserver
import struct
import threading

NAME = "cache.uwu-dns.test"
ADDRESSES = ("127.0.0.2", "127.0.0.3")
TTL = 120


def answer(packet, address):
    """Return (response, is_A_query); malformed packets receive no reply."""
    if len(packet) < 12 or address not in ADDRESSES:
        return None, False
    ident, flags, qd, an, ns, ar = struct.unpack_from("!6H", packet)
    if flags & 0xF800 or qd != 1 or an or ns:
        return None, False
    pos = 12
    labels = []
    while pos < len(packet):
        size = packet[pos]
        pos += 1
        if not size:
            break
        if size > 63 or pos + size > len(packet) or pos + size > 255 + 12:
            return None, False
        labels.append(packet[pos:pos + size])
        pos += size
    else:
        return None, False
    if pos + 4 > len(packet):
        return None, False
    qtype, qclass = struct.unpack_from("!HH", packet, pos)
    question = packet[12:pos + 4]
    known = b".".join(labels).lower() == NAME.encode("ascii") and qclass == 1
    hit = known and qtype == 1
    flags = 0x8400 | (flags & 0x0100) | (0 if known else 3)
    header = struct.pack("!6H", ident, flags, 1, int(hit), 0, 0)
    record = (b"\xc0\x0c" + struct.pack("!HHIH", 1, 1, TTL, 4) +
              socket.inet_aton(address)) if hit else b""
    return header + question + record, hit


class DNSHandler(socketserver.BaseRequestHandler):
    def handle(self):
        packet, sock = self.request
        with self.server.lock:
            reply, hit = answer(packet, self.server.address)
            if hit:
                self.server.queries += 1
        if reply is not None:
            sock.sendto(reply, self.client_address)


class Resolver(socketserver.UDPServer):
    def __init__(self, port=53):
        self.lock = threading.Lock()
        self.address = ADDRESSES[0]
        self.queries = 0
        super().__init__(("127.0.0.1", port), DNSHandler)

    def set_address(self, address):
        if address not in ADDRESSES:
            raise ValueError("unexpected fixture address")
        with self.lock:
            self.address = address

    def count(self):
        with self.lock:
            return self.queries
