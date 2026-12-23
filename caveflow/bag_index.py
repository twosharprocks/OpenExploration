"""Read ROS 1 bag v2 index summaries without replaying sensor data."""
import argparse
import io
from pathlib import Path
import struct

from .__main__ import write


def take(f, length):
    if length > 16 * 1024**2:
        raise ValueError("Unexpected index field length")
    data = f.read(length)
    if len(data) != length:
        raise ValueError("Truncated index")
    return data


def block(f):
    return take(f, struct.unpack("<I", take(f, 4))[0])


def fields(data):
    f = io.BytesIO(data)
    result = {}
    while f.tell() < len(data):
        key, _, value = block(f).partition(b"=")
        if not _ or key in result:
            raise ValueError("Invalid or duplicate field")
        result[key] = value
    return result


def stamp(value):
    sec, nano = struct.unpack("<II", value)
    if nano >= 10**9:
        raise ValueError("Invalid timestamp")
    return sec * 10**9 + nano


def number(value):
    return struct.unpack("<I", value)[0]


def inspect(path):
    """Read file header and terminal index only. Times are ROS recording times."""
    size = path.stat().st_size
    with path.open("rb") as f:
        if take(f, 13) != b"#ROSBAG V2.0\n":
            raise ValueError("Expected ROS bag v2")
        h = fields(block(f))
        start, = struct.unpack("<Q", h[b"index_pos"])
        if h[b"op"] != b"\x03" or not f.tell() < start < size:
            raise ValueError("Missing or invalid final index")
        f.seek(start)
        connections = {}
        for _ in range(number(h[b"conn_count"])):
            conn = fields(block(f))
            info = fields(block(f))
            key = number(conn[b"conn"])
            if conn[b"op"] != b"\x07" or key in connections:
                raise ValueError("Expected a unique connection")
            connections[key] = dict(topic=conn[b"topic"].decode(), type=info[b"type"].decode(), messages=0)
        times = []
        previous = 0
        for _ in range(number(h[b"chunk_count"])):
            chunk = fields(block(f))
            pos, = struct.unpack("<Q", chunk[b"chunk_pos"])
            first, last = stamp(chunk[b"start_time"]), stamp(chunk[b"end_time"])
            if chunk[b"op"] != b"\x06" or not previous < pos < start or last < first:
                raise ValueError("Invalid chunk index")
            previous = pos
            times.append((first, last))
            counts = block(f)
            if len(counts) != 8*number(chunk[b"count"]):
                raise ValueError("Invalid message counts")
            for key, count in struct.iter_unpack("<II", counts):
                connections[key]["messages"] += count
        if not times or f.read(1):
            raise ValueError("Empty or inconsistent index")
    first = min(t[0] for t in times)
    last = max(t[1] for t in times)
    gaps = [(a[1], b[0]-a[1]) for a,b in zip(times, times[1:])]
    return dict(bytes=size, connections=connections, chunks=len(times),
                first_ns=first, last_ns=last, duration_s=(last-first)/1e9,
                reversed_starts=sum(a[0] > b[0] for a,b in zip(times,times[1:])),
                max_chunk_gap_s=max([0]+[g for _,g in gaps])/1e9,
                gaps_over_1s=[dict(at_s=(t-first)/1e9, duration_s=g/1e9) for t,g in gaps if g>10**9])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("output", type=Path, help="New JSON file outside the recording tree")
    from .storage import parse_paths
    a = parse_paths(p, raw="directory", exports="output")
    try:
        root = a.directory.resolve()
        if a.output.resolve().is_relative_to(root) or a.output.exists():
            raise ValueError("Use a new output outside the source")
        logs = {}
        for path in sorted(root.rglob("*.bag")):
            if not path.resolve().is_relative_to(root) or not path.is_file():
                raise ValueError(f"Unexpected recording path {path}")
            try:
                logs[path.relative_to(root).as_posix()] = inspect(path)
            except (KeyError, ValueError, struct.error) as exc:
                raise ValueError(f"{path.name} has an unreadable index ({exc})") from exc
        if not logs:
            raise ValueError("No bag files found")
        write(a.output, dict(recordings=logs, scope="Chunk metadata only. Payload integrity and tracking remain untested."))
        print(f"Read indexes for {len(logs)} recordings")
    except (OSError, ValueError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
