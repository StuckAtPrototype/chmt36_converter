"""Pre-export validation.

The CHM is format-allergic, so we catch problems before they reach the
machine. Issues come back with a severity so the GUI can block export on
errors while still surfacing warnings.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import List, Optional

from .library import Library
from .models import Project
from .rotation import compute_angle


class Severity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass
class Issue:
    severity: Severity
    message: str
    ref: Optional[str] = None

    def __str__(self) -> str:
        where = f" [{self.ref}]" if self.ref else ""
        return f"{self.severity.value.upper()}{where}: {self.message}"


_ALLOWED_ANGLES = {0.0, 90.0, 180.0, 270.0}


def validate(project: Project, library: Optional[Library] = None) -> List[Issue]:
    issues: List[Issue] = []
    base_rot = library.base_rotation if library else 90.0

    if not project.components:
        issues.append(Issue(Severity.ERROR, "No components to export."))
        return issues

    # Duplicate stack ids.
    seen_ids = set()
    for s in project.stacks:
        if s.stack_id in seen_ids:
            issues.append(Issue(Severity.ERROR, f"Duplicate stack id {s.stack_id}."))
        seen_ids.add(s.stack_id)
        if s.stack_id <= 0:
            issues.append(Issue(Severity.ERROR, f"Stack id must be positive (got {s.stack_id})."))
        if s.feed_width <= 0:
            issues.append(Issue(Severity.WARNING, f"Stack {s.stack_id} has non-positive feed width."))

    stack_ids = {s.stack_id for s in project.stacks}

    # Per-component checks.
    refs_seen = set()
    for c in project.components:
        if not c.ref:
            issues.append(Issue(Severity.WARNING, "Component with empty reference designator."))
        elif c.ref in refs_seen:
            issues.append(Issue(Severity.WARNING, "Duplicate reference designator.", c.ref))
        refs_seen.add(c.ref)

        if c.stack_id is None:
            issues.append(Issue(Severity.ERROR, "No feeder/stack assigned.", c.ref))
        elif c.stack_id not in stack_ids:
            issues.append(Issue(Severity.ERROR,
                                f"Assigned to stack {c.stack_id} which is not defined.", c.ref))

        offset = library.rotation_offset_for(c.package) if library else 0.0
        angle = compute_angle(c, base_rotation=base_rot, footprint_offset=offset)
        if angle not in _ALLOWED_ANGLES:
            issues.append(Issue(Severity.WARNING,
                                f"Angle {angle} is not a cardinal 0/90/180/270.", c.ref))

        if c.skip not in (0, 1):
            issues.append(Issue(Severity.ERROR, f"Skip must be 0 or 1 (got {c.skip}).", c.ref))
        if c.head not in (1, 2):
            issues.append(Issue(Severity.WARNING, f"Unusual head number {c.head}.", c.ref))
        if not (0 < c.speed <= 100):
            issues.append(Issue(Severity.WARNING, f"Speed {c.speed} outside 1..100.", c.ref))
        if c.height <= 0:
            issues.append(Issue(Severity.WARNING, f"Height {c.height} should be > 0.", c.ref))

        for axis, v in (("X", c.x), ("Y", c.y)):
            if v != v:  # NaN
                issues.append(Issue(Severity.ERROR, f"{axis} is not a number.", c.ref))

        if library and c.package and not library.feeders.get(c.key):
            issues.append(Issue(Severity.INFO,
                                f"Footprint '{c.package}' / '{c.val}' not in library yet.", c.ref))

    return issues


def has_errors(issues: List[Issue]) -> bool:
    return any(i.severity == Severity.ERROR for i in issues)


def summarize(issues: List[Issue]) -> str:
    errors = sum(1 for i in issues if i.severity == Severity.ERROR)
    warnings = sum(1 for i in issues if i.severity == Severity.WARNING)
    infos = sum(1 for i in issues if i.severity == Severity.INFO)
    return f"{errors} error(s), {warnings} warning(s), {infos} info"
