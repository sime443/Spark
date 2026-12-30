"""Foreground-only private Spark server. Setup and upgrades are explicit operator actions."""
import os

from django.conf import settings
from django.core.wsgi import get_wsgi_application
from waitress import create_server

from hiveapp.operations import prepare


def main():
    if os.name == "posix":
        os.umask(0o077)
    prepare("start")
    app = get_wsgi_application()
    server = create_server(
        app, host="127.0.0.1", port=settings.PORT, threads=6, channel_timeout=45,
        max_request_body_size=6 * 1024 * 1024, clear_untrusted_proxy_headers=True,
        url_scheme="https" if settings.PUBLIC_ORIGIN else "http",
    )
    origin = settings.PUBLIC_ORIGIN or f"http://127.0.0.1:{settings.PORT}"
    if settings.INTERFACE == "web":
        from hiveapp import observer
        observer.start()
        print(f"Open Spark at {origin}/   |   Ctrl+C to stop", flush=True)
    else:
        print(f"Spark data API at {origin}/api/v1/   |   Ctrl+C to stop", flush=True)
    server.run()


if __name__ == "__main__":
    main()
