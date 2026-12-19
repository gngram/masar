"""HttpServer — runs Masar WSGI application over HTTP."""
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, make_server

from backend.masar_core.server.base import BaseServer


class _ThreadedWSGIServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


class HttpServer(BaseServer):
    """Multi-threaded HTTP WSGI server."""

    protocol = 'http'

    def build_server(self):
        return make_server(
            self.host,
            self.port,
            self.get_wsgi_application(),
            server_class=_ThreadedWSGIServer,
        )
