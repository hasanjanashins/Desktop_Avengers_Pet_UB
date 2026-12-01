"""Non-mutating, non-inference checks of final artifacts and legacy CLI."""
import json
import os
from pathlib import Path
import subprocess

from bench import E, ROOT, MODELS, HAT, evidence, guest, emit


PROBE = r"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

results = {}
for name, argv in (
    ("check_assets", ["--check-assets"]), ("help", ["--help"]), ("stop_all", ["--stop"]),
    ("stop_named", ["pikachu", "--stop"]), ("invalid_choice", ["not-a-pokemon"]),
):
    with tempfile.TemporaryDirectory() as temp:
        state = Path(temp) / "state"
        cmd = [sys.executable, "-B", "/workspace/main.py", *argv]
        env = dict(os.environ, XDG_STATE_HOME=str(state))
        try:
            proc = subprocess.run(cmd, cwd="/unrelated", env=env, capture_output=True, text=True, timeout=4)
            results[name] = {"exit": proc.returncode, "stdout": proc.stdout,
                             "stderr": proc.stderr, "state_created": state.exists()}
        except subprocess.TimeoutExpired:
            results[name] = {"timed_out": True, "state_created": state.exists()}
print(json.dumps(results))
"""


def main():
    paths = {"original": E / "original", "production": ROOT, "cloud": E / "cloud" / "workspace"}
    paths.update({m: E / m.replace(":", "_") / "workspace" for m in MODELS})
    merged = {}
    for name, workspace in paths.items():
        dest = E / f"smoke-{name.replace(':', '_')}.json"
        rc = evidence([HAT, "run", "--timeout", "60", "--",
                       *guest("validation", workspace, "-I", "-B", "-c", PROBE)], dest, workspace, 80)
        assert rc == 0, dest
        data = json.loads(json.loads(dest.read_text())["stdout"])
        merged[name] = data
    for data in merged.values():
        old = merged["original"]
        help_result = data["help"]
        help_ok = help_result.get("exit") == 0 and not help_result["stderr"] and all(
            flag in help_result["stdout"] for flag in ("--all", "--interactive", "--stop")
        )
        data["unchanged_legacy_cli"] = help_ok and all(
            data[k] == old[k] for k in ("stop_all", "stop_named")
        ) and data["invalid_choice"].get("exit") == old["invalid_choice"]["exit"] == 2 and \
            "invalid choice" in data["invalid_choice"]["stderr"]
    xdg = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    pid_dir = xdg / "poke-deskbuddy" / "pids"
    records = sorted(p.name for p in pid_dir.glob("*.pid"))
    emit(E / "actual-state.json", {"pid_dir": str(pid_dir), "pid_dir_exists": pid_dir.is_dir(),
                                  "pid_records": records})
    emit(E / "smoke-results.json", merged)


if __name__ == "__main__":
    main()
