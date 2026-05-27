"""Build StreamInstances and Frames for inter-ECU dependencies only.

A stream is created exactly for one selected job-level dependency whose
producer and consumer live on different ECUs. Same-ECU (local) deps do
NOT get a stream; they are enforced by data-aware EDF only.

Frame splitting: stream data size is partitioned into MTU-sized chunks,
with a possibly smaller tail frame. Frames inherit the stream's route.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Mapping, Tuple

from .models import Frame, Job, JobDependency, Route, StreamInstance, Task


DEFAULT_MTU_BYTES = 1500


def _frames_for_payload(
    stream_id: str, size_bytes: int, mtu_bytes: int, route: Route
) -> List[Frame]:
    """Split `size_bytes` into MTU-sized frames; tail frame may be smaller."""
    if size_bytes <= 0:
        return []
    frames: List[Frame] = []
    remaining = size_bytes
    idx = 0
    while remaining > 0:
        chunk = min(mtu_bytes, remaining)
        frames.append(
            Frame(
                frame_id=f"{stream_id}__f{idx}",
                stream_id=stream_id,
                frame_idx=idx,
                size_bytes=chunk,
                route=route,
            )
        )
        remaining -= chunk
        idx += 1
    return frames


def build_streams(
    dependencies: Iterable[JobDependency],
    jobs: Dict[str, Job],
    tasks_by_name: Mapping[str, Task],
    routes: Mapping[Tuple[str, str], Route],
    mtu_bytes: int = DEFAULT_MTU_BYTES,
) -> List[StreamInstance]:
    """Create one StreamInstance per inter-ECU dependency.

    routes maps (src_ecu, dst_ecu) -> Route. Local (same-ECU) deps and
    deps with zero payload size produce no stream.

    Side effect: sets dep.stream_id for each inter-ECU dep that gets one.
    """
    streams: List[StreamInstance] = []

    for dep in dependencies:
        if dep.is_local:
            continue

        pj = jobs[dep.producer_job_id]
        cj = jobs[dep.consumer_job_id]
        producer_task = tasks_by_name[pj.task]
        payload = int(producer_task.output_sizes.get(cj.task, 0))

        route = routes.get((pj.ecu, cj.ecu))
        if route is None:
            raise KeyError(
                f"No route given for ECU pair {pj.ecu} -> {cj.ecu}"
            )

        stream_id = f"S__{pj.job_id}__to__{cj.job_id}"
        frames = _frames_for_payload(stream_id, payload, mtu_bytes, route)

        streams.append(
            StreamInstance(
                stream_id=stream_id,
                producer_job_id=pj.job_id,
                consumer_job_id=cj.job_id,
                src_ecu=pj.ecu,
                dst_ecu=cj.ecu,
                route=route,
                size_bytes=payload,
                mtu_bytes=mtu_bytes,
                frames=frames,
            )
        )
        dep.stream_id = stream_id

    return streams
