"""GPU Worker health endpoint - stdlib HTTP server on loopback"""
import http.server
import json
import threading
from typing import Any


def build_health(
    config: Any,
    loaded_capabilities: dict[str, bool],
    runtime_state: Any | None = None,
) -> dict[str, Any]:
    """Build health response from config and loaded capabilities state"""
    required = set(config.capabilities)
    loaded = set(cap for cap, is_loaded in loaded_capabilities.items() if is_loaded)
    missing = required - loaded

    if missing:
        health = {
            "ready": False,
            "status": "loading",
            "required_capabilities": sorted(required),
            "loaded_capabilities": sorted(loaded),
            "missing_capabilities": sorted(missing),
        }
    else:
        health = {
            "ready": True,
            "status": "ready",
            "capabilities": sorted(loaded),
        }

    if runtime_state is not None:
        health.update(
            {
                "free_vram_mib": runtime_state.free_vram_mib(),
                "active_task_id": runtime_state.current_task_id,
                "stage": runtime_state.current_stage,
                "stage_progress": runtime_state.current_stage_progress,
            }
        )
    return health


class HealthServer:
    """Loopback HTTP health server with synchronous start and clean shutdown"""

    def __init__(
        self,
        port: int,
        config: Any,
        loaded_capabilities: dict[str, bool],
        runtime_state: Any | None = None,
    ):
        self.port = port
        self.config = config
        self.loaded_capabilities = loaded_capabilities
        self.runtime_state = runtime_state
        self._httpd = None
        self._thread = None

    def start(self):
        """Start server synchronously: binds loopback, then serves in background thread"""
        handler = self._make_handler()
        self._httpd = http.server.HTTPServer(("127.0.0.1", self.port), handler)

        # Extract the bound port (important when port=0 for dynamic allocation)
        self.port = self._httpd.server_port

        # Serve in background thread
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()

    def stop(self):
        """Stop server cleanly: shutdown, close socket, join thread"""
        if self._httpd:
            self._httpd.shutdown()
            self._httpd.server_close()
        if self._thread:
            self._thread.join(timeout=5.0)

    def is_running(self) -> bool:
        """Check if server thread is alive"""
        return self._thread is not None and self._thread.is_alive()

    def _make_handler(self):
        """Create request handler with closure over config and loaded_capabilities"""
        config = self.config
        loaded_capabilities = self.loaded_capabilities
        runtime_state = self.runtime_state

        class HealthHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/health":
                    health = build_health(config, loaded_capabilities, runtime_state)
                    body = json.dumps(health).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_response(404)
                    self.end_headers()

            def log_message(self, format, *args):
                # Suppress request logs
                pass

        return HealthHandler
