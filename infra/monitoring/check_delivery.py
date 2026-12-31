"""Exercise the real rules and webhook delivery with synthetic loopback traffic only."""

import json
import secrets
import socket
import subprocess
import threading
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
events: Queue[str] = Queue()
drained = threading.Event()


class Receiver(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        if self.path != "/metrics":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.end_headers()
        self.wfile.write(
            f"memora_oldest_queued_seconds {0 if drained.is_set() else 301}\n".encode()
        )

    def do_POST(self) -> None:
        if self.path != "/receive":
            self.send_error(404)
            return
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.send_response(200)
        self.end_headers()
        for alert in payload["alerts"]:
            if alert["labels"]["alertname"] == "MemoraQueueDelayed":
                events.put(alert["status"])


def address() -> str:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return f"127.0.0.1:{sock.getsockname()[1]}"


def run() -> None:
    with (
        TemporaryDirectory() as root,
        HTTPServer(("127.0.0.1", 0), Receiver) as server,
        ExitStack() as stack,
    ):
        work = Path(root)
        endpoint = f"127.0.0.1:{server.server_port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        stack.callback(server.shutdown)
        rules = (HERE / "alerts.yml").read_text()
        (work / "alerts.yml").write_text(rules)
        (work / "alerts.test.yml").write_text((HERE / "alerts.test.yml").read_text())
        template = (HERE / "prometheus.example.yml").read_text()
        for name in ("memora_metrics", "memora_operator_access"):
            (work / name).write_text(secrets.token_hex(32))
        (work / "example.yml").write_text(template.replace("/run/secrets/", root + "/"))
        for args in (
            ["check", "config", "example.yml"],
            ["test", "rules", "alerts.test.yml"],
        ):
            subprocess.run(["promtool", *args], cwd=root, check=True)
        manager = address()
        (work / "receiver.yml").write_text(f"""route:
  receiver: local
  group_wait: 1s
  group_interval: 1s
  repeat_interval: 1m
receivers:
  - name: local
    webhook_configs:
      - url: http://{endpoint}/receive
        send_resolved: true
""")
        (work / "monitor.yml").write_text(f"""global:
  scrape_interval: 1s
  scrape_timeout: 900ms
  evaluation_interval: 1s
rule_files: [alerts.yml]
alerting:
  alertmanagers:
    - static_configs:
        - targets: ['{manager}']
scrape_configs:
  - job_name: memora-project
    static_configs:
      - targets: ['{endpoint}']
""")
        for cmd in (
            [
                "prometheus-alertmanager",
                "--config.file=receiver.yml",
                "--storage.path=am",
                "--cluster.listen-address=",
                f"--web.listen-address={manager}",
            ],
            [
                "prometheus",
                "--config.file=monitor.yml",
                "--storage.tsdb.path=store",
                f"--web.listen-address={address()}",
            ],
        ):
            proc = stack.enter_context(
                subprocess.Popen(
                    [*cmd, "--log.level=warn"], cwd=root, stdout=subprocess.DEVNULL
                )
            )
            stack.callback(proc.terminate)
        for expected in ("firing", "resolved"):
            if events.get(timeout=45) != expected:
                raise RuntimeError("Unexpected alert delivery")
            print("MemoraQueueDelayed", expected, flush=True)
            drained.set()


if __name__ == "__main__":
    run()
