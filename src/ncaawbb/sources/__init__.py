"""Source adapters. Each module exposes Source subclasses."""

from .base import Source
from .ncaa_net import NcaaNet
from .torvik import Torvik
from .warrennolan import WarrenNolan

REGISTRY: dict[str, type[Source]] = {cls.name: cls for cls in (Torvik, WarrenNolan, NcaaNet)}

__all__ = ["REGISTRY", "Source", "Torvik", "WarrenNolan", "NcaaNet"]
