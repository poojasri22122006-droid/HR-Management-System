"""Payslip PDF generation (reportlab). Pure-Python, no system libraries."""
from io import BytesIO

from django.conf import settings
from django.http import FileResponse
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

CUR = settings.CURRENCY_SYMBOL
# The base PDF fonts (Helvetica) have no rupee glyph, so a non-ASCII symbol such
# as "₹" renders as a blank box. Fall back to the portable "Rs" prefix for PDFs.
PDF_CUR = "Rs " if any(ord(ch) > 127 for ch in CUR) else CUR
INK = colors.HexColor("#141a2e")
MUTED = colors.HexColor("#656d82")
BRAND = colors.HexColor("#4f46e5")
LINE = colors.HexColor("#e6e8f0")


def _money(v):
    return f"{PDF_CUR}{v:,.2f}"


def render_payslip(payroll):
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    emp = payroll.employee
    x = 20 * mm
    y = h - 24 * mm

    c.setFillColor(BRAND)
    c.roundRect(x, y - 2 * mm, 11 * mm, 11 * mm, 3, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 15)
    c.drawCentredString(x + 5.5 * mm, y + 1.2 * mm, "P")
    c.setFillColor(INK)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(x + 15 * mm, y + 3 * mm, "PeopleHub HR Suite")
    c.setFillColor(MUTED)
    c.setFont("Helvetica", 10)
    c.drawString(x + 15 * mm, y - 1.5 * mm, "Payslip")
    c.setFillColor(INK)
    c.setFont("Helvetica-Bold", 12)
    c.drawRightString(w - 20 * mm, y + 3 * mm, payroll.month.strftime("%B %Y"))
    c.setFillColor(colors.HexColor("#0f7a53") if payroll.paid else colors.HexColor("#9a6400"))
    c.setFont("Helvetica-Bold", 9)
    c.drawRightString(w - 20 * mm, y - 1.5 * mm, "PAID" if payroll.paid else "UNPAID")

    y -= 14 * mm
    c.setStrokeColor(LINE)
    c.line(x, y, w - 20 * mm, y)
    y -= 9 * mm

    c.setFillColor(MUTED); c.setFont("Helvetica", 8)
    c.drawString(x, y, "EMPLOYEE")
    c.drawString(x + 90 * mm, y, "DETAILS")
    y -= 5 * mm
    c.setFillColor(INK); c.setFont("Helvetica-Bold", 11)
    c.drawString(x, y, emp.full_name)
    c.setFont("Helvetica", 9); c.setFillColor(MUTED)
    c.drawString(x + 90 * mm, y, f"ID: {emp.employee_id}")
    y -= 5 * mm
    c.setFont("Helvetica", 9); c.setFillColor(MUTED)
    c.drawString(x, y, f"{emp.designation} · {emp.department.name}")
    c.drawString(x + 90 * mm, y, f"Department: {emp.department.name}")

    y -= 12 * mm
    earnings = [("Basic salary", payroll.basic_salary), ("Allowances", payroll.allowances)]
    deductions = [("Deductions", payroll.deductions)] if payroll.deductions else []
    for line in payroll.lines.all():
        (earnings if line.kind == "earning" else deductions).append((line.name, line.amount))
    statutory = getattr(payroll, "statutory", None)
    employer_rows = []
    if statutory:
        if statutory.pf_employee:
            deductions.append(("Provident Fund (employee)", statutory.pf_employee))
        if statutory.esi_applicable:
            deductions.append(("ESI (employee)", statutory.esi_employee))
        if statutory.professional_tax:
            deductions.append(("Professional tax", statutory.professional_tax))
        if statutory.tds:
            deductions.append((f"TDS (income tax · {statutory.regime} regime)", statutory.tds))
        if statutory.pf_employer_epf or statutory.pf_employer_eps:
            employer_rows += [("Provident Fund — EPF", statutory.pf_employer_epf),
                              ("Pension — EPS", statutory.pf_employer_eps)]
        if statutory.esi_applicable:
            employer_rows.append(("ESI (employer)", statutory.esi_employer))

    def section(title, rows, start_y):
        c.setFillColor(INK); c.setFont("Helvetica-Bold", 10)
        c.drawString(x, start_y, title)
        c.drawRightString(w - 20 * mm, start_y, "Amount")
        yy = start_y - 3 * mm
        c.setStrokeColor(LINE); c.line(x, yy, w - 20 * mm, yy)
        yy -= 6 * mm
        c.setFont("Helvetica", 10)
        for label, amount in rows:
            c.setFillColor(INK); c.drawString(x, yy, label)
            c.drawRightString(w - 20 * mm, yy, _money(amount))
            yy -= 6 * mm
        return yy

    y = section("EARNINGS", earnings, y)
    y -= 2 * mm
    c.setFont("Helvetica-Bold", 10); c.setFillColor(INK)
    c.drawString(x, y, "Gross earnings")
    c.drawRightString(w - 20 * mm, y, _money(payroll.gross_salary))
    y -= 12 * mm
    y = section("DEDUCTIONS", deductions or [("None", 0)], y)
    y -= 2 * mm
    c.setFont("Helvetica-Bold", 10)
    c.drawString(x, y, "Total deductions")
    c.drawRightString(w - 20 * mm, y, _money(payroll.total_deductions))

    y -= 14 * mm
    c.setFillColor(BRAND)
    c.roundRect(x, y - 4 * mm, w - 40 * mm, 12 * mm, 4, fill=1, stroke=0)
    c.setFillColor(colors.white); c.setFont("Helvetica-Bold", 12)
    c.drawString(x + 5 * mm, y, "NET PAY")
    c.drawRightString(w - 25 * mm, y, _money(payroll.net_salary))

    if employer_rows:
        y -= 16 * mm
        y = section("EMPLOYER CONTRIBUTIONS", employer_rows, y)
        y -= 2 * mm
        c.setFont("Helvetica-Bold", 10); c.setFillColor(INK)
        c.drawString(x, y, "Cost to company (month)")
        c.drawRightString(w - 20 * mm, y, _money(statutory.ctc_month))

    c.setFillColor(MUTED); c.setFont("Helvetica", 8)
    note = ("Statutory figures (PF, ESI, professional tax, TDS) computed for India per FY 2025-26 rules. "
            "TDS is an s.192 estimate; reconcile at year end." if statutory
            else "This is a system-generated payslip.")
    c.drawString(x, 18 * mm, note)
    c.showPage(); c.save()
    buf.seek(0)
    return FileResponse(buf, as_attachment=True,
                        filename=f"payslip-{emp.employee_id}-{payroll.month:%Y-%m}.pdf")


def _header(c, w, y, title, subtitle):
    """Shared branded header; returns the y below it."""
    x = 20 * mm
    c.setFillColor(BRAND)
    c.roundRect(x, y - 2 * mm, 11 * mm, 11 * mm, 3, fill=1, stroke=0)
    c.setFillColor(colors.white); c.setFont("Helvetica-Bold", 15)
    c.drawCentredString(x + 5.5 * mm, y + 1.2 * mm, "P")
    c.setFillColor(INK); c.setFont("Helvetica-Bold", 16)
    c.drawString(x + 15 * mm, y + 3 * mm, "PeopleHub HR Suite")
    c.setFillColor(MUTED); c.setFont("Helvetica", 10)
    c.drawString(x + 15 * mm, y - 1.5 * mm, title)
    c.setFillColor(MUTED); c.setFont("Helvetica", 9)
    c.drawRightString(w - 20 * mm, y + 1 * mm, subtitle)
    y -= 12 * mm
    c.setStrokeColor(LINE); c.line(x, y, w - 20 * mm, y)
    return y - 10 * mm


def _kv(c, x, y, label, value, w, bold=False):
    c.setFont("Helvetica", 9); c.setFillColor(MUTED)
    c.drawString(x, y, label)
    c.setFont("Helvetica-Bold" if bold else "Helvetica", 10); c.setFillColor(INK)
    c.drawRightString(w - 20 * mm, y, value)
    return y - 6.5 * mm


def render_form16(data):
    """Form 16 (Part B) annual TDS certificate for one employee and FY."""
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    x = 20 * mm
    emp, profile, comp = data["employee"], data["profile"], data["computation"]
    y = _header(c, w, h - 24 * mm, "Form 16 · Part B (TDS certificate)",
                f"FY {data['fy_label']} · AY {data['assessment_year']}")

    c.setFont("Helvetica-Bold", 13); c.setFillColor(INK)
    c.drawString(x, y, "Certificate under section 203 of the Income-tax Act, 1961")
    y -= 10 * mm

    # Employee / employer identification
    col2 = x + 95 * mm
    c.setFont("Helvetica-Bold", 10); c.setFillColor(INK)
    c.drawString(x, y, "Employee"); c.drawString(col2, y, "Deductor")
    y -= 7 * mm
    rows = [
        (f"Name: {emp.full_name}", f"Name: {emp.organization.name}"),
        (f"Designation: {emp.designation}", f"Department: {emp.department.name}"),
        (f"PAN: {profile.pan or '—'}", f"Tax regime: {profile.get_tax_regime_display()}"),
        (f"UAN: {profile.uan or '—'}", f"PT state: {profile.pt_state or '—'}"),
    ]
    c.setFont("Helvetica", 9); c.setFillColor(INK)
    for left, right in rows:
        c.drawString(x, y, left); c.drawString(col2, y, right); y -= 6 * mm
    y -= 4 * mm

    # Part B computation
    c.setFillColor(INK); c.setFont("Helvetica-Bold", 10)
    c.drawString(x, y, "PART B — COMPUTATION OF TAX"); y -= 3 * mm
    c.setStrokeColor(LINE); c.line(x, y, w - 20 * mm, y); y -= 8 * mm
    y = _kv(c, x, y, "1. Gross salary", _money(comp["gross"]), w, bold=True)
    y = _kv(c, x, y, "2. Standard deduction u/s 16(ia)", f"({_money(comp['standard_deduction'])})", w)
    if comp["professional_tax"]:
        y = _kv(c, x, y, "3. Tax on employment u/s 16(iii)", f"({_money(comp['professional_tax'])})", w)
    if comp["chapter_80c"]:
        y = _kv(c, x, y, "4. Deduction u/s 80C (incl. employee PF)", f"({_money(comp['chapter_80c'])})", w)
    if comp["other_deductions"]:
        y = _kv(c, x, y, "5. Other Chapter VI-A deductions", f"({_money(comp['other_deductions'])})", w)
    y -= 1 * mm
    y = _kv(c, x, y, "Total taxable income", _money(comp["taxable_income"]), w, bold=True)
    y = _kv(c, x, y, "Tax on total income", _money(comp["tax_before_rebate"]), w)
    if comp["rebate"]:
        y = _kv(c, x, y, "Less: rebate u/s 87A", f"({_money(comp['rebate'])})", w)
    y = _kv(c, x, y, "Add: health & education cess (4%)", _money(comp["cess"]), w)
    y -= 2 * mm

    # Tax payable / deducted highlight
    c.setFillColor(BRAND)
    c.roundRect(x, y - 5 * mm, w - 40 * mm, 11 * mm, 4, fill=1, stroke=0)
    c.setFillColor(colors.white); c.setFont("Helvetica-Bold", 11)
    c.drawString(x + 5 * mm, y, "Total tax liability")
    c.drawRightString(w - 25 * mm, y, _money(comp["total_tax"]))
    y -= 16 * mm

    y = _kv(c, x, y, "TDS deducted & deposited during the year", _money(data["tds_deducted"]), w, bold=True)
    bal = data["balance_payable"]
    label = "Balance tax payable" if bal >= 0 else "Refund due"
    y = _kv(c, x, y, label, _money(abs(bal)), w, bold=True)
    y -= 4 * mm

    # Quarterly TDS summary (Part A style)
    c.setFillColor(INK); c.setFont("Helvetica-Bold", 10)
    c.drawString(x, y, "Quarterly summary of TDS deposited"); y -= 8 * mm
    qx = x
    cell = (w - 40 * mm) / 4
    for q in ("Q1", "Q2", "Q3", "Q4"):
        c.setStrokeColor(LINE); c.rect(qx, y - 10 * mm, cell, 14 * mm)
        c.setFillColor(MUTED); c.setFont("Helvetica", 8)
        c.drawCentredString(qx + cell / 2, y + 1 * mm, q)
        c.setFillColor(INK); c.setFont("Helvetica-Bold", 9)
        c.drawCentredString(qx + cell / 2, y - 6 * mm, _money(data["quarters"][q]))
        qx += cell
    y -= 20 * mm

    c.setFillColor(MUTED); c.setFont("Helvetica", 8)
    c.drawString(x, 20 * mm, "Computed for India per FY 2025-26 rules. Part A (TRACES) carries the challan-wise")
    c.drawString(x, 16 * mm, "deposit detail; TDS is an s.192 estimate to be reconciled with investment proofs at year end.")
    c.showPage(); c.save()
    buf.seek(0)
    return FileResponse(buf, as_attachment=True,
                        filename=f"form16-{emp.employee_id}-{data['fy_label']}.pdf")


def render_challan_summary(organization, data):
    """One-page statutory challan summary for a month (PF/ESI/PT/TDS)."""
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    x = 20 * mm
    y = _header(c, w, h - 24 * mm, "Statutory challan summary",
                f"{data['month']:%B %Y} · {organization.name}")

    def block(title, lines, start_y):
        c.setFillColor(INK); c.setFont("Helvetica-Bold", 11)
        c.drawString(x, start_y, title); start_y -= 3 * mm
        c.setStrokeColor(LINE); c.line(x, start_y, w - 20 * mm, start_y); start_y -= 8 * mm
        for label, value, *bold in lines:
            start_y = _kv(c, x, start_y, label, value, w, bold=bool(bold and bold[0]))
        return start_y - 6 * mm

    pf = data["pf"]
    y = block("Provident Fund — EPFO ECR challan", [
        ("A/c 1 — EPF (EE 12% + ER 3.67%)", _money(pf["ac1"])),
        ("A/c 10 — EPS (8.33%)", _money(pf["ac10"])),
        ("A/c 2 — Administration (0.5%)", _money(pf["ac2"])),
        ("A/c 21 — EDLI (0.5%)", _money(pf["ac21"])),
        ("Total PF challan", _money(pf["total"]), True),
    ], y)

    esi = data["esi"]
    y = block("Employees' State Insurance — ESIC challan", [
        ("Employee contribution (0.75%)", _money(esi["employee"])),
        ("Employer contribution (3.25%)", _money(esi["employer"])),
        ("Total ESI challan", _money(esi["total"]), True),
    ], y)

    pt = data["pt"]
    pt_lines = [(f"Professional tax — {state}", _money(amt))
                for state, amt in sorted(pt["by_state"].items())] or [("No professional tax", _money(0))]
    pt_lines.append(("Total professional tax", _money(pt["total"]), True))
    y = block("Professional tax — state remittance", pt_lines, y)

    y = block("TDS — income tax (ITNS 281)", [
        ("Tax deducted at source (s.192)", _money(data["tds"]["total"]), True),
    ], y)

    c.setFillColor(MUTED); c.setFont("Helvetica", 8)
    c.drawString(x, 18 * mm, f"Based on {data['employees']} finalized payslip(s) for the month. "
                 "Figures follow India FY 2025-26 rules; verify against the latest notifications before remitting.")
    c.showPage(); c.save()
    buf.seek(0)
    return FileResponse(buf, as_attachment=True,
                        filename=f"challans-{organization.slug}-{data['month']:%Y-%m}.pdf")
