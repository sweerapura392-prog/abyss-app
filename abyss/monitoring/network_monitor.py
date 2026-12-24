"""Throughput from interface counters. Connection status is inferred from local interface
state only; the app never sends probe traffic."""
import socket
import time

import psutil


class NetworkMonitor:
    def __init__(self):
        self._prev = None

    @staticmethod
    def _connected():
        try:
            stats = psutil.net_if_stats()
            addrs = psutil.net_if_addrs()
        except Exception:
            return None
        for name, st in stats.items():
            if not st.isup or name.lower().startswith(("lo", "loopback")):
                continue
            for a in addrs.get(name, []):
                if a.family == socket.AF_INET and not a.address.startswith(("127.", "169.254.")):
                    return True
        return False

    def sample(self):
        out = {"down_bps": None, "up_bps": None, "recv_total": None, "sent_total": None, "connected": None}
        try:
            io = psutil.net_io_counters()
        except Exception:
            io = None
        if io is not None:
            now = time.monotonic()
            out["recv_total"], out["sent_total"] = io.bytes_recv, io.bytes_sent
            if self._prev:
                dt = now - self._prev[0]
                if dt > 0:
                    out["down_bps"] = max(0.0, (io.bytes_recv - self._prev[1]) / dt)
                    out["up_bps"] = max(0.0, (io.bytes_sent - self._prev[2]) / dt)
            self._prev = (now, io.bytes_recv, io.bytes_sent)
        out["connected"] = self._connected()
        return out
