"""Demo checkout regression tests; all fixtures use a temporary SQLite database.

Run: python tests/check_demo_payments.py
Use --serve for a temporary demo browser preview on port 5000.
"""
import os
import re
import sys
import tempfile
import time
import unittest
from decimal import Decimal
from pathlib import Path
from auth_fixtures import account_fields

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
temporary = tempfile.TemporaryDirectory(prefix="fitzone-gateway-", dir=ROOT)
os.environ["DATABASE_URL"] = "sqlite:///" + (Path(temporary.name) / "tests.db").as_posix()

from app import app
from models import Membership, Payment, User, db
from seed import seed
from utils import due_amount, paid_total

app.config.update(TESTING=True, QRCODE_FOLDER=str(Path(temporary.name) / "qr"))
with app.app_context():
    assert Path(db.engine.url.database).resolve().is_relative_to(Path(temporary.name))
    seed()


class DemoPaymentsTests(unittest.TestCase):
    def setUp(self):
        self.context = app.app_context()
        self.context.push()
        self.client = app.test_client()
        self.member = User.query.filter_by(mobile="9724345678").one()
        self.membership = next(m for m in self.member.memberships if due_amount(m) > 0)
        self.payment_count = Payment.query.count()
        self.original_due = due_amount(self.membership)
        self.original_paid = paid_total(self.membership)
        self.login()

    def tearDown(self):
        db.session.remove()
        self.context.pop()

    def login(self, mobile="9724345678", password="member123"):
        _, fields = account_fields(self.client, "/login")
        response = self.client.post("/login", data={"mobile": mobile, "password": password, **fields})
        self.assertEqual(response.status_code, 302)

    def token(self, response):
        return re.search(rb'name="csrf_token" value="([^"]+)"', response.data).group(1).decode()

    def checkout(self, membership_id=None):
        path = "/payments/demo"
        if membership_id is not None:
            path += f"?membership_id={membership_id}"
        page = self.client.get(path)
        self.assertEqual(page.status_code, 200)
        order_id = re.search(rb'/payments/demo/([0-9a-f]+)/complete', page.data).group(1).decode()
        return order_id, self.token(page), page

    def complete(self, order_id, token, **changes):
        form = dict(csrf_token=token, action="pay", payment_method="upi", outcome="success")
        form.update(changes)
        return self.client.post(f"/payments/demo/{order_id}/complete", data=form)

    def assert_accounting_unchanged(self):
        db.session.expire_all()
        self.assertEqual(Payment.query.count(), self.payment_count)
        self.assertEqual(due_amount(self.membership), self.original_due)
        self.assertEqual(paid_total(self.membership), self.original_paid)

    def test_sample_works_without_payment_keys_or_membership(self):
        order_id, token, page = self.checkout()
        self.assertIn(b"Monthly membership (sample)", page.data)
        self.assertIn(b"No bank details, PIN or OTP", page.data)
        self.assertNotIn(b'name="card_number"', page.data)
        self.assertEqual(self.complete(order_id, token).status_code, 302)
        self.assert_accounting_unchanged()

    def test_all_payment_methods_complete(self):
        for method in ("upi", "card", "netbanking"):
            order_id, token, _ = self.checkout(self.membership.id)
            response = self.complete(order_id, token, payment_method=method)
            result = self.client.get(response.location)
            self.assertIn(b"Demo payment successful!", result.data)
            self.assertIn(b"This is not a payment receipt", result.data)
            self.assertIn(b"DEMO-", result.data)
        self.assert_accounting_unchanged()

    def test_failure_and_retry(self):
        order_id, token, _ = self.checkout()
        response = self.complete(order_id, token, outcome="failed")
        result = self.client.get(response.location)
        self.assertIn(b"Demo payment failed", result.data)
        self.assertIn(b"Try again", result.data)
        retry_id, _, _ = self.checkout()
        self.assertNotEqual(order_id, retry_id)
        self.assert_accounting_unchanged()

    def test_cancellation(self):
        order_id, token, _ = self.checkout()
        response = self.complete(order_id, token, action="cancel", payment_method="")
        self.assertIn(b"Demo payment cancelled", self.client.get(response.location).data)
        self.assert_accounting_unchanged()

    def test_replay_does_not_change_a_completed_result(self):
        order_id, token, _ = self.checkout(self.membership.id)
        first = self.complete(order_id, token)
        duplicate = self.complete(order_id, token, outcome="failed")
        self.assertEqual(first.location, duplicate.location)
        self.assertIn(b"Demo payment successful!", self.client.get(duplicate.location).data)
        self.assert_accounting_unchanged()

    def test_request_amount_cannot_override_server_balance(self):
        order_id, token, _ = self.checkout(self.membership.id)
        self.complete(order_id, token, amount="0.01", amount_paise="1", membership_id="999999")
        with self.client.session_transaction() as signed_session:
            order = signed_session["demo_payment_orders"][order_id]
            self.assertEqual(order["amount_paise"], int(self.original_due * 100))
            self.assertEqual(order["membership_id"], self.membership.id)
        self.assert_accounting_unchanged()

    def test_csrf_and_invalid_requests(self):
        order_id, token, _ = self.checkout()
        path = f"/payments/demo/{order_id}/complete"
        self.assertEqual(self.client.post(path, data={"action": "pay"}).status_code, 400)
        self.assertEqual(self.client.get(path).status_code, 405)
        self.assertEqual(self.complete(order_id, token, payment_method="wire").status_code, 400)
        self.assertEqual(self.complete(order_id, token, outcome="real_payment").status_code, 400)
        self.assertEqual(self.complete(order_id, token, action="refund").status_code, 400)
        self.assertEqual(self.client.get("/payments/demo?membership_id=invalid").status_code, 400)
        self.assertEqual(self.client.get("/payments/demo?membership_id=999999").status_code, 404)
        self.assert_accounting_unchanged()

    def test_members_cannot_use_another_members_membership(self):
        other = Membership.query.filter(Membership.member_id != self.member.id).first()
        self.assertEqual(self.client.get(f"/payments/demo?membership_id={other.id}").status_code, 403)

    def test_order_is_bound_to_its_creator_across_logins(self):
        order_id, token, _ = self.checkout()
        self.complete(order_id, token)
        self.client.get("/logout")
        self.login("9876543210")
        self.assertEqual(self.client.get(f"/payments/demo/{order_id}/result").status_code, 403)

    def test_admin_can_preview_member_balance(self):
        self.client.get("/logout")
        self.login("9999999999", "admin123")
        order_id, token, page = self.checkout(self.membership.id)
        self.assertIn(self.member.name.encode(), page.data)
        self.assertEqual(self.complete(order_id, token).status_code, 302)
        self.assert_accounting_unchanged()

    def test_expired_and_pending_orders(self):
        order_id, token, _ = self.checkout()
        self.assertEqual(self.client.get(f"/payments/demo/{order_id}/result").status_code, 302)
        with self.client.session_transaction() as signed_session:
            orders = signed_session["demo_payment_orders"]
            orders[order_id]["created_at"] = int(time.time()) - 1801
            signed_session["demo_payment_orders"] = orders
        expired = self.complete(order_id, token)
        self.assertEqual(expired.status_code, 302)
        new_id, _, _ = self.checkout()
        self.assertNotEqual(order_id, new_id)
        self.assertEqual(self.client.get(f"/payments/demo/{order_id}/result").status_code, 404)

    def test_fully_paid_and_cancelled_memberships_use_sample(self):
        original_amount = self.membership.amount
        self.membership.amount = paid_total(self.membership)
        db.session.commit()
        try:
            self.assertEqual(self.client.get(f"/payments/demo?membership_id={self.membership.id}").status_code, 302)
        finally:
            self.membership.amount = original_amount
            db.session.commit()
        original_status = self.membership.status
        self.membership.status = "cancelled"
        db.session.commit()
        try:
            self.assertEqual(self.client.get(f"/payments/demo?membership_id={self.membership.id}").status_code, 302)
        finally:
            self.membership.status = original_status
            db.session.commit()

    def test_balance_change_requires_fresh_checkout(self):
        order_id, token, _ = self.checkout(self.membership.id)
        original_amount = self.membership.amount
        self.membership.amount += Decimal("1.00")
        db.session.commit()
        try:
            response = self.complete(order_id, token)
            self.assertEqual(response.status_code, 302)
            self.assertIn("/payments/demo?membership_id=", response.location)
            with self.client.session_transaction() as signed_session:
                self.assertEqual(signed_session["demo_payment_orders"][order_id]["status"], "pending")
        finally:
            self.membership.amount = original_amount
            db.session.commit()

    def test_orders_are_bounded_and_pending_checkout_is_reused(self):
        first_id, token, _ = self.checkout()
        self.assertEqual(first_id, self.checkout()[0])
        self.complete(first_id, token)
        for _ in range(6):
            order_id, token, _ = self.checkout()
            self.complete(order_id, token)
        with self.client.session_transaction() as signed_session:
            self.assertLessEqual(len(signed_session["demo_payment_orders"]), 5)
        self.assert_accounting_unchanged()

    def test_checkout_requires_login_and_links_are_available(self):
        self.assertIn(b"Try demo checkout", self.client.get("/member/payments").data)
        self.client.get("/logout")
        self.assertEqual(self.client.get("/payments/demo").status_code, 302)
        self.assertEqual(self.client.get("/payments/demo/unknown/result").status_code, 302)


if __name__ == "__main__":
    try:
        if "--serve" in sys.argv:
            app.config["TESTING"] = False
            app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False)
        else:
            result = unittest.main(verbosity=2, exit=False).result
            if not result.wasSuccessful():
                raise SystemExit(1)
    finally:
        with app.app_context():
            db.session.remove()
            db.engine.dispose()
        temporary.cleanup()
