"""Start the existing FitZone WSGI application inside the Android process."""
from hmac import compare_digest
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from secrets import token_urlsafe
from threading import Thread

from waitress import create_server

from fitzone_app import create_app

_server = None
_token = token_urlsafe(32)
_origin = None


def cookie():
    return f"fitzone_device={_token}; Path=/; HttpOnly; SameSite=Strict"


def device_only(app, environ, start_response):
    cookies = SimpleCookie()
    try:
        cookies.load(environ.get("HTTP_COOKIE", ""))
    except CookieError:
        cookies.clear()
    candidate = cookies.get("fitzone_device")
    if (environ.get("HTTP_HOST") != _origin.removeprefix("http://")
            or candidate is None
            or not compare_digest(candidate.value.encode(), _token.encode())):
        start_response("404 Not Found", [("Content-Type", "text/plain"), ("Cache-Control", "no-store")])
        return [b"FitZone is accessible through the Android app."]
    return app(environ, start_response)


def start(directory):
    global _origin, _server
    if _server is not None:
        return _origin
    data = Path(directory).resolve()
    app = create_app(str(data), {
        "DEVICE_MODE": True,
        "SECRET_KEY": None,
        "GOOGLE_CLIENT_ID": "",
        "GOOGLE_CLIENT_SECRET": "",
        "GOOGLE_REDIRECT_URI": "",
        "SQLALCHEMY_DATABASE_URI": "sqlite:///fitzone.db",
        "UPLOAD_FOLDER": str(data / "members"),
        "QRCODE_FOLDER": str(data / "qrcodes"),
        "SESSION_COOKIE_NAME": "fitzone_session",
        "SESSION_COOKIE_SAMESITE": "Strict",
    })

    @app.after_request
    def local_resources(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
            "media-src 'self' blob:; worker-src 'self' blob:; "
            "object-src 'none'; frame-src 'none'; frame-ancestors 'none'; "
            "form-action 'self'; base-uri 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if response.mimetype == "text/html":
            response.headers["Cache-Control"] = "no-store"
        return response

    port_file = data / ".device-port"
    try:
        port = int(port_file.read_text(encoding="ascii"))
    except (OSError, ValueError):
        port = 0

    def application(environ, start_response):
        return device_only(app, environ, start_response)

    for candidate in (port, 0) if port else (0,):
        try:
            server = create_server(application, host="127.0.0.1", port=candidate, threads=4,
                                   channel_timeout=30, ident="FitZone")
            break
        except OSError:
            if candidate == 0:
                raise
    _origin = f"http://127.0.0.1:{server.effective_port}"
    port_file.write_text(str(server.effective_port), encoding="ascii")
    _server = server
    Thread(target=server.run, name="fitzone-http", daemon=True).start()
    return _origin
