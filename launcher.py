import json, socket, webbrowser, threading
from pathlib import Path
import uvicorn
from server import app, configured

def main():
    folder = Path(__file__).resolve().parent / "data"
    folder.mkdir(exist_ok=True)
    config = folder / "server.json"
    try:
        saved = int(json.loads(config.read_text())["port"])
    except (OSError, ValueError, KeyError, TypeError):
        saved = 5828
    sock = socket.socket()
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    for port in dict.fromkeys([saved, *range(5828, 5929), 0]):
        try:
            sock.bind(("127.0.0.1", port))
            break
        except OSError:
            continue
    else:
        raise RuntimeError("No available port")
    port = sock.getsockname()[1]
    tmp = config.with_suffix(".tmp")
    tmp.write_text(json.dumps({"port": port}))
    tmp.replace(config)
    print(f"Polaris Facesign: http://127.0.0.1:{port}/consolemanager")
    if port != saved:
        print(f"Port changed from {saved} to {port}")
    if not configured():
        threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{port}/consolemanager")).start()
    uvicorn.Server(uvicorn.Config(app, log_level="info", proxy_headers=False)).run(sockets=[sock])

if __name__ == "__main__":
    main()
