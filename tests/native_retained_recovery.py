"""Fresh owner interpreter for the disposable native lab, never an installed CLI."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

REFUSED = 7


class RecoveryChannel:
    """Only the fixture's existing fixed Core submit, no prepare/worker."""
    def __init__(self, bundle, settings):
        self.bundle = bundle
        self.settings = settings
        self.submissions = []

    def submit(self, job, output):
        self.submissions.append({
            "job_sha256": hashlib.sha256(job).hexdigest(),
            "artifact_sha256": hashlib.sha256(output).hexdigest(),
            "size_bytes": len(output),
        })
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(self.bundle / "supervisor.py"),
             json.dumps(self.settings), "submit", job.decode("ascii")],
            input=output, cwd="/", env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
            close_fds=True, capture_output=True, timeout=15,
            user=65532, group=65532, extra_groups=[], umask=0o077)
        if result.returncode:
            raise RuntimeError("fixed Core submit refused")
        return json.loads(result.stdout)


def main():
    if (os.geteuid() != 0 or os.environ.get("ARSNT_DISPOSABLE_NATIVE_CGROUP_LAB") != "1"
            or os.environ.get("GITHUB_ACTIONS") != "true"
            or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"):
        raise SystemExit(3)
    if len(sys.argv) != 5:
        raise SystemExit(2)
    bundle = Path(__file__).resolve().parent
    sys.path.insert(0, str(bundle))
    from arsnt.core.enrolled_worker_sequence import reconcile_retained_fluid_job
    from arsnt.core.supervisor_retention import SupervisorRetention, SupervisorRetentionError

    fd = int(sys.argv[1])
    channel = RecoveryChannel(bundle, json.loads(sys.argv[4]))
    try:
        with SupervisorRetention(fd, workspace_sha256=sys.argv[2]) as journal:
            try:
                receipt = reconcile_retained_fluid_job(sys.argv[3], journal=journal, core=channel)
            except SupervisorRetentionError:
                # Structured proof no fixed submit was reached; never print
                # retained engineering bytes or a traceback.
                print(json.dumps({"submissions": channel.submissions}))
                raise SystemExit(REFUSED)
    finally:
        os.close(fd)
    print(json.dumps({"receipt": receipt, "submissions": channel.submissions}))


if __name__ == "__main__":
    main()
