"""Run the CAPTCHA and Google login checks against an isolated database."""
from pathlib import Path
from time import time
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from authlib.integrations.base_client import OAuthError
from flask import g
from sqlalchemy import create_engine

from auth_fixtures import account_fields
from check_fitness import app, db, temporary, User
from models import GoogleIdentity, LoginChallenge
from google_signin import init_google
from db_migrations import allow_members_without_mobile

CALLBACK = "/auth/google/callback"
FINISH = "/auth/google/finish"
GOOGLE_START = "/auth/google"
FITZONE_ORIGIN = "http://127.0.0.1:5001"
REDIRECT_URI = FITZONE_ORIGIN + CALLBACK


class Accounts(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.context = app.app_context()
        self.context.push()
        self.google = Mock()
        self.google.authorize_access_token.return_value = {
            "userinfo": {"sub": self._testMethodName, "email": "example@gmail.com",
                         "email_verified": True, "name": "Google Member"}
        }
        self.login_client = patch("routes.auth.google_client", return_value=self.google)
        self.login_client.start()

    def tearDown(self):
        self.login_client.stop()
        app.extensions.pop("fitzone_google", None)
        db.session.remove()
        self.context.pop()

    def test_wrong_replayed_expired_and_cross_session_codes(self):
        _, fields = account_fields(self.client, "/login")
        image_url = f"/auth/captcha/{fields['captcha_id']}.png"
        self.assertEqual(self.client.get(image_url).data[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(app.test_client().get(image_url).status_code, 404)
        credentials = {"mobile":"9876543210", "password":"member123"}
        wrong = self.client.post("/login", data={**credentials, **fields, "captcha_answer":"WRONG"})
        self.assertIn(b"Enter the new verification code", wrong.data)
        self.assertIn(b"Enter the new verification code", self.client.post("/login", data={**credentials, **fields}).data)
        _, fields = account_fields(self.client, "/login")
        row = db.session.get(LoginChallenge, fields["captcha_id"])
        row.expires_at = 0
        db.session.commit()
        self.assertIn(b"Enter the new verification code", self.client.post("/login", data={**credentials, **fields}).data)
        _, fields = account_fields(self.client, "/login")
        self.assertEqual(self.client.post("/login", data={**credentials, **fields}).location, "/member")

    def test_captcha_enforced_before_mobile_registration(self):
        _, fields = account_fields(self.client, "/register")
        data = dict(name="Mobile Member", mobile="7981123456", password="password123", confirm="password123")
        denied = self.client.post("/register", data={**fields, **data, "captcha_answer":""})
        self.assertIn(b"Enter the new verification code", denied.data)
        self.assertIsNone(User.query.filter_by(mobile=data["mobile"]).first())
        _, fields = account_fields(self.client, "/register")
        self.assertEqual(self.client.post("/register", data={**fields, **data}).location, "/login")
        self.assertEqual(User.query.filter_by(mobile=data["mobile"]).one().status, "pending")

    def test_authlib_real_redirect_state_nonce_and_pkce(self):
        app.config.update(GOOGLE_CLIENT_ID="local-tests.apps.googleusercontent.com",
                          GOOGLE_CLIENT_SECRET="test-only", GOOGLE_REDIRECT_URI=REDIRECT_URI)
        try:
            init_google(app)
            google = app.extensions["fitzone_google"]
            with patch("routes.auth.google_client", return_value=google), patch.object(google, "load_server_metadata",
                return_value={"authorization_endpoint":"https://accounts.google.com/o/oauth2/v2/auth",
                              "token_endpoint":"https://oauth2.googleapis.com/token"}):
                login = self.client.get("/login", base_url=FITZONE_ORIGIN)
                register = self.client.get("/register", base_url=FITZONE_ORIGIN)
                for page in (login, register):
                    self.assertIn(b'href="/auth/google"',page.data)
                    self.assertIn(b'/static/media/google-g.png',page.data)
                canonical = self.client.get(GOOGLE_START, base_url="http://localhost:5001")
                self.assertEqual(canonical.location, FITZONE_ORIGIN + GOOGLE_START)
                before = LoginChallenge.query.count()
                result = self.client.get(GOOGLE_START, base_url=FITZONE_ORIGIN)
                self.assertEqual(result.status_code, 302)
                self.assertEqual(LoginChallenge.query.count(), before)
                params = parse_qs(urlsplit(result.location).query)
                self.assertEqual(urlsplit(result.location).netloc, "accounts.google.com")
                self.assertEqual(params["redirect_uri"], [REDIRECT_URI])
                self.assertEqual(params["code_challenge_method"], ["S256"])
                self.assertTrue(params["state"] and params["nonce"] and params["code_challenge"])
                bad = self.client.get(CALLBACK+"?code=placeholder&state=wrong", base_url=FITZONE_ORIGIN)
                self.assertEqual(bad.location, "/login")
        finally:
            app.config.update(GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET="", GOOGLE_REDIRECT_URI="")

    def test_first_google_sign_in_opens_dashboard_without_member_inputs(self):
        before = LoginChallenge.query.count()
        self.assertEqual(self.client.get(CALLBACK).location, "/member")
        identity = db.session.get(GoogleIdentity, self._testMethodName)
        self.assertEqual(identity.user.status, "active")
        self.assertEqual(identity.user.role, "member")
        self.assertIsNone(identity.user.mobile)
        self.assertEqual(identity.user.email, "example@gmail.com")
        self.assertTrue(identity.user.profile.qr_token)
        self.assertFalse(identity.user.memberships)
        self.assertEqual(LoginChallenge.query.count(), before)
        g.pop("_login_user", None)
        self.assertEqual(self.client.get("/member").status_code, 200)
        self.assertIn(b"example@gmail.com", self.client.get("/member/profile").data)
        self.client.get("/logout")
        g.pop("_login_user", None)
        self.assertEqual(self.client.get(CALLBACK).location, "/member")
        self.assertEqual(GoogleIdentity.query.filter_by(user_id=identity.user_id).count(), 1)

    def test_existing_subject_retains_its_account_status(self):
        user = User.query.filter_by(mobile="9876543210").one()
        db.session.add(GoogleIdentity(subject=self._testMethodName, user=user))
        user.status = "inactive"
        db.session.commit()
        self.assertEqual(self.client.get(CALLBACK).location, "/login")
        user.status = "active"
        db.session.commit()
        self.assertEqual(self.client.get(CALLBACK).location, "/member")
        self.assertEqual(db.session.get(GoogleIdentity, self._testMethodName).user.mobile, "9876543210")

    def test_google_does_not_claim_accounts_with_matching_contact_email(self):
        admin = User.query.filter_by(role="admin").first()
        original_email = admin.email
        admin.email = "example@gmail.com"
        db.session.commit()
        try:
            self.assertEqual(self.client.get(CALLBACK).location, "/member")
            self.assertNotEqual(db.session.get(GoogleIdentity, self._testMethodName).user_id, admin.id)
            self.assertEqual(admin.role, "admin")
        finally:
            admin.email = original_email
            db.session.commit()

    def test_already_verified_session_resumes_without_a_form(self):
        with self.client.session_transaction() as saved:
            saved["google_profile"] = {"subject":self._testMethodName,"name":"Pending Google",
                                       "email":"example@gmail.com","expires":int(time())+60}
        self.assertEqual(self.client.get(FINISH).location, "/member")
        self.assertIsNone(db.session.get(GoogleIdentity,self._testMethodName).user.mobile)
        with self.client.session_transaction() as saved:
            self.assertNotIn("google_profile",saved)

    def test_sqlite_upgrade_preserves_existing_members_and_foreign_keys(self):
        path = Path(temporary.name) / (self._testMethodName+".db")
        engine = create_engine("sqlite:///" + path.as_posix())
        try:
            with engine.begin() as connection:
                connection.exec_driver_sql("CREATE TABLE users (\n id INTEGER PRIMARY KEY,\n mobile TEXT NOT NULL,\n UNIQUE(mobile)\n)")
                connection.exec_driver_sql("CREATE TABLE contacts (owner INTEGER REFERENCES users(id))")
                connection.exec_driver_sql("INSERT INTO users VALUES (1, '9876543210')")
                connection.exec_driver_sql("INSERT INTO contacts VALUES (1)")
            allow_members_without_mobile(engine)
            allow_members_without_mobile(engine)
            with engine.begin() as connection:
                connection.exec_driver_sql("INSERT INTO users VALUES (2, NULL), (3, NULL)")
                self.assertEqual(connection.exec_driver_sql("SELECT mobile FROM users WHERE id=1").scalar(), "9876543210")
                self.assertEqual(connection.exec_driver_sql("SELECT owner FROM contacts").scalar(), 1)
                self.assertFalse(connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall())
                self.assertEqual(connection.exec_driver_sql("PRAGMA foreign_keys").scalar(), 1)
        finally:
            engine.dispose()

    def test_unverified_or_rejected_provider_is_denied(self):
        self.google.authorize_access_token.return_value["userinfo"]["email_verified"] = False
        self.assertEqual(self.client.get(CALLBACK).location, "/login")
        self.google.authorize_access_token.side_effect = OAuthError(description="bad-state")
        self.assertEqual(self.client.get(CALLBACK).location, "/login")
        with self.client.session_transaction() as saved:
            self.assertNotIn("google_profile", saved)


if __name__ == "__main__":
    try:
        result = unittest.main(verbosity=2, exit=False).result
        if not result.wasSuccessful():
            raise SystemExit(1)
    finally:
        with app.app_context():
            db.session.remove()
            db.engine.dispose()
        temporary.cleanup()
