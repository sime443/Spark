"""Private instance configuration. These helpers never import Django settings at import time."""
import hashlib
import os
import re
import secrets
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from django.core.exceptions import DisallowedHost, ImproperlyConfigured


def parse_origin(value):
    """Return one HTTPS origin whose authority must survive the reverse proxy."""
    if not value:
        return ""
    error = ImproperlyConfigured(
        "HIVE_PUBLIC_ORIGIN needs a single HTTPS hostname and optional port, "
        "for example https://spark.example.test"
    )
    if not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[1-9][0-9]{0,4})?/?", value):
        raise error
    origin = urlsplit(value)
    host = origin.hostname
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if not host or len(host) > 253 or not all(re.fullmatch(label, part) for part in host.split(".")):
        raise error
    try:
        port = origin.port
    except ValueError:
        raise error from None
    return "https://" + host + (f":{port}" if port and port != 443 else "")


def parse_port(value):
    if not re.fullmatch(r"[1-9][0-9]{3,4}", value) or not 1024 <= int(value) <= 65535:
        raise ImproperlyConfigured("Set HIVE_PORT to a port from 1024 through 65535.")
    return int(value)


class ProxyAuthority:
    """Django's ALLOWED_HOSTS validates the domain but ignores the port."""

    def __init__(self, get_response):
        from django.conf import settings
        self.authority = urlsplit(settings.PUBLIC_ORIGIN).netloc
        self.get_response = get_response

    def __call__(self, request):
        if self.authority and request.get_host().lower() != self.authority:
            raise DisallowedHost("The proxy must preserve the configured HTTPS host and port.")
        return self.get_response(request)


def data_directory(base):
    path = Path(os.environ.get("HIVE_DATA_DIR", base / "var"))
    if not path.is_absolute():
        raise ImproperlyConfigured("Use an absolute, private HIVE_DATA_DIR.")
    return path.resolve()


def require_private(path):
    if path.is_symlink():
        raise ImproperlyConfigured(f"Refusing a symbolic link for {path.name}.")
    if os.name == "posix":
        info = path.stat()
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ImproperlyConfigured(
                f"Only the Spark account may access {path.name}. "
                "Check ownership and use 700 for directories, 600 for files."
            )


def generate_key(directory):
    """Publish a complete file exclusively, even if another setup races us."""
    path = directory / "signing.key"
    with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as temporary:
        temporary.write(secrets.token_urlsafe(55))
    try:
        if os.name == "nt":
            os.rename(temporary.name, path)  # On Windows an existing target is an error.
        else:
            os.link(temporary.name, path)
    except FileExistsError:
        pass
    finally:
        Path(temporary.name).unlink(missing_ok=True)


def signing_key(directory, shared):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    require_private(directory)
    db = directory / "hive.sqlite3"
    if db.exists() or db.is_symlink():
        require_private(db)
    key = os.environ.get("HIVE_SECRET_KEY")
    if key is None:
        path = directory / "signing.key"
        if not path.exists():
            if shared or db.exists():
                raise ImproperlyConfigured(
                    "Missing signing key. Supply the original key or restore a verified snapshot "
                    "into a new directory."
                )
            generate_key(directory)
        require_private(path)
        try:
            key = path.read_text(encoding="ascii").strip()
        except UnicodeError:
            raise ImproperlyConfigured("Invalid signing.key file.") from None
    if len(key) < 50 or len(set(key)) < 5 or key.startswith("django-insecure-"):
        raise ImproperlyConfigured("Use a random Spark signing key of at least 50 characters.")
    return key


def cookie_scope(directory, port, origin):
    # Cookies ignore ports. Keep independent Spark copies from replacing one another.
    scope = f"{directory}\n{port}\n{origin}".encode()
    return ("__Host-" if origin else "") + "spark_" + hashlib.sha256(scope).hexdigest()[:16]
