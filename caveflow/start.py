"""Prompt-driven local launcher. No GUI or network required."""
from pathlib import Path
import subprocess
import sys


def ask(prompt):
    while True:
        value = input(prompt+" > ").strip().strip('"')
        if value:
            return value


def command(read=ask):
    task = read("1 Survey CSV   2 Metric PLY   3 Inventory folder   4 Verify folder   5 Photo pilot   6 Register PLY   7 A2 map recipe   8 Synthetic demo")
    if task=="8":
        return [sys.executable, "-m", "caveflow", "demo", read("New output folder")]
    cmd = {"1":"survey","2":"surface","3":"inventory","4":"verify","5":"sparse","6":"surface","7":"maps"}[task]
    src = Path(read("Source file or folder")).expanduser()
    out = read("Manifest filename" if task in ("3","4") else "New output folder")
    args = [sys.executable,"-m","caveflow",cmd,str(src),str(Path(out).expanduser())]
    if task in ("1","2","6"):
        args += ["--title",read("Review title")]
    if task=="2":
        if read("Confirmed metres and Z up? Type YES to continue")!="YES":
            raise ValueError("Use option 6 with controls to register an unknown frame")
        args.append("--metres-z-up")
    if task=="6":
        args += ["--controls",read("Fit and check controls CSV")]
        mode = read("Type SCALE for unscaled imagery or RIGID for metric data")
        if mode=="SCALE":
            args.append("--solve-scale")
        elif mode!="RIGID":
            raise ValueError("Select SCALE or RIGID")
    if task in ("1","6"):
        args += ["--limit",read("Review tolerance in metres chosen before fitting")]
    if task=="5":
        if read("Single ordinary perspective camera only. Type YES to confirm")!="YES":
            raise ValueError("Read the camera guide first")
        args += ["--colmap",read("COLMAP executable or colmap if on PATH")]
    return args


if __name__=="__main__":
    try:
        args = command()
        print("Selected arguments",args[3:])
        if ask("Type RUN to begin")=="RUN":
            sys.exit(subprocess.call(args))
    except (KeyError,ValueError,EOFError,KeyboardInterrupt) as e:
        sys.exit(f"Stopped. Check your selection. {e}")
