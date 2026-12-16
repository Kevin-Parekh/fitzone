"""Local payment simulation. No bank calls and no writes to payment records."""
import time
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required

from models import Membership, db
from utils import due_amount

bp = Blueprint("demo_payments", __name__, url_prefix="/payments/demo")
METHODS = {"upi": "UPI", "card": "Debit / credit card", "netbanking": "Netbanking"}
ORDER_LIFETIME = 30 * 60
MAX_ORDERS = 5


def _membership(membership_id):
    membership = db.get_or_404(Membership, membership_id)
    if current_user.role != "admin" and membership.member_id != current_user.id:
        abort(403)
    return membership


def _return_url(membership_id=None):
    if current_user.role == "admin":
        if membership_id:
            membership = _membership(membership_id)
            return url_for("members.detail", user_id=membership.member_id)
        return url_for("payments.new_payment")
    return url_for("member.payments")


def _order(order_id):
    order = session.get("demo_payment_orders", {}).get(order_id)
    if not order:
        abort(404)
    if order["created_by"] != current_user.id:
        abort(403)
    if order.get("membership_id"):
        _membership(order["membership_id"])
    return order


def _checkout_url(order):
    return url_for("demo_payments.checkout", membership_id=order.get("membership_id"))


@bp.route("")
@login_required
def checkout():
    membership_id = request.args.get("membership_id", type=int)
    if "membership_id" in request.args and membership_id is None:
        abort(400)
    # A sample checkout works even before a member has been assigned a plan.
    summary = {"membership_id": None, "plan_name": "Monthly membership (sample)",
               "member_name": current_user.name, "amount_paise": 100000,
               "period": "Sample 1-month plan", "sample": True}
    if membership_id is not None:
        membership = _membership(membership_id)
        balance = due_amount(membership)
        if membership.status == "cancelled" or balance <= 0:
            flash("This membership has no payable balance. You can still try the sample checkout.", "info")
            return redirect(url_for("demo_payments.checkout"))
        summary.update(membership_id=membership.id, plan_name=membership.plan.name,
                       member_name=membership.member.name, amount_paise=int(balance * 100),
                       period=f"{membership.start_date:%d %b %Y} to {membership.end_date:%d %b %Y}",
                       sample=False)

    now = int(time.time())
    orders = {key: value for key, value in session.get("demo_payment_orders", {}).items()
              if value["created_by"] == current_user.id and now - value["created_at"] < ORDER_LIFETIME}
    matching = next(((key, value) for key, value in orders.items()
                     if value["status"] == "pending" and value["membership_id"] == summary["membership_id"]
                     and value["amount_paise"] == summary["amount_paise"]), None)
    if matching:
        order_id, order = matching
    else:
        order_id = uuid.uuid4().hex
        order = dict(summary, created_by=current_user.id, created_at=now, status="pending")
        # Cookie-backed previews remain bounded; financial records are never touched.
        orders = dict(sorted(orders.items(), key=lambda item: item[1]["created_at"])[-(MAX_ORDERS - 1):])
        orders[order_id] = order
    session["demo_payment_orders"] = orders
    return render_template("payments/demo_checkout.html", order=order, order_id=order_id,
                           amount=Decimal(order["amount_paise"]) / 100,
                           back_url=_return_url(order["membership_id"]))


@bp.route("/<order_id>/complete", methods=["POST"])
@login_required
def complete(order_id):
    order = _order(order_id)
    if order["status"] != "pending":
        return redirect(url_for("demo_payments.result", order_id=order_id))
    if time.time() - order["created_at"] >= ORDER_LIFETIME:
        flash("This demo checkout expired. Start a fresh preview below.", "warning")
        return redirect(_checkout_url(order))
    action = request.form.get("action")
    method = request.form.get("payment_method", "")
    outcome = request.form.get("outcome", "success")
    if action not in ("pay", "cancel"):
        abort(400)
    if action == "cancel":
        status = "cancelled"
    else:
        if method not in METHODS or outcome not in ("success", "failed"):
            abort(400)
        if order["membership_id"]:
            membership = _membership(order["membership_id"])
            if membership.status == "cancelled" or int(due_amount(membership) * 100) != order["amount_paise"]:
                flash("The membership balance changed. Please start a fresh demo checkout.", "warning")
                return redirect(_checkout_url(order))
        status = outcome
    updated = dict(order, status=status, method=method if method in METHODS else "upi",
                   completed_at=int(time.time()))
    orders = dict(session["demo_payment_orders"])
    orders[order_id] = updated
    session["demo_payment_orders"] = orders
    return redirect(url_for("demo_payments.result", order_id=order_id))


@bp.route("/<order_id>/result")
@login_required
def result(order_id):
    order = _order(order_id)
    if order["status"] == "pending":
        return redirect(_checkout_url(order))
    return render_template("payments/demo_result.html", order=order,
                           amount=Decimal(order["amount_paise"]) / 100,
                           method=METHODS[order["method"]], reference="DEMO-" + order_id[:12].upper(),
                           completed_at=datetime.fromtimestamp(order["completed_at"],
                                                               timezone(timedelta(hours=5, minutes=30))),
                           retry_url=_checkout_url(order), back_url=_return_url(order["membership_id"]))
