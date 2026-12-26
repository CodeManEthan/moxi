"""The names of `parked` under the module's older name, for the modules that import it
so: each is the same object as in `parked`."""

from __future__ import annotations

# keep-sorted start
from .parked import Hold
from .parked import LEVEL
from .parked import NEVER
from .parked import PROJECT
from .parked import STAGE
from .parked import WORDS
from .parked import by_level
from .parked import finished
from .parked import is_project_parked
from .parked import items
from .parked import listed
from .parked import listed_said
from .parked import of
from .parked import of_project
from .parked import said
# keep-sorted end

__all__ = ["STAGE", "PROJECT", "LEVEL", "NEVER", "WORDS", "Hold", "of", "of_project",
           "finished", "by_level", "items", "is_project_parked", "listed", "said",
           "listed_said"]
