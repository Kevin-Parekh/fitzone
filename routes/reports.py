from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO

from flask import Blueprint, render_template, request, send_file
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from decorators import admin_required
from models import Attendance, Payment
from utils import member_rows, parse_date

bp = Blueprint("reports", __name__, url_prefix="/admin/reports")

STATE_LABEL = {"active": "Active", "expiring": "Expiring soon", "expired": "Expired", "none": "No plan",
               "pending": "Pending", "inactive": "Inactive"}


def _revenue(d_from, d_to):
    rows = (Payment.query.filter(Payment.is_void.is_(False), Payment.paid_on >= d_from, Payment.paid_on <= d_to)
            .order_by(Payment.paid_on, Payment.id).all())
    data = [[p.paid_on.strftime("%d %b %Y"), p.receipt_no, p.membership.member.name, p.membership.plan.name,
             p.method.upper(), p.reference or "", float(p.amount)] for p in rows]
    head = ["Date", "Receipt", "Member", "Plan", "Method", "Reference", "Amount"]
    return head, data, ("Total revenue", float(sum((p.amount for p in rows), Decimal("0"))))


def _attendance(d_from, d_to):
    rows = (Attendance.query.filter(Attendance.date >= d_from, Attendance.date <= d_to)
            .order_by(Attendance.date, Attendance.id).all())
    data = [[a.date.strftime("%d %b %Y"), a.member.name, a.member.mobile, a.check_in_time or "", a.method.upper()]
            for a in rows]
    head = ["Date", "Member", "Mobile", "Time", "Method"]
    return head, data, ("Total check-ins", len(rows))


def _members():
    head = ["Name", "Mobile", "Plan", "Start", "End", "Days left", "Status", "Due"]
    data = []
    for r in member_rows():
        m = r["membership"]
        data.append([r["user"].name, r["user"].mobile, m.plan.name if m else "-",
                     m.start_date.strftime("%d %b %Y") if m else "-",
                     m.end_date.strftime("%d %b %Y") if m else "-",
                     r["days_left"] if r["days_left"] is not None else "-",
                     STATE_LABEL.get(r["status"], r["status"]), float(r["due"])])
    return head, data, ("Total members", len(data))


def _build(kind, d_from, d_to):
    if kind == "attendance":
        return _attendance(d_from, d_to)
    if kind == "members":
        return _members()
    return _revenue(d_from, d_to)


@bp.route("/")
@admin_required
def reports():
    t = date.today()
    kind = request.args.get("type", "revenue")
    if kind not in ("revenue", "attendance", "members"):
        kind = "revenue"
    d_from = parse_date(request.args.get("from"), t.replace(day=1))
    d_to = parse_date(request.args.get("to"), t)
    head, data, total = _build(kind, d_from, d_to)

    if request.args.get("export") == "xlsx":
        wb = Workbook()
        ws = wb.active
        ws.title = kind.title()
        ws.append([f"FitZone {kind.title()} Report"])
        ws["A1"].font = Font(bold=True, size=14)
        if kind != "members":
            ws.append([f"From {d_from:%d %b %Y} to {d_to:%d %b %Y}"])
        ws.append([])
        ws.append(head)
        for c in ws[ws.max_row]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="111827")
        for row in data:
            ws.append(row)
        ws.append([])
        ws.append([total[0], total[1]])
        for c in ws[ws.max_row]:
            c.font = Font(bold=True)
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = 20
        buf = BytesIO()
        wb.save(buf)
        buf.seek(0)
        return send_file(buf, as_attachment=True, download_name=f"fitzone_{kind}_report.xlsx",
                         mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    return render_template("admin/reports.html", kind=kind, d_from=d_from, d_to=d_to,
                           head=head, data=data, total=total)
