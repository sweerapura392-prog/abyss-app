"""Project Abyss launcher."""
import argparse
import sys

from abyss.core import lifecycle
from abyss.core.state_manager import Settings


def run_app(args):
    from PySide6.QtWidgets import QApplication
    from abyss.core.application import AbyssApplication
    from abyss.interface.theme import QSS

    settings = Settings()
    lifecycle.setup_logging(settings.get("system.log_level", "INFO"), settings.get("system.log_to_file", True))
    lifecycle.install_excepthooks()
    qapp = QApplication(sys.argv[:1])
    qapp.setApplicationName("Project Abyss")
    qapp.setStyleSheet(QSS)
    lock = lifecycle.SingleInstance()
    if not lock.acquire():
        print("Abyss is already running.")
        return 2
    sampler = None
    if args.mock_sensors:
        from abyss.monitoring.mock_data import MockSampler
        sampler = MockSampler()
    app = AbyssApplication(qapp, settings=settings, sampler=sampler)
    qapp.aboutToQuit.connect(app.shutdown)
    code = qapp.exec()
    app.shutdown()
    lock.release()
    return code


def main():
    ap = argparse.ArgumentParser(description="Project Abyss - offline desktop creature")
    ap.add_argument("--check", action="store_true", help="run dependency/environment diagnostics and exit")
    ap.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--no-supervisor", action="store_true", help="do not restart automatically after a crash")
    ap.add_argument("--mock-sensors", action="store_true", help="use simulated hardware data")
    args = ap.parse_args()
    if args.check:
        from abyss.tools.setup_check import run
        return 1 if run() else 0
    if not args.child and not args.no_supervisor and Settings().get("system.supervised", True):
        extra = ["--mock-sensors"] if args.mock_sensors else []
        return lifecycle.supervise(extra)
    return run_app(args)


if __name__ == "__main__":
    sys.exit(main())
