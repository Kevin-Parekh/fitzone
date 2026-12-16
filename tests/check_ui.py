"""Route and asset checks in a temporary database. Never resets the real gym data.

Run: python tests/check_ui.py
Use --capture to save temporary HTML previews under static/ui-check.
"""
import os
import json
import re
import sys
import tempfile
from pathlib import Path
from auth_fixtures import account_fields

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def run():
    with tempfile.TemporaryDirectory(prefix="fitzone-ui-", dir=ROOT) as temporary:
        os.environ["DATABASE_URL"] = "sqlite:///" + (Path(temporary) / "check.db").as_posix()
        from app import app
        from models import Payment, Plan, User, WorkoutPlan, db
        from seed import seed

        app.config.update(TESTING=True, QRCODE_FOLDER=str(Path(temporary) / "qr"))
        with app.app_context():
            # seed() only touches the temporary database configured above.
            assert Path(db.engine.url.database).resolve().is_relative_to(Path(temporary))
            seed()
            member = User.query.filter_by(mobile="9876543210").one()
            member_id = member.id
            other_id = User.query.filter(User.role == "member", User.id != member_id).first().id
            plan_id = Plan.query.first().id
            workout_id = WorkoutPlan.query.first().id
            receipt_no = Payment.query.join(Payment.membership).filter_by(member_id=member_id).first().receipt_no
            other_receipt = Payment.query.join(Payment.membership).filter_by(member_id=other_id).first().receipt_no

        checked = 0
        client = app.test_client()
        captures = []
        capture_dir = ROOT / "static" / "ui-check"
        if "--capture" in sys.argv:
            capture_dir.mkdir(exist_ok=True)

        def page(path, expected=200):
            nonlocal checked
            response = client.get(path, follow_redirects=True)
            assert response.status_code == expected, (path, response.status_code)
            if response.mimetype == "text/html":
                assert b"data-set-theme=\"light\"" in response.data, path
                assert b"data-set-theme=\"dark\"" in response.data, path
                assert b"name=\"viewport\"" in response.data, path
                if "--capture" in sys.argv:
                    name = str(checked) + "-" + re.sub(r"[^a-zA-Z0-9]+", "-", path).strip("-") + ".html"
                    (capture_dir / name).write_bytes(response.data)
                    captures.append({"route": path, "file": "/static/ui-check/" + name})
            checked += 1
            return response

        def token(response):
            return re.search(rb'name="csrf_token" value="([^"]+)"', response.data).group(1).decode()

        def login(mobile, password):
            _, fields = account_fields(client, "/login")
            response = client.post("/login", data={"mobile": mobile, "password": password, **fields},
                                   follow_redirects=True)
            assert response.status_code == 200
            assert b"Logout" in response.data

        for path in ["/", "/login", "/register"]:
            page(path)
        page("/not-a-page", 404)
        _, fields = account_fields(client, "/register")
        invalid = client.post("/register", data=fields)
        assert b"Please enter your name" in invalid.data
        assert client.post("/login", data={"mobile": "9999999999", "password": "bad"}).status_code == 400
        login("9999999999", "admin123")
        for path in ["/admin", "/admin/settings", "/admin/members/", "/admin/members/new",
                     f"/admin/members/{member_id}", f"/admin/members/{member_id}/edit",
                     f"/admin/members/{member_id}/membership", "/admin/payments/new", "/admin/checkin",
                     "/admin/plans/", "/admin/plans/new", f"/admin/plans/{plan_id}/edit",
                     "/admin/workouts/", "/admin/workouts/new", f"/admin/workouts/{workout_id}/edit",
                     f"/admin/workouts/{workout_id}/assign", "/admin/reports/",
                     "/admin/reports/?type=attendance", "/admin/reports/?type=members",
                     "/change-password", f"/receipts/{receipt_no}"]:
            page(path)
        export = client.get("/admin/reports/?export=xlsx")
        assert export.status_code == 200 and export.data[:2] == b"PK"
        page("/logout")
        login("9876543210", "member123")
        for path in ["/member", "/member/attendance", "/member/attendance?year=2026&month=2",
                     "/member/payments", "/member/workout", "/member/profile", "/change-password",
                     f"/receipts/{receipt_no}"]:
            page(path)
        page("/admin", 403)
        page(f"/receipts/{other_receipt}", 403)
        page(f"/qr/{member_id}.png")
        page(f"/qr/{other_id}.png", 403)
        for asset in ["gym-floor.jpg", "strength-training.jpg", "athlete-training.jpg",
                      "functional-training.jpg", "gym-workout.mp4", "favicon.svg"]:
            page("/static/media/" + asset)
        video = client.get("/static/media/gym-workout.mp4", headers={"Range": "bytes=0-1023"})
        assert video.status_code == 206 and len(video.data) == 1024
        assert b"ftyp" in video.data[:32]
        for template in app.jinja_env.list_templates():
            app.jinja_env.get_template(template)
        with app.app_context():
            db.session.remove()
            db.engine.dispose()
        print(f"PASS: {checked} page and asset checks; all templates compile; CSRF, role access, receipts, Excel export and video ranges work.")
        if captures:
            (capture_dir / "pages.json").write_text(json.dumps(captures, indent=2), encoding="utf-8")
            print(json.dumps(captures))


if __name__ == "__main__":
    run()
