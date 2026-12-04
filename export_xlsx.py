"""
Excel export of the source org's subscriptions and where they've been
allocated.

Sheet "Allocations": one row per unexpired subscription (including ones
with nothing left, Avail 0, since those are usually the most allocated),
with the main table's columns, then one column per org showing how many
units of that subscription have been moved there. The config's destination
orgs come first, in config order, then any other org that has received
moves (named when the API token can read it, otherwise by ID).

Sheet "Moves": every unexpired move out, one row each.
Sheet "About": what the workbook was made from, and when.

Only unexpired moves are counted, the same ones the main page lists as
returnable.
"""

import io
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HEADER_FILL = PatternFill("solid", fgColor="0A6CBD")
HEADER_FONT = Font(bold=True, color="FFFFFF")
ORG_FILL = PatternFill("solid", fgColor="DCEBF8")
TOTAL_FONT = Font(bold=True)
DATE_FMT = "yyyy-mm-dd"


def _date(ts):
    return datetime.fromtimestamp(ts) if ts else None


def collect_subscriptions(licenses_data: dict, now: float = None) -> list:
    """Unexpired subscriptions, Avail 0 included (unlike the main page)."""
    now = datetime.now().timestamp() if now is None else now
    moved_out = {}
    for a in licenses_data.get("amendments", []):
        if a.get("quantity", 0) < 0:
            moved_out[a.get("subscription_id")] = moved_out.get(a.get("subscription_id"), 0) + a["quantity"]
    rows = []
    for lic in licenses_data.get("licenses", []):
        sub_id = lic.get("subscription_id")
        start, end = lic.get("start_time", 0), lic.get("end_time", 0)
        if not sub_id or end < now:
            continue
        quantity = lic.get("quantity", 0)
        remaining = lic.get("remaining_quantity")
        if remaining is None:
            remaining = quantity + moved_out.get(sub_id, 0)
        rows.append({
            "subscription_id": sub_id,
            "type": lic.get("type", "unknown"),
            "quantity": quantity,
            "remaining": remaining,
            "start_time": start,
            "end_time": end,
            "status": "Active" if start <= now else "Not Started",
        })
    rows.sort(key=lambda r: r["subscription_id"])
    return rows


def org_columns(dest_org_ids, amendments, names) -> list:
    """[(org_id, header)]: configured destinations first, then other orgs
    that have received moves."""
    order = list(dict.fromkeys(dest_org_ids))
    others = sorted({a["dst_org_id"] for a in amendments} - set(order),
                    key=lambda o: ((names.get(o) or "~").lower(), o))
    return [(o, names.get(o) or f"Unknown org {o}") for o in order + others]


def allocation_matrix(amendments) -> dict:
    """{(subscription_id, org_id): units moved there} (positive numbers)."""
    alloc = {}
    for a in amendments:
        key = (a["subscription_id"], a["dst_org_id"])
        alloc[key] = alloc.get(key, 0) - a["quantity"]
    return alloc


def _header(ws, headers):
    ws.append(headers)
    for cell in ws[1]:
        cell.fill, cell.font = HEADER_FILL, HEADER_FONT
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}1"


def _widths(ws, widths):
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w


def build_workbook(*, config_name, source_org_id, source_name, base_url, dest_org_ids,
                   licenses_data, amendments, names, user, now=None) -> bytes:
    """`amendments` are core.collect_returnable_amendments() rows."""
    subs = collect_subscriptions(licenses_data, now)
    orgs = org_columns(dest_org_ids, amendments, names)
    alloc = allocation_matrix(amendments)
    wb = Workbook()

    # -- Allocations --------------------------------------------------------
    ws = wb.active
    ws.title = "Allocations"
    fixed = ["Subscription ID", "Sub type", "Total", "Avail", "Start", "End", "Status", "Moved out (all orgs)"]
    _header(ws, fixed + [h for _, h in orgs])
    for c in range(len(fixed) + 1, len(fixed) + len(orgs) + 1):
        ws.cell(row=1, column=c).fill = PatternFill("solid", fgColor="1D4F7A")
    for r in subs:
        per_org = [alloc.get((r["subscription_id"], o)) for o, _ in orgs]
        ws.append([r["subscription_id"], r["type"], r["quantity"], r["remaining"],
                   _date(r["start_time"]), _date(r["end_time"]), r["status"],
                   sum(v for v in per_org if v)] + per_org)
    last = ws.max_row
    if subs:
        # Plain numbers, not =SUM/SUBTOTAL formulas: openpyxl can't store a
        # formula's result, so viewers that don't recalculate (Quick Look,
        # phone previews, many mail clients) would show every total as 0.
        total_row = last + 1
        ws.cell(row=total_row, column=1, value="Total (all subscriptions)").font = TOTAL_FONT
        for col in [3, 4, 8] + list(range(len(fixed) + 1, len(fixed) + len(orgs) + 1)):
            values = [ws.cell(row=r, column=col).value or 0 for r in range(2, last + 1)]
            ws.cell(row=total_row, column=col, value=sum(values)).font = TOTAL_FONT
        ws.auto_filter.ref = f"A1:{get_column_letter(len(fixed) + len(orgs))}{last}"
    for row in ws.iter_rows(min_row=2, max_row=last, min_col=5, max_col=6):
        for cell in row:
            cell.number_format = DATE_FMT
    for row in ws.iter_rows(min_row=2, max_row=last, min_col=len(fixed) + 1, max_col=len(fixed) + len(orgs)):
        for cell in row:
            if cell.value:
                cell.fill = ORG_FILL
    ws.row_dimensions[1].height = 45
    _widths(ws, [24, 12, 9, 9, 12, 12, 12, 12] + [18] * len(orgs))

    # -- Moves --------------------------------------------------------------
    mv = wb.create_sheet("Moves")
    _header(mv, ["Subscription ID", "Sub type", "Quantity moved", "Start", "End",
                 "Destination org", "Destination org ID", "Amendment ID"])
    for a in sorted(amendments, key=lambda a: (a["subscription_id"], a["start_time"])):
        mv.append([a["subscription_id"], a["type"], -a["quantity"], _date(a["start_time"]),
                   _date(a["end_time"]), names.get(a["dst_org_id"]) or "Unknown (no access)",
                   a["dst_org_id"], a["amendment_id"]])
    for row in mv.iter_rows(min_row=2, min_col=4, max_col=5):
        for cell in row:
            cell.number_format = DATE_FMT
    _widths(mv, [18, 12, 10, 12, 12, 30, 38, 38])

    # -- About --------------------------------------------------------------
    ab = wb.create_sheet("About")
    for k, v in [
        ("Source org", source_name),
        ("Source org ID", source_org_id),
        ("Mist API", base_url),
        ("Config", config_name),
        ("Generated", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        ("Generated by", user),
        ("Subscriptions", len(subs)),
        ("Moves out", len(amendments)),
        ("Notes", "Unexpired subscriptions only, including ones with Avail 0. Org columns count "
                  "units in unexpired moves out of the source org (what the app can return). "
                  "Configured destination orgs come first; other orgs that received moves follow."),
    ]:
        ab.append([k, v])
        ab.cell(row=ab.max_row, column=1).font = TOTAL_FONT
    ab.column_dimensions["A"].width = 16
    ab.column_dimensions["B"].width = 90
    ab.cell(row=ab.max_row, column=2).alignment = Alignment(wrap_text=True, vertical="top")

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
