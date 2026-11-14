"""Launch the resumable local global worker independently of a terminal session."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

from global_preflight import write_json
from run_singapore import ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "results/global")
    parser.add_argument("--max-files", type=int)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    import fcntl
    with (output / "run.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError("A worker already owns this run directory.") from error
    command = [sys.executable, "-u", str(ROOT / "scripts/run_global.py"), "--output", str(output)]
    if args.max_files is not None:
        command += ["--max-files", str(args.max_files)]
    if sys.platform == "darwin":
        command = ["/usr/bin/caffeinate", "-i", *command]
    with (output / "run.log").open("ab", buffering=0) as log:
        process = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL,
            stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    receipt = {"launcher_pid": process.pid, "command": command, "output": str(output),
        "launched_at_utc": datetime.now(timezone.utc).isoformat(),
        "idle_sleep_inhibited_while_running": sys.platform == "darwin",
        "notes": "Local process, no cloud spend; closing the laptop, shutdown or network loss can interrupt it. Resume with unchanged inputs/code and the same output directory."}
    write_json(output / "launch.json", receipt)
    print(json.dumps(receipt), flush=True)


if __name__ == "__main__":
    main()
