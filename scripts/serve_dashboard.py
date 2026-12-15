"""Uso: python scripts/serve_dashboard.py [--port 8000] [--no-browser]

Serve a raiz do projeto para o dashboard ler data/features/dashboard_data.json.
Rode scripts/run_pipeline.py sempre que houver relatórios novos; o painel se atualiza sozinho em até 15 s.
"""
import functools
import http.server
import sys
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 8000


class Handler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass


url = f"http://localhost:{port}/dashboard/"
server = http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(Handler, directory=str(ROOT)))
print(f"Dashboard em {url}  (Ctrl+C para parar)")
if "--no-browser" not in sys.argv:
    threading.Timer(0.5, webbrowser.open, args=(url,)).start()
try:
    server.serve_forever()
except KeyboardInterrupt:
    print("\nencerrado")
