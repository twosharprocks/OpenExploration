"""Decode a ROS1 PointCloud2 + Imu recording into a local time-indexed cache."""
import argparse
import io
import json
import hashlib
import shutil
import struct
from pathlib import Path

import numpy as np

from .bag_index import block, fields, inspect, number, stamp, take
from .__main__ import write


def messages(stream, topics):
    """Sequential ROS1 bag reader for uncompressed and LZ4 frame chunks."""
    if take(stream, 13) != b"#ROSBAG V2.0\n":
        raise ValueError("ROS1 v2 required")
    head = fields(block(stream))
    index, = struct.unpack("<Q", head[b"index_pos"])
    block(stream)
    while stream.tell() < index:
        h = fields(block(stream))
        payload = block(stream)
        if h[b"op"] != b"\x05":
            continue
        if h[b"compression"] == b"lz4":
            import lz4.frame
            payload = lz4.frame.decompress(payload)
        elif h[b"compression"] != b"none":
            raise ValueError("Unknown chunk compression")
        if len(payload) != number(h[b"size"]):
            raise ValueError("Chunk size mismatch")
        chunk = io.BytesIO(payload)
        while chunk.tell() < len(payload):
            k = fields(block(chunk))
            data = block(chunk)
            if k[b"op"] == b"\x02":
                yield topics[number(k[b"conn"])], stamp(k[b"time"]), data
    if stream.tell() != index:
        raise ValueError("Bad index offset")


def sensor_header(data):
    seq, sec, ns, n = struct.unpack_from("<4I", data)
    if n > 1024 or ns >= 10**9 or len(data) < 16+n:
        raise ValueError("Invalid ROS header")
    return seq, sec*10**9+ns, data[16:16+n].decode(), 16+n


def cloud(data, offset):
    """Read organised or flat little-endian Raven packets without losing firing times."""
    height, width, count = struct.unpack_from("<III", data, offset)
    if not 1 <= count <= 64 or not 0 < height*width <= 1000000:
        raise ValueError("Invalid point dimensions")
    i = offset + 12
    cols = {}
    for _ in range(count):
        n, = struct.unpack_from("<I", data, i)
        name = data[i+4:i+4+n].decode()
        i += 4+n
        at, kind, length = struct.unpack_from("<IBI", data, i)
        i += 9
        if name in cols or length != 1 or not 1 <= kind <= 8:
            raise ValueError("Unexpected PointField")
        cols[name] = (at, ("i1","u1","<i2","<u2","<i4","<u4","<f4","<f8")[kind-1])
    big, step, stride, n = struct.unpack_from("<BIII", data, i)
    if big or stride != width*step or n != stride*height or len(data) != i+14+n:
        raise ValueError("Invalid or unsupported point layout")
    keys = ["x","y","z","timestamp","intensity","ring"]
    if not set(keys) <= cols.keys():
        raise ValueError("Expected XYZ, timestamp, intensity and ring")
    dtype = np.dtype(dict(names=keys, offsets=[cols[k][0] for k in keys],
                          formats=[cols[k][1] for k in keys], itemsize=step))
    a = np.frombuffer(data, dtype=dtype, count=width*height, offset=i+13)
    valid = np.isfinite(a["x"]) & np.isfinite(a["y"]) & np.isfinite(a["z"])
    p = np.column_stack([a[k][valid] for k in keys]).astype("<f4")
    if not np.isfinite(p).all() or len(p) and (p[:,3].min() < -0.001 or p[:,3].max() > 0.25):
        raise ValueError("Expected relative firing times in seconds and finite attributes")
    return p, len(a)


def decode(source, out, expected=None, progress=None):
    source, out = source.resolve(), out.resolve()
    if out.exists() or out.is_relative_to(source.parent):
        raise ValueError("Use a new work directory outside the source folder")
    ancestor = next(p for p in out.parents if p.exists())
    if shutil.disk_usage(ancestor).free < 3*source.stat().st_size + 2**30:
        raise ValueError("Insufficient space")
    index = inspect(source)
    topics = {n:v["type"].split("/")[-1] for n,v in index["connections"].items()}
    if sorted(topics.values()) != ["Imu","PointCloud2"]:
        raise ValueError("Expected one Imu and one PointCloud2 connection")
    # Bound RAM by using a buffered file handle. Hash the exact input before use.
    with source.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    if expected and expected != digest:
        raise ValueError("Recording hash changed")
    before = source.stat()
    out.mkdir(parents=True)
    frames, sensors, readings, packet = set(), [], [], []
    total = 0
    sweeps=sum(index["connections"][n]["messages"] for n in topics if topics[n]=="PointCloud2")
    with source.open("rb", buffering=4*1024**2) as f, (out/"returns.f32").open("xb") as dst:
        for topic, rx, buf in messages(f, topics):
            seq, t, frame, start = sensor_header(buf)
            frames.add(frame)
            if topic == "Imu":
                vals = struct.unpack("<37d", buf[start:])
                sensors.append((seq,t,rx))
                readings.append(vals[13:16]+vals[25:28])
            else:
                points, raw = cloud(buf, start)
                packet.append((seq,t,rx,total,len(points),raw))
                if progress and len(packet)%max(100,sweeps//50)==0:
                    progress(f"Decoding sweep {len(packet):,} of {sweeps:,}")
                total += len(points)
                dst.write(points.tobytes())
    if len(frames) != 1:
        raise ValueError("Sensor frames differ, supply a calibrated transform first")
    for key,count in [("Imu",len(sensors)),("PointCloud2",len(packet))]:
        if count < 2 or count != sum(index["connections"][n]["messages"] for n in topics if topics[n]==key):
            raise ValueError(f"Missing messages for {key}")
    if not total or not np.isfinite(readings).all() or source.stat().st_mtime_ns != before.st_mtime_ns:
        raise ValueError("Missing or changing data")
    np.savez(out/"timing.npz", imu=np.array(sensors,dtype="i8"), motion=np.array(readings),
             sweeps=np.array(packet,dtype="i8"))
    report = dict(schema=1,source=source.name,sha256=digest,frame=frames.pop(),sweeps=len(packet),
                  imu=len(readings),returns=total,columns=["x","y","z","seconds","intensity","ring"])
    write(out/"decode.json",report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bag",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--sha256")
    from .storage import parse_paths
    a = parse_paths(parser, raw="bag", derivatives="output")
    print(decode(a.bag,a.output,a.sha256))


if __name__ == "__main__":
    main()
