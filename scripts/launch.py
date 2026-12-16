"""Local Windows entry point. Production data never shares a database with test runs."""

import json
import os
import socket
import subprocess
import sys
import time
import webbrowser
from uuid import uuid4

import httpx
import psutil

from app.config import LOCAL, PORT, ROOT
from scripts import postgres

PYTHON = sys.executable
STATE = LOCAL / "server.json"


def command(*args, env=None):
    subprocess.run([PYTHON, "-m", *args], check=True, env=env)


def running():
    if STATE.exists():
        info = json.loads(STATE.read_text())
        try:
            proc = psutil.Process(info["pid"])
            if (
                abs(proc.create_time() - info["created"]) < 0.01
                and "app.main:app" in proc.cmdline()
                and "uvicorn" in proc.cmdline()
                # The Windows redirector changes its cwd to %TEMP% while waiting.
                and (
                    os.path.samefile(proc.cwd(), ROOT)
                    or os.path.samefile(proc.cmdline()[0], ROOT / ".venv/Scripts/python.exe")
                )
            ):
                return proc
        except psutil.NoSuchProcess:
            pass
    return None


def stop_server():
    proc = running()
    if proc:
        # Windows venv may create a redirector. Stop its own Uvicorn child first.
        for child in proc.children(recursive=True):
            try:
                args = child.cmdline()
                if "app.main:app" in args and "uvicorn" in args and os.path.samefile(child.cwd(), ROOT):
                    child.terminate()
                    child.wait(12)
            except psutil.NoSuchProcess:
                pass
        try:
            if proc.is_running():
                proc.terminate()
            proc.wait(12)
        except psutil.NoSuchProcess:
            pass
    STATE.unlink(missing_ok=True)


def start(action):
    if running():
        info = json.loads(STATE.read_text())
        if action == "start" and info["name"] == "docuflow":
            print(info["url"])
            return info["url"]
        stop_server()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", PORT))
    name = "docuflow" if action == "start" else "docuflow_demo_" + uuid4().hex[:8]
    postgres.provision(name)
    env = dict(os.environ, DF_DB=name)
    command("alembic", "upgrade", "head", env=env)
    base = f"http://127.0.0.1:{PORT}"
    url = base
    with (LOCAL / "api.log").open("ab") as log:
        proc = subprocess.Popen(
            [
                PYTHON,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(PORT),
                "--no-access-log",
            ],
            stdout=log,
            stderr=log,
            stdin=subprocess.DEVNULL,
            env=env,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    info = {
        "name": name,
        "pid": proc.pid,
        "created": psutil.Process(proc.pid).create_time(),
        "url": url,
    }
    STATE.write_text(json.dumps(info))
    with httpx.Client(base_url=base, trust_env=False, timeout=10) as client:
        for _ in range(120):
            if proc.poll() is not None:
                raise RuntimeError("API stopped. See .local/api.log")
            try:
                if client.get("/api/documents").is_success:
                    break
            except httpx.TransportError:
                pass
            time.sleep(0.25)
        else:
            raise TimeoutError("API")
        if action == "demo":
            folder = ROOT / "fixtures"
            path = folder / "examples" / (folder / "index.txt").read_text().splitlines()[1].split()[1]
            response = client.post(
                "/api/documents?training=true", files={"file": (path.name, path.read_bytes())}
            )
            response.raise_for_status()
            did = response.json()["id"]
            for _ in range(250):
                row = client.get("/api/documents/" + did).json()
                if row["processing"] == "ready":
                    break
                if row["processing"] == "failed":
                    raise RuntimeError(row["error"])
                time.sleep(0.5)
            url += "/#" + did
            STATE.write_text(json.dumps(dict(info, url=url)))
    print(url, flush=True)
    return url


def run(action):
    if action == "stop":
        stop_server()
        postgres.main("stop")
        return
    postgres.main("start")
    if action in ("demo", "start"):
        url = start(action)
        if not os.getenv("DF_NO_BROWSER"):
            webbrowser.open(url)
    elif action in ("pilot", "record"):
        command("tests.story", *(["--record"] if action == "record" else []))
    elif action in ("test", "verify-demo"):
        command("fixtures.generate")
        if action == "test":
            subprocess.run(["npm.cmd", "run", "lint"], check=True)
            command("ruff", "check", "app", "tests", "scripts", "fixtures")
            command("mypy", "app")
            command("pytest", "-q")
            command("tests.story")
            command("tests.resilience")
            command("tests.exchange")
            command("tests.exchange_ui")
            command("tests.verify", "--measure")
        else:
            command("tests.verify")
        print(ROOT / "docs/pilot.md", ROOT / "docs/results.json", sep="\n")


if __name__ == "__main__":
    run(sys.argv[1])
