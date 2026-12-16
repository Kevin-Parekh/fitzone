"""Google OpenID Connect registration for the existing Flask application."""
from urllib.parse import urlsplit

from flask import current_app

DISCOVERY_URL = "https://accounts.google.com/.well-known/openid-configuration"


def init_google(app):
    if not all(app.config[key] for key in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REDIRECT_URI")):
        return
    from authlib.integrations.flask_client import OAuth

    uri = urlsplit(app.config["GOOGLE_REDIRECT_URI"])
    local = uri.hostname in ("localhost", "127.0.0.1", "::1")
    if (uri.scheme != "https" and not (local and uri.scheme == "http")) or (
            not uri.hostname or uri.path != "/auth/google/callback" or uri.query or uri.fragment
            or uri.username or uri.password):
        raise ValueError("GOOGLE_REDIRECT_URI must be the configured FitZone Google callback URL.")
    oauth = OAuth(app)
    app.extensions["fitzone_google"] = oauth.register(
        name="google",
        client_id=app.config["GOOGLE_CLIENT_ID"],
        client_secret=app.config["GOOGLE_CLIENT_SECRET"],
        server_metadata_url=DISCOVERY_URL,
        client_kwargs={"scope": "openid email profile", "code_challenge_method": "S256", "default_timeout": 10},
    )


def google_client():
    return current_app.extensions.get("fitzone_google")
