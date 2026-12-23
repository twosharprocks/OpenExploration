"""Sequential native-resolution grayscale decoding, preserving presentation times."""
from collections import deque
import json
import re
import subprocess
from threading import Thread
from queue import Empty, Queue

import numpy as np


def decode(path, stream, stride, accept):
    info = subprocess.check_output([
        "ffprobe","-v","error","-select_streams","v","-show_streams","-of","json",str(path)])
    streams = json.loads(info)["streams"]
    if stream is not None and not 0 <= stream < len(streams):
        raise ValueError("No such video stream")
    data = []
    for i, track in enumerate(streams):
        if stream is not None and stream != i:
            continue
        if track.get("disposition",{}).get("attached_pic"):
            continue
        width,height = int(track["width"]),int(track["height"])
        if not 0 < width*height <= 100_000_000:
            raise ValueError("Unsupported video dimensions")
        vf = (f"select=not(mod(n\\,{stride}))," if stride>1 else "")+"format=gray,showinfo=checksum=0"
        args = ["ffmpeg","-hide_banner","-nostdin","-nostats","-xerror","-copyts",
                "-noautorotate","-i",str(path),"-map",f"0:v:{i}","-vf",vf,
                "-fps_mode","passthrough","-c:v","rawvideo","-pix_fmt","gray","-f","rawvideo","pipe:1"]
        stats = scan_stream(args, width, height, path.name, i, stride, accept)
        total = track.get("nb_frames")
        if total and total.isdigit() and (int(total)+stride-1)//stride != stats["count"]:
            raise ValueError("Video frame count differs from the stream header")
        data.append(dict(stream=i,container_stream=track["index"],width=width,height=height,**stats))
    if not data:
        raise ValueError("No usable video stream")
    return dict(streams=data, ffmpeg=subprocess.check_output(
        ["ffmpeg","-version"],encoding="utf8",errors="replace").splitlines()[0])


def scan_stream(args,width,height,name,i,stride,accept):
    # FFmpeg can block on a full stderr pipe. Drain showinfo concurrently with rawvideo.
    times = Queue()
    tail = deque(maxlen=6)
    def drain():
        try:
            for msg in proc.stderr:
                tail.append(msg.decode("utf8","replace").strip())
                if b"showinfo" not in msg:
                    continue
                match = re.search(rb"\bn:\s*(\d+)\s+pts:\s*(-?\d+).*?\bs:(\d+)x(\d+)",msg)
                if match:
                    times.put(tuple(map(int,match.groups())))
                tb = re.search(rb"config in time_base:\s*(\d+)/(\d+)",msg)
                if tb:
                    times.put(tuple(map(int,tb.groups())))
        finally:
            times.put(None)
    n = 0
    tb = None
    with subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as proc:
        thread = Thread(target=drain,daemon=True)
        thread.start()
        try:
            while True:
                block = proc.stdout.read(width*height)
                if not block:
                    break
                if len(block)!=width*height:
                    raise ValueError("Truncated video frame")
                item = times.get(timeout=15)
                while item and len(item)==2:
                    tb = item
                    item = times.get(timeout=15)
                if not tb or min(tb)<=0 or not item or item[0]!=n or item[2:]!=(width,height):
                    raise ValueError("Cannot confirm timestamps or video dimensions")
                timestamp = item[1]*tb[0]/tb[1]
                accept(name,i,n*stride,timestamp,np.frombuffer(block,np.uint8).reshape(height,width))
                n += 1
            proc.wait()
        except Empty as exc:
            raise ValueError("FFmpeg did not provide frame timestamps") from exc
        finally:
            if proc.poll() is None:
                proc.kill()
            thread.join()
        if proc.returncode or not n or times.get() is not None:
            raise ValueError("Incomplete video decode. "+" ".join(tail))
    return dict(count=n,time_base=tb)
