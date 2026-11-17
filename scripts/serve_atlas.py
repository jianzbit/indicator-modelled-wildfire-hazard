"""Serve only the generated private atlas on loopback, never the repository root."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]


class AtlasHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/__atlas_health":
            content = json.dumps({"service": "building-wildfire-atlas", "pid": os.getpid()}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(content)
            return
        super().do_GET()


def background(port):
    url = f"http://127.0.0.1:{port}/"
    def health():
        with urlopen(url + "__atlas_health", timeout=1) as response:
            result = json.load(response)
        if result.get("service") != "building-wildfire-atlas":
            raise ValueError("Port belongs to another service")
        return result
    try:
        result = health()
    except (OSError, ValueError):
        result = None
    if result:
        print(f"Atlas already running: {url} (PID {result['pid']})", flush=True)
        return
    runtime = ROOT / "tmp"
    runtime.mkdir(exist_ok=True)
    log_path = runtime / f"atlas-server-{port}.log"
    with log_path.open("ab") as log:
        child = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--port", str(port)],
            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=True, close_fds=True)
    for _ in range(50):
        if child.poll() is not None:
            raise RuntimeError(f"Atlas failed to start. See {log_path}")
        try:
            result = health()
            if result["pid"] == child.pid:
                (runtime / f"atlas-server-{port}.pid").write_text(str(child.pid) + "\n")
                print(f"Atlas running independently: {url} (PID {child.pid})", flush=True)
                return
        except (OSError, ValueError):
            pass
        time.sleep(.1)
    child.terminate()
    raise RuntimeError(f"Atlas did not become ready. See {log_path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--background", action="store_true", help="Keep the map available after the launching terminal/chat command exits")
    args = parser.parse_args()
    directory = ROOT / "atlas/output"
    if not (directory / "index.html").exists():
        parser.error("Build the atlas first: python scripts/build_atlas_data.py && python scripts/build_atlas_site.py")
    if args.background:
        background(args.port)
        return
    server = ThreadingHTTPServer(("127.0.0.1", args.port), partial(AtlasHandler, directory=str(directory)))
    print(f"Private local wildfire atlas: http://127.0.0.1:{args.port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
