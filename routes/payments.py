from datetime import date

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from decorators import admin_required
from models import Membership, Payment, db
from utils import due_amount, next_receipt_no, parse_date, to_decimal

bp = Blueprint("payments", __name__)


@bp.route("/admin/payments/new", methods=["GET", "POST"])
@admin_required
def new_payment():
    t = date.today()
    options = [(m, due_amount(m)) for m in Membership.query.filter(Membership.status != "cancelled").all()]
    options = sorted([o for o in options if o[1] > 0], key=lambda o: (o[0].member.name, o[0].start_date))
    errors = {}
    v = {"membership_id": request.args.get("membership_id", ""), "method": "cash", "paid_on": t.isoformat()}
    if request.method == "POST":
        f = request.form
        v = f
        m = db.session.get(Membership, f.get("membership_id", type=int)) if f.get("membership_id") else None
        amount = to_decimal(f.get("amount", ""))
        paid_on = parse_date(f.get("paid_on"))
        if m is None or m.status == "cancelled":
            errors["membership_id"] = "Choose a membership."
        if amount is None or amount <= 0:
            errors["amount"] = "Enter an amount greater than 0."
        elif m is not None and amount > due_amount(m):                      # BR06
            errors["amount"] = f"Cannot pay more than the due amount (\u20b9{due_amount(m):,.2f})."
        if f.get("method") not in ("cash", "upi"):
            errors["method"] = "Choose cash or UPI."
        if paid_on is None or paid_on > t:
            errors["paid_on"] = "Enter a valid date (not in the future)."
        if not errors:
            p = Payment(receipt_no=next_receipt_no(paid_on), membership_id=m.id, amount=amount,
                        method=f["method"], reference=f.get("reference", "").strip() or None, paid_on=paid_on)
            db.session.add(p)
            db.session.commit()
            flash("Payment recorded.", "success")
            return redirect(url_for("payments.receipt", receipt_no=p.receipt_no))
    return render_template("admin/payment_form.html", options=options, errors=errors, v=v)


@bp.route("/admin/payments/<int:payment_id>/void", methods=["POST"])
@admin_required
def void_payment(payment_id):
    p = db.get_or_404(Payment, payment_id)
    reason = request.form.get("void_reason", "").strip()
    if p.is_void:
        flash("This payment is already void.", "warning")
    elif not reason:
        flash("Please type a reason to void a payment.", "danger")
    else:
        p.is_void, p.void_reason = True, reason
        db.session.commit()
        flash(f"Receipt {p.receipt_no} voided.", "success")
    return redirect(url_for("members.detail", user_id=p.membership.member_id))


@bp.route("/receipts/<receipt_no>")
@login_required
def receipt(receipt_no):
    p = Payment.query.filter_by(receipt_no=receipt_no).first_or_404()
    m = p.membership
    if current_user.role != "admin" and m.member_id != current_user.id:      # BR09
        abort(403)
    return render_template("receipt.html", p=p, m=m, member=m.member, balance=due_amount(m))
