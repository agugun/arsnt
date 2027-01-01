"""arsnt command line: setup helpers (servers are started by the MCP client)."""
from __future__ import annotations

import argparse
import os
import sys
import shutil
import subprocess
from pathlib import Path

from . import __version__
from .core import config as cfgmod
from .core import db

def _version_line() -> str:
    from .release import describe
    try:
        return describe()
    except Exception:       # never let git trouble break the command line
        return f"arsnt {__version__}"


MODEL_KINDS = ("fluid", "geo", "res", "well")   # res: the dynamic model (SCAL, rock, contacts, regions) on a geo grid


def cmd_init_db(args):
    cfg = cfgmod.load(args.config)
    db.init_db(cfg.database)
    for sub in ("inbox", "models", "decks", "qc", "debug"):
        (cfg.file_store / sub).mkdir(parents=True, exist_ok=True)
    print(f"database created: {cfg.database}\nfile store: {cfg.file_store}")


def cmd_doctor(args):
    """Check the prerequisites the servers need."""
    ok = True

    def check(name, fn, fix=None):
        nonlocal ok
        try:
            detail = fn()
            print(f"[ok]   {name}: {detail}")
        except Exception as e:  # noqa: BLE001
            ok = False
            print(f"[FAIL] {name}: {e}")
            if fix:
                print(f"       install: {fix}")

    extras = 'pipx install --force "arsnt[geo,opm]" (or pip install "arsnt[geo,opm]" in its virtual environment)'

    cfg = None
    try:
        cfg = cfgmod.load(args.config)
        cp = cfgmod.find_path(args.config)
        import os
        why = ("--config" if args.config else "ARSNT_CONFIG" if os.environ.get("ARSNT_CONFIG") else
               "the default workspace, ~/.config/arsnt/arsnt.toml" if cp and cfgmod.USER_CONFIG.is_file()
               and cp == cfgmod.USER_CONFIG.resolve() else "this folder")
        print(f"[ok]   config: database={cfg.database}  ({cp}, from {why})")
    except Exception as e:  # noqa: BLE001
        ok = False
        print(f"[FAIL] config: {e}")
    check("java", lambda: next(line for line in subprocess.run(["java", "-version"], capture_output=True, text=True, check=True).stderr.splitlines() if "version" in line),
          "Java 17, for NeqSim: sudo apt install openjdk-17-jre-headless")
    check("neqsim", lambda: __import__("neqsim").__name__ and "importable", extras)
    flow = cfg.flow_bin if cfg else "flow"
    check("opm parser (opm.io)", lambda: __import__("opm.io") and "importable", extras)
    check("lasio, segyio (LAS and SEG-Y catalog)", lambda: __import__("lasio") and __import__("segyio")
          and "importable", extras)

    def simulator():
        if shutil.which(flow):
            return f"flow binary: {shutil.which(flow)}"
        __import__("opm.simulators")
        return "opm.simulators Python bindings (flow binary not on PATH; optional)"
    check("OPM simulator", simulator, "OPM Flow: sudo add-apt-repository ppa:opm/ppa && sudo apt install "
                                      "libopm-simulators-bin (or the opm extra: " + extras + ")")

    def resinsight():
        from .viewer import find_resinsight, install_hint
        exe = find_resinsight(cfg.resinsight_bin if cfg else None)
        if exe:
            return exe + (" (ResInsight for Windows)" if exe.lower().endswith(".exe") else "")
        raise FileNotFoundError("not found (optional, to view runs): " + install_hint())
    try:
        print(f"[ok]   ResInsight: {resinsight()}")
    except FileNotFoundError as e:
        print(f"[warn] ResInsight: {e}")
    from .doctor import studio                  # optional, like OPM Flow and ResInsight: never fails doctor (#402)
    st, detail = studio()
    print(f"[{st}]{' ' * (5 - len(st))}ARSNT Studio: {detail}")
    if cfg:
        check("database", lambda: "exists" if not db.missing(cfg.database) else (_ for _ in ()).throw(FileNotFoundError("run: arsnt init-db")))

    # the agents: the workspace is --workspace, or the folder of the config when setup made it (it has .mcp.json)
    from .doctor import agents_report, format_report
    cp = cfgmod.find_path(args.config)
    ws = Path(args.workspace).expanduser() if args.workspace else (cp.parent if cp else None)
    if ws is not None and (ws / ".mcp.json").is_file():
        from .setup import SKILLS
        from .clients import parse
        try:
            clients = parse(getattr(args, "client", None))
        except ValueError as e:
            raise SystemExit(f"arsnt doctor: {e}") from None
        r = agents_report(ws, cfg, SKILLS, deep=args.deep, clients=clients)
        if args.json:
            import json
            print(json.dumps(r, indent=2, default=str))
        else:
            print(format_report(r, verbose=args.verbose))
        ok = ok and r["status"] != "fail"
    elif ws and (ws / ".arsnt-cli").is_file() and not args.client:
        print("[info] command-line workspace (no AI client)")
    elif args.workspace:
        ok = False
        print(f"[FAIL] agents: {ws} has no .mcp.json (not a workspace made by arsnt setup)")
    else:
        print("[info] agents: no workspace found next to the config (run in the workspace, or pass --workspace)")
    raise SystemExit(0 if ok else 1)


def cmd_res_template(args):
    from .res.scal_excel import write_template
    print(f"SCAL template written: {write_template(args.out, example=args.example)}  (put it in the study's inbox, "
          "then arsnt data load)")


def cmd_fluid_template(args):
    from .fluid.excel import write_template
    print(f"template written: {write_template(args.out, example=args.example, unit_system=args.unit_system)}")


def cmd_fluid_build(args):
    import json

    from .fluid.excel import read_lab_report
    from .fluid.pipeline import build_fluid_model
    from .core.errors import ToolError
    from .servers.data_server import DataService
    from .servers.pvt_server import PVTService

    cfg = cfgmod.load(args.config)
    fi, gaps = read_lab_report(args.input)
    if args.check:
        print(json.dumps({"gaps": gaps, "fluid_input": fi}, indent=2, default=str))
        return
    opts = {"eos": args.eos, "volume_shift": args.volume_shift, "pseudo_components": args.pseudo_components}
    if args.no_eos_regression:
        opts["eos_regression"] = False
    if args.no_recombination:
        opts["recombination"] = False
    try:
        r = build_fluid_model(fi, args.name, data=DataService("fluid", cfg), pvt=PVTService(cfg), options=opts,
                              origin=args.origin, user_description=args.description, gaps=gaps,
                              allow_default_stages=args.allow_default_stages,
                              accept_tolerance_miss=args.accept_tolerance_miss)
    except ToolError as e:
        r = e.to_dict()
    print(json.dumps(r, indent=2, default=str))
    raise SystemExit(0 if r.get("ok") else 2)


def cmd_fluid_qc_data(args):
    """Declared read-only dataset transport for Studio, never a QC/approval writer."""
    import json
    import sqlite3

    from .fluid.qc_data import read_workspace_fluid_qc_data

    try:
        cfg = cfgmod.load(args.config)
        result = read_workspace_fluid_qc_data(cfg, args.version_id)
        rendered = json.dumps(result, indent=2, allow_nan=False)
    except (sqlite3.Error, OSError, ValueError, LookupError, RuntimeError, TypeError, OverflowError) as e:
        print(str(e), file=sys.stderr)
        raise SystemExit(1) from None
    print(rendered)



def cmd_fluid_preflight(args):
    """Read-only preflight; accept draft intents via bounded standard input."""
    import json
    import sqlite3

    from .fluid.preflight_transport import MAX_REQUEST_BYTES, parse_request, preflight_response

    try:
        if sys.stdin.isatty():
            raise ValueError("pipe the fluid preflight JSON request via stdin")
        request = parse_request(sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1))
        cfg = cfgmod.load(args.config)
        result = preflight_response(cfg, request)
        rendered = json.dumps(result, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    except (sqlite3.Error, OSError, ValueError, LookupError, RuntimeError, TypeError, OverflowError) as e:
        print(str(e), file=sys.stderr)
        raise SystemExit(1) from None
    print(rendered)


def cmd_fluid_review_data(args):
    """Read-only review transport; no build, submission or acceptance."""
    import json
    import sqlite3

    from .fluid.review_transport import read_review_evidence, read_review_summary

    try:
        cfg = cfgmod.load(args.config)
        if args.scope_evidence:
            result = read_review_evidence(cfg, args.version_id, args.review_id,
                                          args.scope, args.inventory_sha256)
        else:
            result = read_review_summary(cfg, args.version_id, args.review_id)
        rendered = json.dumps(result, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    except (sqlite3.Error, OSError, ValueError, LookupError, RuntimeError, TypeError, OverflowError) as e:
        print(str(e), file=sys.stderr)
        raise SystemExit(1) from None
    print(rendered)

def cmd_fluid_auto_review(args):
    """Read the current submission's automatic draft evidence; never write."""
    import json
    import sqlite3
    from .fluid.auto_review_transport import read_auto_review

    try:
        result = read_auto_review(cfgmod.load(args.config), args.version_id)
        rendered = json.dumps(result, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    except (sqlite3.Error, OSError, ValueError, LookupError, RuntimeError, TypeError, OverflowError) as e:
        print(str(e), file=sys.stderr)
        raise SystemExit(1) from None
    print(rendered)


def cmd_fluid_auto_qc_lifecycle(args):
    """Read capture lifecycle or explicitly retry the exact submitted revision."""
    import json
    import sqlite3
    from .fluid.auto_review_transport import RetryRefused, read_auto_qc_status, retry_auto_qc
    from .fluid.review_registry import SubmissionChanged

    try:
        cfg = cfgmod.load(args.config)
        if args.retry:
            result = retry_auto_qc(cfg, args.version_id, args.report_id, args.submitted_at)
        else:
            result = read_auto_qc_status(cfg, args.version_id)
        rendered = json.dumps(result, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    except (sqlite3.Error, OSError, ValueError, LookupError, RuntimeError, TypeError, OverflowError) as e:
        # Do not expose raw file errors or configuration paths on this transport.
        print(str(e) if isinstance(e, (RetryRefused, SubmissionChanged)) else
              "Automatic fluid QC operation refused; inspect Core diagnostics.", file=sys.stderr)
        raise SystemExit(1) from None
    print(rendered)


def cmd_model_auto_qc(args):
    """#669: a geological, rock or well submission's automatic QC, read, or captured again for the exact current
    submission. Never a decision."""
    import json
    import sqlite3
    from .core import auto_qc
    from .core.errors import ToolError

    try:
        cfg = cfgmod.load(args.config)
        if args.retry:
            result = auto_qc.retry(cfg, args.kind, args.version_id, args.report_id, args.submitted_at)
        else:
            result = auto_qc.status(cfg, args.kind, args.version_id)
        rendered = json.dumps(result, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    except ToolError as e:
        print(e.message, file=sys.stderr)
        raise SystemExit(1) from None
    except auto_qc.CaptureFailed as e:
        print(f"automatic {args.kind} QC not captured: {e} (recorded as failed)", file=sys.stderr)
        raise SystemExit(1) from None
    except (sqlite3.Error, OSError, ValueError, LookupError, RuntimeError, TypeError, OverflowError):
        print(f"Automatic {args.kind} QC operation refused; inspect Core diagnostics.", file=sys.stderr)
        raise SystemExit(1) from None
    print(rendered)


def _auto_qc_parsers(sub, kind: str) -> None:
    """auto-qc-status and retry-auto-qc for a geo, res or well version (#669), as fluid has them (#624)."""
    x = sub.add_parser("auto-qc-status", help="read the automatic QC capture of a version's submission (no writes)")
    x.add_argument("version_id", type=int)
    x.add_argument("--json", action="store_true", required=True)
    x.set_defaults(fn=cmd_model_auto_qc, kind=kind, retry=False)
    x = sub.add_parser("retry-auto-qc", help="capture the automatic QC of the exact current submission again "
                                             "(not approval)")
    x.add_argument("version_id", type=int)
    x.add_argument("--report-id", type=int, required=True)
    x.add_argument("--submitted-at", required=True)
    x.add_argument("--json", action="store_true", required=True)
    x.set_defaults(fn=cmd_model_auto_qc, kind=kind, retry=True)


def cmd_fluid_review_receipt(args):
    """Explicit receipt registration or read-only historical lookup; never a decision."""
    import json
    import sqlite3

    from .fluid.review_receipt_transport import review_receipt

    try:
        cfg = cfgmod.load(args.config)
        result = review_receipt(cfg, args.version_id, args.review_id, args.inventory_sha256,
                                register=args.register_receipt)
        rendered = json.dumps(result, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    except (sqlite3.Error, OSError, ValueError, LookupError, RuntimeError, TypeError, OverflowError) as e:
        print(str(e), file=sys.stderr)
        raise SystemExit(1) from None
    print(rendered)


def cmd_res_qc_data(args):
    """Declared read-only rock dataset transport for Studio, never a QC/approval writer (#475)."""
    import json
    import sqlite3

    from .res.qc_data import read_workspace_rock_qc_data

    try:
        cfg = cfgmod.load(args.config)
        result = read_workspace_rock_qc_data(cfg, args.version_id)
        rendered = json.dumps(result, indent=2, allow_nan=False)
    except (sqlite3.Error, OSError, ValueError, LookupError, RuntimeError, TypeError, OverflowError) as e:
        print(str(e), file=sys.stderr)
        raise SystemExit(1) from None
    print(rendered)


def cmd_well_qc_data(args):
    """Declared read-only well dataset transport for Studio, never a QC/approval writer (#512)."""
    import json
    import sqlite3

    from .well.qc_data import read_workspace_well_qc_data

    try:
        cfg = cfgmod.load(args.config)
        result = read_workspace_well_qc_data(cfg, args.version_id)
        rendered = json.dumps(result, indent=2, allow_nan=False)
    except (sqlite3.Error, OSError, ValueError, LookupError, RuntimeError, TypeError, OverflowError) as e:
        print(str(e), file=sys.stderr)
        raise SystemExit(1) from None
    print(rendered)


def cmd_results_qc_data(args):
    """Declared read-only simulation run QA/QC dataset transport for Studio (#518 / #442)."""
    import json
    import sqlite3

    from .sim.qc_data import read_workspace_sim_qc_data

    try:
        cfg = cfgmod.load(args.config)
        result = read_workspace_sim_qc_data(cfg, args.run_id)
        rendered = json.dumps(result, indent=2, allow_nan=False)
    except (sqlite3.Error, OSError, ValueError, LookupError, RuntimeError, TypeError, OverflowError) as e:
        print(str(e), file=sys.stderr)
        raise SystemExit(1) from None
    print(rendered)


def cmd_results_state(args):
    """A run's restart state: its report steps and cell keywords, or one keyword at one step as a layer, row or
    column slice (#546). Read-only; inactive cells are null."""
    import json
    import sqlite3

    from .sim.state import read_workspace_state

    axis = next(((a, getattr(args, a)) for a in ("layer", "row", "column") if getattr(args, a) is not None), (None, None))
    try:
        cfg = cfgmod.load(args.config)
        result = read_workspace_state(cfg, args.run_id, args.step, args.kw, *axis, region=args.region)
        rendered = json.dumps(result, indent=2, allow_nan=False)
    except (sqlite3.Error, OSError, ValueError, LookupError, RuntimeError, TypeError, OverflowError) as e:
        print(str(e), file=sys.stderr)
        raise SystemExit(1) from None
    print(rendered)


def cmd_deck_init_state(args):
    """A deck's initial state from its initialization view: the cell keywords, or one as a layer, row or column slice
    (#747). Read-only; inactive cells are null."""
    import json
    import sqlite3

    from .core.errors import ToolError
    from .deck.init_state import read_workspace_init_state

    axis = next(((a, getattr(args, a)) for a in ("layer", "row", "column") if getattr(args, a) is not None),
                (None, None))
    try:
        cfg = cfgmod.load(args.config)
        result = read_workspace_init_state(cfg, args.deck_id, args.kw, *axis, region=args.region)
        rendered = json.dumps(result, indent=2, allow_nan=False)
    except (ToolError, sqlite3.Error, OSError, ValueError, LookupError, RuntimeError, TypeError, OverflowError) as e:
        print(str(e), file=sys.stderr)
        raise SystemExit(1) from None
    print(rendered)


def cmd_deck_init_zones(args):
    """Fluids in place and regions of a deck's initial state by zone and by layer (#757). Read-only."""
    from .deck.init_zones import read_workspace_init_zones
    _print_init(args, read_workspace_init_zones)


def cmd_deck_init_mobile_water(args):
    """Water that can flow above the OWC in a deck's initial state (#766). Read-only."""
    from .deck.init_mobile_water import read_workspace_mobile_water
    _print_init(args, read_workspace_mobile_water)


def _print_init(args, read) -> None:
    """What `read` gives of the deck's initialization view, as JSON; a refusal on stderr with exit 1."""
    import json
    import sqlite3

    from .core.errors import ToolError

    try:
        rendered = json.dumps(read(cfgmod.load(args.config), args.deck_id), indent=2, allow_nan=False)
    except (ToolError, sqlite3.Error, OSError, ValueError, LookupError, RuntimeError, TypeError, OverflowError) as e:
        print(str(e), file=sys.stderr)
        raise SystemExit(1) from None
    print(rendered)


def cmd_deck_qc_data(args):
    """Declared read-only initialization & FIP QA/QC dataset transport for Studio (#522 / #441)."""
    import json
    import sqlite3

    from .deck.qc_data import read_workspace_init_qc_data

    try:
        cfg = cfgmod.load(args.config)
        result = read_workspace_init_qc_data(cfg, args.deck_id)
        rendered = json.dumps(result, indent=2, allow_nan=False)
    except (sqlite3.Error, OSError, ValueError, LookupError, RuntimeError, TypeError, OverflowError) as e:
        print(str(e), file=sys.stderr)
        raise SystemExit(1) from None
    print(rendered)


def cmd_model_notebook(args):
    """QC notebooks (fluid or geo): re-run the standard QC, start or run an investigation (same rules as the
    MCP tools)."""
    import json
    import subprocess

    from .servers.data_server import DataService, wrap

    cfg = cfgmod.load(args.config)
    kind = getattr(args, "nb_kind", "fluid")
    svc = DataService(kind, cfg)
    cmd = {"fluid": "fcmd", "geo": "gcmd", "res": "rscmd", "well": "wcmd"}[kind]
    cmd = getattr(args, cmd)
    if cmd == "qc":
        r = wrap(svc, "run_qc_notebook")(version_id=args.version_id)
    elif cmd == "investigate":
        r = wrap(svc, "create_investigation_notebook")(version_id=args.version_id, purpose=args.purpose)
        if r.get("ok") and args.open:
            try:
                subprocess.Popen([cfg.vscode_bin, r["path"]])
            except OSError as e:
                r["open_error"] = str(e)
    else:
        r = wrap(svc, "run_investigation_notebook")(path=args.path)
    print(json.dumps(r, indent=2, default=str))
    raise SystemExit(0 if r.get("ok") else 2)


def _reviewer(cfg):
    from .servers.data_server import DataService
    return DataService("reviewer", cfg)


def _hm_review(rv, args):
    """The engineer's decision on a match proposal: show, accept (requests to the modelers) or reject."""
    from .core.errors import ToolError
    from .hm import proposals
    try:
        if args.action == "show":
            p = proposals.show(rv.con, args.proposal_id)
            print(f"Proposal {p['id']} for history match {p['hm']['name']} (revision {p['hm']['revision']}, deck "
                  f"{p['hm']['deck_id']}{', study ' + p['hm']['study'] if p['hm']['study'] else ''}): {p['status']}")
            print(f"  misfit {p['misfit']:.4g}" + (f" (base {p['base_misfit']:.4g})" if p["base_misfit"] is not None
                                                  else "") + f", case {p['case_no']}")
            for owner, lines in ((p["requests"] or {}).get("changes") or {}).items():
                for line in lines:
                    print(f"  {owner}: {line}")
            f = p["flags"] or {}
            if f.get("at_bound"):
                print(f"  at a bound of its range: {', '.join(f['at_bound'])}")
            if f.get("wells_worse"):
                print(f"  wells worse than the base case: {', '.join(f['wells_worse'])}")
            if p.get("report_path"):
                print(f"  report: {p['report_path']}")
            if p["status"] == "proposed":
                print(f"  decide: arsnt review hm accept {p['id']}   or   arsnt review hm reject {p['id']} "
                      "--comment '...'")
            return
        r = proposals.decide(rv.con, args.proposal_id, args.action, comment=args.comment)
    except ToolError as e:
        raise SystemExit(f"{e.code}: {e.message}") from None
    if args.action == "accept":
        print(f"Proposal {args.proposal_id} accepted.")
        for q in r["raised"]:
            print(f"  request {q['request_id']} to {q['to']}: {q['message']}")
        if not r["raised"]:
            print("  No study: give these changes to the modelers yourself:")
            for owner, lines in ((r["requests"] or {}).get("changes") or {}).items():
                print(f"    {owner}: {'; '.join(lines)}")
    else:
        print(f"Proposal {args.proposal_id} rejected; the comment goes back to the history matcher.")


def _review_thread(rv, args):
    """A review comment's thread (geo review workbench); --reply writes in it as you (reopens an answered one)."""
    from .core.errors import ToolError
    try:
        if args.reply:
            rv.reply_review(feedback_id=args.feedback_id, body=args.reply)
        t = rv.get_review_thread(feedback_id=args.feedback_id)["thread"]
    except ToolError as e:
        raise SystemExit(f"{e.code}: {e.message}") from None
    print(f"#{t['id']} {t['model_kind']} {t['model_name']} v{t['version']} [{t['label']}] {t['severity']}, {t['status']}"
          + (f", waiting on the {t['waiting_on']}" if t["waiting_on"] else ""))
    print(f"  {t['created_at']}  {t['reviewer']}: {t['comment']}")
    for m in t["messages"]:
        extra = (f" (views: {', '.join(v['fig'] for v in m['views'])})" if m["views"] else "")
        print(f"  {m['created_at']}  {m['author']} [{m['kind']}]: {m['body']}{extra}")


def _review_proposal(rv, args):
    """A geo review proposal: show it, accept it (you type 'accept'; the modeler then builds it) or reject it."""
    from .core.errors import ToolError
    from .core.proposals import describe_changes
    try:
        p = rv.get_proposal(proposal_id=args.proposal_id)["proposal"]
        if args.action == "show":
            print(f"Proposal {p['id']} on {p['model_kind']} {p['model_name']} v{p['base_version']}: {p['status']}"
                  + (f" (built v{p['built_version']})" if p.get("built_version") else ""))
            print(f"  changes: {describe_changes(p['changes'])}")
            print(f"  why: {p['rationale']}")
            if p["expected"]:
                print(f"  expected: {p['expected']}")
            print(f"  threads: {', '.join('#' + str(i) for i in p['feedback_ids'])}")
            if p.get("comment"):
                print(f"  {p['reviewer']}: {p['comment']}")
            if p["status"] == "proposed":
                print(f"  decide: arsnt review proposal accept {p['id']}   or   arsnt review proposal reject "
                      f"{p['id']} --comment '...'")
            return
        if args.action == "accept":
            print(f"Accept proposal {p['id']} on {p['model_name']} v{p['base_version']}: {describe_changes(p['changes'])}")
            try:
                ok = input("Type 'accept' to confirm: ").strip().lower() == "accept"
            except EOFError:
                ok = False
            if not ok:
                raise SystemExit("Not accepted.")
        r = rv.decide_proposal(proposal_id=args.proposal_id, action=args.action, comment=args.comment)
    except ToolError as e:
        raise SystemExit(f"{e.code}: {e.message}") from None
    print(r["spoken_summary"] + (f" The {p['model_kind']} modeler builds it next." if args.action == "accept" else
                                 " The comment is in its threads."))


def cmd_review_readiness(args):
    """Read existing model-review guards without opening a writable reviewer service."""
    import json
    import sqlite3
    from contextlib import closing

    from .contract import database_state
    from .core import models
    from .core.errors import ToolError

    cfg = cfgmod.load(args.config)
    state = database_state(cfg.database)
    if state["state"] != "current":
        raise SystemExit(state["message"])
    try:
        with closing(sqlite3.connect(cfg.database.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as con:
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA query_only = ON")
            con.execute("BEGIN")  # all rows from one snapshot, even if a writer submits another revision
            # Recheck inside that snapshot: the workspace could have been upgraded after database_state().
            if con.execute("PRAGMA user_version").fetchone()[0] != db.schema_version() or db.pending(con):
                raise SystemExit("Workspace schema changed; run arsnt contract --json and refresh.")
            out = models.review_readiness(con, args.kind, args.version_id,
                                          qc_report_file_id=args.qc_report, qc_ready_at=args.submitted)
    except (sqlite3.Error, ToolError) as e:
        raise SystemExit(str(e)) from None
    print(json.dumps(out, indent=2))


def _given_justifications(args) -> dict[str, str]:
    """--justify FINDING TEXT, given more than once: finding -> text."""
    out = {}
    for finding, text in getattr(args, "justify", None) or []:
        if finding in out:
            raise SystemExit(f"--justify {finding}: given twice. Nothing was recorded.")
        out[finding] = text
    return out


def _show_findings(found: list[dict]) -> list[dict]:
    """What QC found, printed before the decision; returns the material warnings, which need a justification (#815)."""
    from .core.warning_review import describe
    for f in found:
        what = {"material": "material warning", "mandatory": "MANDATORY CHECK FAILED"}.get(f["class"], f["status"])
        print(f"  {what}: {describe(f)}")
    return [f for f in found if f["needs_justification"]]


def _justify(needed: list[dict], given: dict[str, str], ask: bool) -> dict[str, str]:
    """A justification for each material warning: the one given, or asked for (ask: at a person's terminal, when no
    program named what it showed them)."""
    from .core.warning_review import describe
    out = dict(given)
    missing = [f for f in needed if not (given.get(f["finding"]) or "").strip()]
    if missing and not ask:
        raise SystemExit("material warning(s) to justify before approving: " + "; ".join(
            f"{describe(f)} [{f['finding']}]" for f in missing) + ". Give --justify FINDING TEXT for each, or approve "
            "without --qc-report and --submitted to be asked. Nothing was recorded.")
    for f in missing:
        try:
            text = input(f"Why is this acceptable? {describe(f)}\n> ").strip()
        except EOFError:
            text = ""
        if not text:
            raise SystemExit("A material warning needs a justification. Nothing was recorded.")
        out[f["finding"]] = text
    return out


def cmd_review_together(args):
    """Approve several versions with one confirmation, all or none (#814): `review approve`'s checks, for each."""
    import sys
    from .core.errors import ToolError
    from .core.models import header, review_readiness
    rv = _reviewer(cfgmod.load(args.config))
    versions, justify = [], _given_justifications(args)
    for given in args.model:
        if len(given) not in (2, 4) or given[0] not in MODEL_KINDS or not all(
                g.isascii() and g.isdigit() for g in given[1:3]):
            raise SystemExit(f"--model {' '.join(given)}: give a kind ({', '.join(MODEL_KINDS)}) and a version id, then, "
                             "if you were shown them, its QC report's file id and when it was submitted")
        kind, vid = given[0], int(given[1])
        shown = {"qc_report_file_id": int(given[2]), "qc_ready_at": given[3]} if len(given) == 4 else {}
        try:
            h = header(rv.con, kind, vid)
            r = review_readiness(rv.con, kind, vid, qc_report_file_id=shown.get("qc_report_file_id"),
                                 qc_ready_at=shown.get("qc_ready_at"))
        except ToolError as e:
            raise SystemExit(f"{e}. Nothing was recorded.")
        if not r["legacy_review"]["guard_passed"]:      # said before asking; checked again as they are recorded
            raise SystemExit(f"{r['legacy_review']['message']}. Nothing was recorded.")
        print(f"approve: {kind} {h['model_name']} v{h['version']} (QC report {h['qc_ready_at']}, "
              f"{(r['qc_report'] or {}).get('path')})")
        needed = _show_findings(r["qc_findings"])
        mine = {f["finding"]: justify.pop(f["finding"]) for f in needed if f["finding"] in justify}
        versions.append({"kind": kind, "version_id": vid, "qc_report_file_id": h["qc_report_file_id"],
                         "qc_ready_at": h["qc_ready_at"], "justifications": mine, "needed": needed, "shown": shown})
    if justify:
        raise SystemExit(f"--justify {', '.join(justify)}: not a material warning of these versions as they were "
                         "submitted. Nothing was recorded.")
    for v in versions:                  # what a program showed is given with its justifications, never asked for
        if v["shown"]:
            _justify(v["needed"], v["justifications"], ask=False)
    if not sys.stdin.isatty():
        raise SystemExit("Approvals need an interactive terminal (a person typing). Agents can't approve.")
    if input(f"All {len(versions)}, or none. Type 'approve' to confirm: ").strip().lower() != "approve":
        print("Cancelled.")
        return
    versions = [{**{k: v[k] for k in v if k not in ("needed", "shown")},
                 "justifications": _justify(v["needed"], v["justifications"], ask=True)} for v in versions]
    try:
        r = rv.approve_together(versions, args.comment)
    except ToolError as e:
        raise SystemExit(f"{e}. Nothing was recorded.")
    print(r["spoken_summary"])


def cmd_review(args):
    """Human review from the terminal (uses the reviewer profile)."""
    import json
    cfg = cfgmod.load(args.config)
    rv = _reviewer(cfg)
    if args.rcmd == "comment":
        from .core.errors import ToolError
        try:
            r = rv.add_review_comment(kind=args.kind, version_id=args.version_id, comment=args.text, item=args.item,
                                      severity=args.severity)
        except ToolError as e:
            raise SystemExit(str(e))
        print(r["spoken_summary"])
        return
    if args.rcmd == "feedback":
        items = rv.get_review_feedback(kind=args.kind, model_name=args.model, status=None if args.all else "open")
        print(items["spoken_summary"] if not items["feedback"] else f"{len(items['feedback'])} comment(s):")
        for f in items["feedback"]:
            ans = (f"  -> {f['status']}" + (f" in version id {f['addressed_in_version_id']}"
                                            if f["addressed_in_version_id"] else "") + f": {f['response']}"
                   if f["status"] != "open" else "")
            print(f"  #{f['id']:<4} {f['model_kind']:5} {f['model_name']} v{f['version']} ({f['severity']}"
                  f"{', ' + f['label'] if f['item'] else ''}) {f['comment']}{ans}"[:300])
        return
    if args.rcmd == "list":
        import json
        w = rv.list_pending_reviews()                # model versions, and decks whose initial state waits (#347)
        versions = []
        for p in w["pending"]:
            q = rv.get_qc_report(kind=p["kind"], version_id=p["version_id"])
            from .core.models import header
            versions.append({**p, "qc_ready_at": header(rv.con, p["kind"], p["version_id"]).get("qc_ready_at"),
                             "qc_report": (q["qc_report"] or {}).get("path")})
        if args.json:                                # Studio's (the contract's "review list")
            print(json.dumps({"versions": versions, "decks": w["decks"]}, indent=2, default=str))
            return
        for p in w["decks"]:
            if p["since"]:           # accepted, but the run gate refuses it (#345)
                print(f"  deck  id={p['id']:<4} {p['name']}: initial state accepted by {p['was']}, but since then "
                      f"{p['since']}: waiting again: {p['next']}")
            else:
                print(f"  deck  id={p['id']:<4} {p['name']}: initial state waiting: {p['next']}")
        print("No model version is waiting for review." if w["decks"] and not versions else w["spoken_summary"])
        for p in versions:
            print(f"  {p['kind']:5} id={p['version_id']:<4} {p['model_name']} v{p['version']}  report: {p['qc_report']}")
        return
    if args.rcmd in ("accept-init", "reject-init"):
        return _init_review(cfg, rv, args)
    if args.rcmd == "hm":
        return _hm_review(rv, args)
    if args.rcmd == "thread":
        return _review_thread(rv, args)
    if args.rcmd == "proposal":
        return _review_proposal(rv, args)
    from .core.errors import ToolError
    try:
        q = rv.get_qc_report(kind=args.kind, version_id=args.version_id)
    except ToolError as e:
        raise SystemExit(f"{e}. Run `arsnt review list` to see what is waiting.")
    if q["status"] != "qc_ready":   # decided already (or still a draft): nothing to confirm
        raise SystemExit(f"{args.kind} {q['model_name']} v{q['version']} (id {args.version_id}) is already "
                         f"{q['status']}; nothing to do. Run `arsnt review list` to see what is waiting.")
    rid = (q["qc_report"] or {}).get("id")      # the report shown here is the one decided on (#336)
    print(f"{args.rcmd}: {args.kind} {q['model_name']} v{q['version']} "
          f"(QC report {q['qc_ready_at']}, {(q['qc_report'] or {}).get('path')})")
    if not rid:
        raise SystemExit(f"{args.kind} {q['model_name']} v{q['version']} has no QC report to decide on; nothing to "
                         "confirm.")
    # what a program such as ARSNT Studio showed the engineer, when it says (#339): refused before asking
    shown_report, shown_at = getattr(args, "qc_report", None), getattr(args, "submitted", None)
    if shown_report is not None and shown_report != rid:
        raise SystemExit(f"{args.kind} {q['model_name']} v{q['version']}'s QC report changed since you were shown it "
                         f"(now file {rid}, you were shown file {shown_report}): look at the new report, then decide; "
                         "nothing was recorded.")
    if shown_at is not None and shown_at != q["qc_ready_at"]:
        raise SystemExit(f"{args.kind} {q['model_name']} v{q['version']} was resubmitted since you were shown it (at "
                         f"{q['qc_ready_at']}, you were shown the one submitted at {shown_at}): look at it again, then "
                         "decide; nothing was recorded.")
    if args.rcmd == "approve":
        from .core.models import open_change_comments
        if blockers := open_change_comments(rv.con, args.kind, args.version_id):
            raise SystemExit(f"open change comment(s) on {args.kind} {q['model_name']} v{q['version']}: "
                             + ", ".join(f"#{i}" for i in blockers) + "; they are answered first (or reject the "
                             "version). See them with `arsnt review feedback`.")
    given, needed = _given_justifications(args), []
    if args.rcmd == "approve":
        from .core.models import review_readiness
        r = review_readiness(rv.con, args.kind, args.version_id)
        if not r["legacy_review"]["guard_passed"]:
            raise SystemExit(f"{r['legacy_review']['message']}. Nothing was recorded.")
        needed = _show_findings(r["qc_findings"])
        if shown_report is not None or shown_at is not None:
            _justify(needed, given, ask=False)
    import sys
    if not sys.stdin.isatty():
        raise SystemExit("Approvals need an interactive terminal (a person typing). Agents can't approve.")
    word = "reject" if args.rcmd == "reject" else "approve"
    if input(f"Type '{word}' to confirm: ").strip().lower() != word:
        print("Cancelled.")
        return
    decide, more = (rv.reject, {}) if args.rcmd == "reject" else \
        (rv.approve, {"justifications": _justify(needed, given, ask=True)})
    try:
        r = decide(kind=args.kind, version_id=args.version_id, qc_report_file_id=rid, comment=args.comment,
                   qc_ready_at=q["qc_ready_at"], **more)
    except ToolError as e:
        raise SystemExit(f"{e}. Nothing was recorded.")
    print(r["spoken_summary"])


def _init_review(cfg, rv, args, accept: bool | None = None) -> None:
    """Accept or reject a deck's initial state, after showing it; a person typing at a terminal."""
    import sys
    from .core.errors import ToolError
    from .deck import init_review as ir
    accept = (args.rcmd == "accept-init") if accept is None else accept
    try:
        view, shown = ir._view(cfg, rv.con, args.deck_id)     # the view shown is the one decided on (#336)
    except ToolError as e:
        raise SystemExit(str(e))
    if getattr(args, "view_sha256", None) is not None and args.view_sha256 != shown:     # what a program showed (#339)
        raise SystemExit(f"deck {args.deck_id}'s initialisation view changed since you were shown it: look at it "
                         "again, then decide; nothing was recorded.")
    r = ir.decided(cfg, rv.con, args.deck_id)     # none, or an acceptance no longer the deck's (#341)
    if r:
        raise SystemExit(f"deck {args.deck_id}'s initial state was already {r['decision']} by {r['reviewer']}; "
                         "nothing to do.")
    print(f"Initial state of deck {args.deck_id} ({view.get('deck')}):")
    for line in ir.summary_lines(view):
        print(f"  {line}")
    print(f"  look at it in 3D: arsnt results open --deck {args.deck_id} --init")
    if not sys.stdin.isatty():
        raise SystemExit("Accepting an initial state needs an interactive terminal (a person typing). "
                         "Agents can't accept it.")
    word = "accept" if accept else "reject"
    if input(f"Type '{word}' to confirm: ").strip().lower() != word:
        print("Cancelled.")
        return
    try:
        r = (ir.accept(cfg, rv.con, args.deck_id, rv._reviewer(), args.comment, view_sha256=shown) if accept else
             ir.reject(cfg, rv.con, args.deck_id, rv._reviewer(), args.comment, args.to, view_sha256=shown))
    except ToolError as e:
        raise SystemExit(str(e))
    print(r["spoken_summary"])


def cmd_deck_build(args):
    import json
    from .core.errors import ToolError
    from .deck.build import build_deck
    cfg = cfgmod.load(args.config)
    spec = json.loads(open(args.spec).read())
    try:
        r = build_deck(spec, cfg)
    except ToolError as e:
        r = e.to_dict()
    print(json.dumps(r, indent=2, default=str))
    raise SystemExit(0 if r.get("ok") else 2)


def cmd_deck_init(args):
    """The initialisation view of a deck: initial state and fluids in place at time zero (OPM Flow, no wells)."""
    import json
    from .core.errors import ToolError
    from .deck.init_view import build_init_view
    from .viewer import open_in_resinsight
    cfg = cfgmod.load(args.config)
    con = db.connect(cfg.database)
    try:
        r = build_init_view(cfg, con, args.deck_id)
    except ToolError as e:
        r = e.to_dict()
    if r.get("ok") and args.open:
        o = open_in_resinsight(cfg, case=r["egrid"])
        r["spoken_summary"] += " " + o["spoken_summary"]
    if args.json:
        print(json.dumps(r, indent=2, default=str))
    else:
        print(r.get("spoken_summary") or r.get("message"))
        for c in r.get("checks", []):
            print(f"  [{c['status']}] {c['check']}: {c['detail']}")
        for reg, v in sorted((r.get("regions") or {}).items(), key=lambda kv: int(kv[0])):
            print(f"  region {reg}: " + ", ".join(f"{k} {x:,.6g}" for k, x in v.items()))
    raise SystemExit(0 if r.get("ok") else 2)


def cmd_deck_compare(args):
    """Are two decks the same simulation deck? Grid, tables, cell arrays and schedule, without running either."""
    import json
    from .deck.deck_compare import compare_decks
    r = compare_decks(args.original, args.generated)
    if args.json:                            # the JSON alone, so it parses (#91)
        print(json.dumps(r, indent=2, default=str))
        raise SystemExit(0 if r["passed"] else 2)
    print(r["spoken_summary"])
    for s_ in r["sections"]:
        print(f"  {s_['section']:<9} {'same' if s_['passed'] else 'DIFFERENT'}")
        for d in s_["differences"][:10]:
            print(f"      {d}"[:220])
        if s_.get("output_only_differences"):
            print(f"      output-only keywords differ (not compared): {', '.join(s_['output_only_differences'])}")
    raise SystemExit(0 if r["passed"] else 2)


def _progress_printer(label: str = ""):
    """on_progress callback for runner.run_deck: one refreshing line on a terminal, a line per report step otherwise.
    Writes to stderr, so JSON on stdout stays clean."""
    import sys
    tty = sys.stderr.isatty()
    state = {"step": None}

    def show(p):
        text = f"{label}{p['line']}"
        if tty:
            sys.stderr.write("\r\033[K" + text + ("\n" if p["state"] == "finished" else ""))
        elif p.get("report_step") != state["step"] or p["state"] == "finished" or p.get("stalled"):
            sys.stderr.write(text + "\n")
        sys.stderr.flush()
        state["step"] = p.get("report_step")
    return show


def _flow_process(out_dir: Path) -> tuple[int | None, float]:
    """(pid, seconds running) of a Flow process whose --output-dir is out_dir, from /proc; (None, 0) if none."""
    import os
    want = f"--output-dir={out_dir}"
    for d in Path("/proc").glob("[0-9]*"):
        try:
            argv = (d / "cmdline").read_bytes().split(b"\0")
            if want.encode() in argv or str(out_dir).encode() + b"/" in b" ".join(argv):
                if b"flow" in Path(argv[0].decode()).name.encode():
                    ticks = int((d / "stat").read_text().rsplit(")", 1)[1].split()[19])
                    uptime = float(Path("/proc/uptime").read_text().split()[0])
                    return int(d.name), uptime - ticks / os.sysconf("SC_CLK_TCK")
        except (OSError, ValueError, IndexError):
            continue
    return None, 0.0


def cmd_runs(args):
    """List runs, store a finished one's results, stop one, or follow one live (a run id, a run folder or a run.log;
    default: the latest run)."""
    import os
    import sys
    import time
    from datetime import datetime
    from .sim.runner import STALL_S, progress
    cfg = cfgmod.load(args.config)
    con = _reviewer(cfg).con
    rows = [dict(r) for r in con.execute("SELECT r.*, d.name AS deck_name FROM runs r JOIN decks d ON d.id=r.deck_id "
                                         "ORDER BY r.id DESC")]
    if args.rcmd == "list":
        if not rows:
            print("No runs yet (runs started by the run agent are listed here).")
        for r in rows:
            print(f"  run {r['id']:<4} {r['deck_name']:<20} {r['status']:<8} started {r['started_at'] or '-'}  "
                  f"finished {r['finished_at'] or '-'}  {r['log_path'] or ''}")
        return
    if args.rcmd == "store":   # a finished run whose results weren't stored (e.g. the store failed, #184)
        from .servers.sim_server import SimService
        from .servers.sim_server import wrap as swrap
        r = swrap(SimService(cfg), "store_results")(run_id=args.run)
        print(r.get("spoken_summary") or r.get("message"))
        raise SystemExit(0 if r.get("ok") else 2)
    if args.rcmd == "stop":
        import getpass
        from .servers.sim_server import SimService
        from .servers.sim_server import wrap as swrap
        r = swrap(SimService(cfg), "stop_run")(run_id=args.run, by=getpass.getuser(), grace_s=args.grace)
        print(r.get("spoken_summary") or r.get("message"))
        raise SystemExit(0 if r.get("ok") else 2)
    target, pid, started, finished = args.run, None, None, None
    if target is None or str(target).isdigit():
        r = next((r for r in rows if target is None or r["id"] == int(target)), None)
        if not r:
            raise SystemExit(f"no run {target}" if target else "no runs yet")
        log, pid = Path(r["log_path"] or ""), r["pid"] if r["status"] == "running" else None
        started = datetime.fromisoformat(r["started_at"]) if r["started_at"] else None
        finished = datetime.fromisoformat(r["finished_at"]) if r["finished_at"] else None
        print(f"run {r['id']} of deck {r['deck_name']} ({r['status']}), log {log}", file=sys.stderr)
    else:   # a folder or log (e.g. an import verify run): find the Flow process writing there, for elapsed/ETA
        p = Path(target).expanduser().resolve()
        log = p / "run.log" if p.is_dir() else p
        if not log.exists():
            raise SystemExit(f"no run log at {log}")
        pid, age = _flow_process(log.parent)
        if pid:
            started = datetime.fromtimestamp(time.time() - age)
            print(f"Flow pid {pid} is writing {log}", file=sys.stderr)
        elif progress(log)["state"] != "finished":
            print(f"No Flow process is writing {log.parent} and its log has no 'End of simulation': "
                  f"the run was stopped or failed. Last lines:", file=sys.stderr)
            print("\n".join(log.read_text(errors="replace").splitlines()[-15:]), file=sys.stderr)
            raise SystemExit(2)

    def alive():
        if not pid:
            return None   # unknown (a folder given): stop on 'End of simulation'
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

    show = _progress_printer()
    try:
        while True:
            pr = progress(log, ((finished or datetime.now()) - started).total_seconds() if started else None)
            show(pr)
            if pr["state"] == "finished":
                break
            if alive() is False:
                print(f"\nFlow (pid {pid}) is no longer running and the log has no 'End of simulation': "
                      f"the run failed or was stopped. Last lines:", file=sys.stderr)
                print("\n".join(log.read_text(errors="replace").splitlines()[-15:]), file=sys.stderr)
                raise SystemExit(2)
            if args.once:
                print(file=sys.stderr)
                break
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nstopped watching (the run itself keeps going)", file=sys.stderr)
    if pr.get("stalled"):
        print(f"no new log output for over {STALL_S} s: check `top` for flow, or the log {log}", file=sys.stderr)


def cmd_run(args):
    import json
    from .sim.runner import run_deck, summary_values
    cfg = cfgmod.load(args.config)
    rv = _reviewer(cfg)
    d = next((d for d in reversed(rv.list_decks()["decks"]) if d["name"] == args.deck), None)
    if not d:
        raise SystemExit(f"no deck named {args.deck}")
    deck = rv.get_deck(deck_id=d["id"])["deck"]
    if deck["status"] != "validated":
        raise SystemExit(f"deck {args.deck} is {deck['status']}, not validated")
    from .core.errors import ToolError
    from .deck.init_review import require
    try:
        require(cfg, rv.con, d["id"])
    except ToolError as e:
        raise SystemExit(str(e))
    from .core.models import run_file
    path = run_file(rv.con, d["id"])["path"]                  # the file the gate checked (#341)
    out = base = cfg.file_store / "runs" / f"{args.deck}_deck{d['id']}"
    n = 1
    while out.exists() or out.is_symlink():                  # a new folder for each run (#343 review)
        n += 1
        out = base.with_name(f"{base.name}_{n}")
    import sys
    print(f"running {args.deck} in {out} (log: {out / 'run.log'})", file=sys.stderr)
    from .core.studies import deck_flow_options
    from .deck.init_review import given
    try:
        r = run_deck(path, out, cfg.flow_bin, on_progress=_progress_printer(),
                     options=deck_flow_options(rv.con, d["id"]),
                     check=lambda deck, copy, opts: given(cfg, rv.con, d["id"], deck, copy, opts))     # #343
    except ToolError as e:
        raise SystemExit(str(e))
    if r["ok"]:
        r["summary"] = {k: v["last"] for k, v in summary_values(r["smspec"], ["FOPR", "FPR", "FWCT", "FOPT"]).items()
                        if isinstance(v, dict)}
    print(json.dumps(r, indent=2, default=str))
    raise SystemExit(0 if r["ok"] else 2)


def cmd_import(args):
    import json
    from .core.errors import ToolError
    from .deck.import_pipeline import import_to_drafts, verify
    cfg = cfgmod.load(args.config)
    try:
        if args.icmd == "deck":
            r = import_to_drafts(cfg, args.input, args.name)
        else:
            r = verify(cfg, args.name, on_progress=lambda label: _progress_printer(f"{label}: "))
    except ToolError as e:
        r = e.to_dict()
    print(r.get("spoken_summary", ""))
    print(json.dumps({k: v for k, v in r.items() if k not in ("deck",)}, indent=2, default=str)[:6000])
    raise SystemExit(0 if r.get("ok") else 2)


def cmd_well_build(args):
    import json
    from .core.errors import ToolError
    from .well.pipeline import build_well_model
    cfg = cfgmod.load(args.config)
    files = {"wells": args.wells, "surveys": args.surveys, "perforations": args.perforations, "history": args.history,
             "controls": args.controls, "groups": args.groups, "history_format": args.history_format}
    try:
        r = build_well_model(cfg, {k: v for k, v in files.items() if v}, args.name, start_date=args.start_date,
                             geo_version_id=args.geo_version, unit_system=args.unit_system, description=args.description,
                             allow_gaps=args.allow_gaps)
    except (ToolError, ValueError) as e:
        r = e.to_dict() if isinstance(e, ToolError) else {"ok": False, "code": "INVALID_INPUT", "message": str(e)}
    print(json.dumps(r, indent=2, default=str))
    raise SystemExit(0 if r.get("ok") else 2)


def cmd_geo_build(args):
    import json
    from .core.errors import ToolError
    from .geo.pipeline import build_geo_model
    cfg = cfgmod.load(args.config)
    if args.from_proposal is not None:
        if args.tops or args.logs or args.spec or args.name:
            raise SystemExit("--from-proposal takes the base version's data and spec: no --tops/--logs/--spec/--name")
        from .geo.proposal_build import build_from_proposal
        try:
            r = build_from_proposal(cfg, args.from_proposal, surveys=args.surveys)
        except ToolError as e:
            r = e.to_dict()
        print(json.dumps(r, indent=2, default=str)[:6000])
        raise SystemExit(0 if r.get("ok") else 2)
    if not (args.tops and args.spec and args.name):
        raise SystemExit("geo build needs --tops, --spec and --name (or --from-proposal)")
    spec = json.loads(open(args.spec).read())
    try:
        r = build_geo_model(cfg, tops=args.tops, logs=args.logs or [], spec=spec, name=args.name, surveys=args.surveys,
                            description=args.description)
    except ToolError as e:
        r = e.to_dict()
    print(json.dumps({k: v for k, v in r.items()}, indent=2, default=str)[:6000])
    raise SystemExit(0 if r.get("ok") else 2)


def cmd_geo_import(args):
    """Bring your own geo model (#151): a grid from other software as a geo version."""
    import json
    from .core.errors import ToolError
    from .geo.grid_import import import_geo_model
    cfg = cfgmod.load(args.config)
    try:
        wells = None
        if args.surveys:
            import pandas as pd
            from .well.ingest import read_table, surveys as to_xyz
            wells = pd.DataFrame(to_xyz(read_table(args.surveys), {}))
        r = import_geo_model(cfg, args.files, name=args.name, units=args.units, unit_system=args.unit_system,
                             grid_title=args.grid_title, kv_kh=args.kv_kh, minpv=args.minpv, pinch=args.pinch,
                             description=args.description, wells=wells)
    except ToolError as e:
        r = e.to_dict()
    print(json.dumps(r, indent=2, default=str)[:6000])
    raise SystemExit(0 if r.get("ok") else 2)


def cmd_geo_view(args):
    """The static view of a geo version: a static deck made into EGRID + INIT by an OPM Flow dry run."""
    import json
    from .core.errors import ToolError
    from .geo.static_view import build_static_view, latest_res_on
    from .viewer import open_in_resinsight
    cfg = cfgmod.load(args.config)
    con = db.connect(cfg.database)
    res = None if args.no_res else (args.res if args.res is not None else latest_res_on(con, args.version_id))
    try:
        r = build_static_view(cfg, con, args.version_id, res_version_id=res)
    except ToolError as e:
        r = e.to_dict()
    if r.get("ok") and args.open:
        o = open_in_resinsight(cfg, case=r["egrid"])
        r["opened"] = o["ok"]
        r["spoken_summary"] += " " + o["spoken_summary"]
    print(json.dumps(r, indent=2, default=str) if args.json else r.get("spoken_summary") or r.get("message"))
    raise SystemExit(0 if r.get("ok") else 2)


def cmd_geo_review(args):
    """The review workbench (`review open <kind>`, or `geo|res|well|fluid review`): a local web app for the engineer
    (the QC report, anchored comments, threads, proposals and what-if previews for geo and res; fluid: the QC report,
    comments and the decision)."""
    import webbrowser
    from .core.errors import ToolError
    from .geo.review_app import ReviewApp, make_server, url
    cfg = cfgmod.load(args.config)
    try:
        # only an engineer at a terminal can approve or reject in the app; one an agent starts (no tty) can't
        kind = getattr(args, "review_kind", None) or getattr(args, "kind", None) or "geo"
        app = ReviewApp(cfg, args.version_id, kind=kind, can_decide=sys.stdin.isatty())
    except ToolError as e:
        raise SystemExit(e.message) from None
    srv = make_server(app, args.port)
    link = url(srv, app)
    k = app.kind
    if getattr(args, "json", False):    # one line, then the server: what a program reads (#325)
        import json
        print(json.dumps({"url": link, "port": srv.server_address[1], "kind": k, "version_id": args.version_id,
                          "can_decide": app.can_decide}), flush=True)
    else:
        print(f"{k.capitalize()} review workbench for {k} version {args.version_id}:\n  {link}\n"
              "The link holds this session's review token: comments are written as you "
              f"({app.reviewer._reviewer()}). Keep it to yourself. Ctrl-C stops it."
              + ("" if app.can_decide else "\nStarted without a terminal: approve and reject in your terminal, "
                 "not the app."), flush=True)
    if not args.no_open:
        webbrowser.open(link)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


def cmd_res_build(args):
    import json
    from .core.errors import ToolError
    from .res.pipeline import build_res_model
    cfg = cfgmod.load(args.config)
    if getattr(args, "from_proposal", None) is not None:
        if args.spec or args.name or args.geo_version or args.scal:
            raise SystemExit("--from-proposal takes the base version's spec and geo version: no --spec/--name/--geo-version/--scal")
        from .res.proposal_build import build_from_proposal
        try:
            r = build_from_proposal(cfg, args.from_proposal)
        except ToolError as e:
            r = e.to_dict()
        print(json.dumps(r, indent=2, default=str)[:6000])
        raise SystemExit(0 if r.get("ok") else 2)
    if not (args.spec and args.name and args.geo_version):
        raise SystemExit("res build needs --spec, --name and --geo-version (or --from-proposal)")
    spec = json.loads(open(args.spec).read())
    if args.scal:
        from .res.lab_scal import read_lab
        from .res.scal_excel import read_scal
        types, unit, gaps = read_scal(args.scal)
        lab, lab_gaps = read_lab(args.scal, unit, {t["satnum"] for t in types}) if types else (None, [])
        gaps += lab_gaps
        for g in gaps:
            print(f"[{g['severity']}] {g['item']}: {g['message']}")
        if any(g["severity"] == "required" for g in gaps):
            raise SystemExit(f"{args.scal}: fix the required items first")
        spec["scal"] = types
        spec.pop("scal_lab", None)      # the workbook's lab sheets go with its rock types (#495)
        if lab:
            spec["scal_lab"] = lab
    try:
        r = build_res_model(cfg, spec=spec, name=args.name, geo_version_id=args.geo_version, description=args.description)
    except ToolError as e:
        r = e.to_dict()
    print(json.dumps(r, indent=2, default=str)[:6000])
    raise SystemExit(0 if r.get("ok") else 2)


def cmd_study(args):
    """Studies: init / status / list / events, and build a model or the deck from the study's data."""
    import json
    import getpass
    from .core import db as dbmod, studies
    from .core.errors import ToolError
    cfg = cfgmod.load(args.config)
    con = dbmod.connect(cfg.database)
    try:
        if args.scmd == "init":
            sample = None
            if args.sample:
                from .samples.studies import SAMPLE_STUDIES, lacking, retired_error
                if msg := retired_error(args.sample):
                    raise SystemExit(msg)
                if args.sample not in SAMPLE_STUDIES:
                    raise SystemExit(f"no sample study '{args.sample}': {', '.join(SAMPLE_STUDIES)} "
                                     "(arsnt samples studies says what each is)")
                sample = SAMPLE_STUDIES[args.sample]
                lack = lacking(args.sample)
                if lack:
                    raise SystemExit(lack)
                for k in ("requirement", "years", "end_date", "start_date", "report"):
                    if getattr(args, k) is None and not (k == "end_date" and args.years is not None):
                        setattr(args, k, sample.get(k))
            if not args.requirement:
                raise SystemExit("arsnt study init: --requirement is needed (what the simulation should answer)")
            r = studies.init_study(con, cfg.studies_dir, args.name, args.requirement, actor=getpass.getuser(),
                                   years=args.years, end_date=args.end_date, start_date=args.start_date,
                                   report=args.report or "monthly", unit_system=args.unit_system,
                                   summary=args.summary.split(",") if args.summary else None, sample=args.sample)
            folder = r['study']['folder']
            if sample:
                from .samples.studies import fill_inbox
                if sample.get("flow_options"):      # SPE10: Flow's own checks the published deck fails (#267)
                    studies.set_flow_options(con, r["study"]["id"], sample["flow_options"], getpass.getuser(),
                                             f"the {args.sample} sample study")
                files = fill_inbox(args.sample, Path(folder))
                print(f"Study {args.name} created from the sample {args.sample}: {folder}\n"
                      f"{sample['title']}. {len(files)} files in its inbox.\n")
                print(sample["next"].format(name=args.name))
                return
            print(f"Study {args.name} created: {folder}\nPut its raw data in {folder}/inbox; the data manager is next.")
            return
        if args.scmd == "list":
            for s in studies.list_studies(con):
                print(f"  {s['name']:<24} {s['status']:<9} {s['tasks_done']}/{s['tasks']} tasks done  "
                      f"updated {s['updated_at']}")
            return
        if args.scmd == "events":
            for e in studies.events(con, args.name, args.limit):
                print(f"  {e['at']}  {(e['task'] or '-'):<6} {e['event']:<10} {e['actor'] or '':<8} {e['detail'] or ''}"[:200])
            return
        if args.scmd == "period":       # the study's start and end, after init (#156)
            st = studies._study(con, args.name)
            if not (args.start or args.end):
                print(f"{args.name}: {st['spec']['start_date']} to {studies.end_date(st['spec'])}")
                return
            spec = studies.set_period(con, st["id"], args.start or st["spec"]["start_date"], args.end,
                                      getpass.getuser(), "arsnt study period")
            print(f"{args.name}: {spec['start_date']} to {studies.end_date(spec)}. Load the data again "
                  f"(arsnt data load {args.name}) so its checks use the new period; built models keep the old one "
                  "until rebuilt.")
            return
        if args.scmd == "flow-options":     # OPM Flow options for every run of the study's decks (#267)
            st = studies._study(con, args.name)
            clear = args.options == ["--clear"]
            if not args.options:
                opts = studies.flow_options(st["spec"])
                print(f"{args.name}: " + (" ".join(opts) if opts else "no Flow options of its own"))
                return
            try:
                spec = studies.set_flow_options(con, st["id"], [] if clear else
                                                studies.flow_options(st["spec"]) + list(args.options),
                                                getpass.getuser(), "arsnt study flow-options")
            except ToolError as e:
                raise SystemExit(e.message) from None
            opts = studies.flow_options(spec)
            print(f"{args.name}: every Flow run of its decks gets " + (" ".join(opts) if opts else "no options of "
                  "its own") + " (the initialisation, the runs, history matching and the source deck's run).")
            return
        if args.scmd == "fill":         # a sample study's missing files back from the data library (#254)
            try:
                r = studies.fill_from_sample(con, args.name)
            except ToolError as e:
                raise SystemExit(e.message) from None
            print(r["spoken_summary"])
            return
        if args.scmd == "wells":        # the study's well selection (#232)
            st = studies._study(con, args.name)
            if args.all:
                spec = studies.set_wells(con, st["id"], None, None, getpass.getuser(), "arsnt study wells --all")
            elif args.only or args.leave_out:
                spec = studies.set_wells(con, st["id"], args.only, args.leave_out, getpass.getuser(),
                                         "arsnt study wells")
            else:
                print(f"{args.name}: {studies.describe_wells(st['spec'])}")
                return
            print(f"{args.name}: {studies.describe_wells(spec)}. Load the data again (arsnt data load {args.name}) "
                  "so the well tables follow it; built models keep their wells until rebuilt.")
            return
        if args.scmd == "status":
            st = studies.status(con, args.name, cfg)      # the run as the gate sees it (#347)
            if args.json:
                print(json.dumps(st, indent=2, default=str))
                return
            print(st["spoken_summary"])
            for t in st["tasks"]:
                res = json.dumps(t["result"]) if t["result"] else ""
                print(f"  {t['task']:<6} {studies.AGENT[t['task']]:<15} {t['status']:<11} {res}{('  ' + t['note']) if t['note'] else ''}"[:220])
            for r in st["open_requests"]:
                print(f"  request {r['id']}: {r['from_task']} -> {r['to_task']} ({r['kind']}): {r['message']}")
            return
        if args.scmd == "readiness":                  # each component and the case in engineering terms (#660)
            from .core import readiness
            try:
                r = readiness.study_readiness(cfg, con, args.name)
            except ToolError as e:                    # the contract's exit 1, the reason on stderr
                print(e.message, file=sys.stderr)
                raise SystemExit(1) from None
            if args.json:
                print(readiness.dumps(r))
                return
            print(r["spoken_summary"])
            for c in [*r["components"], r["reservoir"]]:
                print(f"  {c['name']:<10} {c['label']:<16} {c['reason']}"[:220])
                if c["next_action"]:
                    print(f"  {'':<10} {'':<16} next: {c['next_action']}"[:220])
            print(f"  ({r['engineering_acceptance']['message']})")
            return
        if args.scmd == "compare":
            from .data.deck_source import compare_with_source
            r = compare_with_source(cfg, con, args.name, deck_only=args.deck_only)
            print(r["spoken_summary"])
            for s_ in r["deck"]["sections"]:
                print(f"  deck {s_['section']:<9} {'same' if s_['passed'] else 'DIFFERENT'}"
                      + ("" if s_["passed"] else "  " + "; ".join(s_["differences"][:3]))[:200])
            for lv in (r.get("comparison") or {}).get("levels", []):
                print(f"  run  {lv.get('level', '?'):<9} {'same' if lv['passed'] else 'DIFFERENT'}")
            print(f"  report: {r.get('report')}")
            raise SystemExit(0 if r["ok"] else 2)
        if args.scmd == "adopt":                      # the engineer's explicit step to a new revision (#680 D3)
            try:
                st = studies.adopt(con, args.name, args.kind, args.version_id, actor=getpass.getuser(),
                                   expected_study_id=args.expected_study_id,
                                   expected_adopted_version=args.expected_adopted_version,
                                   expected_task_status=args.expected_task_status)
            except ToolError as e:                    # exit 1, the reason on stderr; nothing changed
                print(e.message, file=sys.stderr)
                raise SystemExit(1) from None
            out = {"schema": {"name": studies.ADOPTION_SCHEMA, "version": 1}, "study": args.name, "kind": args.kind,
                   "adopted": st["adopted"], "waiting_again": st["waiting_again"]}
            if args.json:
                print(json.dumps(out, default=str))
                return
            a = st["adopted"]
            first = [t for t in ("res", "well") if t in st["waiting_again"]]     # on geo's grid: before the deck (#821)
            then = "; then " if first else ""
            print(f"Study {args.name} now uses {args.kind} {a.get('model')} v{a.get('version')} (version "
                  f"{a.get('version_id')})" + (f"; waiting for it again: {', '.join(st['waiting_again'])}: "
                                                + ", ".join(f"build {t} again (arsnt study build {t} {args.name} "
                                                            "--complete)" for t in first)
                                                + f"{then}build the "
                                                f"deck again (arsnt study build deck {args.name} --complete)"
                                                if st["waiting_again"] else "") + ".")
            return
        if args.scmd == "task":
            res = json.loads(args.result) if args.result else {}
            if args.action == "reopen":
                st = studies.reopen_task(con, args.name, args.task, actor=getpass.getuser())
                print(f"{args.task} is ready again" + (f"; waiting for it again: {', '.join(st['waiting_again'])}"
                                                       if st["waiting_again"] else ""))
                return
            t = (studies.start_task(con, args.name, args.task, actor=getpass.getuser(), cfg=cfg) if args.action == "start" else
                 studies.complete_task(con, args.name, args.task, res, actor=getpass.getuser(),
                                       auto_approve=cfg.auto_approve, cfg=cfg))
            print(json.dumps(t, indent=2, default=str)[:3000])
            return
        if args.scmd == "run":
            r = _study_run(cfg, con, args.name, args.timeout)
            print(r["spoken_summary"] + (f" [{r['code']}]" if r.get("code") else ""))     # the gate's code (#345)
            raise SystemExit(0 if r["ok"] else 2)
        if args.scmd == "report":
            from .reports import study_report
            r = study_report.write(cfg, con, args.name, actor=getpass.getuser())
            if args.open:
                import webbrowser
                webbrowser.open(Path(r["html"]).as_uri())
            print(r["spoken_summary"])
            return
        if args.scmd == "view":
            r = _study_view(con, args.name, args.kinds or list(MODEL_KINDS), args.open, cfg)
            for v in r["views"]:
                print(f"  {v['kind']:<6} {v.get('model', ''):<20} {v.get('status', ''):<10} {v.get('qc_report') or v['note']}")
                if v.get("resinsight"):
                    print(f"         static view (ResInsight): {v['resinsight']}")
            raise SystemExit(0 if r["ok"] else 2)
        if args.complete:
            studies.start_task(con, args.name, args.what, actor=getpass.getuser())
        r = _study_build(cfg, con, args.what, args.name, getattr(args, "from_proposal", None),
                         fluid_options=_fluid_build_flags(args),
                         grid_import=_grid_import_flags(args))
        if args.complete and r.get("ok"):
            key = "deck_id" if args.what == "deck" else "version_id"
            from .deck.init_review import state as init_state
            # a study with nothing adopted for the task adopts on the person's decision (#680 D1); one with an adopted
            # baseline keeps it until the engineer adopts the new one
            kept = (studies.adopted(con, args.name).get(args.what) or {}).get("version_id" if args.what != "deck"
                                                                               else "deck_id")
            if args.what == "deck" and init_state(con, r["deck_id"]) != "accepted":
                then = (f", then `arsnt study task {args.name} deck complete --result "
                        f"'{{\"deck_id\": {r['deck_id']}}}'` (deck {kept} stays the study's until then)" if kept else
                        ": accepting it adopts it as the study's deck and completes the task")
                r["task"] = (f"not completed: deck {r['deck_id']}'s initial state waits for you. Look at it "
                             f"(`arsnt results open --deck {r['deck_id']} --init`), accept it "
                             f"(`arsnt review accept-init {r['deck_id']}`){then}")
            elif args.what != "deck" and r.get("status") != "approved":
                then = (f", then adopt it: `arsnt study adopt {args.name} {args.what} {r['version_id']}` (version "
                        f"{kept} stays the study's until then)" if kept else
                        ": approving it adopts it as the study's first and completes the task")
                r["task"] = (f"not completed: version {r['version_id']} is {r.get('status')}; approve it "
                             f"(`arsnt review approve {args.what} {r['version_id']}`){then}")
            else:
                studies.complete_task(con, args.name, args.what, {key: r[key]}, actor=getpass.getuser(),
                                      auto_approve=cfg.auto_approve, cfg=cfg)
                r["task"] = f"{args.what} task completed"
    except ToolError as e:
        r = e.to_dict()
    # Study build results are machine-readable JSON, including full tuning evidence.
    # Slicing the serialized text can leave invalid JSON and discard evidence.
    print(json.dumps(r, indent=2, default=str))
    raise SystemExit(0 if r.get("ok") else 2)


def _study_run(cfg, con, name, timeout_s=3600):
    """The run agent's step from a terminal: start the run task, run the study's deck in Flow (registered in runs),
    store its results and complete the task with the run id."""
    import getpass
    import sys
    from .core import studies
    from .servers.sim_server import SimService
    from .servers.sim_server import wrap as swrap
    st = studies.status(con, name)
    deck_id = ({t["task"]: t["result"] for t in st["tasks"]}.get("deck") or {}).get("deck_id")
    if not deck_id:
        return {"ok": False, "spoken_summary": f"Study {name} has no deck yet: the deck task isn't done."}
    from .core.errors import ToolError
    from .deck.init_review import require
    try:
        require(cfg, con, int(deck_id))         # before the task is started: a refused run starts nothing (#345)
    except ToolError as e:
        return {"ok": False, "spoken_summary": e.message, "code": e.code}
    studies.start_task(con, name, "run", actor=getpass.getuser(), cfg=cfg)
    sim = SimService(cfg)
    r = swrap(sim, "run_simulation")(deck_id=int(deck_id), note=f"study {name}")
    if not r.get("ok", True) or "run_id" not in r:      # the gate's code kept (#345)
        return {"ok": False, "spoken_summary": r.get("message", "the run didn't start"),
                **({"code": r["code"]} if r.get("code") else {})}
    print(f"run {r['run_id']} started (deck {deck_id}); follow it with `arsnt runs watch {r['run_id']}`",
          file=sys.stderr)
    w = swrap(sim, "wait")(run_id=r["run_id"], timeout_s=int(timeout_s))
    if not w.get("ok"):
        return {"ok": False, "spoken_summary": w.get("spoken_summary") or w.get("message", "the run failed")}
    studies.complete_task(con, name, "run", {"run_id": r["run_id"]}, actor=getpass.getuser())
    return {"ok": True, "run_id": r["run_id"],
            "spoken_summary": f"Run {r['run_id']} finished and stored; the run task is done. "
                              + (w.get("spoken_summary") or "")}


def cmd_scenario(args):
    """Forecast scenarios (#149): a study's what-ifs on its base deck (the confirmed match's, or the run's)."""
    import getpass
    import json
    from .core import db as dbmod
    from .core.errors import ToolError
    from .forecast import scenarios as sc
    cfg = cfgmod.load(args.config)
    con = dbmod.connect(cfg.database)
    try:
        if args.ccmd == "create":
            r = sc.create(cfg, con, args.study, args.name, end_date=args.end, data=args.data,
                          description=args.description, actor=getpass.getuser())
        elif args.ccmd == "list":
            r = sc.list_scenarios(cfg, con, args.study)
            if not args.json:
                for x in r["scenarios"]:
                    print(f"  {x['name']:<16} {x['status']:<6} to {x['end_date']}  well {x['well']} ({x['well_status']})"
                          f"  deck {x['deck_id'] or '-'}  run {x['run_id'] or '-'}  next: {x['next']}")
                print(r["spoken_summary"])
                return
        elif args.ccmd == "build":
            r = sc.build(cfg, con, args.study, args.name)
        elif args.ccmd == "run":
            def started(run_id, deck_id):
                print(f"run {run_id} started (deck {deck_id}); follow it with `arsnt runs watch {run_id}`",
                      file=sys.stderr)
            r = sc.run(cfg, con, args.study, args.name, timeout_s=args.timeout, on_start=started)
        else:
            r = sc.compare(cfg, con, args.study, args.names or None)
            if r.get("ok") and args.open:
                import webbrowser
                webbrowser.open(Path(r["report"]).as_uri())
    except ToolError as e:
        r = e.to_dict()
    print(json.dumps(r, indent=2, default=str)[:8000] if args.json else r.get("spoken_summary") or r.get("message"))
    raise SystemExit(0 if r.get("ok") else 2)


def _study_view(con, name, kinds, open_=False, cfg=None):
    """Each model of the study as its QC report (plots and tables of what the model holds), before any simulation:
    the version the modeler completed its task with, or the study's latest version while it waits for review."""
    import webbrowser
    from .core import models, studies
    st = studies.status(con, name)
    res = {t["task"]: t["result"] for t in st["tasks"]}
    views = []
    for kind in kinds:
        vid = (res.get(kind) or {}).get("version_id")
        if not vid:
            k = models.KINDS[kind]
            r = con.execute(f"SELECT v.id FROM {k['versions']} v JOIN {k['models']} m ON m.id = v.{k['fk']} "
                            f"WHERE m.name = ? ORDER BY v.version DESC LIMIT 1",
                            (st["study"]["spec"]["models"][kind],)).fetchone()
            vid = r["id"] if r else None
        if not vid:
            views.append({"kind": kind, "note": "not built yet"})
            continue
        q = models.get_qc_report(con, kind, int(vid))
        path = (q["qc_report"] or {}).get("path")
        views.append({"kind": kind, "version_id": int(vid), "model": f"{q['model_name']} v{q['version']}",
                      "status": q["status"], "qc_report": path, "note": "" if path else "no QC report"})
        if kind == "geo":
            from .geo.static_view import static_case
            sc = static_case(cfg, con, int(vid)) if cfg is not None else None
            views[-1]["static_view"] = str(sc) if sc else None
            views[-1]["resinsight"] = f"arsnt results open --geo {int(vid)}"
        if open_ and path:
            webbrowser.open(Path(path).as_uri())
    did = (res.get("deck") or {}).get("deck_id")
    if did:
        from .deck.init_view import init_case
        ic = init_case(cfg, con, int(did)) if cfg is not None else None
        views.append({"kind": "deck", "deck_id": int(did), "qc_report": str(ic) if ic else None,
                      "note": "" if ic else "no initialisation view yet: arsnt deck init " + str(did),
                      "resinsight": f"arsnt results open --deck {int(did)} --init", "model": "initialisation view"})
    return {"ok": all(v.get("qc_report") for v in views if v["kind"] != "deck"), "views": views}


def _fluid_build_flags(args) -> dict:
    """The fluid options given on `study build`: EOS options, and the user's decisions (a default separator, an
    accepted tolerance miss). Only those given."""
    flags = {k: getattr(args, k, None) for k in ("eos", "volume_shift", "pseudo_components")}
    flags.update({k: True for k in ("allow_default_stages", "accept_tolerance_miss") if getattr(args, k, False)})
    if getattr(args, "no_eos_regression", False):
        flags["eos_regression"] = False
    if getattr(args, "no_recombination", False):
        flags["recombination"] = False
    return {k: v for k, v in flags.items() if v is not None}


def _grid_import_flags(args) -> dict | None:
    """study build geo --import [files] --units --grid: None when not importing."""
    files = getattr(args, "grid_import", None)
    if files is None:
        if getattr(args, "units", None) or getattr(args, "grid_title", None):
            raise SystemExit("--units and --grid go with --import")
        return None
    return {"files": files, "units": getattr(args, "units", None), "grid_title": getattr(args, "grid_title", None)}


def _study_build(cfg, con, what, name, from_proposal=None, fluid_options: dict | None = None,
                 grid_import: dict | None = None):
    """Run a modeler or the deck builder on the study's data in the database, with the study's names.
    from_proposal: geo only, an accepted review proposal on one of the study's geo versions.
    fluid_options: fluid only, from _fluid_build_flags. grid_import: geo only, {files, units, grid_title}: import the
    study's filed grid instead of building one (#151)."""
    import json
    from .core import studies
    from .core.errors import INVALID_INPUT, ToolError
    from .data import store
    if grid_import is not None:
        if what != "geo":
            raise ToolError(INVALID_INPUT, f"--import imports a geo grid, not a {what} model")
        from .geo.grid_import import import_geo_model, study_grid_files
        st = studies.status(con, name)
        paths, ids = study_grid_files(con, name, grid_import.get("files") or None)
        return import_geo_model(cfg, paths, name=st["study"]["spec"]["models"]["geo"], units=grid_import.get("units"),
                                unit_system="METRIC",     # a study's models are METRIC (#156)
                                grid_title=grid_import.get("grid_title"), description=f"study {name}",
                                data_source={"study": name}, source_file_ids=ids, wells=store.survey_xyz(con, name))
    fluid_options = dict(fluid_options or {})
    if fluid_options and what != "fluid":
        flag = lambda k: {"eos_regression": "no-eos-regression",  # noqa: E731
                          "recombination": "no-recombination"}.get(k, k.replace("_", "-"))
        raise ToolError(INVALID_INPUT, f"--{', --'.join(flag(k) for k in fluid_options)} only "
                                       f"apply to a fluid build, not {what}")
    if from_proposal is not None:
        from .core import models as mdl
        from .core import proposals as props
        from .geo.proposal_build import build_from_proposal
        from .reviews import build_from_proposal as build_kind
        if what not in props.KINDS:
            raise ToolError(INVALID_INPUT, f"--from-proposal builds a {' or '.join(props.KINDS)} model")
        p = props.get(con, from_proposal)
        if p["model_kind"] != what:
            raise ToolError(INVALID_INPUT, f"proposal {from_proposal} is for a {p['model_kind']} model, not {what}")
        src = (mdl.header(con, what, p["base_version_id"]).get("spec_json") or {}).get("data_source") or {}
        if src.get("study") != name:
            raise ToolError(INVALID_INPUT, f"proposal {from_proposal} is on a {what} version that isn't from study {name}")
        return build_kind(cfg, what, from_proposal)
    st = studies.status(con, name)
    spec, folder = st["study"]["spec"], Path(st["study"]["folder"])
    if what != "deck" and not store.ready(con, name, what):
        blocking = [i for i in store.issues(con, name, what) if i["severity"] in ("required", "decision")]
        # the user's OK for the default separator settles the missing separator stages; the build records it
        waived = [i for i in blocking if what == "fluid" and fluid_options.get("allow_default_stages")
                  and i["item"] == "separator"]
        todo = [i["message"] for i in blocking if i not in waived]
        if todo or not waived:
            raise ToolError(INVALID_INPUT, f"the {what} data isn't ready: " + ("; ".join(todo) if todo else
                            f"nothing loaded; the data manager runs `arsnt data load {name}`"))
    res = {t["task"]: t["result"] for t in st["tasks"]}
    src = {"study": name}
    from .data import deck_source
    if deck_source.has_deck(con, name):   # data read from a deck: rebuild it as it was
        if fluid_options:
            raise ToolError(INVALID_INPUT, f"study {name} was read from a deck: its fluid model is the deck's PVT, "
                                           f"rebuilt as it was, so the fluid build options don't apply")
        if what in ("fluid", "geo", "res", "well"):
            geo_v = (res.get("geo") or {}).get("version_id") if what in ("well", "res") else None
            return deck_source.build_model(cfg, con, name, what, spec["models"][what], geo_version_id=geo_v,
                                           description=f"study {name}")
        if what == "deck":
            from .deck.build import build_deck
            missing = [k for k in MODEL_KINDS if not (res.get(k) or {}).get("version_id")]
            if missing:
                raise ToolError(INVALID_INPUT, f"no finished {', '.join(missing)} model in study {name} yet")
            ds = deck_source.deck_spec(con, name, spec["deck"], spec["requirement"],
                                       {k: int(res[k]["version_id"]) for k in MODEL_KINDS})
            (folder / "deck").mkdir(exist_ok=True)
            (folder / "deck" / "deck_spec.json").write_text(json.dumps(ds, indent=2, default=str))
            return build_deck(ds, cfg)
    if what == "fluid":
        from .fluid.pipeline import build_fluid_model
        from .servers.data_server import DataService
        from .servers.pvt_server import PVTService
        fi, gaps = store.fluid_input(con, name)
        decisions = {k: fluid_options.pop(k, False) for k in ("allow_default_stages", "accept_tolerance_miss")}
        return build_fluid_model(fi, spec["models"]["fluid"], data=DataService("fluid", cfg), pvt=PVTService(cfg),
                                 options=fluid_options, origin="built", user_description=f"study {name}", gaps=gaps,
                                 **decisions)
    if what == "geo":
        from .geo.pipeline import build_geo_model
        gspec = store.geo_spec(con, name)
        return build_geo_model(cfg, tops=store.tops(con, name), logs=store.logs(con, name, gspec.get("curves")),
                               spec=gspec, name=spec["models"]["geo"], surveys=store.survey_xyz(con, name),
                               description=f"study {name}", data_source=src,
                               source_file_ids=store.source_file_ids(con, name, store.FOR["geo"]))
    if what == "res":
        from .res.pipeline import build_res_model
        geo_v = (res.get("geo") or {}).get("version_id")
        if not geo_v:
            raise ToolError(INVALID_INPUT, f"study {name} has no finished geo model yet: the res model is defined on it")
        return build_res_model(cfg, spec=store.res_spec(con, name), name=spec["models"].get("res", f"{name}_Res"),
                               geo_version_id=int(geo_v), description=f"study {name}", data_source=src,
                               source_file_ids=store.source_file_ids(con, name, store.FOR["res"]))
    if what == "well":
        from .well.pipeline import build_well_model
        geo_v = (res.get("geo") or {}).get("version_id")
        inputs, left_out = store.study_window(store.well_inputs(con, name), str(spec["start_date"])[:10],
                                              studies.end_date(spec))
        return build_well_model(cfg, inputs, spec["models"]["well"], notes=left_out,
                                start_date=spec["start_date"], geo_version_id=geo_v,
                                unit_system="METRIC", description=f"study {name}",    # its data is METRIC (#156)
                                data_source=src, source_file_ids=store.source_file_ids(con, name, store.FOR["well"]))
    if what == "deck":
        from .deck.build import build_deck
        missing = [k for k in MODEL_KINDS if not (res.get(k) or {}).get("version_id")]
        if missing:
            raise ToolError(INVALID_INPUT, f"no finished {', '.join(missing)} model in study {name} yet")
        ds = {"name": spec["deck"], "requirement": spec["requirement"], "start_date": spec["start_date"],
              "report": spec["report"], **{k: int(res[k]["version_id"]) for k in MODEL_KINDS}}
        for k in ("years", "end_date", "summary"):
            if spec.get(k):
                ds[k] = spec[k]
        (folder / "deck").mkdir(exist_ok=True)
        (folder / "deck" / "deck_spec.json").write_text(json.dumps(ds, indent=2))
        return build_deck(ds, cfg)
    raise ToolError(INVALID_INPUT, "build fluid, geo, res, well or deck")


def cmd_data(args):
    """Data manager: load a study's inbox into the database (load), only report (check), or show what is loaded."""
    import getpass
    import json
    from .core import db as dbmod
    from .core.errors import ToolError
    from .data import store
    from .data.load import load
    cfg = cfgmod.load(args.config)
    con = dbmod.connect(cfg.database)
    try:
        if args.dcmd == "from-deck":
            from .data.deck_source import load_deck
            m = load_deck(con, args.name, args.deck, write=not args.check)
            if args.json:                    # the JSON alone, so it parses (the summary is its spoken_summary, #91)
                print(json.dumps(m, indent=2, default=str))
                raise SystemExit(0 if m["all_ready"] else 2)
            print(m["spoken_summary"])
            for kind, tabs in m["deck"]["tables"].items():
                print(f"  {kind:<6} " + ", ".join(f"{t} {n}" for t, n in tabs.items()))
            print(f"  coverage: {m['deck']['coverage']}  period {m['deck']['start_date']} to {m['deck']['end_date']}")
            for i in m["issues"]:
                print(f"    {i['modeler']:<5} [{i['severity']}] {i['item']}: {i['message']}"[:220])
            if args.complete and not args.check:
                _complete_data_task(con, args.name, m)
            raise SystemExit(0 if m["all_ready"] else 2)
        if args.dcmd == "export-deck":
            from .data.deck_extract import export_deck
            r = export_deck(con, args.name, args.folder, with_source=not args.no_source)
            print(json.dumps(r, indent=2, default=str) if args.json else r["spoken_summary"])
            return
        if args.dcmd == "from-study":
            from .data.deck_source import copy_input
            m = copy_input(con, args.name, args.source, write=not args.check)
            print(json.dumps(m, indent=2, default=str) if args.json else m["spoken_summary"])
            raise SystemExit(0 if m["all_ready"] else 2)
        if args.dcmd == "verify":
            v = store.verify(con, args.name)
            print(v["spoken_summary"])
            for b in v["not_ok"]:
                print(f"  {b['status']:<8} {b['original']}  ({b['path']})")
            for b in v.get("decks_overwritten", []):
                print(f"  note     {b['original']}: written over by deck {b['overwritten_by']}'s build (before 1.0.0)")
            raise SystemExit(0 if not v["not_ok"] else 2)
        if args.dcmd == "show":
            m = store.inventory(con, args.name)
            if args.dataset == "deck":
                from .data.deck_source import deck_info
                d = deck_info(con, args.name)
                print(json.dumps({k: d[k] for k in ("source_path", "folder", "grid", "coverage", "spec")},
                                 indent=2, default=str)[:6000])
                return
            if args.dataset == "files":
                for f in store.files(con, args.name, well=args.well):
                    print(f"  {f['category']:<10} {f['format']:<10} {f['status']:<7} {f['original']}"
                          f"{'  (' + f['well_name'] + ')' if f['well_name'] else ''}")
                return
            if args.dataset:
                out = (store.log_stats(con, args.name, args.well) if args.dataset == "logs" else
                       store.rows(con, args.name, args.dataset, args.well, args.limit))
                print(json.dumps(out, indent=2, default=str))
                return
        else:
            m = load(con, args.name, write=args.dcmd == "load")
    except ToolError as e:
        raise SystemExit(str(e))
    if args.json:                            # the JSON alone, so it parses (#91)
        print(json.dumps(m, indent=2, default=str))
        raise SystemExit(0 if m["all_ready"] else 2)
    print(m["spoken_summary"] + ("" if m.get("loaded", True) else "  (check only: nothing was written)"))
    for k, d in m["datasets"].items():
        if d["rows"] or args.dcmd != "show":
            extra = (f"  wells: {', '.join(d['wells'][:10])}" if d.get("wells") else "") + \
                    (f"  curves: {', '.join(d['curves'][:10])}" if d.get("curves") else "")
            print(f"  {k:<13} {d['rows']:>7} {d.get('unit', 'rows')}{extra}"[:200])
    for kind in MODEL_KINDS:
        print(f"  {kind}: {'ready' if m['ready'][kind] else 'NOT ready'}")
    for i in m["issues"]:
        print(f"    {i['modeler']:<5} [{i['severity']}] {i['item']}: {i['message']}"[:220])
    if m.get("unrecognised"):
        print(f"  not recognised (left in the inbox): {', '.join(m['unrecognised'])}")
    if getattr(args, "complete", False):
        _complete_data_task(con, args.name, m)
    raise SystemExit(0 if m["all_ready"] else 2)


def _complete_data_task(con, name: str, m: dict) -> None:
    """`data load` or `data from-deck` with --complete: the terminal's way to finish the data task once every
    modeler is ready (#156, #265)."""
    import getpass
    from .core import studies
    if not m["all_ready"]:
        print("  the data task is not completed: not every modeler is ready (see above)")
        return
    t = studies._task(con, studies._study(con, name)["id"], "data")
    if t["status"] == "done":
        print(f"  the data task was already done: a model built before this load keeps the data it was built "
              f"from until it is rebuilt (arsnt study task {name} <model> reopen, then arsnt study build "
              f"<model> {name} --complete)")
    else:
        studies.start_task(con, name, "data", actor=getpass.getuser())
        studies.complete_task(con, name, "data", {}, actor=getpass.getuser())
        print("  data task done: the modelers can start")


def cmd_results(args):
    """Results viewer: open a run in ResInsight (grid, properties over time, summary vectors)."""
    import json
    from .viewer import open_in_resinsight
    cfg = cfgmod.load(args.config)
    if args.init and args.deck is None:
        raise SystemExit("--init needs --deck <deck id>")
    from .core.errors import ToolError
    try:
        r = open_in_resinsight(cfg, run_id=args.run, study=args.study, case=args.case, geo=args.geo,
                               deck=args.deck if args.init or args.deck is not None else None, dry_run=args.dry_run)
    except ToolError as e:      # an unknown study or deck: the same answer as the other targets (#325)
        r = {"ok": False, "spoken_summary": f"Nothing to open: {e.message}."}
    if getattr(args, "json", False):
        print(json.dumps(r, indent=2, default=str))
        raise SystemExit(0 if r["ok"] else 2)
    print(r["spoken_summary"])
    if args.dry_run and r.get("command"):
        print(" ".join(r["command"]))
    raise SystemExit(0 if r["ok"] else 2)


def _json_arg(value: str):
    """A JSON option as written on the command line, or the file holding it (#265: the help said JSON, and only a
    file was read)."""
    import json as _json
    text = value if value.lstrip().startswith(("{", "[")) else Path(value).expanduser().read_text()
    return _json.loads(text)


def cmd_hm(args):
    """History matching: observations, misfit and the HM report on finished runs; setups, variants, sensitivities."""
    import json as _json

    from .core.errors import ToolError
    from .hm import service
    cfg = cfgmod.load(args.config)
    con = db.connect(cfg.database)
    if args.hcmd in HM_PHASE2:
        try:
            _cmd_hm2(args, cfg, con)
        except ToolError as e:
            raise SystemExit(f"{e.code}: {e.message}") from None
        return
    obj = _json_arg(args.objective) if getattr(args, "objective", None) else None
    kw = dict(study=args.study, source=args.source, truth_run_id=args.truth_run)
    try:
        if args.hcmd == "observations":
            r = service.observation_inventory(con, run_id=args.run, **kw)
            if args.json:
                print(_json.dumps(r, indent=2, default=str))
                return
            print(f"source {r['source']}, {r['period'][0]} to {r['period'][1]}, {r['points']} points")
            for w in r["wells"]:
                qs = ", ".join(f"{q} {d['non_zero']}/{d['points']}" for q, d in w["quantities"].items())
                ctl = f"  control {'/'.join(w['controls'])}, honoured {', '.join(w['honoured']) or '-'}" \
                    if w["controls"] else ""
                print(f"  {w['well']:<8} {qs}{ctl}")
            return
        if args.hcmd == "misfit":
            r = service.public(service.run_misfit(con, args.run, objective=obj, **kw), max_terms=args.terms)
            if args.json:
                print(_json.dumps(r, indent=2, default=str))
                return
            print(r["spoken_summary"])
            for t in r["terms"]:
                extra = (f"cum {t['cum_error_pct']:+.1f} %" if t.get("cum_error_pct") is not None else
                         f"last {t['last_error']:+.1f}" if "last_error" in t else "")
                flag = "" if t["in_total"] else "  (honoured, not in total)"
                print(f"  {t['well']:<8} {t['quantity']:<9} misfit {t['misfit']:10.3f}  n {t['n']:4d}  {extra}{flag}")
            return
        if args.hcmd == "report":
            r = service.write_report(cfg, con, args.run, objective=obj, **kw)
            print(r["spoken_summary"])
            print(r["report"])
            raise SystemExit(0 if r["report_ok"] else 2)
    except ToolError as e:
        raise SystemExit(f"{e.code}: {e.message}") from None


HM_PHASE2 = ("targets", "setup", "base", "sensitivity", "status", "stop", "cases", "case", "match-report",
             "optimise", "propose", "proposal", "confirm")


def _cmd_hm2(args, cfg, con):
    import json as _json

    from .hm import jobs, params
    out = lambda r: print(_json.dumps(r, indent=2, default=str))  # noqa: E731
    c = args.hcmd
    if c == "targets":
        t = params.targets(con, args.deck)
        if args.json:
            return out(t)
        print(f"grid {' x '.join(map(str, t['grid']))}")
        for z in t["zones"]:
            print(f"  zone {z['zone']:<12} layers {z['layers']:<7} PERMX {z['mean_permx']}")
        if not t["zones"]:     # an imported grid has no zones: parameters target layer ranges
            fmt = lambda v: "-" if v is None else f"{v:.4g}"  # noqa: E731
            print("  no zones: target layer ranges. Mean per layer:")
            for lay in t["layers"]:
                print(f"  layer {lay['layer']:<3} PERMX {fmt(lay['mean_permx']):>8}  PERMZ {fmt(lay['mean_permz']):>8}  "
                      f"PORO {fmt(lay['mean_poro']):>6}")
        for f in t["faults"]:
            print(f"  fault {f['fault']:<12} MULTFLT {f['multflt']:g}")
        for st in t["satnums"]:
            print(f"  SATNUM {st['satnum']}: " + ("tabulated" if st["tabulated"] else _json.dumps(st["corey"])))
        for a in t["aquifers"]:
            print(f"  aquifer {a['aquifer']} {a['type']} volume {a['water_volume']} PI {a['productivity_index']}")
        print("kinds: " + ", ".join(t["kinds"]))
        return
    if c == "setup":
        spec = _json_arg(args.params)
        ps = spec["parameters"] if isinstance(spec, dict) else spec
        obj = spec.get("objective") if isinstance(spec, dict) else None
        jobs.check_base_deck(cfg, con, args.deck)
        r = jobs.setup(con, args.name, args.deck, ps, study=args.study, source=args.source,
                       truth_run_id=args.truth_run, objective=obj)
        print(r["read_back"])
        print(f"hm id {r['hm_id']}, revision {r['revision']}")
        return
    if c in ("base", "sensitivity"):
        h = jobs.get_hm(con, args.hm)
        jobs.check_base_deck(cfg, con, h["deck_id"])
        job = jobs.create_job(con, h, c)
        print(f"job {job}: {len(jobs.plan(h, c))} case(s), {jobs.slots(cfg)} at a time")
        j = jobs.Runner(cfg, job, log=lambda m: print("  " + m)).run()
        print(jobs.spoken_job(j))
        if c == "sensitivity" and j.get("result"):
            for d in j["result"]["tornado"]:
                lo = "failed" if d["misfit_low"] is None else f"{d['misfit_low']:.4g}"
                hi = "failed" if d["misfit_high"] is None else f"{d['misfit_high']:.4g}"
                print(f"  {d['rank']:>2}. {d['name']:<16} low {lo:>10}  high {hi:>10}  "
                      f"best reduction {d['best_reduction']:.4g}")
        return
    if c == "status":
        j = jobs.get_job(con, args.job)
        return out(j) if args.json else print(jobs.spoken_job(j))
    if c == "stop":
        jobs.stop_job(con, args.job, args.now)
        print(f"job {args.job} will stop" + (" now" if args.now else " after its running cases"))
        return
    if c == "cases":
        h = jobs.get_hm(con, args.hm)
        rows = jobs.cases(con, h["id"], args.order, args.limit)
        if args.json:
            return out(rows)
        for r in rows:
            m = "-" if r["misfit"] is None else f"{r['misfit']:.4g}"
            vals = ", ".join(f"{k}={v:.4g}" for k, v in r["values"].items())
            print(f"  case {r['case_no']:>3} {r['status']:<7} misfit {m:>10}  {r['label'] or ''}  [{vals}]")
        return
    if c == "case":
        h = jobs.get_hm(con, args.hm)
        return out(jobs.case_detail(con, h["id"], args.case))
    if c == "optimise":
        h = jobs.get_hm(con, args.hm)
        jobs.check_base_deck(cfg, con, h["deck_id"])
        job = jobs.create_job(con, h, "optimise", {"method": "lsq", "start": args.start,
                                                   "budget_runs": args.budget_runs, "budget_hours": args.budget_hours,
                                                   "target_misfit": args.target})
        print(f"job {job}: least squares, up to {args.budget_runs} case(s), {jobs.slots(cfg)} at a time")
        j = jobs.Runner(cfg, job, log=lambda m: print("  " + m)).run()
        print(jobs.spoken_job(j))
        r = j.get("result") or {}
        if r:
            print(f"  stopped because {r['stopped_because']} after {r['iterations']} iteration(s), "
                  f"{r['cases_run']} case(s); best case {r['best_case']} misfit {r['best_misfit']:.4g} "
                  f"(base {r['base_misfit'] if r['base_misfit'] is None else format(r['base_misfit'], '.4g')})")
            for k, v in r["best_values"].items():
                print(f"    {k} = {v:.6g}" + ("  (at a bound)" if k in r["at_bound"] else ""))
        return
    if c == "propose":
        from .hm import proposals
        r = proposals.propose(cfg, con, args.hm, case=args.case, note=args.note, digits=args.digits)
        print(r["spoken_summary"])
        return
    if c == "proposal":
        from .hm import proposals
        return out(proposals.show(con, args.proposal_id))
    if c == "confirm":
        from .hm import proposals
        r = proposals.confirm(con, args.proposal_id, args.run)
        print(r["spoken_summary"])
        raise SystemExit(0 if r["status"] == "confirmed" else 2)
    if c == "match-report":
        r = jobs.write_match_report(cfg, con, args.hm)
        print(r["spoken_summary"])
        print(r["report"])
        raise SystemExit(0 if r["report_ok"] else 2)


def cmd_setup(args):
    from pathlib import Path
    from .core import db as dbmod
    from .setup import write_workspace
    from .clients import NAMES, parse, reviewer_hint
    try:
        clients = parse(args.client)
    except ValueError as e:
        raise SystemExit(f"arsnt setup: {e}")
    r = write_workspace(Path(args.workspace), config=args.config, force=args.force, clients=clients)
    cfg = cfgmod.load(r["config"])
    if not cfg.database.exists():
        dbmod.init_db(cfg.database)
    for sub_ in ("inbox", "models", "decks", "qc", "debug", "runs", "imports"):
        (cfg.file_store / sub_).mkdir(parents=True, exist_ok=True)
    print(f"Workspace ready: {r['workspace']}")
    print(f"  config      {r['config']}")
    print(f"  database    {cfg.database}")
    print(f"  inbox       {cfg.inbox}")
    print(f"  MCP servers {', '.join(r['servers'])}  (.mcp.json)")
    print("  agents      .claude/agents/  skills .claude/skills/  rules CLAUDE.md")
    from .clients import AGENT_FILE, MCP_FILE
    for c in r["clients"][1:]:
        print(f"  {NAMES[c]:<16} servers {MCP_FILE[c]}  agents {Path(AGENT_FILE[c]).parent}/  skills .agents/skills/"
              "  rules AGENTS.md")
    print(f"\nReviewer (YOUR client only): add the server in {r['reviewer']}")
    for c in r["clients"]:
        print(f"  {reviewer_hint(c, r['reviewer'])}")
    print("  in a session you use yourself, never in the agents workspace.")
    print(f"\nNext: cd {r['workspace']} && arsnt --config {r['config']} doctor")


def cmd_workspace(args):
    """`arsnt workspace create|update`: the agents' workspace in one command (see arsnt/workspace.py)."""
    from . import workspace as wsmod
    from .clients import ask, workspace_clients
    from .core.errors import ToolError
    try:
        if args.wcmd == "create":
            # New workspaces require an explicit choice.
            clients = workspace_clients(args.client) if args.client or not sys.stdin.isatty() else ask()
            wsmod.create(args.workspace, auto_approve=args.auto_approve, resinsight=args.resinsight,
                         approve=args.approve_servers, default=not args.no_default, arsws=not args.no_arsws,
                         clients=clients)
        elif args.wcmd == "update":
            wsmod.update(args.workspace, arsws=not args.no_arsws, approve=args.approve_servers,
                         clients=workspace_clients(args.client) if args.client else None)
        elif args.wcmd == "switch":
            wsmod.switch(args.workspace)
        elif args.wcmd == "list":
            wsmod.list_workspaces()
        elif args.wcmd == "remove":
            confirm = None
            if args.delete:
                from pathlib import Path
                target = Path(args.workspace).expanduser().resolve()
                if target.exists():
                    if not sys.stdin.isatty():
                        raise SystemExit("FAIL deleting a workspace needs a person at a terminal (you type its name); "
                                         "without --delete it is only forgotten")
                    confirm = input(f"Delete {target}: its database, data, runs and QC reports. This can't be undone. "
                                    f"Type '{target.name}' to confirm: ")
            wsmod.remove(args.workspace, delete=args.delete, confirm=confirm)
        else:
            wsmod.show()
    except ToolError as e:
        raise SystemExit(f"FAIL {e.message}") from None
    except ValueError as e:                          # an unknown --client
        raise SystemExit(f"FAIL {e}") from None


def cmd_remaster(args):
    """Remaster (#355): an existing deck taken through inspection, extraction, packaging and, with --rebuild, a
    rebuild and comparison, into files/remaster/<name>/. Never opens the workspace's database or any Study."""
    import json
    from . import remaster
    cfg = cfgmod.load(args.config)
    if args.rcmd == "run":
        say = None if args.json else (lambda s: print(f"  {s} ...", file=sys.stderr, flush=True))
        r = remaster.run(cfg, args.deck, args.name, rebuild=args.rebuild, on_progress=say)
    elif args.rcmd == "status":
        r = remaster.status(cfg, args.name)
    elif args.rcmd == "remove":
        r = remaster.remove(cfg, args.name)
    else:
        rows = remaster.list_(cfg)
        if args.json:
            print(json.dumps({"remasters": rows}, indent=2))
        else:
            for x in rows:
                print(f"  {x['name']:<24} {x['status']:<7} {x['updated']}  {x['source']}")
            print(f"{len(rows)} Remaster(s) in {remaster.home(cfg)}")
        return
    if args.json:
        print(json.dumps(r, indent=2, default=str))
    else:
        print(r["spoken_summary"])
    raise SystemExit(0 if r["ok"] else 2)


def cmd_projects(args):
    """Every Study and Remaster in the workspace (#355), for a project selector."""
    import json
    from . import remaster
    from .core import db as dbmod
    cfg = cfgmod.load(args.config)
    con = dbmod.connect(cfg.database)
    try:
        rows = remaster.projects(cfg, con)
    finally:
        con.close()
    if args.json:
        print(json.dumps({"projects": rows}, indent=2))
        return
    for x in rows:
        print(f"  {x['type']:<8} {x['name']:<24} {x['status']}")


def cmd_contract(args):
    """What ARSNT Studio may rely on (#325): the contract revision, the schema, the commands and tables it uses,
    and the workspace database's state, read only."""
    import json
    from .contract import describe
    path = cfgmod.find_path(args.config)
    if args.config and path is None:
        raise SystemExit(f"{args.config}: no such config file")
    r = describe(cfgmod.load(path) if path else None, path)
    ws = r["workspace"]
    if args.json:
        print(json.dumps(r, indent=2, default=str))
    else:
        print(f"ARSNT {r['arsnt']}: contract {r['contract']}, schema {r['schema']}")
        print(f"  workspace: {ws['config']}: {ws['message']}" if ws else "  no workspace (no arsnt.toml found)")
    raise SystemExit(0 if ws is None or ws["state"] == "current" else 2)


def cmd_backup(args):
    """A consistent copy of the database, the config and a manifest (and with --files the file store)."""
    from . import maintenance as mt
    cfg = cfgmod.load(args.config)
    r = mt.backup(cfg, config_path=cfgmod.find_path(args.config), out=args.out, files=args.files)
    m = r["manifest"]
    rows = ", ".join(f"{v} {k}" for k, v in m["rows"].items() if v)
    print(f"Backup: {r['archive']} ({mt.human(r['bytes'])})")
    print(f"  database {m['database']}{' and the file store' if m['with_files'] else ''}; {rows or 'empty'}")
    if not m["with_files"]:
        print(f"  the file store ({m['file_store']}) is not in it: add --files")


def cmd_clean(args):
    """List what can go (failed runs, older unapproved imports, views); remove it with --yes."""
    from . import maintenance as mt
    cfg = cfgmod.load(args.config)
    cats = [c for c in mt.CATEGORIES if getattr(args, c)] or list(mt.CATEGORIES)
    print(f"File store {cfg.file_store}: " + ", ".join(f"{u['folder']} {mt.human(u['bytes'])}" for u in mt.usage(cfg)))
    items = mt.plan(cfg, cats)
    if not items:
        print(f"Nothing to clean ({', '.join(cats)}).")
        return
    for c in cats:
        mine = [i for i in items if i["category"] == c]
        if mine:
            print(f"\n{c}: {len(mine)}, {mt.human(sum(i['bytes'] for i in mine))}")
            for i in mine:
                print(f"  {mt.human(i['bytes']):>9}  {i['path']}  ({i['why']})")
    total = sum(i["bytes"] for i in items)
    if not args.yes:
        print(f"\n{mt.human(total)} can go. Nothing removed: run again with --yes to remove it.")
        return
    r = mt.clean(cfg, items)
    print(f"\nRemoved {len(r['removed'])} folder(s), {mt.human(r['bytes'])} freed.")


def _mode(argv) -> None:
    """`arsnt mode ...` belongs to the arsnt on PATH (the launcher, arsnt/launcher.py), which switches installs; this
    install's own command (an activated venv, .venv/bin/arsnt, or a pipx or uv install) hands it over: to the copy
    on PATH when there is one that knows package installs (0.6's knew only checkouts, #222), else to the launcher in
    this package."""
    here = Path(sys.argv[0]).resolve() if sys.argv and sys.argv[0] else None
    on_path = Path.home() / ".local" / "bin" / "arsnt"
    try:
        knows_packages = "def venv_bin(" in on_path.read_text(errors="replace")
    except OSError:
        knows_packages = False
    for cand in ((on_path,) if knows_packages else ()) + (Path(__file__).resolve().with_name("launcher.py"),):
        if cand.is_file() and cand.resolve() != here:
            os.execv(sys.executable, [sys.executable, str(cand), "mode", *argv])
    sys.exit("arsnt mode: the launcher isn't installed (arsnt/launcher.py)")


def cmd_samples(args):
    """The sample data sets (#144): list, studies, fetch, derive, where, verify."""
    import json

    from . import samples as S
    from .samples.catalog import DATASETS
    base = Path(args.root).expanduser() if getattr(args, "root", None) else S.root()
    study = next((d for d in (base.resolve(), *base.resolve().parents) if (d / "study.json").is_file()), None)
    if study is not None and args.scmd in ("fetch", "derive"):
        # sample data reaches a study only when it's started from a sample, or by `study fill` (#254)
        raise SystemExit(f"{base} is inside the study {study.name}: sample data goes into a study only through "
                         f"arsnt study init --sample, or arsnt study fill {study.name} for a study started from a "
                         "sample")
    names = lambda: S.order(S.all_names() if args.names == ["all"] else args.names)
    try:
        if args.scmd == "list":
            for d in DATASETS:
                st = S.status(d.name, base)
                print(f"{d.name:20s} {st['state']:9s} {d.kind:8s} {d.title}")
                if args.verbose:
                    print(f"    source:  {d.source}\n    licence: {d.licence}\n    credit:  {d.credit}\n"
                          f"    holds:   {d.holds}\n    use:     {d.use}")
                    if d.note:
                        print(f"    note:    {d.note}")
            print(f"\nsamples folder: {base}")
        elif args.scmd == "where":
            if args.env:
                for k, v in S.env(base).items():
                    print(f'export {k}="{v}"')
            else:
                print(S.path(args.name, base))
        elif args.scmd == "fetch" and args.for_:    # only the files one sample study reads (#273)
            from .samples import cases as C
            from .samples.studies import SAMPLE_STUDIES
            if args.for_ not in SAMPLE_STUDIES:
                raise SystemExit(f"arsnt samples fetch --for: no sample study '{args.for_}': "
                                 f"{', '.join(SAMPLE_STUDIES)}")
            src = Path(args.from_).expanduser() if args.from_ else None
            s = SAMPLE_STUDIES[args.for_]
            for n in s["needs"]:
                paths = C.recorded_sources(s["case"]) if n == "opm-tests" else None
                r = S.fetch(n, base, src, paths=paths)
                print(f"{n}: {r['status']}" + (f" ({len(paths)} files for {args.for_})" if paths else ""))
            print(f"Start it: arsnt study init <name> --sample {args.for_}")
        elif args.scmd == "studies":            # the sample studies to choose from (#273)
            from .samples import studies as SS
            if args.name:
                print(SS.describe(args.name, base))
                return
            rows = SS.listing(base)
            if args.json:
                print(json.dumps(rows, indent=2))
                return
            print(f"  {'Sample':7s} {'What you learn':42s} {'Download':9s} {'Needs':16s} {'Time':15s} Data")
            for r in rows:
                print(f"{'*' if r['recommended'] else ' '} {r['sample']:7s} {r['teaches']:42s} {r['download']:9s} "
                      f"{r['needs']:16s} {r['time']:15s} {'here' if r['here'] else 'to fetch'}")
            print("\n* recommended to start. Details: arsnt samples studies <sample>. "
                  "Start one: arsnt study init <name> --sample <sample>")
        elif args.scmd == "fetch":
            if not args.names:
                raise SystemExit("arsnt samples fetch: name the data sets (or all), or --for <sample>")
            src = Path(args.from_).expanduser() if args.from_ else None
            if src is not None and args.databricks:
                raise SystemExit("arsnt samples fetch: --from or --databricks, not both")
            from .samples.databricks import FOLDERS as SHARED
            for n in names():
                via = args.databricks if n in SHARED else None
                if args.databricks and not via and args.names != ["all"]:
                    raise SystemExit(f"arsnt samples fetch: --databricks is for {' and '.join(SHARED)} "
                                     f"(Equinor's Volve share), not {n}")
                if args.names == ["all"] and S.dataset(n).kind == "manual" and src is None and not via:
                    print(f"{n}: skipped (manual: {S.dataset(n).note})")
                    continue
                r = S.fetch(n, base, src, databricks=via)
                print(f"{n}: {r['status']}")
            if args.derive:
                args.scmd = "derive"
                return cmd_samples(args)
        elif args.scmd == "derive":
            for n in names():
                if S.dataset(n).kind == "manual" and args.names == ["all"]:
                    continue
                r = S.derive(n, base)
                if r["files"]:
                    print(f"{n}: {len(r['files'])} files" + (f"; NOT as the reference: {', '.join(r['differ'])}"
                                                            if r["differ"] else ""))
        elif args.scmd == "verify":
            bad = 0
            for n in names():
                st = S.status(n, base)
                print(f"{n}: {st['state']} ({st['ok']} ok)")
                for m in st["missing"]:
                    print(f"    missing  {m}")
                for c in st["changed"]:
                    print(f"    CHANGED  {c}")
                bad += bool(st["changed"]) + bool(st["missing"])
            sys.exit(1 if bad else 0)
        elif args.scmd == "cases":
            from .samples import cases as C
            if args.action == "list":
                ref = C.recorded()
                for c in C.CASES:
                    gone = C.gone(c, base)
                    print(f"{c.key:12s} {'ready' if not gone else 'needs ' + ' '.join(gone):24s} "
                          f"{' '.join(c.verify):26s} {c.title}{'' if c.key in ref else '  (no checksums kept)'}")
                print("\narsnt samples cases build --to <folder> [cases]: one folder per case, with its README "
                      "and MANIFEST.csv; --check compares them with the checksums ARSNT keeps")
                return
            if not args.to:
                raise SystemExit(f"arsnt samples cases {args.action}: --to <folder> is needed")
            to = Path(args.to).expanduser()
            if args.action == "check":      # folders built earlier, against the checksums ARSNT keeps (#272)
                keys = args.names or [k for k in C.recorded() if (to / k).is_dir()]
            else:
                for n in args.names:
                    if n not in C.BY_KEY:
                        raise SystemExit(f"arsnt samples: no case '{n}': {', '.join(C.BY_KEY)}")
                keys = args.names or [c.key for c in C.CASES if not C.gone(c, base)]
                for k in keys:
                    r = C.build(k, to, base)
                    prov = ", ".join(f"{n} {k_}" for k_, n in r["provenance"].items() if n)
                    print(f"{k}: {r['files']} files ({prov}) in {r['folder']}")
                print(f"index: {C.index(to)}")
                if args.record:
                    print(f"checksums of {', '.join(keys)} kept in {C.record(to, keys, base)}")
                    return
                if not args.check:
                    return
            if not keys:
                raise SystemExit(f"arsnt samples cases check: no case folder in {to} that ARSNT keeps checksums for")
            bad = 0
            for k in keys:
                r = C.compare(to / k, k)
                print(f"{k}: {r['state']}" + (f" ({r['files']} files)" if r["state"] == "matches" else ""))
                for p in r["problems"]:
                    print(f"    {p}")
                bad += r["state"] != "matches"
            if bad:
                sys.exit(1)
    except S.SamplesError as e:
        sys.exit(f"arsnt samples: {e}")


def cmd_verify(args):
    """ARSNT's test cases on the sample data, with a report (#145)."""
    import time

    from . import verify
    if args.cases[:1] == ["agents"]:
        return _verify_agents(args)
    if args.cases == ["list"]:
        for c in verify.listing():
            here = "ready" if not c["missing"] else "needs: arsnt samples fetch " + " ".join(c["missing"]) + " --derive"
            print(f"{c['case']:10s} {c['title']}\n{'':10s} {here}{'' if c['in_all'] else '   (not in all)'}")
        return
    out = Path(args.out).expanduser() if args.out else Path.cwd() / f"arsnt-verify-{time.strftime('%Y%m%d-%H%M%S')}"
    rep = verify.run(args.cases, out, keep=args.keep)
    print(f"\n{rep['status']}: " + ", ".join(f"{c['case']} {c['status']}" for c in rep["cases"]))
    print(f"report: {out / 'report.md'} (and report.json)")
    sys.exit(0 if rep["status"] == "PASS" else 1 if rep["status"] == "FAIL" else 3)


def _verify_agents(args):
    """arsnt verify agents (#158): what the agents do, with each AI tool, on the sample study."""
    import json
    import time

    from .verify import agents as ag
    if args.cases[1:] == ["list"]:
        for c in ag.CLIENTS:
            why = ag.available(c)
            print(f"{ag.NAMES[c]:20s} {ag.version(c) if not why else 'NOT RUN: ' + why}")
        for s in ag.SCENARIOS:
            print(f"  {s.id:12s} {s.title}")
        return
    clients = [c.strip() for v in (args.client or []) for c in v.split(",") if c.strip()] or list(ag.CLIENTS)
    bad = [c for c in clients if c not in ag.NAMES]
    scen = [s.strip() for v in (args.scenario or []) for s in v.split(",") if s.strip()] or None
    bad += [s for s in scen or [] if s not in ag.BY_ID]
    if bad:
        raise SystemExit(f"unknown: {', '.join(bad)} (tools: {', '.join(ag.NAMES)}; scenarios: {', '.join(ag.BY_ID)})")
    models = dict(m.split("=", 1) for m in (args.model or []) if "=" in m)
    out = Path(args.out).expanduser() if args.out else Path.cwd() / f"arsnt-agents-{time.strftime('%Y%m%d-%H%M%S')}"
    merge = None
    if args.merge:
        try:
            merge = json.loads(Path(args.merge).expanduser().read_text())
        except (OSError, ValueError) as e:
            raise SystemExit(f"--merge {args.merge}: {e}") from None
    rep = ag.run(clients, out, runs=args.runs, models=models, scenarios=scen, keep=args.keep, timeout=args.timeout,
                 merge=merge)
    print(f"\n{rep['status']}: " + ", ".join(f"{c['name']} {c['status']}" for c in rep["clients"]))
    print(f"report: {out / 'report.md'} (and report.json; transcripts in {out / 'transcripts'})")
    sys.exit(0 if rep["status"] == "PASS" else 1 if rep["status"] == "FAIL" else 3)


def legacy_main(argv=None):
    """`opmagent`: the 0.3 name of `arsnt`."""
    print("note: `opmagent` is now `arsnt`; the old name goes in a later release", file=sys.stderr)
    main(argv)


def _given(text: str) -> str:
    """An option that says what the engineer was shown can't be empty: an empty one would skip the check (#339)."""
    if not text.strip():
        raise argparse.ArgumentTypeError("empty: give what you were shown, or leave the option out")
    return text.strip()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["mode"]:
        _mode(argv[1:])
    p = argparse.ArgumentParser(prog="arsnt", epilog="arsnt mode: switch between the user (latest release) and "
                                                     "dev (your clone) installs; see `arsnt mode help`")
    p.add_argument("--version", action="version", version=_version_line(),
                   help="the version, and the release or main-branch commit it runs from")
    p.add_argument("--config", help="path to arsnt.toml")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db", help="create the SQLite database and file store").set_defaults(fn=cmd_init_db)
    x = sub.add_parser("backup", help="back up the database (a consistent copy) and the config, into one archive")
    x.add_argument("--out", help="the folder for the archive (default: ~/.local/share/arsnt/backups)")
    x.add_argument("--files", action="store_true", help="also the file store (without the views: remade when opened)")
    x.set_defaults(fn=cmd_backup)
    x = sub.add_parser("contract", help="what ARSNT Studio may rely on: contract revision, schema, commands, and the "
                                        "workspace database's state (read only)")
    x.add_argument("--json", action="store_true")
    x.set_defaults(fn=cmd_contract)
    rm = sub.add_parser("remaster", help="take an existing deck through inspection, extraction and packaging (and "
                                         "with --rebuild, a rebuild and comparison) into files/remaster/<name>/, "
                                         "outside every study").add_subparsers(dest="rcmd", required=True)
    x = rm.add_parser("run", help="run every stage; a rerun replaces only this Remaster's folder")
    x.add_argument("deck", help="the deck's .DATA file (read, never written)")
    x.add_argument("--name", required=True, help="the Remaster's name (letters, digits, _ or -)")
    x.add_argument("--rebuild", action="store_true",
                   help="also build the models and deck again, in the Remaster's private workspace, and compare them "
                        "with the source (decks; runs too, with Flow)")
    x.add_argument("--json", action="store_true")
    for c_, h_ in (("status", "a Remaster's stages and outputs"),
                   ("remove", "delete a Remaster's folder (no study, nor the source deck, is touched)")):
        x = rm.add_parser(c_, help=h_)
        x.add_argument("name")
        x.add_argument("--json", action="store_true")
    x = rm.add_parser("list", help="the workspace's Remasters")
    x.add_argument("--json", action="store_true")
    for x in rm.choices.values():
        x.set_defaults(fn=cmd_remaster)
    x = sub.add_parser("projects", help="every study and Remaster in the workspace, with its type")
    x.add_argument("--json", action="store_true")
    x.set_defaults(fn=cmd_projects)
    x = sub.add_parser("clean", help="list (and with --yes remove) failed runs' files, older unapproved imports, views")
    x.add_argument("--runs", action="store_true", help="only the output folders of failed runs")
    x.add_argument("--imports", action="store_true", help="only older imports none of whose models are approved")
    x.add_argument("--views", action="store_true", help="only initialisation and static views (remade when opened)")
    x.add_argument("--yes", action="store_true", help="remove them (without it: only list them)")
    x.set_defaults(fn=cmd_clean)
    sm = sub.add_parser("samples", help="the sample data sets: open data from its sources, checked, to learn and test "
                                        "on").add_subparsers(dest="scmd", required=True)
    x = sm.add_parser("list", help="each data set: whether it is here, and (-v) its source, licence and credit")
    x.add_argument("-v", "--verbose", action="store_true")
    x = sm.add_parser("fetch", help="download data sets from their sources (or --from a local copy), sha256 checked")
    x.add_argument("names", nargs="*", help="data set names, or all")
    x.add_argument("--for", dest="for_", metavar="SAMPLE", help="only the files one sample study reads (spe1: "
                                                                 "about 400 KB), see arsnt samples studies")
    x.add_argument("--from", dest="from_", help="a local copy (a folder, e.g. on a USB disk; for volve also its zip)")
    x.add_argument("--databricks", metavar="PROFILE", help="volve and volve-raw from Equinor's share on Databricks, "
                                                           "with this Databricks CLI profile's login (after Get "
                                                           "instant access to the Volve Data Village listing)")
    x.add_argument("--derive", action="store_true", help="then rebuild the derived files")
    x = sm.add_parser("studies", help="the sample studies to choose from: what each teaches, its download, needs "
                                      "and time; with a sample, everything about it (#273)")
    x.add_argument("name", nargs="?")
    x.add_argument("--json", action="store_true")
    x = sm.add_parser("derive", help="rebuild the files ARSNT makes from the data sets (tables, workbooks, surfaces)")
    x.add_argument("names", nargs="+", help="data set names, or all")
    x = sm.add_parser("where", help="where the samples (or one data set) are; --env: shell exports for testing/")
    x.add_argument("name", nargs="?")
    x.add_argument("--env", action="store_true")
    x = sm.add_parser("verify", help="check every file against its sha256 (derived files against the reference)")
    x.add_argument("names", nargs="*", default=["all"])
    x = sm.add_parser("cases", help="the test cases' input, one folder per case, ready to copy into a study's inbox "
                                    "(#267): list them, or build them")
    x.add_argument("action", nargs="?", choices=["list", "build", "check"], default="list")
    x.add_argument("names", nargs="*", help="build: the cases (default: every case whose data is here); check: the "
                                            "cases (default: every folder there ARSNT keeps checksums for)")
    x.add_argument("--to", help="build: the folder to build them in (one sub-folder per case); check: where they are")
    x.add_argument("--check", action="store_true", help="build: then compare each folder, byte for byte, with the "
                                                        "checksums ARSNT keeps (#272)")
    x.add_argument("--record", action="store_true", help="build: keep the folders' checksums in ARSNT's cases.json "
                                                         "(maintainers, in a pull request)")
    for y in sm.choices.values():
        y.add_argument("--root", help="the samples folder (default: $ARSNT_SAMPLES or ~/.local/share/arsnt/samples)")
        y.set_defaults(fn=cmd_samples)
    x = sub.add_parser("verify", help="run ARSNT's test cases on the sample data and write a report: each check, its "
                                      "value, the reference and tolerance, PASS or FAIL, and the environment")
    x.add_argument("cases", nargs="*", default=["all"], help="all (default), list, volve (the cases on Volve's data, which all leaves out), or cases: TC-02 ... TC-09, NORNE-ECL, SPE3-ECL, SPE10; or agents (what the agents do, with each AI tool: arsnt verify agents list)")
    x.add_argument("--out", help="the folder for the report and the cases' workspaces (default: ./arsnt-verify-<time>)")
    x.add_argument("--keep", action="store_true", help="keep each case's workspace (always kept when it fails)")
    x.add_argument("--client", action="append", help="agents: the AI tools (claude, copilot, codex, antigravity; "
                                                     "default: all four); repeat or comma-separate")
    x.add_argument("--runs", type=int, default=3, help="agents: runs per scenario and AI tool (default 3)")
    x.add_argument("--model", action="append", help="agents: a tool's model, as tool=model (codex=gpt-6.2-sol)")
    x.add_argument("--scenario", action="append", help="agents: only these scenarios (arsnt verify agents list)")
    x.add_argument("--merge", metavar="REPORT", help="agents: an earlier report.json to keep the other AI tools of; "
                                                     "the tools run now replace theirs (same version and scenarios)")
    x.add_argument("--timeout", type=int, default=900, help="agents: seconds per run (default 900)")
    x.set_defaults(fn=cmd_verify)
    x = sub.add_parser("doctor", help="check prerequisites and the condition of each agent in the workspace")
    x.add_argument("--workspace", help="the agents workspace (default: the folder of the config, if setup made it)")
    x.add_argument("--deep", action="store_true", help="also start each MCP server over stdio and list its tools")
    x.add_argument("-v", "--verbose", action="store_true", help="every check, and each agent's tasks, requests, reviews, runs")
    x.add_argument("--json", action="store_true", help="the agents report as JSON")
    x.add_argument("--client", action="append", metavar="TOOL", help="also check this AI tool's files (copilot, "
                   "codex, antigravity), even if it isn't set up; those set up are always checked")
    x.set_defaults(fn=cmd_doctor)
    wk = sub.add_parser("workspace", help="create or update the agents' workspace (setup, options, shell variables, "
                                          "checks)").add_subparsers(dest="wcmd", required=True)
    x = wk.add_parser("create", help="a new workspace: files, default workspace, $ARSWS shell variables, doctor")
    x.add_argument("workspace", nargs="?", default="~/ars-agents", help="the folder (default: ~/ars-agents; must be "
                                                                         "new or empty)")
    x.add_argument("--auto-approve", action="store_true", help="approve models that pass their validator "
                                                               "([study] auto_approve = true); default: you approve")
    x.add_argument("--resinsight", help="the ResInsight launcher, if it isn't on PATH, in /opt/ResInsight or "
                                        "~/.local/opt/ResInsight")
    x.add_argument("--approve-servers", action=argparse.BooleanOptionalAction, default=True,
                   help="approve the workspace's MCP servers for Claude Code (.claude/settings.local.json), so it "
                        "doesn't ask at its first start; servers you declined stay declined (default: approve; "
                        "--no-approve-servers: Claude Code asks)")
    x.add_argument("--no-default", action="store_true", help="don't make it the default workspace")
    # --no-opws: the name before 1.0, which arsnt mode still passes to installs of any version
    x.add_argument("--no-arsws", "--no-opws", dest="no_arsws", action="store_true",
                   help="don't add $ARSWS and its folder variables to the shell's startup file")
    x.add_argument("--client", action="append", metavar="TOOL", help="none for command line only, or claude, codex, antigravity (comma-separated). Without it, "
                   "asked at a terminal (--client claude: Claude Code only, no question)")
    x.set_defaults(fn=cmd_workspace)
    x = wk.add_parser("update", help="after an upgrade (tools/upgrade.sh): refresh the agents, skills, MCP servers and CLAUDE.md; keep "
                                     "arsnt.toml, the database and the data")
    x.add_argument("workspace", nargs="?", default=None, help="the workspace (default: the current one, $ARSWS, else "
                                                                "the default workspace)")
    x.add_argument("--approve-servers", action=argparse.BooleanOptionalAction, default=True,
                   help="approve the workspace's MCP servers for Claude Code (.claude/settings.local.json), so it "
                        "doesn't ask at its first start; servers you declined stay declined (default: approve; "
                        "--no-approve-servers: Claude Code asks)")
    x.add_argument("--no-arsws", "--no-opws", dest="no_arsws", action="store_true",
                   help="don't add or refresh the $ARSWS shell variables")
    x.add_argument("--client", action="append", metavar="TOOL", help="none for command line only, or claude, codex, antigravity")
    x.set_defaults(fn=cmd_workspace)
    x = wk.add_parser("switch", help="make another workspace the current one: the default workspace link and $ARSWS "
                                     "point to it")
    x.add_argument("workspace")
    x.set_defaults(fn=cmd_workspace)
    wk.add_parser("show", help="the current workspace, and where $ARSWS, the startup file and the default link "
                               "point").set_defaults(fn=cmd_workspace)
    wk.add_parser("list", help="every workspace this machine knows: which is current, which are missing, their "
                               "studies").set_defaults(fn=cmd_workspace)
    x = wk.add_parser("remove", help="forget a workspace (never the current one); --delete also deletes its folder")
    x.add_argument("workspace")
    x.add_argument("--delete", action="store_true", help="also delete the folder: database, data, runs (you type its "
                                                         "name to confirm; can't be undone)")
    x.set_defaults(fn=cmd_workspace)
    x = sub.add_parser("setup", help="create a local agents workspace for Claude Code (MCP servers, agents, skills)")
    x.add_argument("workspace", nargs="?", default="~/ars-agents")
    x.add_argument("--force", action="store_true", help="overwrite .mcp.json instead of merging")
    x.add_argument("--client", action="append", metavar="TOOL", help="also set up this AI tool: copilot (GitHub Copilot), codex (Codex CLI), antigravity (Antigravity CLI); repeat or comma-separate. Claude Code is always set up")
    x.set_defaults(fn=cmd_setup)
    fl = sub.add_parser("fluid", help="fluid modeler").add_subparsers(dest="fcmd", required=True)
    t = fl.add_parser("template", help="write the Excel lab report template")
    t.add_argument("out")
    t.add_argument("--example", action="store_true", help="fill in the built-in demo oil")
    t.add_argument("--unit-system", dest="unit_system", choices=["METRIC", "FIELD"], default="METRIC",
                   help="the workbook's units: METRIC (degC, bar, sm3/sm3) or FIELD (degF, psia, scf/stb)")
    t.set_defaults(fn=cmd_fluid_template)
    b = fl.add_parser("build", help="build a fluid model from an Excel lab report and submit it for review")
    b.add_argument("--input", required=True)
    b.add_argument("--name", help="model name, e.g. FieldA_Oil")
    b.add_argument("--description")
    b.add_argument("--eos", choices=["PR", "PR78", "SRK"])
    b.add_argument("--volume-shift", dest="volume_shift", action=argparse.BooleanOptionalAction, default=None)
    b.add_argument("--pseudo-components", dest="pseudo_components", type=int)
    b.add_argument("--origin", choices=["built", "demo"], default="built")
    b.add_argument("--allow-default-stages", action="store_true")
    b.add_argument("--accept-tolerance-miss", action="store_true")
    b.add_argument("--no-eos-regression", action="store_true",
                   help="don't regress the EOS to the DL when Bo or Rs miss, nor, with no DL, to the measured GOR and "
                        "Bo (they are still checked)")
    b.add_argument("--no-recombination", action="store_true",
                   help="with no DL: don't recombine the light ends to the measured GOR (it is still checked)")
    b.add_argument("--check", action="store_true", help="only read the workbook and list gaps")
    b.set_defaults(fn=cmd_fluid_build)
    x = fl.add_parser("review", help="review workbench for a fluid version (same as: arsnt review open fluid)")
    x.add_argument("version_id", type=int)
    x.add_argument("--port", type=int, default=0, help="port on 127.0.0.1 (default: any free one)")
    x.add_argument("--no-open", action="store_true", help="print the link only (e.g. for the Claude desktop browser pane)")
    x.set_defaults(fn=cmd_geo_review, review_kind="fluid")
    x = fl.add_parser("qc-data", help="read the versioned fluid QA/QC dataset (no build, QC run, or approval)")
    x.add_argument("version_id", type=int)
    x.add_argument("--json", action="store_true", required=True)
    x.set_defaults(fn=cmd_fluid_qc_data)
    x = fl.add_parser("review-preflight", help="read-only draft fluid decision preflight; never an approval")
    x.add_argument("--request-stdin", action="store_true", required=True,
                   help="read the versioned JSON request from stdin (no justification in command arguments)")
    x.add_argument("--json", action="store_true", required=True)
    x.set_defaults(fn=cmd_fluid_preflight)
    x = fl.add_parser("auto-review", help="read automatic submission draft evidence (no writes)")
    x.add_argument("version_id", type=int)
    x.add_argument("--json", action="store_true", required=True)
    x.set_defaults(fn=cmd_fluid_auto_review)
    x = fl.add_parser("auto-qc-status", help="read automatic QC capture lifecycle (no writes)")
    x.add_argument("version_id", type=int)
    x.add_argument("--json", action="store_true", required=True)
    x.set_defaults(fn=cmd_fluid_auto_qc_lifecycle, retry=False)
    x = fl.add_parser("retry-auto-qc", help="retry automatic QC for the exact current submission (not approval)")
    x.add_argument("version_id", type=int)
    x.add_argument("--report-id", type=int, required=True)
    x.add_argument("--submitted-at", required=True)
    x.add_argument("--json", action="store_true", required=True)
    x.set_defaults(fn=cmd_fluid_auto_qc_lifecycle, retry=True)
    x = fl.add_parser("review-data", help="read consolidated draft fluid review findings, without evidence bodies")
    x.add_argument("version_id", type=int)
    x.add_argument("--review-id", required=True)
    x.add_argument("--json", action="store_true", required=True)
    x.set_defaults(fn=cmd_fluid_review_data, scope_evidence=False)
    x = fl.add_parser("review-evidence", help="read one exact fluid review scope, bound to the summary digest")
    x.add_argument("version_id", type=int)
    x.add_argument("--review-id", required=True)
    x.add_argument("--scope", required=True)
    x.add_argument("--inventory-sha256", required=True)
    x.add_argument("--json", action="store_true", required=True)
    x.set_defaults(fn=cmd_fluid_review_data, scope_evidence=True)
    for name, register, help_text in (
        ("review-register", True, "register exact draft fluid evidence (writes receipt only; no approval)"),
        ("review-receipt", False, "read a verified historical draft receipt (no current source check)"),
    ):
        x = fl.add_parser(name, help=help_text)
        x.add_argument("version_id", type=int)
        x.add_argument("--review-id", required=True)
        x.add_argument("--inventory-sha256", required=True)
        x.add_argument("--json", action="store_true", required=True)
        x.set_defaults(fn=cmd_fluid_review_receipt, register_receipt=register)
    x = fl.add_parser("qc", help="re-run the standard QC notebook for a draft version (prints the new report's file id)")
    x.add_argument("version_id", type=int)
    x.set_defaults(fn=cmd_model_notebook)
    x = fl.add_parser("investigate", help="start an investigation notebook for a fluid version")
    x.add_argument("version_id", type=int)
    x.add_argument("--purpose", required=True, help='what to look into, e.g. "C7+ MW sensitivity on the CVD match"')
    x.add_argument("--open", action="store_true", help="open it in VS Code ([debug] vscode_bin)")
    x.set_defaults(fn=cmd_model_notebook)
    x = fl.add_parser("run-notebook", help="execute an investigation notebook and export it to HTML")
    x.add_argument("path")
    x.set_defaults(fn=cmd_model_notebook)
    rv = sub.add_parser("review", help="human review (approve / reject)").add_subparsers(dest="rcmd", required=True)
    x = rv.add_parser("list", help="what is waiting for review: model versions, and decks whose initial state waits")
    x.add_argument("--json", action="store_true", help="as JSON: versions and decks (each deck's since: why it waits "
                                                       "again, null for no decision yet)")
    x.set_defaults(fn=cmd_review)
    x = rv.add_parser("readiness", help="read an exact model version and its existing review guards (not approval)")
    x.add_argument("kind", choices=list(MODEL_KINDS))
    x.add_argument("version_id", type=int)
    x.add_argument("--qc-report", type=int, metavar="FILE_ID", help="the report previously shown")
    x.add_argument("--submitted", metavar="QC_READY_AT", type=_given, help="the submission previously shown")
    x.add_argument("--json", action="store_true", required=True)
    x.set_defaults(fn=cmd_review_readiness)
    for name in ("approve", "reject"):
        x = rv.add_parser(name)
        x.add_argument("kind", choices=list(MODEL_KINDS))
        x.add_argument("version_id", type=int)
        x.add_argument("--comment", required=name == "reject")
        x.add_argument("--qc-report", type=int, metavar="FILE_ID",
                       help="the QC report you were shown (its file id); refused if the version has another (#339)")
        x.add_argument("--submitted", metavar="QC_READY_AT", type=_given,
                       help="when the version you were shown was submitted (its qc_ready_at); refused if it was "
                            "resubmitted since (#339)")
        if name == "approve":
            x.add_argument("--justify", nargs=2, action="append", metavar=("FINDING", "TEXT"),
                           help="why a material warning is acceptable; FINDING is its id in `review readiness --json` "
                                "(asked for at the terminal when not given)")
        x.set_defaults(fn=cmd_review)
    x = rv.add_parser("approve-together", help="approve several model versions with one confirmation, all or none")
    x.add_argument("--model", action="append", nargs="+", required=True, metavar=("KIND", "ID"),
                   help="a version to approve: its kind and id, then, if you were shown them, its QC report's file id "
                        "and when it was submitted (refused if either changed); give --model for each version")
    x.add_argument("--comment", help="recorded with each approval")
    x.add_argument("--justify", nargs=2, action="append", metavar=("FINDING", "TEXT"),
                   help="why a material warning is acceptable; FINDING is its id in `review readiness --json` "
                        "(asked for at the terminal when not given)")
    x.set_defaults(fn=cmd_review_together)
    x = rv.add_parser("open", help="open a model version in the review workbench: its QC report, comments with the "
                                   "modeler, and (from a terminal) approve or reject")
    x.add_argument("kind", choices=list(MODEL_KINDS))
    x.add_argument("version_id", type=int)
    x.add_argument("--port", type=int, default=0, help="port on 127.0.0.1 (default: any free one)")
    x.add_argument("--no-open", action="store_true", help="print the link only (e.g. for the Claude desktop browser pane)")
    x.add_argument("--json", action="store_true", help="print the link as one JSON line (url, port, kind, version_id, "
                                                       "can_decide), for a program such as ARSNT Studio")
    x.set_defaults(fn=cmd_geo_review)
    x = rv.add_parser("comment", help="comment on a model version; the modeler answers it in its next version")
    x.add_argument("kind", choices=list(MODEL_KINDS))
    x.add_argument("version_id", type=int)
    x.add_argument("text")
    x.add_argument("--item", help="what it is about, e.g. 'PERMX layer 3' or 'Psat'")
    x.add_argument("--severity", choices=["change", "question", "note"], default="change")
    x.set_defaults(fn=cmd_review)
    x = rv.add_parser("feedback", help="review comments and the modelers' answers (open ones unless --all)")
    x.add_argument("--kind", choices=list(MODEL_KINDS))
    x.add_argument("--model", help="model name")
    x.add_argument("--all", action="store_true")
    x.set_defaults(fn=cmd_review)
    x = rv.add_parser("thread", help="a review comment's thread with the modeler's replies; --reply to write in it")
    x.add_argument("feedback_id", type=int)
    x.add_argument("--reply", help="your message (reopens an answered comment)")
    x.set_defaults(fn=cmd_review)
    x = rv.add_parser("proposal", help="a review proposal (geo or res): show it, accept it (the modeler builds it) or reject it")
    x.add_argument("action", choices=["show", "accept", "reject"])
    x.add_argument("proposal_id", type=int)
    x.add_argument("--comment", help="why (required to reject)")
    x.set_defaults(fn=cmd_review)
    x = rv.add_parser("hm", help="a history-match proposal: show it, accept it (requests to the modelers) or reject it")
    x.add_argument("action", choices=["show", "accept", "reject"])
    x.add_argument("proposal_id", type=int)
    x.add_argument("--comment", help="why (required to reject)")
    x.set_defaults(fn=cmd_review)
    x = rv.add_parser("accept-init", help="accept a deck's initial state (the initialisation view) so it can run")
    x.add_argument("deck_id", type=int)
    x.add_argument("--comment")
    x.add_argument("--view-sha256", metavar="SHA256", type=_given,
                   help="the initialisation view you were shown (its sha256); refused if it was made again (#339)")
    x.set_defaults(fn=cmd_review)
    x = rv.add_parser("reject-init", help="reject a deck's initial state; the comment goes to the model concerned")
    x.add_argument("deck_id", type=int)
    x.add_argument("--comment", required=True, help="what is wrong, e.g. 'oil below the OWC in EQLNUM 2'")
    x.add_argument("--to", default="res", choices=["fluid", "geo", "res", "well"],
                   help="the model the comment is for (default res: contacts, SCAL, regions)")
    x.add_argument("--view-sha256", metavar="SHA256", type=_given,
                   help="the initialisation view you were shown (its sha256); refused if it was made again (#339)")
    x.set_defaults(fn=cmd_review)
    dk = sub.add_parser("deck", help="deck builder").add_subparsers(dest="dcmd", required=True)
    x = dk.add_parser("build", help="build a deck from a JSON spec")
    x.add_argument("--spec", required=True)
    x.set_defaults(fn=cmd_deck_build)
    x = dk.add_parser("init", help="initialisation view: the deck at time zero (initial state, fluids in place) for ResInsight")
    x.add_argument("deck_id", type=int)
    x.add_argument("--open", action="store_true", help="open it in ResInsight")
    x.add_argument("--json", action="store_true")
    x.set_defaults(fn=cmd_deck_init)
    x = dk.add_parser("qc-data", help="read the versioned initialization & FIP QA/QC dataset (no build, Flow run, or approval)")
    x.add_argument("deck_id", type=int)
    x.add_argument("--json", action="store_true", required=True, help="emit the versioned JSON dataset")
    x.set_defaults(fn=cmd_deck_qc_data)
    x = dk.add_parser("init-state", help="a deck's initial state from its initialization view: the cell keywords, or "
                                         "one as a layer, row or column slice (read-only; inactive cells null)")
    x.add_argument("deck_id", type=int)
    x.add_argument("--kw", help="a cell keyword Flow wrote (PRESSURE, SWAT, SGAS, RS, ...)")
    sl = x.add_mutually_exclusive_group()
    sl.add_argument("--layer", type=int, help="layer K (1-based)")
    sl.add_argument("--row", type=int, help="row J (1-based): a section along I")
    sl.add_argument("--column", type=int, help="column I (1-based): a section along J")
    x.add_argument("--region", metavar="NAME=N", help="within one region of the view's INIT file, e.g. EQLNUM=2: the "
                                                      "cells outside it null, the stats over it only")
    x.add_argument("--json", action="store_true", required=True, help="emit the JSON answer")
    x.set_defaults(fn=cmd_deck_init_state)
    x = dk.add_parser("init-zones", help="fluids in place and region numbers of a deck's initial state, by zone and by "
                                         "layer, from its initialization view (read-only)")
    x.add_argument("deck_id", type=int)
    x.add_argument("--json", action="store_true", required=True, help="print one JSON document")
    x.set_defaults(fn=cmd_deck_init_zones)
    x = dk.add_parser("init-mobile-water", help="water above the critical saturation in cells above the OWC, per "
                                                "equilibration region, from the initialization view (read-only)")
    x.add_argument("deck_id", type=int)
    x.add_argument("--json", action="store_true", required=True, help="print one JSON document")
    x.set_defaults(fn=cmd_deck_init_mobile_water)
    x = dk.add_parser("compare", help="are two decks the same simulation deck? (parsed: grid, tables, arrays, schedule)")
    x.add_argument("original")
    x.add_argument("generated")
    x.add_argument("--json", action="store_true")
    x.set_defaults(fn=cmd_deck_compare)
    x = sub.add_parser("run", help="run a validated deck (shows live progress)")
    x.add_argument("--deck", required=True)
    x.set_defaults(fn=cmd_run)
    rn = sub.add_parser("runs", help="list runs, or follow one live").add_subparsers(dest="rcmd", required=True)
    rn.add_parser("list", help="runs started by the run agent").set_defaults(fn=cmd_runs)
    x = rn.add_parser("store", help="store a finished run's results (when storing them after the run failed)")
    x.add_argument("run", type=int, help="run id")
    x.set_defaults(fn=cmd_runs)
    x = rn.add_parser("stop", help="stop a running simulation; it is recorded as failed, with who stopped it")
    x.add_argument("run", type=int, help="run id")
    x.add_argument("--grace", type=float, default=10.0, help="seconds Flow gets to stop before it is killed")
    x.set_defaults(fn=cmd_runs)
    x = rn.add_parser("watch", help="follow a run: report step, date, %% done, elapsed, time left, stalls")
    x.add_argument("run", nargs="?", help="run id, a run folder or a run.log (default: the latest run)")
    x.add_argument("--interval", type=float, default=2.0, help="seconds between updates")
    x.add_argument("--once", action="store_true", help="print the current progress once and exit")
    x.set_defaults(fn=cmd_runs)
    wl = sub.add_parser("well", help="well modeler").add_subparsers(dest="wcmd", required=True)
    _auto_qc_parsers(wl, "well")
    x = wl.add_parser("review", help="review workbench: a local web app to look at a well version and pin comments")
    x.add_argument("version_id", type=int)
    x.add_argument("--port", type=int, default=0, help="port on 127.0.0.1 (default: any free one)")
    x.add_argument("--no-open", action="store_true", help="print the link only (e.g. for the Claude desktop browser pane)")
    x.set_defaults(fn=cmd_geo_review, review_kind="well")
    x = wl.add_parser("build", help="build a well model from CSV/Excel inputs and submit it for review")
    for a_ in ("wells", "surveys", "perforations", "history", "controls", "groups"):
        x.add_argument(f"--{a_}")
    x.add_argument("--history-format", dest="history_format", choices=["standard", "volve"], default="standard")
    x.add_argument("--name", required=True)
    x.add_argument("--start-date", dest="start_date")
    x.add_argument("--geo-version", dest="geo_version", type=int)
    x.add_argument("--unit-system", dest="unit_system", choices=["METRIC", "FIELD"], default="METRIC")
    x.add_argument("--description")
    x.add_argument("--allow-gaps", action="store_true")
    x.set_defaults(fn=cmd_well_build)
    x = wl.add_parser("qc", help="re-run the standard QC notebook for a draft version (prints the new report's file id)")
    x.add_argument("version_id", type=int)
    x.set_defaults(fn=cmd_model_notebook, nb_kind="well")
    x = wl.add_parser("qc-data", help="read the versioned well QA/QC dataset (no build, QC run, or approval)")
    x.add_argument("version_id", type=int)
    x.add_argument("--json", action="store_true", required=True, help="emit the versioned JSON dataset")
    x.set_defaults(fn=cmd_well_qc_data)
    x = wl.add_parser("investigate", help="start an investigation notebook for a well version")
    x.add_argument("version_id", type=int)
    x.add_argument("--purpose", required=True, help='what to look into, e.g. "P1 oil volume above measured"')
    x.add_argument("--open", action="store_true", help="open it in VS Code ([debug] vscode_bin)")
    x.set_defaults(fn=cmd_model_notebook, nb_kind="well")
    x = wl.add_parser("run-notebook", help="execute an investigation notebook and export it to HTML")
    x.add_argument("path")
    x.set_defaults(fn=cmd_model_notebook, nb_kind="well")
    sd = sub.add_parser("study", help="studies: the shared task board the agents work through").add_subparsers(
        dest="scmd", required=True)
    x = sd.add_parser("init", help="start a study: folder, study.json, task chain (deck builder)")
    x.add_argument("name")
    x.add_argument("--requirement", help="what the simulation should answer (needed unless --sample)")
    x.add_argument("--sample", nargs="?", const="spe1",
                   help="a guided study on sample data, its inbox filled: spe1 (recommended, and with --sample "
                        "alone), spe9, norne, spe10; arsnt samples studies says what each teaches, downloads and "
                        "takes")
    x.add_argument("--years", type=int)
    x.add_argument("--end-date", dest="end_date")
    x.add_argument("--start-date", dest="start_date")
    x.add_argument("--report", choices=["monthly", "quarterly", "yearly"], help="report steps (default monthly)")
    x.add_argument("--unit-system", dest="unit_system", choices=["METRIC", "FIELD"], default="METRIC",
                   help="the units of the study's data where a file doesn't say its own (FIELD: ft, stb, Mscf, psia); "
                        "converted to METRIC on loading, the units of the study's models")
    x.add_argument("--summary", help="summary vectors, comma separated (default set if omitted)")
    x.set_defaults(fn=cmd_study)
    x = sd.add_parser("flow-options", help="OPM Flow options every run of the study's decks gets, such as "
                                           "--check-satfunc-consistency=false; with no option, says which")
    x.add_argument("name")
    x.add_argument("options", nargs=argparse.REMAINDER, metavar="--NAME=VALUE",
                   help="options to add (the same name again replaces its value), or --clear to remove them all")
    x.set_defaults(fn=cmd_study)
    x = sd.add_parser("fill", help="a sample study: put the files it lacks back in its inbox from the data library "
                                   "(never overwrites; refused for other studies)")
    x.add_argument("name")
    x.set_defaults(fn=cmd_study)
    sd.add_parser("list", help="all studies").set_defaults(fn=cmd_study)
    x = sd.add_parser("period", help="the study's start and end dates; with --start or --end, change them")
    x.add_argument("name")
    x.add_argument("--start", help="the new start date (YYYY-MM-DD): the deck starts here, from equilibrium")
    x.add_argument("--end", help="the new end date (YYYY-MM-DD)")
    x.set_defaults(fn=cmd_study)
    x = sd.add_parser("wells", help="the study's wells: the well tables keep only these when the data is loaded; "
                                    "with no option, says which they are")
    x.add_argument("name")
    x.add_argument("--only", action="append", metavar="WELLS",
                   help="keep only these wells: names or patterns (* and ?), comma separated or repeated, "
                        "e.g. \"15/9-F-*\"")
    x.add_argument("--leave-out", action="append", metavar="WELLS",
                   help="leave out these wells (names or patterns), after --only")
    x.add_argument("--all", action="store_true", help="clear the selection: every well in the data is the study's")
    x.set_defaults(fn=cmd_study)
    x = sd.add_parser("status", help="tasks, open requests and what is next")
    x.add_argument("name")
    x.add_argument("--json", action="store_true")
    x.set_defaults(fn=cmd_study)
    x = sd.add_parser("readiness", help="each component and the reservoir case: not started, in progress, ready for "
                                        "review, accepted or needs attention, with why and what to do (read only)")
    x.add_argument("name")
    x.add_argument("--json", action="store_true")
    x.set_defaults(fn=cmd_study)
    x = sd.add_parser("events", help="the study's history")
    x.add_argument("name")
    x.add_argument("--limit", type=int, default=50)
    x.set_defaults(fn=cmd_study)
    x = sd.add_parser("compare", help="study from a deck: is the study's deck the source deck again (decks, then runs)?")
    x.add_argument("name")
    x.add_argument("--deck-only", dest="deck_only", action="store_true",
                   help="compare the two decks only (no simulation; needs the deck task, not the run)")
    x.set_defaults(fn=cmd_study)
    x = sd.add_parser("task", help="start or complete a study task from a terminal (agents use start_task/complete_task)")
    x.add_argument("name")
    x.add_argument("task", choices=["data", "fluid", "geo", "res", "well", "deck", "run", "view", "match", "forecast"])
    x.add_argument("action", choices=["start", "complete", "reopen"],
                   help="reopen: a done task ready again, to rebuild its model; the tasks after it wait for it again")
    x.add_argument("--result", help='the task result as JSON, e.g. \'{"version_id": 12}\'')
    x.set_defaults(fn=cmd_study)
    x = sd.add_parser("adopt", help="use an approved model version in the study in place of the adopted one; the deck "
                                    "and run built on the old one wait for it again (their history is kept)")
    x.add_argument("name")
    x.add_argument("kind", choices=["fluid", "geo", "res", "well"])
    x.add_argument("version_id", type=int)
    x.add_argument("--expected-study-id", type=int,
                   help="guard: study ID shown before deciding (all three expected options required)")
    x.add_argument("--expected-adopted-version", type=int, help="guard: adopted version ID shown before deciding")
    x.add_argument("--expected-task-status", help="guard: task status shown before deciding (done, ready, in_progress)")
    x.add_argument("--json", action="store_true")
    x.set_defaults(fn=cmd_study)
    x = sd.add_parser("run", help="run the study's deck in Flow, store the results, complete the run task")
    x.add_argument("name")
    x.add_argument("--timeout", type=int, default=3600, help="seconds to wait for the run")
    x.set_defaults(fn=cmd_study)
    x = sd.add_parser("view", help="each model's QC report (plots of what it holds), before any simulation")
    x.add_argument("name")
    x.add_argument("kinds", nargs="*", choices=list(MODEL_KINDS), metavar="fluid|geo|res|well")
    x.add_argument("--open", action="store_true", help="open the reports in the browser")
    x.set_defaults(fn=cmd_study)
    x = sd.add_parser("report", help="the study report: one HTML and Word document from the database (#150)")
    x.add_argument("name")
    x.add_argument("--open", action="store_true", help="open the HTML report in the browser")
    x.set_defaults(fn=cmd_study)
    x = sd.add_parser("build", help="build a model or the deck from the study's data in the database")
    x.add_argument("what", choices=["fluid", "geo", "res", "well", "deck"])
    x.add_argument("name")
    x.add_argument("--complete", action="store_true",
                   help="start the task first and complete it with the result (a model only once it is approved)")
    x.add_argument("--from-proposal", dest="from_proposal", type=int,
                   help="geo or res: build from an accepted review proposal (the base version's spec with its patch)")
    x.add_argument("--import", dest="grid_import", nargs="*", metavar="FILE",
                   help="geo: import the grid the data manager filed (data/grids/) instead of building one from tops "
                        "and logs; name the files when there are several")
    x.add_argument("--units", choices=["METRIC", "FIELD"],
                   help="geo --import: the grid's units, when its file doesn't say")
    x.add_argument("--grid", dest="grid_title", help="geo --import: the RESQML grid's title, when there are several")
    x.add_argument("--eos", choices=["PR", "PR78", "SRK"], help="fluid: the equation of state (default PR)")
    x.add_argument("--volume-shift", dest="volume_shift", action=argparse.BooleanOptionalAction, default=None,
                   help="fluid: Peneloux volume shift (default on)")
    x.add_argument("--pseudo-components", dest="pseudo_components", type=int,
                   help="fluid: pseudo-components the plus fraction is split into (default 6)")
    x.add_argument("--allow-default-stages", action="store_true",
                   help="fluid, only with the user's OK: the default 2-stage separator when the lab report has none")
    x.add_argument("--accept-tolerance-miss", action="store_true",
                   help="fluid, only with the user's OK: write the model although Bo, Rs or viscosity miss tolerance "
                        "(recorded in its assumptions)")
    x.add_argument("--no-eos-regression", action="store_true",
                   help="fluid: don't regress the EOS to the DL when Bo or Rs miss, nor, with no DL, to the measured "
                        "GOR and Bo (they are still checked)")
    x.add_argument("--no-recombination", action="store_true",
                   help="fluid, with no DL: don't recombine the light ends to the measured GOR (it is still checked)")
    x.set_defaults(fn=cmd_study)
    da = sub.add_parser("data", help="data manager: load a study's raw data into the database").add_subparsers(
        dest="dcmd", required=True)
    for n_, h_ in (("check", "report what the inbox holds and what is missing (writes nothing)"),
                   ("load", "convert the study inbox into the study data tables for the modelers"),
                   ("show", "what is loaded; with a dataset, its rows (logs: per-curve statistics; files: catalog)"),
                   ("verify", "check the filed originals are still the files that were loaded"),
                   ("from-deck", "reverse: read an existing deck into the study's data, so the study rebuilds it"),
                   ("from-study", "take the input another study read from a deck (no new read of the deck)"),
                   ("export-deck", "write the data the study read from a deck as a package for another workspace's "
                                   "inbox (arsnt data load reads it there)")):
        x = da.add_parser(n_, help=h_)
        x.add_argument("name")
        if n_ in ("load", "from-deck"):
            x.add_argument("--complete", action="store_true",
                           help="once all four modelers are ready, start the study's data task and complete it")
        if n_ == "from-deck":
            x.add_argument("deck", help="the .DATA file (absolute, or relative to the study inbox)")
            x.add_argument("--check", action="store_true", help="report only, write nothing")
        if n_ == "export-deck":
            x.add_argument("folder", help="where to write <study>.deck-extract/")
            x.add_argument("--no-source", action="store_true",
                           help="leave out the source deck and its includes (then study compare can't run it)")
        if n_ == "from-study":
            x.add_argument("source", help="the study whose input to take")
            x.add_argument("--check", action="store_true", help="report only, write nothing")
        if n_ == "show":
            x.add_argument("dataset", nargs="?", help="wells, tops, surveys, perforations, controls, history, logs, "
                                                      "files, deck, sources, issues, log_curves, pvt_samples, scal, contacts")
            x.add_argument("--well")
            x.add_argument("--limit", type=int, default=200)
        x.add_argument("--json", action="store_true")
        x.set_defaults(fn=cmd_data)
    rs = sub.add_parser("results", help="results viewer").add_subparsers(dest="vcmd", required=True)
    x = rs.add_parser("open", help="open a run in ResInsight")
    x.add_argument("--run", type=int, help="run id (default: the study's run, or the latest run)")
    x.add_argument("--study")
    x.add_argument("--case", help="an EGRID/.DATA path or a run folder")
    x.add_argument("--geo", type=int, help="a geo version id: its static view (grid and properties, no simulation)")
    x.add_argument("--deck", type=int, help="a deck id: its initialisation view (the dynamic model at time zero)")
    x.add_argument("--init", action="store_true", help="with --deck: the initialisation view (the default for --deck)")
    x.add_argument("--dry-run", action="store_true", help="print the command, don't start ResInsight")
    x.add_argument("--json", action="store_true", help="the result as JSON (ok, command, case, pid, spoken_summary)")
    x.set_defaults(fn=cmd_results)
    x = rs.add_parser("qc-data", help="read the versioned simulation run QA/QC dataset (no run, write, or approval)")
    x.add_argument("run_id", type=int)
    x.add_argument("--json", action="store_true", required=True, help="emit the versioned JSON dataset")
    x.set_defaults(fn=cmd_results_qc_data)
    x = rs.add_parser("state", help="a run's restart state: its report steps and cell keywords, or one keyword at one "
                                    "step as a layer, row or column slice (read-only; inactive cells null)")
    x.add_argument("run_id", type=int)
    x.add_argument("--step", type=int, help="the report step, as the restart file numbers it")
    x.add_argument("--kw", help="a cell keyword written at that step (PRESSURE, SWAT, ...)")
    sl = x.add_mutually_exclusive_group()
    sl.add_argument("--layer", type=int, help="layer K (1-based)")
    sl.add_argument("--row", type=int, help="row J (1-based): a section along I")
    sl.add_argument("--column", type=int, help="column I (1-based): a section along J")
    x.add_argument("--region", metavar="NAME=N", help="within one region of the run's INIT file, e.g. FIPNUM=2: the "
                                                      "cells outside it null, the stats over it only (#573)")
    x.add_argument("--json", action="store_true", required=True, help="emit the JSON answer")
    x.set_defaults(fn=cmd_results_state)
    gm = sub.add_parser("geo", help="geo modeler").add_subparsers(dest="gcmd", required=True)
    _auto_qc_parsers(gm, "geo")
    x = gm.add_parser("build", help="build a corner-point geo model from tops, logs and a spec")
    x.add_argument("--tops")
    x.add_argument("--logs", nargs="*", help="LAS or CSV log files")
    x.add_argument("--surveys", help="deviation surveys (to convert LAS MD to TVD)")
    x.add_argument("--spec", help="geo spec JSON (surfaces, layers, areal, contacts, petro, scal)")
    x.add_argument("--name")
    x.add_argument("--from-proposal", dest="from_proposal", type=int,
                   help="build from an accepted review proposal: the base version's inputs and spec with its patch")
    x.add_argument("--description")
    x.set_defaults(fn=cmd_geo_build)
    x = gm.add_parser("import", help="import a corner-point grid made in other software (GRDECL, EGRID + INIT, or "
                                     "RESQML .epc) as a geo model, checked and submitted for review")
    x.add_argument("files", nargs="+", help="GRDECL file(s) (geometry and properties), an EGRID [+ INIT], or an .epc")
    x.add_argument("--name", required=True, help="the geo model's name")
    x.add_argument("--units", choices=["METRIC", "FIELD"],
                   help="the grid's units, when its file doesn't say (no GRIDUNIT): METRIC metres, FIELD feet")
    x.add_argument("--as", dest="unit_system", choices=["METRIC", "FIELD"],
                   help="the version's unit system: the grid's lengths are converted to it (default: the grid's own)")
    x.add_argument("--grid", dest="grid_title", help="RESQML: the grid's title, when the package holds several")
    x.add_argument("--kv-kh", dest="kv_kh", type=float, default=0.1,
                   help="PERMZ = kv/kh x PERMX when the grid has no PERMZ (default 0.1)")
    x.add_argument("--minpv", type=float, help="MINPV for this grid: cells with less pore volume are inactive")
    x.add_argument("--pinch", type=float, help="PINCH threshold thickness for this grid")
    x.add_argument("--surveys", help="well surveys (CSV: well_name, md, x, y, tvd) to place in the grid for the QC")
    x.add_argument("--description")
    x.set_defaults(fn=cmd_geo_import)
    x = gm.add_parser("view", help="static view: the geo model as EGRID + INIT (OPM Flow dry run) for ResInsight")
    x.add_argument("version_id", type=int)
    x.add_argument("--res", type=int, help="include this res version's region arrays (default: the res on this geo)")
    x.add_argument("--no-res", action="store_true", help="the geo model alone")
    x.add_argument("--open", action="store_true", help="open it in ResInsight")
    x.add_argument("--json", action="store_true")
    x.set_defaults(fn=cmd_geo_view)
    x = gm.add_parser("review", help="review workbench: a local web app to look at a geo version and pin comments on it")
    x.add_argument("version_id", type=int)
    x.add_argument("--port", type=int, default=0, help="port on 127.0.0.1 (default: any free one)")
    x.add_argument("--no-open", action="store_true", help="print the link only (e.g. for the Claude desktop browser pane)")
    x.set_defaults(fn=cmd_geo_review, review_kind="geo")
    x = gm.add_parser("qc", help="re-run the standard QC notebook for a draft version (prints the new report's file id)")
    x.add_argument("version_id", type=int)
    x.set_defaults(fn=cmd_model_notebook, nb_kind="geo")
    x = gm.add_parser("investigate", help="start an investigation notebook for a geo version")
    x.add_argument("version_id", type=int)
    x.add_argument("--purpose", required=True, help='what to look into, e.g. "poor porosity fit at B in layer 2"')
    x.add_argument("--open", action="store_true", help="open it in VS Code ([debug] vscode_bin)")
    x.set_defaults(fn=cmd_model_notebook, nb_kind="geo")
    x = gm.add_parser("run-notebook", help="execute an investigation notebook and export it to HTML")
    x.add_argument("path")
    x.set_defaults(fn=cmd_model_notebook, nb_kind="geo")
    rs = sub.add_parser("res", help="res modeler (SCAL, rock, contacts, regions on a geo grid)").add_subparsers(
        dest="rscmd", required=True)
    _auto_qc_parsers(rs, "res")
    x = rs.add_parser("review", help="review workbench: a local web app to look at a res version, pin comments, "
                                     "preview and propose changes")
    x.add_argument("version_id", type=int)
    x.add_argument("--port", type=int, default=0, help="port on 127.0.0.1 (default: any free one)")
    x.add_argument("--no-open", action="store_true", help="print the link only (e.g. for the Claude desktop browser pane)")
    x.set_defaults(fn=cmd_geo_review, review_kind="res")
    x = rs.add_parser("build", help="build a res model on a geo version from a spec and submit it for review")
    x.add_argument("--spec", help="res spec JSON (scal, rock, contacts, regions)")
    x.add_argument("--geo-version", dest="geo_version", type=int, help="the geo version id it is defined on")
    x.add_argument("--from-proposal", dest="from_proposal", type=int,
                   help="build from an accepted review proposal: the base version's spec with its patch")
    x.add_argument("--name")
    x.add_argument("--description")
    x.add_argument("--scal", help="a SCAL workbook (arsnt res template): its rock types replace the spec's scal")
    x.set_defaults(fn=cmd_res_build)
    x = rs.add_parser("qc-data", help="read the versioned rock (SCAL) QA/QC dataset (no build, QC run, or approval)")
    x.add_argument("version_id", type=int)
    x.add_argument("--json", action="store_true", required=True)
    x.set_defaults(fn=cmd_res_qc_data)
    x = rs.add_parser("qc", help="re-run the standard QC notebook for a draft res version")
    x.add_argument("version_id", type=int)
    x.set_defaults(fn=cmd_model_notebook, nb_kind="res")
    x = rs.add_parser("investigate", help="start an investigation notebook for a res version")
    x.add_argument("version_id", type=int)
    x.add_argument("--purpose", required=True, help='what to look into, e.g. "water below the OWC in EQLNUM 2"')
    x.add_argument("--open", action="store_true", help="open it in VS Code ([debug] vscode_bin)")
    x.set_defaults(fn=cmd_model_notebook, nb_kind="res")
    x = rs.add_parser("run-notebook", help="execute an investigation notebook and export it to HTML")
    x.add_argument("path")
    x.set_defaults(fn=cmd_model_notebook, nb_kind="res")
    x = rs.add_parser("template", help="write the SCAL workbook template (rock types: Corey or measured tables)")
    x.add_argument("out")
    x.add_argument("--example", action="store_true", help="fill in an example: one Corey and one measured rock type")
    x.set_defaults(fn=cmd_res_template)
    im = sub.add_parser("import", help="deck importer (reverse deck)").add_subparsers(dest="icmd", required=True)
    x = im.add_parser("deck", help="import a deck into fluid/geo/well drafts for review")
    x.add_argument("--input", required=True)
    x.add_argument("--name", required=True)
    x.set_defaults(fn=cmd_import)
    x = im.add_parser("verify", help="after approval: rebuild, run both, compare")
    x.add_argument("--name", required=True)
    x.set_defaults(fn=cmd_import)
    sn = sub.add_parser("scenario", help="forecast scenarios: what-ifs on a study's base deck (the confirmed "
                        "match's, or the run's), run to a later end date and compared").add_subparsers(
        dest="ccmd", required=True)
    x = sn.add_parser("create", help="a scenario: the wells it adds and new controls (a folder), and its end date; "
                                     "its well version is reviewed like any other")
    x.add_argument("study")
    x.add_argument("name")
    x.add_argument("--end", required=True, help="the scenario's end date, YYYY-MM-DD (after the base deck's)")
    x.add_argument("--data", help="folder of CSV or Excel tables: wells, surveys, perforations (MD or cells "
                                  "i, j, k1, k2) for new wells; controls (from a date) for any well. None: the "
                                  "base wells, run on to the end date")
    x.add_argument("--description", help="what the scenario tries")
    x = sn.add_parser("list", help="the study's scenarios: status, well version, deck, run and what is next")
    x.add_argument("study")
    x = sn.add_parser("build", help="build the scenario's deck (once its well version is approved)")
    x.add_argument("study")
    x.add_argument("name")
    x = sn.add_parser("run", help="run the scenario in Flow from the start (its deck built first if need be) and "
                                  "store its results")
    x.add_argument("study")
    x.add_argument("name")
    x.add_argument("--timeout", type=int, default=3600, help="seconds to wait for the run")
    x = sn.add_parser("compare", help="the comparison report of the run scenarios, with the base run: rates, "
                                      "cumulatives, recovery factor, well rates, the end date")
    x.add_argument("study")
    x.add_argument("names", nargs="*", help="scenarios to compare (default: every one that has run)")
    x.add_argument("--open", action="store_true", help="open the report in the browser")
    for x in sn.choices.values():
        x.add_argument("--json", action="store_true", help="the full result as JSON")
        x.set_defaults(fn=cmd_scenario)
    hm = sub.add_parser("hm", help="history matching: observations, misfit and the HM report (read only)") \
        .add_subparsers(dest="hcmd", required=True)
    for name, hlp in (("observations", "what can be matched: per well the quantities with data, the history control"),
                      ("misfit", "misfit of a finished run per well and quantity"),
                      ("report", "the HM report of a run (notebook, HTML)")):
        x = hm.add_parser(name, help=hlp)
        if name == "observations":
            x.add_argument("--run", type=int, help="a run: its deck's history and controls")
        else:
            x.add_argument("run", type=int)
            x.add_argument("--objective", help="JSON, or a file holding it: weights, sigma, period, "
                                                       "exclude_wells, include_honoured")
        x.add_argument("--study", help="the study whose measured production history is the observation")
        x.add_argument("--source", default="auto", choices=("auto", "data_production", "deck_history", "run"))
        x.add_argument("--truth-run", dest="truth_run", type=int, help="with --source run: the run taken as truth")
        if name != "report":
            x.add_argument("--json", action="store_true")
        if name == "misfit":
            x.add_argument("--terms", type=int, default=20, help="how many terms to list (worst first)")
        x.set_defaults(fn=cmd_hm)
    x = hm.add_parser("targets", help="what parameters can act on in a deck: zones, layers, faults, SATNUMs, aquifers")
    x.add_argument("--deck", type=int, required=True)
    x.add_argument("--json", action="store_true")
    x = hm.add_parser("setup", help="check and store a history-match setup (prints the read-back)")
    x.add_argument("name")
    x.add_argument("--deck", type=int, required=True)
    x.add_argument("--params", required=True, help='JSON, or a file holding it: [parameters] or '
                                                     '{"parameters": [...], "objective": {...}}')
    x.add_argument("--study")
    x.add_argument("--source", default="auto", choices=("auto", "data_production", "deck_history", "run"))
    x.add_argument("--truth-run", dest="truth_run", type=int)
    for name, hlp in (("base", "the base case's misfit (runs the base deck if it has no finished run)"),
                      ("sensitivity", "each parameter at its low and high end; prints the tornado")):
        x = hm.add_parser(name, help=hlp)
        x.add_argument("hm", help="history match name or id")
    x = hm.add_parser("status", help="a history-match job's progress or result")
    x.add_argument("job", type=int)
    x.add_argument("--json", action="store_true")
    x = hm.add_parser("stop", help="stop a job (continues where it stopped when started again)")
    x.add_argument("job", type=int)
    x.add_argument("--now", action="store_true", help="kill the running cases")
    x = hm.add_parser("cases", help="the evaluated cases, best first")
    x.add_argument("hm")
    x.add_argument("--order", default="misfit", choices=("misfit", "case"))
    x.add_argument("--limit", type=int, default=20)
    x.add_argument("--json", action="store_true")
    x = hm.add_parser("case", help="one case in detail (JSON)")
    x.add_argument("hm")
    x.add_argument("case", type=int)
    x = hm.add_parser("match-report", help="the HM report of a history match (best and base case, tornado)")
    x.add_argument("hm")
    x = hm.add_parser("optimise", help="bounded least squares from the best case so far (foreground, restartable)")
    x.add_argument("hm")
    x.add_argument("--start", default="best", choices=("best", "start"))
    x.add_argument("--budget-runs", dest="budget_runs", type=int, default=200)
    x.add_argument("--budget-hours", dest="budget_hours", type=float)
    x.add_argument("--target", type=float, help="stop at this misfit")
    x = hm.add_parser("propose", help="a match proposal from the best case (values rounded, run, for your review)")
    x.add_argument("hm")
    x.add_argument("--case", type=int)
    x.add_argument("--note")
    x.add_argument("--digits", type=int, default=3, help="significant figures of the proposed values")
    x = hm.add_parser("proposal", help="a match proposal (JSON)")
    x.add_argument("proposal_id", type=int)
    x = hm.add_parser("confirm", help="does a run of the rebuilt deck equal the proposal's case?")
    x.add_argument("proposal_id", type=int)
    x.add_argument("--run", type=int, required=True, help="the run of the deck built from the modelers' versions")
    for x in hm.choices.values():
        x.set_defaults(fn=cmd_hm)
    args = p.parse_args(argv)
    if getattr(args, "fcmd", None) == "build" and not args.check and not args.name:
        p.error("--name is required")
    from .core.errors import ToolError
    try:
        args.fn(args)
    except ToolError as e:        # a refusal any command didn't catch itself: one line, not a traceback (#133)
        print(e.message, file=sys.stderr)
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
