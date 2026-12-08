"""Per-thread state timelines built from kernel THREAD events and KTD markers."""

from .model import Interval, ThreadInfo, SystemModel, build_model

__all__ = ["Interval", "ThreadInfo", "SystemModel", "build_model"]
