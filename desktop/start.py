"""Native app entry point. The frozen binary is also its own export worker."""
import multiprocessing
import os
from pathlib import Path
import sys
import traceback


def start():
    multiprocessing.freeze_support()
    for name in ("stdout","stderr"):
        if getattr(sys,name) is None:
            setattr(sys,name,open(os.devnull,"w",encoding="utf8"))
    args=sys.argv[1:]
    if args[:1]==["--export-worker"]:
        from caveflow.__main__ import main
        return main(args[1:])
    if len(args)==2 and args[0]=="--check-bundle":
        root=Path(args[1]).resolve()
        root.mkdir(parents=True,exist_ok=False)
        try:
            from caveflow.tour import check_bundle
            check_bundle(root)
        except BaseException:
            (root/"failure.txt").write_text(traceback.format_exc(),encoding="utf8")
            return 1
        return 0
    from caveflow.launcher import main
    return main()


if __name__=="__main__":
    sys.exit(start())
