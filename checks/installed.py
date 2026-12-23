"""Check the actual installed distribution outside the source tree, using synthetic data."""
from collections import Counter, defaultdict
import hashlib
import os
from importlib import metadata
import json
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

import caveflow


ROOT = Path(__file__).resolve().parents[1]


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def check_opening(triangles):
    """The synthetic floor must have an outside edge plus one open hole."""
    edges = Counter()
    for a, b, c in triangles:
        for i, j in ((a,b), (b,c), (c,a)):
            edges[tuple(sorted((i,j)))] += 1
    boundary = defaultdict(set)
    for (a,b), count in edges.items():
        check(a != b and count in (1,2), "Degenerate or non-manifold edge")
        if count == 1:
            boundary[a].add(b)
            boundary[b].add(a)
    check(all(len(v)==2 for v in boundary.values()), "Broken boundary")
    remaining = set(boundary)
    loops = []
    while remaining:
        todo = [remaining.pop()]
        size = 0
        while todo:
            size += 1
            for item in boundary[todo.pop()] & remaining:
                remaining.remove(item)
                todo.append(item)
        loops.append(size)
    check(len(loops) == 2, "Expected two boundary loops on the synthetic floor")
    print("Floor boundary lengths in edges", sorted(loops))


def verify(folder, mode):
    record = json.loads((folder / "run.json").read_text(encoding="utf8"))
    for name in ("model.glb", "map.pdf"):
        data = (folder / name).read_bytes()
        check(hashlib.sha256(data).hexdigest() == record["outputs"][name], name)
    check((folder / "map.pdf").read_bytes().startswith(b"%PDF-"), "Invalid PDF")
    data = (folder / "model.glb").read_bytes()
    magic, version, total, length, kind = struct.unpack_from("<4sIIII", data)
    check((magic, version, total, kind) == (b"glTF", 2, len(data), 0x4E4F534A), "GLB header")
    model = json.loads(data[20:20+length])
    primitive = model["meshes"][0]["primitives"][0]
    check(primitive.get("mode", 4) == mode, "Unexpected geometry")
    n = model["accessors"][primitive["attributes"]["POSITION"]]["count"]
    check(n == record["vertices"] and n > 0, "Unexpected vertex count")
    if mode == 4:
        indices = model["accessors"][primitive["indices"]]
        view = model["bufferViews"][indices["bufferView"]]
        offset = 20 + length
        size, chunk = struct.unpack_from("<I4s", data, offset)
        check(chunk == b"BIN\0" and offset+8+size == total, "Unexpected geometry buffer")
        start = offset + 8 + view.get("byteOffset",0)
        check(indices["componentType"] == 5125 and view["byteLength"] == 4*indices["count"],
              "Unexpected triangle index layout")
        raw = data[start:start+view["byteLength"]]
        check(len(raw) == view["byteLength"] and len(raw)%12 == 0, "Broken triangle data")
        check(all(k < n for (k,) in struct.iter_unpack("<I", raw)), "Invalid vertex reference")
        check_opening(struct.iter_unpack("<III", raw))
    elif mode == 1:
        gap = max(record["raw_cycle_misclosures_m"].values())
        check(abs(gap - 0.032668) < 1e-6 and n == 11, "Unexpected practice survey")
    print(folder.name, n, "vertices")


def run(dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    pkg = Path(caveflow.__file__).resolve().parent
    check(pkg != ROOT / "caveflow", "Use a non-editable installation and python -I")
    check(caveflow.__version__ == metadata.version("openexploration-caveflow"), "Version mismatch")
    for worker in ("compare_surfaces", "camera_distances", "measure_photo_pairs", "refine_measure"):
        source = ROOT / "tools" / (worker + ".py")
        installed = pkg / "blender_tools" / source.name
        check(installed.read_bytes() == source.read_bytes(), "Missing or altered Blender worker " + worker)
    def launch(*args):
        env = os.environ.copy()
        env.pop("CAVEFLOW_CONFIG", None)
        subprocess.run([sys.executable, "-I", *args], cwd=dest.parent, check=True, env=env)
    launch("-m", "caveflow", "demo", dest)
    launch("-m", "caveflow", "init", dest/"project", "--source", "auto", dest/"generated")
    launch("-m", "caveflow", "inspect", dest/"project", "--save")
    reports=list((dest/"project").glob("inspect-*.json"))
    check(len(reports)==1, "Missing inspection receipt")
    report=json.loads(reports[0].read_bytes())
    check(report["complete"] and report["sources"][0]["types"]=={"survey":1,"ply":1},
          "Bundled survey and PLY must both be recognised")
    check((dest/"generated/shots.csv").read_bytes() == (ROOT/"examples/shots.csv").read_bytes(),
          "Installed survey sample differs from the source")
    verify(dest/"loop", 1)
    verify(dest/"relief", 4)
    launch("-m","caveflow","process",dest/"project","--next","--metres-z-up")
    path=dest/"project"/"guided"/"r000001"/"run-000001"/"state.json"
    first=json.loads(path.read_bytes())
    check(first["done"]==1,"Expected a single checkpoint")
    launch("-m","caveflow","process",dest/"project","--run")
    final=json.loads(path.read_bytes())
    check(final["status"]=="Complete" and final["done"]==5,"Incomplete guided run")
    check(first["rows"][0]==final["rows"][0],"First stage was repeated")
    for row in final["rows"]:
        if row["kind"] in ("survey","surface"):
            verify(Path(row["folder"])/"export",1 if row["kind"]=="survey" else 4)
    print("Verified installed examples and four Blender workers")


if __name__ == "__main__":
    if len(sys.argv) == 2:
        output = Path(sys.argv[1]).resolve()
        run(output)
    elif len(sys.argv) == 1:
        with TemporaryDirectory() as tmp:
            run(Path(tmp)/"demo")
    else:
        sys.exit("Supply one new directory or omit it for a temporary check.")
