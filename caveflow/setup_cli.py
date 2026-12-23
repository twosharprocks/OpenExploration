"""Project preparation commands, independent of scientific imports."""
import json
from pathlib import Path
from . import doctor, inspection, planning, project
from .coverage_stop import DEFAULT_MIN_IMPROVEMENT_PCT, threshold

COMMANDS = {"init":"Create a local project without copying inputs",
            "process":"Check, step through or resume a saved project",
            "inspect":"List input types, metadata and possible conflicts",
            "plan":"Check requirements and preview steps without processing",
            "doctor":"Check installed software and available space",
            "launcher":"Open the desktop project launcher"}


def configure(sub):
    for task, help_text in COMMANDS.items():
        p=sub.add_parser(task,help=help_text, description=help_text)
        if task=="launcher":
            continue
        p.add_argument("--json",action="store_true",help="Print machine-readable results")
        if task=="doctor":
            continue
        p.add_argument("project",type=Path,help="Local project directory")
        if task=="process":
            mode=p.add_mutually_exclusive_group()
            mode.add_argument("--next",dest="action",action="store_const",const="next")
            mode.add_argument("--run",dest="action",action="store_const",const="run")
            p.set_defaults(action="status")
            p.add_argument("--new",action="store_true",help="Start a separate run and retain existing results")
            p.add_argument("--metres-z-up",action="store_true",default=None,help="Confirm every selected PLY frame")
            p.add_argument("--limit",type=float,help="Survey tolerance in metres for a new run (default 0.10)")
            from .pilots import CAMERAS, MODES
            p.add_argument("--raven",action="store_true",help="Track each compatible Raven sensor bag")
            p.add_argument("--photos",choices=MODES,help="Underwater camera photos only. Dense pauses for inspection.")
            p.add_argument("--camera",choices=CAMERAS)
            p.add_argument("--params",help="Comma-separated lens parameters")
            p.add_argument("--reserve-gib",type=float,help="Reconstruction reserve per drive (default 50)")
            continue
        if task=="init":
            p.add_argument("--source",action="append",nargs=2,metavar=("TYPE","FOLDER"),default=[],
                           help="Repeat for each folder. Add :dry or :wet to the type. Choices: "+", ".join(project.KINDS))
            p.add_argument("--min-improvement-pct",type=threshold,default=DEFAULT_MIN_IMPROVEMENT_PCT)
        else:
            p.add_argument("--samples",type=int,default=0,help="Read image or video metadata for up to 50 files per folder")
            p.add_argument("--hash-photos",action="store_true",help="Compare same-size photo contents with SHA-256")
            p.add_argument("--save",action="store_true",help="Keep a new private JSON report beside project.json")


def run(args, layout):
    if args.task=="launcher":
        from .launcher import main
        return main(layout)
    if args.task=="doctor":
        report=doctor.diagnose(layout=layout)
        print(json.dumps(report,indent=2) if args.json else doctor.describe(report))
        return 0 if report["ready"] else 2
    if layout:
        layout=layout.checked()
    if args.task=="init":
        rows=[]
        for declared, folder in args.source:
            kind,_,medium=declared.partition(":")
            rows.append(project.source(kind,folder,medium or "unknown",layout))
        report=project.save(project.make(args.project,rows,args.min_improvement_pct,layout),layout=layout)
        print(json.dumps(report,indent=2) if args.json else "Created "+report["project"])
        return 0
    info=project.load(args.project,layout)
    if args.task=="process":
        from . import processing
        if args.action=="status" and (args.new or args.metres_z_up or args.limit is not None):
            raise ValueError("Choose --next or --run with processing options")
        cfg={key:getattr(args,key) for key in ("photos","camera","params","reserve_gib") if getattr(args,key) is not None}
        if args.raven:
            cfg["raven"]=True
        state=processing.run(info,layout,action=args.action,metric=args.metres_z_up,
                             limit=args.limit,fresh=args.new,reconstruction=cfg or None)
        print(json.dumps(state,indent=2) if args.json else processing.describe(state))
        return 2 if state["status"] in ("Changed","Stopped","Retry","Interrupted") else 0
    report=inspection.inspect(info,args.samples,args.hash_photos)
    if args.task=="plan":
        report=planning.plan(info,report,doctor.diagnose(info["project"],layout))
    if args.save:
        report["saved_as"]=str(project.save_report(info,report,layout))
    print(json.dumps(report,indent=2) if args.json else planning.describe(report))
    if args.save and not args.json:
        print("Saved",report["saved_as"])
    return 0 if report["complete"] and not report.get("blockers") else 2
