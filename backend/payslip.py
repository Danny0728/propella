from fpdf import FPDF


def _text(value) -> str:
    """The built-in PDF fonts only cover Latin-1; other characters print as '?'."""
    return str(value).encode("latin-1", "replace").decode("latin-1")


def render_payslip(record: dict, app_name: str) -> bytes:
    pdf = FPDF()
    pdf.add_page()

    def line(text, size=10, style="", height=8, align="L"):
        pdf.set_font("Helvetica", style, size)
        pdf.cell(0, height, _text(text), align=align, new_x="LMARGIN", new_y="NEXT")

    line(app_name, 20, "B", 15, "C")
    line("Salary Slip", align="C")
    pdf.ln(5)
    line(f"Name: {record.get('user_name', '')}")
    line(f"Period: {record['year']}-{record['month']:02d}")
    line(f"Attendance: {record.get('attendance_days', 0)} days")
    line(f"Generated: {record.get('updated_at', '')[:10]}")
    pdf.ln(5)

    rate = record.get("usd_to_inr_rate", 0)
    rows = [
        (f"Meetings ({record.get('meeting_count', 0)} of {record.get('target_meetings', 0)} target)",
         record.get("meeting_payout", 0)),
        ("Bonus above target", record.get("bonus", 0)),
        (f"Commission, {record.get('deal_count', 0)} deals (USD {record.get('commission_usd', 0):,.2f} x {rate})",
         record.get("commission", 0)),
        (f"Incentives (USD {record.get('incentives_usd', 0):,.2f} x {rate})", record.get("incentives", 0)),
        ("TOTAL", record.get("total", 0)),
    ]
    for label, value in rows:
        pdf.set_font("Helvetica", "B" if label == "TOTAL" else "", 10)
        pdf.cell(125, 9, _text(label), border=1)
        pdf.cell(65, 9, f"Rs. {value:,.2f}", border=1, align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(8)
    line("This is a system-generated document.", 8, "I", align="C")
    return bytes(pdf.output())
