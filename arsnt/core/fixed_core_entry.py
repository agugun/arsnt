"""Fixed measured child entry for the owner-controlled Core transport.

Not a public CLI. The process is started by the separately trusted owner
under the enrolled Core UID/GID; Core rechecks enrollment before I/O.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys


def _run(args, source, sink):
    from arsnt.core.enrolled_core import EnrolledCoreSettings, prepare_enrolled_job, submit_enrolled_job
    from arsnt.core.fixed_core_channel import _canonical, _PREPARE_MARKER, _receipt

    if len(args) != 3:
        raise ValueError("unexpected fixed Core entry arguments")
    settings_raw, operation, job_raw = args
    # Parent supplies canonical settings independently, not the modeler.
    if len(settings_raw) > 16384 or len(job_raw) > 4096:
        raise ValueError("fixed Core entry context bound")
    settings = json.loads(settings_raw)
    if type(settings) is not dict or _canonical(settings).decode("ascii") != settings_raw:
        raise ValueError("noncanonical Core settings")
    config = EnrolledCoreSettings(**settings)
    job = job_raw.encode("ascii")
    if operation == "prepare":
        if source.read(2) != _PREPARE_MARKER:
            raise ValueError("unexpected prepare payload")
        response = prepare_enrolled_job(config, job)
    elif operation == "submit":
        response = _canonical(submit_enrolled_job(config, job, source))
        _receipt(response)
    else:
        raise ValueError("unknown fixed Core operation")
    sink.write(response)
    sink.flush()


def main():
    # The script itself must be independently measured before launch. Core
    # audit below is not retroactive proof of Python/import integrity.
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode):
        return 2
    sys.path.insert(0, str(Path(__file__).absolute().parents[2]))
    try:
        _run(sys.argv[1:], sys.stdin.buffer, sys.stdout.buffer)
    except Exception:
        # Refusal/ambiguity only; no engineering bytes or traceback in stdout.
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
