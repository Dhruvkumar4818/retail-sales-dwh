"""Run a project-local HiveServer2 (Hive 3.1.3) on Windows or Linux without Docker.

Your installed Hive (HIVE_HOME) and Hadoop (HADOOP_HOME) are used only for their jars. All
state (embedded Derby metastore, ORC warehouse, scratch dirs, logs) lives in ./hive_local and
./hive_local/conf points Hive at the local filesystem and the local MapReduce runner, so an
existing HDFS/YARN/Derby setup is left untouched.

    python scripts/hive_local.py start     # start HiveServer2 in the background, wait until ready
    python scripts/hive_local.py stop
    python scripts/hive_local.py status
    python scripts/hive_local.py beeline -e "show databases"
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / "hive_local"
CONF = LOCAL / "conf"
LOGS = LOCAL / "logs"
PID_FILE = LOCAL / "hiveserver2.pid"
IS_WIN = os.name == "nt"

HIVE_HOME = Path(os.environ.get("HIVE_HOME", r"C:\hive\apache-hive-3.1.3-bin.tar\apache-hive-3.1.3-bin"))
HADOOP_HOME = Path(os.environ.get("HADOOP_HOME", r"C:\hadoopsetup\hadoop-3.2.4"))
JAVA_HOME = Path(os.environ.get("JAVA_HOME", r"C:\Java\jdk1.8.0_501"))
JAVA = JAVA_HOME / "bin" / ("java.exe" if IS_WIN else "java")
WAIT_TIMEOUT_S = 300


def render_conf() -> None:
    template = (CONF / "hive-site.xml.template").read_text(encoding="utf-8")
    (CONF / "hive-site.xml").write_text(template.replace("@ROOT@", ROOT.as_posix()), encoding="utf-8")
    for d in ("warehouse", "scratch", "scratch_local", "resources", "logs/operation"):
        (LOCAL / d).mkdir(parents=True, exist_ok=True)
    if IS_WIN:  # Hive checks scratch-dir permissions through winutils on Windows
        winutils = HADOOP_HOME / "bin" / "winutils.exe"
        if winutils.exists():
            for d in ("scratch", "scratch_local", "warehouse"):
                subprocess.run([str(winutils), "chmod", "-R", "777", str(LOCAL / d)], capture_output=True)


def classpath() -> str:
    hd = HADOOP_HOME / "share" / "hadoop"
    parts = [
        CONF,
        HIVE_HOME / "lib" / "*",
        hd / "common" / "*", hd / "common" / "lib" / "*",
        hd / "hdfs" / "*", hd / "hdfs" / "lib" / "*",
        hd / "mapreduce" / "*",
        hd / "yarn" / "*", hd / "yarn" / "lib" / "*",
    ]
    return os.pathsep.join(str(p) for p in parts)


def java_env() -> dict:
    env = dict(os.environ)
    env.update(HADOOP_CONF_DIR=str(CONF), HIVE_CONF_DIR=str(CONF), HADOOP_HOME=str(HADOOP_HOME),
               HIVE_HOME=str(HIVE_HOME), JAVA_HOME=str(JAVA_HOME))
    return env


def java_cmd(main_class: str, *args: str, heap: str = "3g") -> list[str]:
    return [
        str(JAVA), f"-Xmx{heap}",
        f"-Dhadoop.home.dir={HADOOP_HOME}",
        f"-Djava.library.path={HADOOP_HOME / 'bin'}",
        f"-Dhive.log.dir={LOGS}", "-Dhive.log.file=hive.log",
        f"-Djava.io.tmpdir={LOCAL / 'scratch_local'}",
        "-cp", classpath(), main_class, *args,
    ]


def is_running() -> bool:
    if not PID_FILE.exists():
        return False
    pid = PID_FILE.read_text().strip()
    if IS_WIN:
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return f" {pid} " in f" {out} "
    return subprocess.run(["kill", "-0", pid], capture_output=True).returncode == 0


def wait_until_ready() -> None:
    import logging  # noqa: PLC0415

    logging.getLogger("thrift").setLevel(logging.CRITICAL)  # hide connect-retry noise
    sys.path.insert(0, str(ROOT / "scripts"))
    from hive_client import connect  # noqa: PLC0415

    start = time.time()
    while True:
        try:
            conn = connect(database="default")
            cur = conn.cursor()
            cur.execute("SELECT 1")
            cur.fetchall()
            conn.close()
            print(f"HiveServer2 is ready on localhost:10000 ({time.time() - start:.0f}s)")
            return
        except Exception as exc:  # noqa: BLE001
            if not is_running():
                sys.exit("HiveServer2 exited; see hive_local/logs/hiveserver2.out and hive.log")
            if time.time() - start > WAIT_TIMEOUT_S:
                sys.exit(f"HiveServer2 not ready after {WAIT_TIMEOUT_S}s: {exc}")
            print("waiting for HiveServer2 ...", flush=True)
            time.sleep(10)


def start() -> None:
    for exe in (JAVA, HIVE_HOME / "lib", HADOOP_HOME / "share"):
        if not exe.exists():
            sys.exit(f"Not found: {exe}. Set JAVA_HOME / HIVE_HOME / HADOOP_HOME.")
    render_conf()
    if is_running():
        print("HiveServer2 already running (pid", PID_FILE.read_text().strip() + ")")
    else:
        LOGS.mkdir(parents=True, exist_ok=True)
        log = open(LOGS / "hiveserver2.out", "w")  # noqa: SIM115 - handed to the child process
        flags = (0x00000008 | 0x00000200) if IS_WIN else 0  # DETACHED_PROCESS | NEW_PROCESS_GROUP
        proc = subprocess.Popen(
            java_cmd("org.apache.hive.service.server.HiveServer2"),
            cwd=LOCAL, env=java_env(), stdout=log, stderr=subprocess.STDOUT,
            creationflags=flags, start_new_session=not IS_WIN,
        )
        PID_FILE.write_text(str(proc.pid))
        print(f"Started HiveServer2 (pid {proc.pid}); log: hive_local/logs/hiveserver2.out")
    wait_until_ready()


def stop() -> None:
    if not is_running():
        print("HiveServer2 is not running")
    else:
        pid = PID_FILE.read_text().strip()
        if IS_WIN:
            subprocess.run(["taskkill", "/PID", pid, "/T", "/F"], capture_output=True)
        else:
            subprocess.run(["kill", pid])
        print("Stopped HiveServer2 (pid", pid + ")")
    PID_FILE.unlink(missing_ok=True)


def beeline(args: list[str]) -> int:
    render_conf()
    cmd = java_cmd("org.apache.hive.beeline.BeeLine", "-u", "jdbc:hive2://localhost:10000/retail_dw",
                   "-n", "hive", "--silent=true", *args, heap="512m")
    return subprocess.run(cmd, env=java_env(), cwd=ROOT).returncode


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else ""
    if action == "start":
        start()
    elif action == "stop":
        stop()
    elif action == "status":
        print("running" if is_running() else "stopped")
    elif action == "beeline":
        sys.exit(beeline(sys.argv[2:]))
    else:
        sys.exit(__doc__)
