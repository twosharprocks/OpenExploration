"""Read image membership, poses and surviving track IDs from a COLMAP binary model."""
import struct
from pathlib import Path
import numpy as np


def views(model, *, with_camera=False):
    """Read registered poses and tracks, optionally including their camera IDs."""
    result = {}
    with (Path(model)/"images.bin").open("rb") as stream:
        count, = struct.unpack("<Q",stream.read(8))
        for _ in range(count):
            info = struct.unpack("<I7dI",stream.read(64))
            key = bytearray()
            while True:
                b = stream.read(1)
                if not b or len(key)>4096:
                    raise ValueError("Bad image name in sparse model")
                if b == bytes(1):
                    break
                key.extend(b)
            name = key.decode("utf8")
            if (not name or name in result or "\n" in name or "\r" in name
                    or ".." in Path(name).parts or Path(name).anchor):
                raise ValueError("Invalid or duplicate model path")
            n, = struct.unpack("<Q",stream.read(8))
            if n > 10_000_000:
                raise ValueError("Oversize feature block")
            matches = np.fromfile(stream,dtype=[("xy","<f8",2),("point","<i8")],count=n)
            if len(matches)!=n:
                raise ValueError("Truncated feature block")
            view = (info[1:8],set(matches["point"][matches["point"]>=0].tolist()))
            result[name] = view + (info[8],) if with_camera else view
        if stream.read(1) or not result:
            raise ValueError("Unexpected binary model length")
    return result


def neighbours(data, seed, size, excluded=()):
    """Grow a connected co-visibility group without outside positions or timestamps."""
    if seed not in data or seed in excluded or not 2 <= size <= len(data):
        raise ValueError("Invalid anchor or group size")
    chosen = [seed]
    pool = sorted(set(data)-set(excluded)-{seed})
    support = {k:0 for k in pool}
    while len(chosen)<size:
        anchor = data[chosen[-1]][1]
        for k in support:
            support[k] += len(anchor & data[k][1])
        if not support or max(support.values()) == 0:
            raise ValueError("Insufficient connected views")
        best = max(support,key=support.get)
        chosen.append(best)
        del support[best]
    return chosen
