"""Start, reuse or restart only this workspace's local replay process."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep
from urllib.request import build_opener, ProxyHandler
import webbrowser

import psutil
from service_version import ENTRY, ROOT, PORT, VERSION

URL = f"http://127.0.0.1:{PORT}/"
ARGS = ["-m","uvicorn","replay_api:app","--host","127.0.0.1","--port",str(PORT)]
local = build_opener(ProxyHandler({}))


def get(path):
    with local.open(URL+"api/"+path,timeout=2) as response:
        return json.load(response)


def state():
    try:
        data = get("service")
        if data.get("application")=="a-share-replay":
            return data
    except (OSError,ValueError,AttributeError):
        pass
    return {}


def listener():
    for conn in psutil.net_connections(kind="tcp"):
        if conn.status==psutil.CONN_LISTEN and conn.laddr.port==PORT:
            if not conn.pid or conn.laddr.ip!="127.0.0.1":
                raise SystemExit("新版端口已被其他服务占用，未执行关闭。")
            return psutil.Process(conn.pid)
    return None


def owned(process):
    return (Path(process.cwd()).resolve()==ROOT
            and process.name().lower() in ("python.exe","pythonw.exe","python","python3")
            and process.cmdline()[-len(ARGS):]==ARGS)


def stop_idle(process):
    if not owned(process):
        raise SystemExit("无法核实进程属于当前复盘目录，未执行关闭。")
    if get("download").get("busy", True):
        raise SystemExit("正在下载，请等待完成后再重启。")
    if get("daily/status").get("busy", True):
        raise SystemExit("正在更新日线，请等待完成后再重启。")
    sleep(.25)
    if any(c.status==psutil.CONN_ESTABLISHED and c.laddr.port==PORT
           for c in process.net_connections(kind="tcp")):
        raise SystemExit("仍有页面连接，请先关闭新版复盘标签页再重启。")
    if listener()!=process or not owned(process):
        raise SystemExit("进程状态已变化，已取消重启。")
    process.terminate()
    process.wait(timeout=10)


def ensure(restart=False):
    if not ENTRY.is_file():
        raise SystemExit("缺少正式页面，请先构建 web/dist。")
    process=listener()
    if process:
        if not owned(process):
            raise SystemExit("8511 被其他应用占用，未操作该进程。")
        data=state()
        if data.get("version")==VERSION and data.get("pid")==process.pid and not restart:
            return data
        stop_idle(process)
    log=ROOT/"service.log"
    with log.open("ab") as stream:
        child=subprocess.Popen([sys.executable,"-X","utf8",*ARGS],cwd=ROOT,
            stdin=subprocess.DEVNULL,stdout=stream,stderr=stream,
            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    deadline=monotonic()+40
    while monotonic()<deadline:
        data=state()
        if data.get("version")==VERSION:
            running=listener()
            if running and owned(running) and running.pid==data.get("pid"):
                return data
        if child.poll() is not None:
            break
        sleep(.25)
    raise SystemExit(f"服务未就绪，请查看 {log}")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--restart",action="store_true")
    parser.add_argument("--no-browser",action="store_true")
    parser.add_argument("--status",action="store_true")
    args=parser.parse_args()
    if args.status:
        print(URL, "本地版本", VERSION, "服务",state() or "无版本信息")
    else:
        result=ensure(args.restart)
        print(URL,"版本",VERSION,"PID",result["pid"])
        if not args.no_browser:
            webbrowser.open(URL)
