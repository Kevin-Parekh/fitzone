"""Exercise the same loopback server that the APK creates, using an isolated database."""
from http.cookiejar import CookieJar
from io import BytesIO
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPCookieProcessor, HTTPRedirectHandler, Request
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP = """
import sys
sys.path.insert(0, sys.argv[1])
sys.path.insert(0, sys.argv[2])
import fitzone_device
print(fitzone_device.start(sys.argv[3]), flush=True)
print(fitzone_device.cookie().split(';')[0], flush=True)
sys.stdin.read()
"""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class AndroidBackend(unittest.TestCase):
    def start(self, directory):
        self.server = subprocess.Popen(
            [sys.executable, "-c", BOOTSTRAP, str(ROOT),
             str(ROOT / "android/app/src/main/python"), directory],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
        )
        self.origin = self.server.stdout.readline().strip()
        self.token = self.server.stdout.readline().strip()
        self.assertRegex(self.origin, r"^http://127\.0\.0\.1:\d+$")
        self.jar = CookieJar()
        self.client = build_opener(NoRedirect(), HTTPCookieProcessor(self.jar))

    def stop(self):
        self.server.communicate(input="", timeout=10)

    def read(self, path, *, form=None, private=True, headers=None):
        request = Request(self.origin + path, data=urlencode(form).encode() if form else None,
                          headers=headers or {})
        if private:
            session = next((item.value for item in self.jar if item.name == "fitzone_session"), None)
            cookie = self.token + ("; fitzone_session=" + session if session else "")
            request.add_unredirected_header("Cookie", cookie)
        try:
            return self.client.open(request, timeout=10)
        except HTTPError as response:
            return response

    def csrf(self, path):
        with self.read(path) as response:
            self.assertEqual(response.code, 200)
            return re.search(rb'name="csrf_token" value="([^"]+)"', response.read())[1].decode()

    def test_setup_login_reports_and_persistence(self):
        with TemporaryDirectory() as directory:
            self.start(directory)
            try:
                self.assertEqual(self.read("/device/launch", private=False).code, 404)
                self.assertEqual(self.read("/device/launch", headers={"Host": "wrong.test"}).code, 404)
                self.assertEqual(self.read("/device/launch").headers["Location"], "/device/setup")
                disabled_google = self.read("/device/setup").read()
                self.assertNotIn(b"https://cdn.", disabled_google)
                csrf = self.csrf("/device/setup")
                setup = self.read("/device/setup", form={
                    "csrf_token": csrf, "name": "Phone Admin", "gym_name": "Phone Gym",
                    "mobile": "9988776655", "password": "PhonePass123", "confirm": "PhonePass123",
                })
                self.assertEqual(setup.headers["Location"], "/admin", setup.read())
                self.assertEqual(self.read("/admin").code, 200)
                with self.read("/device/backup") as response:
                    self.assertEqual(response.headers.get_content_type(), "application/zip")
                    with ZipFile(BytesIO(response.read())) as archive:
                        self.assertTrue(archive.read("fitzone.db").startswith(b"SQLite format 3"))
                self.assertEqual(self.read("/logout").code, 302)
                self.assertNotEqual(self.read("/device/backup").code, 200)
                original_port = self.origin
            finally:
                self.stop()
            self.start(directory)
            try:
                self.assertEqual(self.origin, original_port)
                self.assertEqual(self.read("/device/launch").headers["Location"], "/login")
                login = self.read("/login", form={"csrf_token": self.csrf("/login"),
                                                  "mobile": "9988776655", "password": "PhonePass123"})
                self.assertEqual(login.headers["Location"], "/admin", login.read())
                self.assertIn(b"Phone Gym", self.read("/admin/settings").read())
            finally:
                self.stop()


if __name__ == "__main__":
    unittest.main()
