"""Bounded adaptive memory-management prototype.

This package is deliberately separate from PocketForge's inference controller.
It manages application-owned cache data only; it never trims or terminates
other processes and never treats pagefile space as physical RAM.
"""

from .adaptive_memory import AdaptiveMemoryController, MemorySnapshot

__all__ = ["AdaptiveMemoryController", "MemorySnapshot"]
