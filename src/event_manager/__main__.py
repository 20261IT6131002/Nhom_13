"""Cho phép chạy package bằng ``python -m event_manager``."""

from event_manager.app import main


if __name__ == "__main__":
    raise SystemExit(main())
