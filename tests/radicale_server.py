"""A real CalDAV server for the tests: Radicale, in a thread, with a user and a password."""
import threading
from pathlib import Path
from wsgiref.simple_server import WSGIRequestHandler, make_server

import radicale
import radicale.config

USER, PASSWORD = "emil", "hemmelig"


class _Quiet(WSGIRequestHandler):
    def log_message(self, *args):
        pass


class Radicale:
    def __init__(self, folder: Path):
        users = folder / "users"
        users.write_text(f"{USER}:{PASSWORD}\n")
        conf = radicale.config.load()
        conf.update({"auth": {"type": "htpasswd", "htpasswd_filename": str(users),
                              "htpasswd_encryption": "plain", "delay": "0"},
                     "storage": {"filesystem_folder": str(folder / "collections")},
                     "rights": {"type": "owner_only"}}, "test", privileged=True)
        self.app = radicale.Application(conf)
        self.server = make_server("127.0.0.1", 0, self.app, handler_class=_Quiet)
        self.url = f"http://127.0.0.1:{self.server.server_port}/"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
