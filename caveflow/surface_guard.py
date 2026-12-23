"""Extract supported faces from a dense trial. Preserve coordinates and vertex colours."""
import argparse
import json
from pathlib import Path
import numpy as np
from .model import read_ply
from .__main__ import sha, write


def measure(vertices, faces, cloud, scale, workers=1):
    """Return worst probe distance, longest edge and area in metric units."""
    from scipy.spatial import cKDTree
    if (not np.isfinite(scale) or scale <= 0 or not 1 <= workers <= 16 or
            any(a.ndim != 2 or a.shape[1] != 3 or len(a) == 0 for a in (vertices, faces, cloud)) or
            not np.issubdtype(faces.dtype, np.integer) or
            faces.min() < 0 or faces.max() >= len(vertices) or
            not np.isfinite(vertices).all() or not np.isfinite(cloud).all()):
        raise ValueError("Check vertices, triangles, depth samples, scale and workers")
    tree = cKDTree(cloud)
    distances = tree.query(vertices, workers=workers)[0]
    edge, area, worst = (np.empty(len(faces)) for _ in range(3))
    for start in range(0, len(faces), 50000):
        sl = slice(start, start + 50000)
        f = faces[sl]
        xyz = vertices[f]
        delta = xyz - xyz[:, [1, 2, 0]]
        edge[sl] = np.linalg.norm(delta, axis=2).max(axis=1) * scale
        area[sl] = .5 * scale**2 * np.linalg.norm(
            np.cross(delta[:, 0], delta[:, 1]), axis=1)
        probes = np.concatenate((xyz - .5 * delta, xyz.mean(axis=1, keepdims=True)), axis=1)
        middle = tree.query(probes, workers=workers)[0]
        worst[sl] = scale * np.maximum(distances[f].max(axis=1), middle.max(axis=1))
    return worst, edge, area


def screen(worst, edge, area, tolerance, max_edge):
    if (not np.isfinite([tolerance, max_edge]).all() or min(tolerance, max_edge) <= 0 or
            worst.shape != edge.shape or edge.shape != area.shape or
            not all(np.isfinite(a).all() for a in (worst, edge, area))):
        raise ValueError("Invalid support measurements or limits")
    mask = (worst <= tolerance) & (edge <= max_edge) & (area > 0)
    if not mask.any():
        raise ValueError("No triangles survived. Review units, data and thresholds")
    return mask


def save_mesh(file, vertices, colours, faces):
    """Write a triangle PLY in source units, retaining the original face order."""
    used, ids = np.unique(faces.ravel(), return_inverse=True)
    verts = np.empty(len(used), dtype=[('xyz', '<f4', 3), ('rgb', 'u1', 3)])
    verts['xyz'], verts['rgb'] = vertices[used], colours[used]
    tri = np.empty(len(faces), dtype=[('n', 'u1'), ('ids', '<i4', 3)])
    tri['n'], tri['ids'] = 3, ids.reshape(-1, 3)
    header = f"""ply
format binary_little_endian 1.0
element vertex {len(used)}
property float x
property float y
property float z
property uchar red
property uchar green
property uchar blue
element face {len(faces)}
property list uchar int vertex_indices
end_header
"""
    with file.open('xb') as f:
        f.write(header.encode('ascii'))
        verts.tofile(f)
        tri.tofile(f)
    return used


def run(source, edge, output, scale, tolerance, max_edge, workers=1):
    root, output = source.resolve(), output.resolve()
    if output.exists() or output.is_relative_to(root):
        raise ValueError("Use a fresh output outside the dense trial")
    record = root/'run.json'
    before = sha(record)
    info = json.loads(record.read_bytes())['outputs'][str(edge)]
    folder = root/str(edge)
    mesh, cloud = folder/'mesh.ply', folder/'fused.ply'

    def confirm():
        if sha(record) != before or sha(mesh) != info['mesh'] or sha(cloud) != info['cloud']:
            raise ValueError("Dense trial hash mismatch")

    confirm()
    xyz, rgb, faces = read_ply(mesh)
    samples, _, triangles = read_ply(cloud)
    if faces is None or rgb is None or triangles is not None:
        raise ValueError("Expected a coloured triangle mesh and a fused point cloud")
    dist, lengths, areas = measure(xyz, faces, samples, scale, workers)
    keep = screen(dist, lengths, areas, tolerance, max_edge)
    confirm()
    output.mkdir(parents=True)
    used = save_mesh(output/'mesh.ply', xyz, rgb, faces[keep])
    check, colour, index = read_ply(output/'mesh.ply')
    if (not np.array_equal(check, xyz[used]) or not np.array_equal(colour, rgb[used]) or
            not np.array_equal(used[index], faces[keep])):
        raise ValueError("Export failed verification")
    evidence = output/'faces.npz'
    np.savez_compressed(evidence, retained=keep, max_distance_m=dist,
                        max_edge_m=lengths, area_m2=areas, original_vertices=used)
    result = dict(status='EXPERIMENTAL', source=before, edge=edge, input_mesh=info['mesh'],
                  cloud=info['cloud'], metres_per_unit=scale, tolerance_m=tolerance,
                  edge_limit_m=max_edge, original=len(keep), retained=int(keep.sum()),
                  original_area_m2=float(areas.sum()), retained_area_m2=float(areas[keep].sum()),
                  removed_by_distance=int((dist > tolerance).sum()),
                  removed_for_length_only=int(((dist <= tolerance) & (lengths > max_edge)).sum()),
                  code=sha(Path(__file__)), mesh=sha(output/'mesh.ply'), evidence=sha(evidence))
    write(output/'run.json', result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('edge', type=int)
    parser.add_argument('output', type=Path)
    parser.add_argument('--metres-per-unit', required=True, type=float)
    parser.add_argument('--tolerance-m', required=True, type=float)
    parser.add_argument('--max-edge-m', required=True, type=float)
    parser.add_argument('--workers', default=1, type=int)
    from .storage import parse_paths
    args = parse_paths(parser, writes="output")
    try:
        result = run(args.source, args.edge, args.output, args.metres_per_unit,
                     args.tolerance_m, args.max_edge_m, args.workers)
        print(f"Retained {result['retained']} of {result['original']} faces")
    except (ImportError, ValueError, OSError, KeyError) as e:
        parser.error(str(e))


if __name__ == '__main__':
    main()
