"""Opt-in path routing. Profile inspection never creates or moves files."""
from dataclasses import dataclass
import itertools
import json
import os
from pathlib import Path
import shutil
import tomllib

ROLES = ("source", "working", "cache", "output")


def _separate(roots):
    for a, b in itertools.combinations(ROLES, 2):
        if roots[a].is_relative_to(roots[b]) or roots[b].is_relative_to(roots[a]):
            raise ValueError(f"Overlapping storage roots: {a} and {b}")


def _local(path):
    if str(path).startswith(("\\\\", "//")):
        raise ValueError("Only the source root may be a network share")
    if os.name == "nt":
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) == 4:
            raise ValueError("Use local drives for working, cache and output")


@dataclass(frozen=True)
class Storage:
    profile: Path
    source: Path
    working: Path
    cache: Path
    output: Path

    @classmethod
    def load(cls, filename):
        path = Path(filename).expanduser().resolve(strict=True)
        doc = tomllib.loads(path.read_text(encoding="utf-8-sig"))
        settings = doc.get("storage")
        if not isinstance(settings, dict) or set(settings) != set(ROLES):
            raise ValueError("The [storage] table requires exactly source, working, cache and output")
        roots = {}
        for role, value in settings.items():
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"Missing storage path for {role}")
            part = Path(value).expanduser()
            if part.anchor and not part.is_absolute():
                raise ValueError(f"Use a fully qualified or relative path for {role}")
            roots[role] = Path(os.path.abspath(path.parent / part))
        _separate(roots)
        return cls(path, **roots)

    def describe(self):
        return {role: str(getattr(self, role)) for role in ROLES}

    def checked(self):
        """Resolve aliases and reject missing volumes before any writes."""
        roots = {}
        for role in ROLES:
            path = getattr(self, role)
            if role != "source":
                _local(path)
            if not Path(path.anchor).is_dir():
                raise ValueError(f"{role} volume is unavailable: {path.anchor}")
            resolved = path.resolve(strict=(role == "source"))
            if role != "source":
                _local(resolved)
            parent = next(p for p in (resolved, *resolved.parents) if p.exists())
            if not parent.is_dir():
                raise ValueError(f"{role} needs a directory: {parent}")
            roots[role] = resolved
        _separate(roots)
        return Storage(self.profile, **roots)

    def read(self, value, default="source"):
        """Explicit absolute input paths stay usable for external control files."""
        path = Path(value).expanduser()
        if path.is_absolute():
            return path
        role = default
        if path.parts and path.parts[0].startswith("@"):
            role = path.parts[0][1:]
            if role not in ROLES:
                raise ValueError(f"Unknown storage prefix @{role}")
            path = Path(*path.parts[1:])
        root = getattr(self, role)
        if path.anchor or ".." in path.parts or not (root / path).resolve().is_relative_to(root):
            raise ValueError(f"Input escapes the {role} directory: {value}")
        return root / path

    def write(self, value, role="output"):
        if role not in ROLES[1:]:
            raise ValueError("Source is read-only")
        path = self.read(value, role).resolve()
        root = getattr(self, role)
        if path == root or not path.is_relative_to(root):
            raise ValueError(f"Choose a destination inside {role}: {root}")
        _local(path)
        return path

    def scratch_env(self, run):
        """Isolate temporary files of a child process without changing the parent."""
        scratch = self.write(Path("colmap") / run, "cache")
        scratch.mkdir(parents=True)
        return dict(os.environ, TMP=str(scratch), TEMP=str(scratch), TMPDIR=str(scratch),
                    SQLITE_TMPDIR=str(scratch))

    def show(self, check=False):
        if not check:
            print(json.dumps(self.describe(), indent=2))
            return
        ready = self.checked()
        status = {}
        for key in ROLES:
            path = getattr(ready, key)
            info = dict(path=str(path), exists=path.is_dir())
            if key != "source":
                parent = next(p for p in (path, *path.parents) if p.exists())
                info["free_gib"] = round(shutil.disk_usage(parent).free / 2**30, 2)
            status[key] = info
        print(json.dumps(status, indent=2))


def configure(parser):
    parser.add_argument("--config", type=Path, default=os.environ.get("CAVEFLOW_CONFIG"),
                        help="Storage TOML profile (default CAVEFLOW_CONFIG, otherwise direct paths)")


def child_flags(storage):
    """Carry the selected profile into nested CaveFlow commands, even with an env default."""
    return ["--config", str(storage.profile)] if storage else []


def parse_paths(parser, *, raw="", cached="", writes="out", exports="", derivatives="",
                with_layout=False):
    """Route advanced CLIs. Unlisted Path inputs use the working directory."""
    configure(parser)
    args = parser.parse_args()
    profile = vars(args).pop("config")
    if profile is None:
        return (args, None) if with_layout else args
    try:
        layout = Storage.load(profile).checked()
        for name, value in vars(args).items():
            if value is None:
                continue
            if name == "assess" and isinstance(value, list):
                args.assess = [layout.read(value[0], "working"), layout.write(value[1], "working")]
                continue
            if name == "prepare" and isinstance(value, list):
                args.prepare = [str(layout.read(value[0], "working")), str(layout.read(value[1]))]
                continue
            if isinstance(value, list) and value and isinstance(value[0], Path):
                setattr(args, name, [layout.read(v, "working") for v in value])
            if not isinstance(value, Path):
                continue
            if name in writes.split():
                path = layout.write(value, "working")
            elif name in exports.split():
                path = layout.write(value)
            elif name in derivatives.split():
                path = layout.write(value, "cache")
            else:
                role = "source" if name in raw.split() else "cache" if name in cached.split() else "working"
                path = layout.read(value, role)
            setattr(args, name, path)
        return (args, layout) if with_layout else args
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
