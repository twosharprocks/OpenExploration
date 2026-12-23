"""Build one native, relocatable CaveFlow app. Run with the installed package and -I."""
from importlib import metadata
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import zipfile

ROOT=Path(__file__).resolve().parent.parent


def notices(folder):
    """Carry bundled distribution notices, including bundled native libraries."""
    folder.mkdir()
    shutil.copyfile(ROOT/"LICENSE",folder/"OpenExploration.txt")
    for d in metadata.distributions():
        package=d.metadata["Name"]
        if package.lower() in {"pip","wheel","pyinstaller","pyinstaller-hooks-contrib","altgraph","macholib","pefile","pywin32-ctypes"}:
            continue
        records=[package+" "+d.version]
        for f in d.files or ():
            if f.name.lower().startswith(("license","notice","copying","copyright")) and f.suffix.lower() in ("",".md",".txt",".rst",".rtf"):
                records.append(str(f)+"\n"+d.locate_file(f).read_text("utf8",errors="replace"))
        if len(records)==1:
            records.append(d.metadata.get("License") or d.metadata.get("License-Expression",""))
        (folder/(package+".txt")).write_text("\n\n".join(records),encoding="utf8")
    import tkinter
    tcl=Path(tkinter.Tcl().eval("info library"))
    for path in [tcl,*tcl.parent.glob("tk8*")]:
        if (path/"license.terms").exists():
            shutil.copyfile(path/"license.terms",folder/(path.name+".txt"))
    for path in (Path(sys.base_prefix)/"LICENSE.txt",Path(os.__file__).parent/"LICENSE.txt",
                 Path(sys.base_prefix)/"LICENSE",Path(sys.base_prefix)/"Resources"/"License.rtf"):
        if path.is_file():
            shutil.copyfile(path,folder/("Python"+(path.suffix or ".txt")))
            break


def run(target):
    import caveflow
    if not sys.flags.isolated or Path(caveflow.__file__).is_relative_to(ROOT/"caveflow"):
        raise RuntimeError("Install CaveFlow in a clean build environment and use python -I")
    target.mkdir(parents=True,exist_ok=False)
    dist=target/"dist"
    system=platform.system()
    machine=platform.machine().lower().replace("amd64","x86_64").replace("aarch64","arm64")
    name=f"CaveFlow-{caveflow.__version__}-{system.replace('Darwin','macOS')}-{machine}"
    licences=target/"notices"
    notices(licences)
    cmd=[sys.executable,"-I","-m","PyInstaller","--onedir","--windowed","--noupx",
         "--name","CaveFlow","--specpath",str(target),"--distpath",str(dist),
         "--workpath",str(target/"work"),"--log-level","WARN",
         "--add-data",str(licences)+os.pathsep+"notices",
         "--collect-data","caveflow","--collect-data","reportlab",
         "--hidden-import","caveflow.samples.floor","--hidden-import","scipy.spatial",
         "--hidden-import","lz4.frame","--hidden-import","cv2","--copy-metadata","lz4"]
    if system=="Linux":
        # Pillow's native Tk bridge imports this helper dynamically on Linux.
        cmd.extend(["--hidden-import","PIL._tkinter_finder","--hidden-import","PIL._imagingtk"])
    if system=="Darwin":
        cmd.extend(["--osx-bundle-identifier","org.openexploration.caveflow"])
    subprocess.run([*cmd,str(ROOT/"desktop"/"start.py")],cwd=target,check=True)
    unpack=target/"Extracted app"
    unpack.mkdir()
    if system=="Darwin":
        archive=target/(name+".zip")
        subprocess.run(["ditto","-c","-k","--keepParent",dist/"CaveFlow.app",archive],check=True)
        subprocess.run(["ditto","-x","-k",archive,unpack],check=True)
        exe=unpack/"CaveFlow.app/Contents/MacOS/CaveFlow"
    elif system=="Linux":
        archive=target/(name+".tar.gz")
        subprocess.run(["tar","-czf",archive,"-C",dist,"CaveFlow"],check=True)
        subprocess.run(["tar","-xzf",archive,"-C",unpack],check=True)
        exe=unpack/"CaveFlow/CaveFlow"
    else:
        archive=Path(shutil.make_archive(str(target/name),"zip",dist,"CaveFlow"))
        with zipfile.ZipFile(archive) as z:
            z.extractall(unpack)
        exe=unpack/"CaveFlow/CaveFlow.exe"
    smoke=target/"Offline demo"
    env={k:v for k,v in os.environ.items() if not k.startswith(("PYTHON","CAVEFLOW_","_PYI_")) and
         k not in ("VIRTUAL_ENV","TCL_LIBRARY","TK_LIBRARY","TCLLIBPATH")}
    env["PATH"]=os.environ["SystemRoot"]+r"\System32" if system=="Windows" else "/usr/bin:/bin"
    result=subprocess.run([exe,"--check-bundle",smoke],cwd=unpack,env=env,timeout=180)
    if result.returncode or not (smoke/"verified.json").is_file():
        if (smoke/"failure.txt").exists():
            print((smoke/"failure.txt").read_text("utf8"))
        raise RuntimeError(f"Standalone exercise failed ({result.returncode})")
    report=json.loads((smoke/"verified.json").read_bytes())
    if report["version"]!=caveflow.__version__ or not report["frozen"]:
        raise RuntimeError("Unexpected runtime")
    with archive.open("rb") as f:
        checksum=hashlib.file_digest(f,"sha256").hexdigest()
    publish=target/"artifacts"
    publish.mkdir()
    shutil.copyfile(archive,publish/archive.name)
    (publish/(archive.name+".sha256")).write_text(checksum+"  "+archive.name+"\n",encoding="ascii")
    print(report,archive.name,checksum)


if __name__=="__main__":
    run(Path(sys.argv[1]).resolve())
