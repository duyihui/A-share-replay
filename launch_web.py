"""Start the loopback-only service and open one browser tab."""
from pathlib import Path
from threading import Thread
from time import sleep
from urllib.request import urlopen
import os
import webbrowser
import uvicorn

PORT = 8510
URL = f"http://127.0.0.1:{PORT}/"


def running(marker=b'"insights"'):
    try:
        with urlopen(URL + "api/dates", timeout=1) as response:
            return marker in response.read()
    except OSError:
        return False


def open_when_ready():
    for _ in range(100):
        if running():
            webbrowser.open(URL)
            return
        sleep(.25)


if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parent)
    if running(b'"merged"') and not running():
        PORT = 8511
        URL = f"http://127.0.0.1:{PORT}/"
    if running():
        webbrowser.open(URL)
    else:
        if not Path("web/dist/index.html").is_file():
            raise SystemExit("请在 web 目录运行 npm ci 和 npm run build 后再启动。")
        Thread(target=open_when_ready, daemon=True).start()
        uvicorn.run("replay_api:app", host="127.0.0.1", port=PORT)

