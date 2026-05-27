"""Simplified TSN/network scheduler with per-link calendars.

Each directed link owns a sorted list of reserved intervals. A frame's
transmission on a link reserves [start, end) and no two reservations on
the same link may overlap. A frame walks its route hop-by-hop, with hop
h+1 starting no earlier than hop h finishes (store-and-forward).

Earliest-feasible insertion: at each hop, find the earliest gap of the
required duration starting no earlier than the frame's release on that
hop.

This module is intentionally headers/IFG-agnostic. Add overhead by
modifying tx_duration_ms or wrapping it in a richer policy.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Mapping, Tuple

from .models import DirectedLink, Frame, Job, JobDependency, StreamInstance, TransmissionSegment


def tx_duration_ms(size_bytes: int, rate_bps: float) -> float:
    """Pure store-and-forward bit-time. No headers, no IFG (Layer 1)."""
    return (size_bytes * 8.0) / rate_bps * 1000.0


@dataclass
class LinkCalendar:
    """Sorted, non-overlapping (start, end) reservations on one directed link."""
    link: DirectedLink
    reservations: List[Tuple[float, float]] = field(default_factory=list)

    def earliest_slot(self, earliest_start: float, duration: float) -> float:
        """Return the earliest start time >= earliest_start that fits."""
        t = earliest_start
        for s, e in self.reservations:
            if t + duration <= s + 1e-12:
                return t
            if t < e:
                t = e
        return t

    def reserve(self, start: float, end: float) -> None:
        idx = 0
        while idx < len(self.reservations) and self.reservations[idx][0] < start - 1e-12:
            idx += 1
        self.reservations.insert(idx, (start, end))


def schedule_frame(
    frame: Frame,
    earliest_at_src_ms: float,
    calendars: Dict[Tuple[str, str], LinkCalendar],
) -> float:
    """Place one frame across its route. Returns final-hop arrival time."""
    t = earliest_at_src_ms
    segments: List[TransmissionSegment] = []
    for link in frame.route.links:
        cal = calendars[(link.src, link.dst)]
        dur = tx_duration_ms(frame.size_bytes, link.rate_bps)
        start = cal.earliest_slot(t, dur)
        end = start + dur
        cal.reserve(start, end)
        segments.append(TransmissionSegment(link=link, start_ms=start, end_ms=end))
        t = end
    frame.segments = segments
    return segments[-1].end_ms


def schedule_streams(
    streams: List[StreamInstance],
    jobs: Mapping[str, Job],
    links: List[DirectedLink],
    dependencies: List[JobDependency],
) -> Dict[Tuple[str, str], LinkCalendar]:
    """Standalone stream scheduler with the conservative producer-deadline bound.

    NOTE: the main Layer 1 pipeline no longer calls this — streams are now
    scheduled inline by ``edf_scheduler.simulate_edf`` using each producer's
    actual finish time. This function is kept as a directly-callable utility
    for tests and offline analyses that want the conservative bound.

    Frame availability on the first hop is bounded below by the producer
    job's absolute deadline. Frames within one stream are scheduled in index
    order, so frame i+1 cannot overtake frame i on the destination link.
    Streams are processed in producer-deadline order (ties on producer
    release and then on stream_id) for determinism.
    """
    calendars: Dict[Tuple[str, str], LinkCalendar] = {
        (ln.src, ln.dst): LinkCalendar(link=ln) for ln in links
    }

    def stream_key(s: StreamInstance):
        pj = jobs[s.producer_job_id]
        return (pj.deadline_ms, pj.release_ms, s.stream_id)

    for stream in sorted(streams, key=stream_key):
        pj = jobs[stream.producer_job_id]
        earliest = pj.deadline_ms  # conservative safe data-availability bound

        prev_first_hop_end = earliest
        for frame in stream.frames:
            schedule_frame(frame, prev_first_hop_end, calendars)
            prev_first_hop_end = frame.segments[0].end_ms

    return calendars
