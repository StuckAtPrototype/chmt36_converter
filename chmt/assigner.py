"""Automatic feeder/reel ("stack") assignment.

Groups components by ``package|val`` and assigns each group a stack number.
Stack numbers come from the persistent library when the part has been seen
before (so the same part always lands on the same physical reel across
designs); otherwise a fresh id is allocated and remembered.
"""

from __future__ import annotations

import re
from typing import Dict, List

from .library import FeederEntry, Library
from .models import Component, FeederStack, Project


def guess_feed_width(package: str) -> int:
    """Best-effort tape feed pitch (mm) from the footprint name.

    Most parts ride 4mm-pitch tape; modules need 12mm and larger ICs 8mm.
    These match the conventions seen in the reference file and are always
    editable per-stack afterwards.
    """
    p = (package or "").lower()
    if "module" in p or "esp32" in p:
        return 12
    if any(k in p for k in ("qfn", "dfn", "lga", "scd4", "ens161", "vcnl")):
        return 8
    return 4


def short_comment(package: str, val: str) -> str:
    """A compact human label for the feeder, e.g. '0603 10uF'."""
    m = re.search(r"_(0201|0402|0603|0805|1206|1210)", package or "")
    size = m.group(1) if m else ""
    label = " ".join(part for part in (size, (val or "").strip()) if part)
    return label or (package or "").strip()


def auto_assign(project: Project, library: Library,
                apply_defaults: bool = True) -> List[str]:
    """Give every component a feeder, WITHOUT disturbing existing reels.

    This is **non-destructive and idempotent**:

    * Reels already defined in the project (e.g. imported from a known-good
      CHM file) are never renumbered, dropped or zeroed.
    * Components that already sit on a valid reel keep it; another component of
      the same part inherits that same reel.
    * Only parts that still have no reel get one - from the library when known
      (preserving its real pick offsets / feed width / number), otherwise the
      lowest free number, appended to the list.

    Returns the keys that were not found in the library (new footprints) so the
    GUI can flag them. When ``apply_defaults`` is true, also fills in
    skip/speed/height defaults.
    """
    existing_ids = {s.stack_id for s in project.stacks}
    used_ids: set = set(existing_ids)
    key_to_stack: Dict[str, int] = {}

    # Preserve current valid assignments (and let same-part parts share them).
    for comp in project.components:
        if comp.stack_id in existing_ids:
            key_to_stack.setdefault(comp.key, comp.stack_id)
    used_ids |= set(key_to_stack.values())

    # Unique part keys in first-seen order, with a representative component.
    keys_in_order: List[str] = []
    sample: Dict[str, Component] = {}
    for comp in project.components:
        if comp.key not in sample:
            sample[comp.key] = comp
            keys_in_order.append(comp.key)

    new_keys: List[str] = []

    def next_free() -> int:
        i = 1
        while i in used_ids:
            i += 1
        used_ids.add(i)
        return i

    # Pass 1: reserve library-defined stack ids that are still free.
    for key in keys_in_order:
        if key in key_to_stack:
            continue
        entry = library.feeders.get(key)
        if entry and entry.stack_id not in used_ids:
            key_to_stack[key] = entry.stack_id
            used_ids.add(entry.stack_id)

    # Pass 2: allocate the lowest free id for everything still unassigned.
    for key in keys_in_order:
        if key in key_to_stack:
            continue
        if library.feeders.get(key) is None:
            new_keys.append(key)
        key_to_stack[key] = next_free()

    # Append stacks only for ids that don't exist yet (never touch the rest).
    have = {s.stack_id for s in project.stacks}
    for key in keys_in_order:
        sid = key_to_stack[key]
        if sid in have:
            continue
        comp = sample[key]
        entry = library.feeders.get(key)
        if entry is not None:
            project.stacks.append(FeederStack(
                stack_id=sid, pick_x=entry.pick_x, pick_y=entry.pick_y,
                feed_width=entry.feed_width,
                comment=entry.comment or short_comment(comp.package, comp.val),
            ))
        else:
            project.stacks.append(FeederStack(
                stack_id=sid, feed_width=guess_feed_width(comp.package),
                comment=short_comment(comp.package, comp.val),
            ))
        have.add(sid)
    project.stacks.sort(key=lambda s: s.stack_id)

    # Assign components and fill defaults.
    for comp in project.components:
        comp.stack_id = key_to_stack[comp.key]
        if apply_defaults:
            comp.height = comp.height or library.default_height
            comp.speed = comp.speed or library.default_speed
            if library.should_skip(comp.ref, comp.package):
                comp.skip = 1

    return new_keys


def learn_into_library(project: Project, library: Library) -> None:
    """Persist the project's current assignments back into the library."""
    stack_lookup = {s.stack_id: s for s in project.stacks}
    seen_keys: Dict[str, int] = {}
    for comp in project.components:
        if comp.stack_id is None:
            continue
        seen_keys[comp.key] = comp.stack_id
    for key, stack_id in seen_keys.items():
        stack = stack_lookup.get(stack_id)
        if stack is None:
            continue
        library.remember_feeder(
            key,
            FeederEntry(
                stack_id=stack_id,
                feed_width=stack.feed_width,
                pick_x=stack.pick_x,
                pick_y=stack.pick_y,
                comment=stack.comment,
            ),
        )
