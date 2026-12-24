"""Lightweight process scan: names only, never command lines, memory contents or windows."""
import logging

import psutil

from .application_classifier import AppClassifier

log = logging.getLogger(__name__)


class ProcessDetector:
    def __init__(self, classifier: AppClassifier):
        self.classifier = classifier
        self._procs = {}

    def running_categories(self):
        cats = {}
        try:
            for p in psutil.process_iter(["name"]):
                name = p.info.get("name")
                if not name:
                    continue
                cat = self.classifier.classify(name)[0]
                if cat != "other":
                    cats.setdefault(cat, set()).add(name)
        except Exception:
            log.debug("process scan failed", exc_info=True)
        return cats

    def top_consumers(self, n=3):
        """Top processes by CPU since the previous call (first call primes the counters)."""
        rows = []
        alive = set()
        try:
            for p in psutil.process_iter(["pid", "name"]):
                pid = p.info["pid"]
                alive.add(pid)
                proc = self._procs.setdefault(pid, p)
                try:
                    rows.append((proc.cpu_percent(interval=None) / (psutil.cpu_count() or 1), p.info["name"]))
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
        except Exception:
            log.debug("top_consumers failed", exc_info=True)
        for pid in list(self._procs):
            if pid not in alive:
                del self._procs[pid]
        rows.sort(reverse=True)
        return [(name, round(cpu, 1)) for cpu, name in rows[:n] if name and cpu > 0]
