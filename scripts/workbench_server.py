#!/usr/bin/env python3
"""2D 战术工作台本地服务（直接读写工作区 产出/<战术名>/playbook.json）。"""
from __future__ import annotations

import json
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKBENCH_HTML = ROOT / "workbench" / "index.html"
OUTPUT_DIR = ROOT / "产出"
HOST = "127.0.0.1"
PORT = 8765


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, code: int, obj: object) -> None:
        data = json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            html = WORKBENCH_HTML.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return

        if parsed.path == "/api/playbooks":
            names = []
            if OUTPUT_DIR.exists():
                for d in sorted(OUTPUT_DIR.iterdir()):
                    if d.is_dir() and (d / "playbook.json").exists():
                        names.append(d.name)
            self._send_json(200, {"playbooks": names})
            return

        if parsed.path == "/api/playbook":
            qs = urllib.parse.parse_qs(parsed.query)
            name = (qs.get("name") or [""])[0].strip()
            pb_file = OUTPUT_DIR / name / "playbook.json"
            if not name or not pb_file.exists():
                self._send_json(404, {"error": f"找不到剧本: {name}"})
                return
            self._send_json(200, json.loads(pb_file.read_text(encoding="utf-8")))
            return

        self.send_error(404)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/playbook":
            qs = urllib.parse.parse_qs(parsed.query)
            name = (qs.get("name") or [""])[0].strip()
            if not name:
                self._send_json(400, {"error": "缺少 name 参数"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8")
            data = json.loads(raw)
            target_dir = OUTPUT_DIR / name
            target_dir.mkdir(parents=True, exist_ok=True)
            pb_file = target_dir / "playbook.json"
            pb_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            self._send_json(200, {"ok": True, "path": str(pb_file)})
            return
        self.send_error(404)

    def log_message(self, format: str, *args: object) -> None:
        pass


if __name__ == "__main__":
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Workbench server running at http://{HOST}:{PORT}/", flush=True)
    server.serve_forever()
