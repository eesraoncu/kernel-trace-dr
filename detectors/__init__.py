"""Rule-based detectors for classic real-time bugs in QNX kernel traces."""

from .base import Finding
from .runner import DETECTORS, analyze_model, analyze_path

__all__ = ["Finding", "DETECTORS", "analyze_model", "analyze_path"]
