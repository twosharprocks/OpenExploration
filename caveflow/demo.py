"""Run the same synthetic examples from a checkout or an installed distribution."""
import json
from pathlib import Path


def build(out, run, flags):
    if (Path(__file__).parent / "samples").is_dir():
        from .samples import floor
    else:
        # The source checkout keeps the same examples next to the package.
        import importlib.util
        path = Path(__file__).resolve().parents[1]/"examples"/"floor.py"
        spec = importlib.util.spec_from_file_location("synthetic_floor", path)
        floor = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(floor)

    out.mkdir(parents=True)
    inputs = out / "generated"
    floor.generate(inputs)
    shots = inputs / "shots.csv"
    with shots.open("xb") as stream:
        stream.write(Path(floor.__file__).with_name("shots.csv").read_bytes())
    for command, source, name, title, options in (
        ("survey", shots, "loop", "Practice loop", ["--limit", "0.10"]),
        ("surface", inputs/"floor.ply", "relief", "Synthetic floor", ["--metres-z-up"]),
    ):
        result = run([*flags, command, str(source), str(out/name), "--title", title, *options])
        if result:
            return result
    loop = json.loads((out/"loop"/"run.json").read_bytes())
    gap = max(loop["raw_cycle_misclosures_m"].values())
    print(f"Survey loop closure error before adjustment: {100 * gap:.2f} cm")
    print("Open", out/"relief"/"map.pdf", "and look for the oval opening.")
    print("Each example includes a model.glb and a private run.json.")
    return 0
