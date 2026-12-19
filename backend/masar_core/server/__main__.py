"""CLI entrypoint: python -m masar_core.server --protocol http|https --host ... --port ..."""
import argparse
import os

from backend.masar_core.server.http_server import HttpServer
from backend.masar_core.server.https_server import HttpsServer


def main() -> None:
    parser = argparse.ArgumentParser(description='Run the Masar HTTP/HTTPS Server')
    parser.add_argument('--protocol', choices=('http', 'https'), default='http')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8080)
    parser.add_argument('--cert', default='', help='Path to TLS certificate PEM (required for https)')
    parser.add_argument('--key', default='', help='Path to TLS private key PEM (required for https)')
    args = parser.parse_args()

    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'masar_backend.settings')

    if args.protocol == 'https':
        server = HttpsServer(host=args.host, port=args.port, cert_file=args.cert, key_file=args.key)
    else:
        server = HttpServer(host=args.host, port=args.port)

    info = server.describe()
    print(f"Starting Masar {info['protocol'].upper()} Server at {info['url']}")
    try:
        server.start()
    except KeyboardInterrupt:
        server.stop()


if __name__ == '__main__':
    main()
