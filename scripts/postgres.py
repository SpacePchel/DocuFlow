"""Start only DocuFlow's private PostgreSQL installation."""

import secrets
import socket
import subprocess
import sys
from pathlib import Path

import psycopg
from psycopg import sql

from app.config import DB, LOCAL, PASSWORD, PGPORT, ROOT, url

BIN = ROOT / "node_modules/@embedded-postgres/windows-x64/native/bin"
CLUSTER = LOCAL / "pg"


def pg(tool: str, *args: str | Path, check: bool = True) -> int:
    return subprocess.run(
        [BIN / (tool + ".exe"), "-D", CLUSTER, *args],
        check=check,
        creationflags=subprocess.CREATE_NO_WINDOW,
    ).returncode


def provision(name: str) -> None:
    with psycopg.connect(url("postgres").replace("+psycopg", ""), autocommit=True) as db:
        location = db.execute("show data_directory").fetchone()
        if not location or not Path(location[0]).samefile(CLUSTER):
            raise RuntimeError("Port belongs to another cluster")
        if not db.execute("select 1 from pg_database where datname = %s", (name,)).fetchone():
            db.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))


def main(action: str) -> None:
    LOCAL.mkdir(exist_ok=True)
    ready = (CLUSTER / "PG_VERSION").exists()
    running = ready and pg("pg_ctl", "status", check=False) == 0
    if action == "stop":
        if running:
            pg("pg_ctl", "stop", "-m", "fast", "-w")
        return
    if not running:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", PGPORT))
        if not ready:
            PASSWORD.write_text(secrets.token_hex(24))
            pg(
                "initdb",
                "-U",
                "flow",
                "--auth=scram-sha-256",
                f"--pwfile={PASSWORD}",
                "--locale=C",
                "--encoding=UTF8",
                "--no-instructions",
            )
        pg(
            "pg_ctl",
            "start",
            "-w",
            "-l",
            LOCAL / "pg.log",
            "-o",
            f"-p {PGPORT} -h 127.0.0.1 -c max_connections=35 -c log_min_error_statement=panic",
        )
    provision(DB)


if __name__ == "__main__":
    main(sys.argv[1])
