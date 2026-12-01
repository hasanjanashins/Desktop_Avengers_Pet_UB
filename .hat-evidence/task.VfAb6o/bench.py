"""Sequential local OpenCode benchmark; no LLM-driven orchestration."""
import collections
import datetime
import hashlib
import http.client
import http.server
import io
import json
import os
from pathlib import Path
import re
import signal
import socket
import socketserver
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request


E = Path(__file__).resolve().parent
ROOT = E.parent.parent
HAT = "hybrid_agent_toolkit"
IGNORE = ".hat-evidence,.venv,*.pyc,*.egg-info,__pycache__,venv,build-env,mac-env,build,dist,launch.sh,launch.sh.pre-setup,*.spec"
BASE = "a8963de68ba93f755c06c193719000138433d835"
TEST = "tests/test_check_assets.py"
MODELS = ("gpt-oss:20b", "gemma4:12b", "qwen3.5:9b", "qwen3:14b", "devstral-small-2:24b")
PYTHON = "/usr/bin/python3"
BASH = "/bin/bash"
SOCKET = E / "o.sock"
CLI_SUCCESS = "All 13 bundled assets are valid.\n"
ORIGIN = "http://127.0.0.1:11434"
GOOD = re.compile(r"^test_\w+ .* \.\.\. ok$", re.MULTILINE)
LEGACY = "test_legacy_help_stop_and_invalid_choice"


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def emit(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def read(path):
    return json.loads(path.read_text())


def digest(data):
    return hashlib.sha256(data).hexdigest()


def command(args, cwd=ROOT, timeout=15):
    return subprocess.check_output(args, cwd=cwd, timeout=timeout)


def evidence(args, dest, cwd=ROOT, timeout=150):
    with dest.open("w") as output, dest.with_suffix(".stderr").open("w") as err:
        return subprocess.run(args, stdout=output, stderr=err, cwd=cwd, timeout=timeout).returncode


def api(path):
    with urllib.request.urlopen(ORIGIN + path, timeout=2) as response:
        return json.load(response)


def snapshot(cwd, dest):
    assert evidence([HAT, "snapshot", ".", "--ignore", IGNORE], dest, cwd) == 0
    return read(dest)["files"]


def extract(archive, dest):
    dest.mkdir()
    with tarfile.open(fileobj=io.BytesIO(archive)) as source:
        source.extractall(dest, filter="data")


def guest(mode, cwd, *args):
    return [BASH, str(E / "sandbox.sh"), mode, str(cwd), str(E), *args]


def gate(case, prefix):
    cwd = case / "workspace"
    files = snapshot(cwd, case / f"{prefix}-prevalidation.json")
    prior = read(case / "before.json")["files"]
    syntaxfile = case / f"{prefix}-syntax.json"
    verifyfile = case / f"{prefix}-verify.json"
    clifile = case / f"{prefix}-cli.json"
    syntax = evidence([HAT, "run", "--timeout", "60", "--",
                       *guest("validation", cwd, "-m", "compileall", "-q", "main.py")],
                      syntaxfile, cwd, 80)
    verify = evidence([
        HAT, "verify", "--before", case / "before.json", "--after", case / f"{prefix}-after.json",
        "--ignore", IGNORE, "--scope", "main.py", "--timeout", "120",
        "--expect-modified", "main.py", "--min-tests", "11", "--",
        *guest("validation", cwd, "-B", "-m", "unittest", "discover", "-s", "tests", "-v"),
    ], verifyfile, cwd, 150)
    cli = evidence([HAT, "run", "--timeout", "60", "--",
                    *guest("cli", cwd, "-B", "/workspace/main.py", "--check-assets")],
                   clifile, cwd, 80)
    s, v, c = map(read, (syntaxfile, verifyfile, clifile))
    validation = v.get("validation") or {}
    stderr = validation.get("stderr") or ""
    passed = GOOD.findall(stderr)
    assets_same = {k: val for k, val in files.items() if k.startswith("assets/")} == {
        k: val for k, val in prior.items() if k.startswith("assets/")
    }
    tests_same = files.get(TEST) == prior[TEST]
    cli_ok = cli == c["returncode"] == 0 and c["stdout"] == CLI_SUCCESS and not c["stderr"]
    outcome = {
        "ok": syntax == verify == 0 and v["ok"] and len(passed) == 11 and cli_ok
        and assets_same and tests_same,
        "syntax_wrapper": syntax, "syntax_exit": s["returncode"],
        "verify_exit": verify, "test_exit": validation.get("returncode"),
        "tests_discovered": validation.get("test_count"), "tests_passed": len(passed),
        "legacy_cli_regression": "passed" if any(p.startswith(LEGACY) for p in passed) else
        ("failed" if LEGACY in stderr else "not demonstrated"),
        "cli_exit": c["returncode"], "cli_ok": cli_ok,
        "assets_unchanged": assets_same, "tests_unchanged": tests_same,
        **{key: v.get(key) for key in ("changes", "missing", "validation_changes", "failures", "validation")},
    }
    emit(case / f"{prefix}-gates.json", outcome)
    with (case / f"{prefix}-source.diff").open("wb") as out:
        subprocess.run(["diff", "-u", "--label", "a8963de/main.py", "--label", "main.py",
                        E / "original" / "main.py", cwd / "main.py"], stdout=out, timeout=5)
    return outcome


class Proxy(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True


class OllamaProxy(http.server.BaseHTTPRequestHandler):
    """Only native metadata and OpenAI-compatible inference for this one local model."""
    protocol_version = "HTTP/1.0"

    def log_message(self, *_args):
        pass

    def dispatch(self):
        method, route = self.command, self.path
        cid = self.server.counter.__next__()
        self.log_event(id=cid, stage="request", method=method, route=route)
        body = None
        if method == "POST":
            try:
                length = int(self.headers.get("content-length", "0"))
                if not 0 < length <= 16 * 1024 * 1024:
                    raise ValueError("unsupported body")
                body = self.rfile.read(length)
                data = json.loads(body)
                name = data.get("model", data.get("name"))
            except (ValueError, AttributeError):
                self.send_error(400, "Expected a JSON model request")
                return
            if route not in ("/api/show", "/v1/chat/completions") or name != self.server.model:
                self.log_event(id=cid, stage="blocked", model=name, route=route)
                self.send_error(403, "This sandbox permits only its assigned local model")
                return
            self.log_event(id=cid, stage="model_request", model=name, route=route)
        elif method != "GET" or route not in ("/api/tags", "/api/version", "/v1/models"):
            self.send_error(403, "Endpoint not permitted in benchmark")
            return
        conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=605)
        start = time.monotonic()
        try:
            conn.request(method, route, body, {"Content-Type": "application/json"})
            response = conn.getresponse()
            self.log_event(id=cid, stage="headers", status=response.status, route=route,
                           seconds=round(time.monotonic() - start, 3))
            self.send_response(response.status)
            self.send_header("Content-Type", response.getheader("Content-Type", "application/json"))
            self.end_headers()
            if route != "/v1/chat/completions" or response.status != 200:
                payload = response.read()
                if route == "/api/tags" and response.status == 200:
                    inventory = json.loads(payload)
                    inventory["models"] = [m for m in inventory["models"] if m["name"] == self.server.model]
                    payload = json.dumps(inventory).encode()
                if route == "/v1/models" and response.status == 200:
                    inventory = json.loads(payload)
                    inventory["data"] = [m for m in inventory["data"] if m["id"] == self.server.model]
                    payload = json.dumps(inventory).encode()
                if response.status >= 400:
                    self.log_event(id=cid, stage="http_error", route=route, detail=payload.decode(errors="replace")[:1200])
                self.wfile.write(payload)
                return
            first_model = False
            while line := response.readline():
                if line.startswith(b"data: ") and line.strip() != b"data: [DONE]":
                    try:
                        item = json.loads(line[6:])
                        if item.get("model") and not first_model:
                            self.log_event(id=cid, stage="runtime_model", model=item["model"])
                            first_model = True
                        if item.get("usage"):
                            self.log_event(id=cid, stage="usage", usage=item["usage"])
                        for choice in item.get("choices", []):
                            if choice.get("finish_reason"):
                                self.log_event(id=cid, stage="finish", reason=choice["finish_reason"])
                    except (ValueError, TypeError):
                        self.log_event(id=cid, stage="invalid_sse")
                self.wfile.write(line)
        except OSError as exc:
            self.log_event(id=cid, stage="connection_ended", detail=str(exc), route=route)
        finally:
            conn.close()

    do_POST = dispatch
    do_GET = dispatch

    def log_event(self, **event):
        with self.server.log_lock, self.server.logfile.open("a") as out:
            out.write(json.dumps({"time": now(), **event}) + "\n")


def jsonlines(path):
    rows = []
    if path.exists():
        for line in path.read_text(errors="replace").splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
    return rows


def run_worker(case, model, label, prompt, seconds, session=None):
    opts = ["run", "--standalone", "--model", f"ollama/{model}", "--agent", "build",
            "--format", "json", "--title", f"Local benchmark {model}"]
    if session:
        opts.extend(["--session", session])
    argv = guest("worker", case / "workspace", case.name, *opts, prompt)
    started = time.monotonic()
    with (case / f"{label}-events.jsonl").open("w") as out, (case / f"{label}-stderr.log").open("w") as err:
        process = subprocess.Popen(argv, stdout=out, stderr=err, start_new_session=True)
        timed_out = False
        try:
            process.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=4)
    events = jsonlines(case / f"{label}-events.jsonl")
    ids = [ev.get("sessionID", ev.get("sessionId")) for ev in events if isinstance(ev, dict)]
    result = {"seconds": round(time.monotonic() - started, 3),
              "exit": process.returncode, "timed_out": timed_out,
              "session": next((i for i in ids if i), session), "event_count": len(events)}
    emit(case / f"{label}-run.json", result)
    return result


def monitor(stop, case, model):
    with (case / "offload.jsonl").open("w") as out:
        while not stop.is_set():
            try:
                live = api("/api/ps")["models"]
                record = {"models": [{k: m.get(k) for k in ("name", "model", "size", "size_vram", "context_length")}
                                     for m in live if model in (m.get("name"), m.get("model"))]}
            except (OSError, KeyError, ValueError) as exc:
                record = {"error": str(exc)}
            out.write(json.dumps({"time": now(), **record}) + "\n")
            out.flush()
            stop.wait(2)


def diagnostics(case, name):
    v = read(case / f"{name}-verify.json")
    s = read(case / f"{name}-syntax.json")
    c = read(case / f"{name}-cli.json")
    fields = {key: v.get(key) for key in ("changes", "missing", "failures")}
    err = (v.get("validation") or {}).get("stderr", "")
    return (f"HAT scope/acceptance: {json.dumps(fields)}\n"
            f"Syntax exit {s['returncode']}: {s['stderr']}\n"
            f"CLI exit {c['returncode']}: {c['stdout']}{c['stderr']}\n"
            f"Unittest stderr:\n{err[-8500:]}")


def metrics(case, runs, model):
    proxy = jsonlines(case / "provider.jsonl")
    runtime = sorted({p["model"] for p in proxy if p.get("stage") == "runtime_model"})
    usage = [p["usage"] for p in proxy if p.get("stage") == "usage"]
    samples = [m for p in jsonlines(case / "offload.jsonl") for m in p.get("models", []) if m.get("size")]
    pairs = sorted({(m["size"], m.get("size_vram") or 0, m.get("context_length") or 0) for m in samples})
    tool_errors = []
    kinds = collections.Counter()
    for label in ("initial", "correction"):
        for event in jsonlines(case / f"{label}-events.jsonl"):
            kinds[event.get("type", "unknown")] += 1
            part = event.get("part") or {}
            state = part.get("state") or {}
            if state.get("status") == "error" or event.get("type") == "error":
                tool_errors.append({"attempt": label, "tool": part.get("tool"), "error":
                                    state.get("error", event.get("error", event))})
    return {"runtime_models": runtime, "runtime_verified": runtime == [model],
            "tokens": {key: sum(u.get(key, 0) or 0 for u in usage)
                       for key in ("prompt_tokens", "completion_tokens", "total_tokens")} if usage else None,
            "provider_usage_records": len(usage),
            "provider_inference_requests": sum(p.get("stage") == "model_request" and
                                               p.get("route") == "/v1/chat/completions" for p in proxy),
            "finish_reasons": dict(collections.Counter(p["reason"] for p in proxy if p.get("stage") == "finish")),
            "provider_errors": [p for p in proxy if p.get("stage") in
                                ("blocked", "http_error", "connection_ended", "invalid_sse")],
            "offload_bytes_total_gpu_context": pairs, "offload_samples": len(samples),
            "worker_events": dict(kinds), "worker_errors": tool_errors, "runs": runs}


def evaluate(model):
    case = E / model.replace(":", "_")
    if not case.exists():
        case.mkdir()
        (case / "home").mkdir()
        extract((E / "a8963de.tar").read_bytes(), case / "workspace")
        tests = case / "workspace" / TEST
        tests.parent.mkdir()
        tests.write_bytes((E / "cloud" / "workspace" / TEST).read_bytes())
        snapshot(case / "workspace", case / "before.json")
    else:
        assert not (case / "initial-events.jsonl").exists(), "an implementation attempt already started"
        history = case / f"preflight-history-{time.time_ns()}"
        history.mkdir()
        for file in ("harness-error.json", "preflight.txt", "preflight.stderr", "provider.jsonl"):
            if (case / file).exists():
                (case / file).rename(history / file)
    assert snapshot(case / "workspace", case / "startup.json") == read(case / "before.json")["files"] \
        == read(E / "original-before.json")["files"]
    stop = threading.Event()
    sampler = threading.Thread(target=monitor, args=(stop, case, model), daemon=True)
    with Proxy(str(SOCKET), OllamaProxy) as server:
        server.model, server.logfile = model, case / "provider.jsonl"
        server.counter = iter(range(10000))
        server.log_lock = threading.Lock()
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            health = evidence(guest("worker", case / "workspace", case.name, "models", "--standalone"),
                              case / "preflight.txt", timeout=35)
            if health or f"ollama/{model}" not in (case / "preflight.txt").read_text():
                raise RuntimeError(f"isolated OpenCode model discovery failed for {model}")
            sampler.start()
            started = time.monotonic()
            print(f"{now()} starting {model}", flush=True)
            prompt = (E / "spec.txt").read_text()
            runs = [run_worker(case, model, "initial", prompt, 450)]
            first = last = gate(case, "initial")
            remaining = 600 - (time.monotonic() - started) - 12
            if not first["ok"] and remaining >= 5:
                correction = ("CORRECTIVE ATTEMPT: Keep the original scope and requirements. Fix the "
                              "actual independent failures below in main.py only. Do not modify tests.\n\n"
                              + diagnostics(case, "initial"))
                (case / "correction-prompt.txt").write_text(correction)
                runs.append(run_worker(case, model, "correction",
                                       correction if runs[0]["session"] else prompt + "\n\n" + correction,
                                       remaining, runs[0]["session"]))
                last = gate(case, "correction")
            elapsed = time.monotonic() - started
        finally:
            stop.set()
            if sampler.is_alive():
                sampler.join(timeout=3)
            server.shutdown()
            SOCKET.unlink()
    result = {"model": "ollama/" + model, "wall_seconds": round(elapsed, 3),
              "worker_seconds": round(sum(r["seconds"] for r in runs), 3),
              "corrective_attempts": len(runs) - 1, "initial": first, "final": last,
              **metrics(case, runs, model)}
    result["accepted"] = last["ok"] and result["runtime_verified"]
    emit(case / "result.json", result)
    print(f"{now()} finished {model}: accepted={result['accepted']} "
          f"tests={last['tests_passed']}/{last['tests_discovered']} elapsed={elapsed:.1f}s", flush=True)
    return result


def prepare():
    archive = command(["git", "archive", "--format=tar", BASE])
    (E / "a8963de.tar").write_bytes(archive)
    extract(archive, E / "original")
    (E / "original" / TEST).parent.mkdir()
    tests = (ROOT / TEST).read_bytes()
    (E / "original" / TEST).write_bytes(tests)
    original = snapshot(E / "original", E / "original-before.json")
    cloud = E / "cloud"
    cloud.mkdir()
    extract(archive, cloud / "workspace")
    (cloud / "workspace" / TEST).parent.mkdir()
    (cloud / "workspace" / TEST).write_bytes(tests)
    assert snapshot(cloud / "workspace", cloud / "before.json") == original
    (cloud / "workspace" / "main.py").write_bytes((ROOT / "main.py").read_bytes())
    inventory = api("/api/tags")["models"]
    assert set(MODELS) <= {x["name"] for x in inventory}
    emit(E / "environment.json", {
        "started": now(), "git_baseline": BASE, "production_head": command(["git", "rev-parse", "HEAD"]).decode().strip(),
        "production_status": command(["git", "status", "--porcelain=v1"]).decode(),
        "asset_count": sum(k.startswith("assets/") for k in original),
        "acceptance_sha256": digest(tests), "spec_sha256": digest((E / "spec.txt").read_bytes()),
        "reference_sha256": digest((ROOT / "main.py").read_bytes()),
        "opencode_version": command(["opencode", "--version"]).decode().strip(),
        "ollama_version": api("/api/version"), "ollama_inventory": inventory,
        "interpreter": command([PYTHON, "-c", "import sys,PIL;print(sys.version);print(PIL.__version__)"]).decode(),
    })
    prior = ROOT / ".hat-evidence/task.T6CUzY"
    for filename in ("final-verify.json", "final-summary.json", "benchmark-metrics.json",
                     "final-syntax.json", "final-cli.json", "assets-unchanged.json"):
        (cloud / ("historical-" + filename)).write_bytes((prior / filename).read_bytes())
    emit(cloud / "result.json", gate(cloud, "reference"))
    assert read(cloud / "result.json")["ok"], "cloud control did not pass identical gates"


def main():
    if sys.argv[1:] == ["prepare"]:
        prepare()
        return
    if sys.argv[1:] == ["recheck-cloud"]:
        cloud = E / "cloud"
        result = gate(cloud, "reference-recheck")
        emit(cloud / "recheck-result.json", result)
        raise SystemExit(0 if result["ok"] else 1)
    control = E / "cloud" / "recheck-result.json"
    if not read(control if control.exists() else E / "cloud" / "result.json")["ok"]:
        raise RuntimeError("cloud control must pass")
    selected = sys.argv[1:] or MODELS
    if not set(selected) <= set(MODELS) or len(set(selected)) != len(selected):
        raise ValueError("unexpected model selection")
    for model in selected:
        try:
            evaluate(model)
        except Exception as exc:
            case = E / model.replace(":", "_")
            emit(case / "harness-error.json", {"model": model, "error": repr(exc), "time": now()})
            print(f"{now()} harness error for {model}: {exc!r}", file=sys.stderr, flush=True)
    after = snapshot(ROOT, E / "after.json")
    before = read(E / "before.json")["files"]
    rc = evidence([HAT, "compare", E / "before.json", E / "after.json", "--changed-only"],
                  E / "production-compare.json")
    emit(E / "production-preservation.json", {
        "unchanged": before == after, "compare_exit": rc,
        "head": command(["git", "rev-parse", "HEAD"]).decode().strip(),
        "status": command(["git", "status", "--porcelain=v1"]).decode(),
    })
    if before != after or rc:
        raise SystemExit(1)
    if any(not (E / model.replace(":", "_") / "result.json").exists() for model in selected):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
