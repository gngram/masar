"""BaseServer abstract class for Masar HTTP/HTTPS WSGI runners."""
from abc import ABC, abstractmethod


class BaseServer(ABC):
    """Abstract base class wrapping Django's WSGI application."""

    protocol: str = ''

    def __init__(self, host: str = '127.0.0.1', port: int = 8080, wsgi_app=None):
        self.host = str(host or '127.0.0.1').strip()
        self.port = int(port)
        if not (1 <= self.port <= 65535):
            raise ValueError(f'Invalid port number: {self.port}')
        self.wsgi_app = wsgi_app
        self._httpd = None

    def get_wsgi_application(self):
        if self.wsgi_app is not None:
            return self.wsgi_app
        from backend.config.wsgi import application
        return application

    @abstractmethod
    def build_server(self):
        """Construct and return the underlying wsgiref server instance."""

    def start(self) -> None:
        self._httpd = self.build_server()
        self._httpd.serve_forever()

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None

    def describe(self) -> dict:
        return {
            'protocol': self.protocol,
            'host': self.host,
            'port': self.port,
            'url': f'{self.protocol}://{self.host}:{self.port}',
        }
