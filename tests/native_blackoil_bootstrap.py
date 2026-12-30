"""Fixed disposable-lab child only; not an installed ARSNT command."""
import os
from pathlib import Path
import sys

ENGINE_PRESSURE_REFUSAL = 42


def compute_to_pipe(bundle, dependencies):
    # Keep one private, non-inheritable collector descriptor. Redirect FD 1,
    # not just Python sys.stdout: JVM/JPype and native libraries can log there.
    # Both stdout/stderr diagnostics now go to the owner's discarded stderr.
    with os.fdopen(os.dup(1), "wb") as artifact:
        os.dup2(2, 1)
        sys.path[:0] = [str(bundle), str(dependencies)]
        from arsnt.pvt.blackoil_worker import MAX_INPUT_BYTES, compute_black_oil_draft

        raw = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
        try:
            result = compute_black_oil_draft(raw)
        except ValueError as exc:
            # Lab-only distinction from dependency, bootstrap, or OOM failure.
            # This is the engine's existing explicit below-Psat constraint.
            if (type(exc) is ValueError and str(exc).startswith("p_min ")
                    and " must be below Psat " in str(exc)):
                raise SystemExit(ENGINE_PRESSURE_REFUSAL) from exc
            raise
        artifact.write(result)


def main():
    # No dependency imports, input consumption or JVM startup before release.
    if len(sys.argv) != 3:
        raise SystemExit(2)
    barrier = int(sys.argv[1])
    try:
        if os.read(barrier, 1) != b"1":
            raise SystemExit(3)
    finally:
        os.close(barrier)
    if os.getresuid() != (65534,) * 3 or os.getresgid() != (65534,) * 3 or os.getgroups():
        raise SystemExit(4)
    compute_to_pipe(Path(__file__).resolve().parent, Path(sys.argv[2]))


if __name__ == "__main__":
    main()
