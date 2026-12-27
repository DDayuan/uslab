"""Open the existing local instance or run in the foreground until closed."""
import sys
from pathlib import Path
from threading import Thread
from time import sleep
import webbrowser
import requests

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tech.server import main

url = "http://127.0.0.1:8765/"


def open_dashboard(attempts=1):
    with requests.Session() as client:
        client.trust_env = False
        for attempt in range(attempts):
            try:
                response = client.get(url, timeout=3, allow_redirects=False)
            except requests.ConnectionError:
                if attempt + 1 < attempts:
                    sleep(.25)
                continue
            if "衡远 · 美股研究室 | 科技股组合" not in response.content.decode("utf-8",errors="replace"):
                raise SystemExit("8765 端口已被其他服务占用。可运行 python -m tech.server serve --port 8766 --open")
            print(url + "forward", flush=True)
            webbrowser.open(url + "forward")
            return True
    return False


if __name__ == "__main__" and not open_dashboard():
    sys.argv[1:] = ["serve"]
    Thread(target=open_dashboard, args=(30,), daemon=True).start()
    raise SystemExit(main())
