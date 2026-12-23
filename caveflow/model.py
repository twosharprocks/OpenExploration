"""Bounded PLY interchange and self-contained glTF 2.0 binary output."""
import json
import struct
import numpy as np


def read_ply(path, *, max_vertices=3_000_000, max_faces=2_000_000):
    types = dict(float="f4", double="f8", uchar="u1", int="i4", uint="u4",
                 short="i2", ushort="u2", char="i1", float32="f4", float64="f8",
                 int32="i4", uint32="u4", uint8="u1")
    with path.open("rb") as f:
        def line():
            b = f.readline(8192)
            if not b or len(b) == 8192:
                raise ValueError("Invalid PLY row")
            return b.decode("ascii").strip()
        if line() != "ply":
            raise ValueError("Expected PLY")
        fmt = line()
        binary = fmt == "format binary_little_endian 1.0"
        if not binary and fmt != "format ascii 1.0":
            raise ValueError("Export ASCII or little-endian PLY")
        n, nf, props, element, indices = 0, 0, [], "", None
        for _ in range(256):
            p = line().split()
            if not p or p[0] in ("comment", "obj_info"):
                continue
            if p == ["end_header"]:
                break
            if len(p) == 3 and p[:2] == ["element", "vertex"] and not element:
                element, n = p[1], int(p[2])
            elif len(p) == 3 and p[:2] == ["element", "face"] and element == "vertex":
                element, nf = p[1], int(p[2])
            elif p[0] == "property" and element == "vertex" and len(p)==3 and p[1] in types:
                props.append((p[2], "<"+types[p[1]]))
            elif (p[:2] == ["property", "list"] and len(p)==5 and element=="face"
                  and types.get(p[2]) in ("u1","i4","u4") and types.get(p[3]) in ("i4","u4")
                  and p[4] in ("vertex_indices", "vertex_index") and indices is None):
                count_type, indices = "<"+types[p[2]], "<"+types[p[3]]
            else:
                raise ValueError(f"Unsupported PLY declaration {p}")
        else:
            raise ValueError("Missing PLY header end")
        if not 0 < n <= max_vertices or not 0 <= nf <= max_faces or (nf and not indices):
            raise ValueError("Check counts or export a smaller review tile")
        dt = np.dtype(props)
        if not set("xyz") <= set(dt.names):
            raise ValueError("Missing XYZ")
        if binary:
            data = np.fromfile(f, dtype=dt, count=n)
            if len(data)!=n:
                raise ValueError("Truncated vertices")
            data = {k:data[k] for k in dt.names}
        else:
            def values(width, count):
                for _ in range(count):
                    v = line().split()
                    if len(v)!=width:
                        raise ValueError("Check ASCII row length and triangulate faces")
                    yield from v
            raw = np.fromiter(values(len(props), n), float).reshape(n, -1)
            data = dict(zip(dt.names, raw.T))
        xyz = np.column_stack([data[k] for k in "xyz"]).astype(float)
        if not np.isfinite(xyz).all():
            raise ValueError("Remove invalid vertices from a derived copy")
        rgb = None
        keys = ("red","green","blue")
        if any(k in data for k in keys):
            if not all(k in data and dt[k]==np.dtype("u1") for k in keys):
                raise ValueError("Use complete unsigned byte RGB")
            rgb = np.column_stack([data[k] for k in keys])
            if not np.array_equal(rgb, rgb.astype("u1")):
                raise ValueError("Check RGB ranges")
            rgb = rgb.astype("u1")
        faces = None
        if nf:
            if binary:
                a = np.fromfile(f, dtype=[("size",count_type),("ids",indices,(3,))], count=nf)
                if len(a)!=nf or np.any(a["size"]!=3):
                    raise ValueError("Expected complete triangles")
                faces = a["ids"].astype(np.int64)
            else:
                a = np.fromiter(values(4,nf), np.int64).reshape(-1,4)
                if np.any(a[:,0]!=3):
                    raise ValueError("Triangulate the mesh first")
                faces = a[:,1:]
            if faces.min()<0 or faces.max()>=n:
                raise ValueError("Invalid face index")
        if f.read(1).strip():
            raise ValueError("Unexpected PLY data")
    return xyz, rgb, faces


def glb(path, xyz, rgb, indices, mode):
    # Z-up to glTF Y-up, local metres
    positions = xyz[:,[0,2,1]].astype("<f4")
    positions[:,2] *= -1
    if not np.isfinite(positions).all():
        raise ValueError("Coordinates outside float32 range")
    views, accessors, payload = [], [], bytearray()

    def add(array, kind, component, **extra):
        b = array.tobytes()
        views.append(dict(buffer=0, byteOffset=len(payload), byteLength=len(b),
                          target=34963 if kind=="SCALAR" else 34962))
        payload.extend(b)
        accessors.append(dict(bufferView=len(views)-1, componentType=component,
                              count=len(array), type=kind, **extra))
        return len(accessors)-1

    attrs = {"POSITION":add(positions,"VEC3",5126,min=positions.min(0).tolist(),
                            max=positions.max(0).tolist())}
    s = rgb.astype(np.float32)/255
    linear = np.where(s<=0.04045, s/12.92, ((s+0.055)/1.055)**2.4)
    attrs["COLOR_0"] = add(linear.astype("<f4"), "VEC3", 5126)
    primitive = dict(attributes=attrs, mode=mode, material=0)
    if indices is not None:
        primitive["indices"] = add(indices.ravel().astype("<u4"), "SCALAR", 5125)
    doc = dict(asset=dict(version="2.0",generator="OpenExploration"), scene=0,
               scenes=[dict(nodes=[0])], nodes=[dict(mesh=0)],
               meshes=[dict(primitives=[primitive])],
               materials=[dict(doubleSided=True,extensions={"KHR_materials_unlit":{}})],
               extensionsUsed=["KHR_materials_unlit"], buffers=[dict(byteLength=len(payload))],
               bufferViews=views, accessors=accessors)
    head = json.dumps(doc,allow_nan=False).encode()
    head += b" " * (-len(head)%4)
    with path.open("xb") as out:
        out.write(struct.pack("<4sIIII", b"glTF",2,28+len(head)+len(payload),len(head),0x4E4F534A))
        out.write(head)
        out.write(struct.pack("<I4s",len(payload),b"BIN\0"))
        out.write(payload)
