"""Plan a scoped card ingest, then copy to a fresh destination and verify by readback."""
import argparse
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import shutil

from .__main__ import sha, write


def scan(source):
    if not source.is_dir():
        raise ValueError("Expected an accessible folder")
    files, folders = {}, []
    def visit(folder):
        for p in sorted(folder.iterdir()):
            if p.is_symlink() or p.resolve() != p or getattr(p.stat(), "st_file_attributes", 0) & 1024:
                raise ValueError(f"Linked entries cannot be ingested {p}")
            name = p.relative_to(source).as_posix()
            if p.is_dir():
                folders.append(name)
                visit(p)
            elif p.is_file():
                st = p.stat()
                files[name] = (st.st_size, st.st_mtime_ns)
            else:
                raise ValueError(f"Unsupported entry {p}")
    visit(source)
    if not files:
        raise ValueError("Empty source")
    names = [n.casefold() for n in [*files, *folders]]
    if len(set(names)) != len(names):
        raise ValueError("Case collision on destination")
    return files, folders


def ingest(source, destination, receipt, reserve, copy=False):
    source, dest, receipt = (p.resolve() for p in (source, destination, receipt))
    if (dest.is_relative_to(source) or source.is_relative_to(dest)
            or receipt.is_relative_to(source) or receipt.is_relative_to(dest)
            or not dest.parent.is_dir() or not receipt.parent.is_dir()
            or dest.exists() or receipt.exists()):
        raise ValueError("Use a fresh archive folder and separate receipt under existing parents")
    files, folders = scan(source)
    total = sum(size for size, _ in files.values())
    free = shutil.disk_usage(dest.parent).free
    if not 0 <= reserve <= 1_000_000 or total + reserve * 2**30 > free:
        raise ValueError("Insufficient space for the copy and reserve")
    print(f"{len(files)} files, {total} bytes, {free/2**30:.2f} GiB free at destination")
    if not copy:
        return
    hashes = {}
    dest.mkdir()
    for folder in folders:
        (dest/folder).mkdir()
    for name, (size, _) in files.items():
        if shutil.disk_usage(dest).free < size + reserve * 2**30:
            raise ValueError("Archive reserve reached")
        src, out = source/name, dest/name
        if src.resolve() != src or out.resolve() != out:
            raise ValueError("Changed path")
        h = hashlib.sha256()
        with src.open("rb") as reader, out.open("xb") as writer:
            while chunk := reader.read(4*1024**2):
                h.update(chunk)
                if writer.write(chunk) != len(chunk):
                    raise OSError("Short write")
            writer.flush()
            os.fsync(writer.fileno())
        if out.stat().st_size != size:
            raise ValueError(f"Size mismatch at {name}")
        hashes[name] = h.hexdigest()
    if (files, folders) != scan(source):
        raise ValueError("Source changed during ingest")
    archived, directories = scan(dest)
    if directories != folders or archived.keys() != files.keys():
        raise ValueError("Archive membership mismatch")
    for name, digest in hashes.items():
        if sha(dest/name) != digest:
            raise ValueError(f"Failed readback at {name}")
    write(receipt, dict(sha256=hashes, bytes=total, metadata=files, directories=folders,
                        verified_utc=datetime.now(timezone.utc).isoformat(),
                        scope="Source stream compared with a full archive readback"))
    print(f"Verified {len(hashes)} files")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "destination", "receipt"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--reserve-gib", type=float, default=50)
    parser.add_argument("--copy", action="store_true", help="Copy now. Default is a size check only")
    from .storage import parse_paths
    a = parse_paths(parser, raw="source", writes="destination", exports="receipt")
    try:
        ingest(a.source, a.destination, a.receipt, a.reserve_gib, a.copy)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
