"""
core/triage.py — Pre-batch cover check
========================================
Turns measurements into findings: covers that would render badly, look alike
or overwrite each other.  Pure logic; ``core.pipeline.check_covers`` reads the
files.  The check only reports, it never changes or skips a cover.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

from core.models import ProfileGeometry

_MIN_CONTRAST    = 0.02   # below: practically a single colour
_MIN_SHARPNESS   = 0.12   # below: visibly out of focus (sharp artwork measures 0.16 or more)
_MAX_ENLARGEMENT = 1.25   # above: the box face shows the missing pixels
_MAX_DISTORTION  = 1.15   # above: stretched artwork looks wrong (scans of one format vary less)
_MAX_DISTANCE    = 6      # of 64 fingerprint bits; at most this many differ = look-alike


@dataclass(frozen=True)
class CoverStats:
    """Measurements of one readable cover (see ``engine.measure``)."""
    width:       int
    height:      int
    contrast:    float
    sharpness:   float
    fingerprint: int

    @property
    def blank(self) -> bool:
        return self.contrast < _MIN_CONTRAST


@dataclass
class TriageReport:
    """Findings of one check; paths are relative to the covers directory."""
    total:     int
    problems:  dict[str, list[str]] = field(default_factory=dict)
    similar:   list[list[str]]      = field(default_factory=list)
    conflicts: list[list[str]]      = field(default_factory=list)
    small:     list[Path]           = field(default_factory=list)   # also listed in ``problems``
    copied:    str                  = ""   # what happened to the small covers, when asked to copy

    @property
    def clean(self) -> bool:
        return not (self.problems or self.similar or self.conflicts)

    def lines(self) -> list[str]:
        """The report as text; the CLI and the GUI both show these lines."""
        out = [f"⚠  {path}: {', '.join(found)}" for path, found in sorted(self.problems.items())]
        out += [f"≈  look alike: {', '.join(group)}" for group in self.similar]
        out += [f"⚠  same output file, only one survives: {', '.join(group)}"
                for group in self.conflicts]
        if self.copied:
            out.append(self.copied)
        out.append(
            f"■  {self.total} cover(s) checked — {len(self.problems)} with problems, "
            f"{len(self.similar)} look-alike group(s), {len(self.conflicts)} name conflict(s)"
        )
        return out


def build_report(
    stats:      dict[Path, CoverStats],
    unreadable: dict[Path, str],
    geom:       ProfileGeometry,
) -> TriageReport:
    """Classify every cover.  *unreadable* maps a path to the reason it cannot be opened."""
    problems = {p.as_posix(): [f"unreadable ({why})"] for p, why in unreadable.items()}
    for path, s in stats.items():
        if found := _problems(s, geom):
            problems[path.as_posix()] = found

    outputs: dict[Path, list[str]] = {}
    for path in sorted([*stats, *unreadable]):
        outputs.setdefault(path.with_suffix(""), []).append(path.as_posix())

    return TriageReport(
        total     = len(stats) + len(unreadable),
        problems  = problems,
        # Blank covers all look alike; they are already reported as blank.
        similar   = _similar({p.as_posix(): s.fingerprint for p, s in stats.items() if not s.blank}),
        conflicts = [group for group in outputs.values() if len(group) > 1],
        small     = sorted(p for p, s in stats.items()
                           if not s.blank and _enlargement(s, geom) > _MAX_ENLARGEMENT),
    )


def _enlargement(s: CoverStats, geom: ProfileGeometry) -> float:
    """How many times the cover must grow to fill the box face."""
    if geom.needs_logo(s.width, s.height):
        return 0   # the cover is only a blurred background
    q = geom.cover_quad
    return max(
        max(math.dist(q.tl, q.tr), math.dist(q.bl, q.br)) / s.width,
        max(math.dist(q.tl, q.bl), math.dist(q.tr, q.br)) / s.height,
    )


def _problems(s: CoverStats, geom: ProfileGeometry) -> list[str]:
    if s.blank:
        return ["blank"]   # "small" or "blurry" would be noise
    found = []
    enlargement = _enlargement(s, geom)
    if enlargement > _MAX_ENLARGEMENT:
        found.append(f"small ({s.width}x{s.height}, enlarged {enlargement:.1f}x)")
    # Without the real proportions there is nothing to compare: perspective narrows the quad.
    # A label is never the shape of the cover.
    if geom.cover_aspect is not None and geom.spine_quad is not None:
        ratio = s.width / s.height / geom.cover_aspect
        if max(ratio, 1 / ratio) > _MAX_DISTORTION:
            found.append(f"wrong shape for this box ({s.width}x{s.height}, "
                         f"{'too wide' if ratio > 1 else 'too tall'})")
    if s.sharpness < _MIN_SHARPNESS and not geom.needs_logo(s.width, s.height):
        found.append("blurry")
    return found


def _similar(fingerprints: dict[str, int]) -> list[list[str]]:
    """Group covers whose fingerprints are close to that of the group's first cover."""
    groups: list[tuple[int, list[str]]] = []
    for path, fp in sorted(fingerprints.items()):
        for first, group in groups:
            if (first ^ fp).bit_count() <= _MAX_DISTANCE:
                group.append(path)
                break
        else:
            groups.append((fp, [path]))
    return [group for _, group in groups if len(group) > 1]
