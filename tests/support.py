import os
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from uuid import uuid4

import httpx

from app.config import LOCAL


def fresh(label):
    name = "docuflow_" + label + "_" + uuid4().hex[:8]
    env = dict(os.environ, DF_DB=name)
    for args in (["scripts.postgres", "start"], ["alembic", "upgrade", "head"]):
        subprocess.run([sys.executable, "-m", *args], env=env, check=True)
    return name


@contextmanager
def serve(name):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    with (LOCAL / (name + ".log")).open("ab") as log:
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--no-access-log",
            ],
            env=dict(os.environ, DF_DB=name),
            stdout=log,
            stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        try:
            with httpx.Client(base_url=url, timeout=30, trust_env=False) as http:
                for _ in range(100):
                    if proc.poll() is not None:
                        raise RuntimeError(f"Server failed · {name}.log")
                    try:
                        if http.get("/api/documents").status_code == 200:
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(0.25)
                else:
                    raise TimeoutError("API did not start")
                yield url, http
        finally:
            proc.terminate()
            proc.wait(10)
