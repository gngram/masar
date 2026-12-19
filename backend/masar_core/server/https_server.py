"""HttpsServer — runs Masar WSGI application directly over TLS 1.2+ HTTPS."""
from pathlib import Path
import ssl
from wsgiref.simple_server import make_server

from backend.masar_core.server.base import BaseServer
from backend.masar_core.server.http_server import _ThreadedWSGIServer


class HttpsServer(BaseServer):
    """Multi-threaded HTTPS WSGI server with TLS 1.2+ enforcement."""

    protocol = 'https'

    def __init__(
        self,
        host: str = '0.0.0.0',
        port: int = 8443,
        cert_file: str = '',
        key_file: str = '',
        wsgi_app=None,
    ):
        super().__init__(host=host, port=port, wsgi_app=wsgi_app)
        self.cert_file = str(cert_file or '').strip()
        self.key_file = str(key_file or '').strip()

    def build_ssl_context(self) -> ssl.SSLContext:
        if not self.cert_file or not Path(self.cert_file).is_file():
            raise FileNotFoundError(f'TLS certificate file not found: {self.cert_file}')
        if not self.key_file or not Path(self.key_file).is_file():
            raise FileNotFoundError(f'TLS private key file not found: {self.key_file}')
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(certfile=self.cert_file, keyfile=self.key_file)
        return ctx

    def build_server(self):
        httpd = make_server(
            self.host,
            self.port,
            self.get_wsgi_application(),
            server_class=_ThreadedWSGIServer,
        )
        httpd.socket = self.build_ssl_context().wrap_socket(httpd.socket, server_side=True)
        return httpd

    def describe(self) -> dict:
        info = super().describe()
        info['cert_file'] = self.cert_file
        info['key_file'] = self.key_file
        return info
