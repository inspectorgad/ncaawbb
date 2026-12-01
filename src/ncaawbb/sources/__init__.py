"""Source adapters. Each module exposes Source subclasses."""

from .base import Source
from .inhouse import Inhouse
from .ncaa_net import NcaaNet
from .torvik import Torvik
from .warrennolan import WarrenNolan, WarrenNolanElo, WarrenNolanPolls

REGISTRY: dict[str, type[Source]] = {
    cls.name: cls for cls in (Torvik, WarrenNolanElo, Inhouse, WarrenNolan, NcaaNet, WarrenNolanPolls)
}

__all__ = ["REGISTRY", "Source", "Torvik", "WarrenNolanElo", "Inhouse", "WarrenNolan", "NcaaNet", "WarrenNolanPolls"]
