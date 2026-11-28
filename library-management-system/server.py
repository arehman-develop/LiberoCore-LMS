"""HTTP server and REST API for LiberoCore Library Management System."""

from __future__ import annotations

import csv
import io
import json
import mimetypes
import os
import re
import sqlite3
import sys
from datetime import date, datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from db import (
    PATRON_CATEGORY_RULES,
    db_session,
    get_dashboard_summary,
    get_schema_metadata,
    init_db,
    refresh_overdue_statuses,
    rows_to_dicts,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")


class ApiError(Exception):
    def __init__(self, message: str, status: int = HTTPStatus.BAD_REQUEST) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def _next_code(conn: sqlite3.Connection, table: str, column: str, prefix: str, width: int = 5) -> str:
    rows = conn.execute(f"SELECT {column} FROM {table} WHERE {column} LIKE ?", (f"{prefix}%",)).fetchall()
    max_num = 0
    for r in rows:
        m = re.search(r"(\d+)$", r[0] or "")
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f"{prefix}{max_num + 1:0{width}d}"


def _build_marc_json(data: dict[str, Any]) -> str:
    if isinstance(data.get("marc21"), dict):
        return json.dumps(data["marc21"])
    return json.dumps(
        {
            "020": f"$a {data.get('isbn_issn', '')}".strip(),
            "082": f"$a {data.get('call_number', '')}".strip(),
            "100": f"$a {data.get('author', '')}".strip(),
            "245": f"$a {data.get('title', '')}".strip(),
            "260": f"$b {data.get('publisher', '')} $c {data.get('pub_year', '')}".strip(),
            "650": f"$a {data.get('subjects', '')}".strip(),
        }
    )


def list_catalog(conn: sqlite3.Connection, params: dict[str, list[str]]) -> list[dict[str, Any]]:
    q = (params.get("q", [""])[0] or "").strip().lower()
    mtype = (params.get("material_type", [""])[0] or "").strip()
    branch_id = (params.get("branch_id", [""])[0] or "").strip()
    scheme = (params.get("scheme", [""])[0] or "").strip()
    available_only = params.get("available_only", [""])[0].lower() == "true"

    items = rows_to_dicts(conn.execute("SELECT * FROM catalog_items ORDER BY id DESC").fetchall())
    copies = rows_to_dicts(
        conn.execute(
            """
            SELECT ic.*, b.name AS branch_name, b.code AS branch_code
            FROM item_copies ic
            JOIN branches b ON b.id = ic.branch_id
            ORDER BY ic.id
            """
        ).fetchall()
    )
    holds = rows_to_dicts(
        conn.execute(
            "SELECT catalog_id, COUNT(*) AS active_holds FROM holds WHERE status IN ('Waiting', 'Ready for Pickup') GROUP BY catalog_id"
        ).fetchall()
    )
    holds_map = {h["catalog_id"]: h["active_holds"] for h in holds}

    copies_by_cat: dict[int, list[dict[str, Any]]] = {}
    for cp in copies:
        copies_by_cat.setdefault(cp["catalog_id"], []).append(cp)

    result: list[dict[str, Any]] = []
    for item in items:
        item_copies = copies_by_cat.get(item["id"], [])
        if branch_id:
            bid = int(branch_id)
            filtered_copies = [c for c in item_copies if c["branch_id"] == bid]
            if not filtered_copies:
                continue
        else:
            filtered_copies = item_copies

        avail_count = sum(1 for c in filtered_copies if c["status"] == "Available")
        if available_only and avail_count == 0:
            continue
        if mtype and item["material_type"] != mtype:
            continue
        if scheme and item["classification_scheme"] != scheme:
            continue

        if q:
            haystack = " ".join(
                [
                    item["title"],
                    item["subtitle"],
                    item["author"],
                    item["isbn_issn"],
                    item["call_number"],
                    item["subjects"],
                    " ".join(c["barcode"] + " " + c["rfid_tag"] for c in item_copies),
                ]
            ).lower()
            if q not in haystack:
                continue

        try:
            item["marc21"] = json.loads(item.get("marc21_json") or "{}")
        except json.JSONDecodeError:
            item["marc21"] = {}
        item["copies"] = item_copies
        item["total_copies"] = len(item_copies)
        item["available_copies"] = avail_count
        item["active_holds"] = holds_map.get(item["id"], 0)
        result.append(item)
    return result


def create_catalog_item(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    title = (data.get("title") or "").strip()
    author = (data.get("author") or "").strip()
    call_number = (data.get("call_number") or "").strip()
    if not title or not author or not call_number:
        raise ApiError("Title, Author, and Call Number are required.")

    now_iso = datetime.now().isoformat(timespec="seconds")
    marc_json = _build_marc_json(data)
    cur = conn.execute(
        """
        INSERT INTO catalog_items
        (title, subtitle, author, isbn_issn, material_type, classification_scheme, call_number,
         subjects, publisher, pub_year, language, edition, description, marc21_json, cover_accent, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            title,
            (data.get("subtitle") or "").strip(),
            author,
            (data.get("isbn_issn") or "").strip(),
            data.get("material_type") or "Book",
            data.get("classification_scheme") or "Dewey Decimal",
            call_number,
            (data.get("subjects") or "").strip(),
            (data.get("publisher") or "").strip(),
            int(data["pub_year"]) if data.get("pub_year") else date.today().year,
            (data.get("language") or "English").strip(),
            (data.get("edition") or "1st Ed.").strip(),
            (data.get("description") or "").strip(),
            marc_json,
            data.get("cover_accent") or "#1e3a8a",
            now_iso,
        ),
    )
    catalog_id = cur.lastrowid

    # Auto-register author in authority control if missing
    conn.execute(
        "INSERT OR IGNORE INTO authority_terms (term_type, preferred_term, see_also) VALUES ('Author', ?, '')",
        (author,),
    )
    for subj in [s.strip() for s in (data.get("subjects") or "").split(";") if s.strip()]:
        conn.execute(
            "INSERT OR IGNORE INTO authority_terms (term_type, preferred_term, see_also) VALUES ('Subject', ?, '')",
            (subj,),
        )

    if data.get("add_initial_copy", True):
        branch_id = int(data.get("branch_id") or 1)
        barcode = (data.get("barcode") or "").strip() or _next_code(conn, "item_copies", "barcode", "LIB-", 5)
        rfid = (data.get("rfid_tag") or "").strip() or _next_code(conn, "item_copies", "rfid_tag", "RFID-A", 3)
        acc = _next_code(conn, "item_copies", "accession_no", "ACC-2026-", 3)
        conn.execute(
            """
            INSERT INTO item_copies
            (catalog_id, branch_id, barcode, rfid_tag, accession_no, shelf_location, status, condition, last_audited_at)
            VALUES (?, ?, ?, ?, ?, ?, 'Available', 'New', ?)
            """,
            (
                catalog_id,
                branch_id,
                barcode,
                rfid,
                acc,
                (data.get("shelf_location") or "Main Stacks").strip(),
                date.today().isoformat(),
            ),
        )
    return {"id": catalog_id, "message": "Catalog record created."}


def checkout_copy(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    refresh_overdue_statuses(conn)

    patron_row = None
    if data.get("patron_id"):
        patron_row = conn.execute("SELECT * FROM patrons WHERE id = ?", (int(data["patron_id"]),)).fetchone()
    elif data.get("card_number"):
        patron_row = conn.execute(
            "SELECT * FROM patrons WHERE UPPER(card_number) = UPPER(?)", (data["card_number"].strip(),)
        ).fetchone()
    if not patron_row:
        raise ApiError("Patron not found.", HTTPStatus.NOT_FOUND)

    if patron_row["status"] != "Active":
        raise ApiError(f"Patron account is {patron_row['status']}. Borrowing is blocked.")

    active_count = conn.execute(
        "SELECT COUNT(*) FROM loans WHERE patron_id = ? AND status IN ('Active', 'Overdue')",
        (patron_row["id"],),
    ).fetchone()[0]
    if active_count >= patron_row["borrow_limit"]:
        raise ApiError(f"Borrowing limit reached ({active_count}/{patron_row['borrow_limit']}).")

    copy_row = None
    if data.get("copy_id"):
        copy_row = conn.execute(
            """
            SELECT ic.*, c.title
            FROM item_copies ic JOIN catalog_items c ON c.id = ic.catalog_id
            WHERE ic.id = ?
            """,
            (int(data["copy_id"]),),
        ).fetchone()
    elif data.get("barcode"):
        copy_row = conn.execute(
            """
            SELECT ic.*, c.title
            FROM item_copies ic JOIN catalog_items c ON c.id = ic.catalog_id
            WHERE UPPER(ic.barcode) = UPPER(?) OR UPPER(ic.rfid_tag) = UPPER(?)
            """,
            (data["barcode"].strip(), data["barcode"].strip()),
        ).fetchone()
    if not copy_row:
        raise ApiError("Item copy / barcode not found.", HTTPStatus.NOT_FOUND)

    hold_to_fulfill = None
    if copy_row["status"] == "On Hold":
        hold_to_fulfill = conn.execute(
            """
            SELECT * FROM holds
            WHERE copy_id = ? AND patron_id = ? AND status = 'Ready for Pickup'
            """,
            (copy_row["id"], patron_row["id"]),
        ).fetchone()
        if not hold_to_fulfill:
            raise ApiError("This copy is reserved on hold for another patron.")
    elif copy_row["status"] != "Available":
        raise ApiError(f"Copy {copy_row['barcode']} is currently '{copy_row['status']}' and cannot be checked out.")

    today = date.today()
    due_date = today + timedelta(days=patron_row["loan_days"])
    cur = conn.execute(
        """
        INSERT INTO loans (copy_id, patron_id, checkout_date, due_date, return_date, renewal_count, status, fine_accrued)
        VALUES (?, ?, ?, ?, NULL, 0, 'Active', 0.0)
        """,
        (copy_row["id"], patron_row["id"], today.isoformat(), due_date.isoformat()),
    )
    conn.execute("UPDATE item_copies SET status = 'Checked Out' WHERE id = ?", (copy_row["id"],))
    if hold_to_fulfill:
        conn.execute("UPDATE holds SET status = 'Fulfilled' WHERE id = ?", (hold_to_fulfill["id"],))

    return {
        "loan_id": cur.lastrowid,
        "title": copy_row["title"],
        "barcode": copy_row["barcode"],
        "patron_name": patron_row["full_name"],
        "due_date": due_date.isoformat(),
        "message": f"Checked out '{copy_row['title']}' to {patron_row['full_name']} (Due {due_date.isoformat()}).",
    }


def checkin_copy(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    refresh_overdue_statuses(conn)

    loan = None
    if data.get("loan_id"):
        loan = conn.execute(
            """
            SELECT l.*, ic.barcode, ic.catalog_id, ic.branch_id, c.title, p.full_name, p.card_number
            FROM loans l
            JOIN item_copies ic ON ic.id = l.copy_id
            JOIN catalog_items c ON c.id = ic.catalog_id
            JOIN patrons p ON p.id = l.patron_id
            WHERE l.id = ? AND l.status IN ('Active', 'Overdue')
            """,
            (int(data["loan_id"]),),
        ).fetchone()
    elif data.get("barcode"):
        bc = data["barcode"].strip()
        loan = conn.execute(
            """
            SELECT l.*, ic.barcode, ic.catalog_id, ic.branch_id, c.title, p.full_name, p.card_number
            FROM loans l
            JOIN item_copies ic ON ic.id = l.copy_id
            JOIN catalog_items c ON c.id = ic.catalog_id
            JOIN patrons p ON p.id = l.patron_id
            WHERE (UPPER(ic.barcode) = UPPER(?) OR UPPER(ic.rfid_tag) = UPPER(?))
              AND l.status IN ('Active', 'Overdue')
            """,
            (bc, bc),
        ).fetchone()

    if not loan:
        raise ApiError("No active loan found for that item.", HTTPStatus.NOT_FOUND)

    today = date.today()
    conn.execute(
        "UPDATE loans SET status = 'Returned', return_date = ? WHERE id = ?",
        (today.isoformat(), loan["id"]),
    )

    # Check holds queue for this bibliographic item
    next_hold = conn.execute(
        """
        SELECT h.*, p.full_name AS patron_name, p.email, b.name AS pickup_branch
        FROM holds h
        JOIN patrons p ON p.id = h.patron_id
        JOIN branches b ON b.id = h.pickup_branch_id
        WHERE h.catalog_id = ? AND h.status = 'Waiting'
        ORDER BY h.id ASC LIMIT 1
        """,
        (loan["catalog_id"],),
    ).fetchone()

    if next_hold:
        expiry = (today + timedelta(days=7)).isoformat()
        conn.execute("UPDATE item_copies SET status = 'On Hold' WHERE id = ?", (loan["copy_id"],))
        conn.execute(
            "UPDATE holds SET status = 'Ready for Pickup', copy_id = ?, expiry_date = ? WHERE id = ?",
            (loan["copy_id"], expiry, next_hold["id"]),
        )
        conn.execute(
            """
            INSERT INTO notices_log (patron_id, channel, notice_type, subject, message, sent_at)
            VALUES (?, 'Email', 'Hold Ready', ?, ?, ?)
            """,
            (
                next_hold["patron_id"],
                f"Hold Ready for Pickup: {loan['title']}",
                f"Dear {next_hold['patron_name']}, '{loan['title']}' ({loan['barcode']}) is ready at {next_hold['pickup_branch']} until {expiry}.",
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        hold_note = f" Assigned to hold queue for {next_hold['patron_name']}."
    else:
        conn.execute("UPDATE item_copies SET status = 'Available' WHERE id = ?", (loan["copy_id"],))
        hold_note = ""

    fine_msg = f" Overdue fine recorded: ${loan['fine_accrued']:.2f}." if loan["fine_accrued"] > 0 else ""
    return {
        "message": f"Checked in '{loan['title']}' ({loan['barcode']}).{fine_msg}{hold_note}",
        "fine_accrued": loan["fine_accrued"],
        "hold_assigned": bool(next_hold),
    }


def renew_loan(conn: sqlite3.Connection, loan_id: int) -> dict[str, Any]:
    refresh_overdue_statuses(conn)
    loan = conn.execute(
        """
        SELECT l.*, ic.catalog_id, c.title, p.category, p.loan_days, p.status AS patron_status
        FROM loans l
        JOIN item_copies ic ON ic.id = l.copy_id
        JOIN catalog_items c ON c.id = ic.catalog_id
        JOIN patrons p ON p.id = l.patron_id
        WHERE l.id = ?
        """,
        (loan_id,),
    ).fetchone()
    if not loan or loan["status"] == "Returned":
        raise ApiError("Active loan not found.", HTTPStatus.NOT_FOUND)
    if loan["patron_status"] != "Active":
        raise ApiError(f"Patron account is {loan['patron_status']}; renewal denied.")

    max_renewals = PATRON_CATEGORY_RULES[loan["category"]]["max_renewals"]
    if loan["renewal_count"] >= max_renewals:
        raise ApiError(f"Maximum renewal limit ({max_renewals}) reached.")

    waiting_holds = conn.execute(
        "SELECT COUNT(*) FROM holds WHERE catalog_id = ? AND status = 'Waiting'",
        (loan["catalog_id"],),
    ).fetchone()[0]
    if waiting_holds > 0:
        raise ApiError("Renewal blocked: another patron has an active hold on this title.")

    base_date = max(date.today(), date.fromisoformat(loan["due_date"]))
    new_due = base_date + timedelta(days=loan["loan_days"])
    conn.execute(
        "UPDATE loans SET due_date = ?, renewal_count = renewal_count + 1, status = 'Active' WHERE id = ?",
        (new_due.isoformat(), loan_id),
    )
    return {"message": f"Renewed '{loan['title']}' until {new_due.isoformat()}.", "due_date": new_due.isoformat()}


def place_hold(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    catalog_id = int(data.get("catalog_id") or 0)
    patron_id = int(data.get("patron_id") or 0)
    pickup_branch_id = int(data.get("pickup_branch_id") or 1)
    if not catalog_id or not patron_id:
        raise ApiError("Catalog item and patron are required.")

    patron = conn.execute("SELECT * FROM patrons WHERE id = ?", (patron_id,)).fetchone()
    if not patron or patron["status"] != "Active":
        raise ApiError("Only active patrons can place holds.")

    duplicate = conn.execute(
        """
        SELECT id FROM holds
        WHERE catalog_id = ? AND patron_id = ? AND status IN ('Waiting', 'Ready for Pickup')
        """,
        (catalog_id, patron_id),
    ).fetchone()
    if duplicate:
        raise ApiError("Patron already has an active hold for this title.")

    title_row = conn.execute("SELECT title FROM catalog_items WHERE id = ?", (catalog_id,)).fetchone()
    if not title_row:
        raise ApiError("Catalog record not found.", HTTPStatus.NOT_FOUND)

    today = date.today()
    # If an available copy exists, reserve it immediately as Ready for Pickup
    avail_copy = conn.execute(
        """
        SELECT id, barcode FROM item_copies
        WHERE catalog_id = ? AND status = 'Available'
        ORDER BY CASE WHEN branch_id = ? THEN 0 ELSE 1 END, id ASC LIMIT 1
        """,
        (catalog_id, pickup_branch_id),
    ).fetchone()

    if avail_copy:
        expiry = (today + timedelta(days=7)).isoformat()
        conn.execute("UPDATE item_copies SET status = 'On Hold' WHERE id = ?", (avail_copy["id"],))
        cur = conn.execute(
            """
            INSERT INTO holds (catalog_id, patron_id, pickup_branch_id, copy_id, request_date, expiry_date, status)
            VALUES (?, ?, ?, ?, ?, ?, 'Ready for Pickup')
            """,
            (catalog_id, patron_id, pickup_branch_id, avail_copy["id"], today.isoformat(), expiry),
        )
        msg = f"Hold placed and copy {avail_copy['barcode']} is Ready for Pickup until {expiry}."
    else:
        cur = conn.execute(
            """
            INSERT INTO holds (catalog_id, patron_id, pickup_branch_id, copy_id, request_date, expiry_date, status)
            VALUES (?, ?, ?, NULL, ?, NULL, 'Waiting')
            """,
            (catalog_id, patron_id, pickup_branch_id, today.isoformat()),
        )
        msg = f"Added {patron['full_name']} to the waiting queue for '{title_row['title']}'."

    return {"id": cur.lastrowid, "message": msg}


def update_po_status(conn: sqlite3.Connection, po_id: int, new_status: str) -> dict[str, Any]:
    po = conn.execute("SELECT * FROM purchase_orders WHERE id = ?", (po_id,)).fetchone()
    if not po:
        raise ApiError("Purchase Order not found.", HTTPStatus.NOT_FOUND)

    old_status = po["status"]
    if old_status == new_status:
        return {"message": f"PO is already {new_status}."}
    if old_status in ("Received & Cataloged", "Cancelled"):
        raise ApiError(f"Cannot modify PO in final status '{old_status}'.")

    amt = float(po["total_amount"])
    if new_status == "Cancelled":
        conn.execute("UPDATE budgets SET encumbered = MAX(0, encumbered - ?) WHERE id = ?", (amt, po["budget_id"]))
        conn.execute("UPDATE purchase_orders SET status = 'Cancelled' WHERE id = ?", (po_id,))
        return {"message": f"Purchase Order {po['po_number']} cancelled and ${amt:.2f} unencumbered."}

    if new_status == "Ordered":
        conn.execute("UPDATE purchase_orders SET status = 'Ordered' WHERE id = ?", (po_id,))
        return {"message": f"Purchase Order {po['po_number']} marked as Ordered with vendor."}

    if new_status == "Received & Cataloged":
        today_iso = date.today().isoformat()
        conn.execute(
            "UPDATE budgets SET encumbered = MAX(0, encumbered - ?), expended = expended + ? WHERE id = ?",
            (amt, amt, po["budget_id"]),
        )
        conn.execute(
            "UPDATE purchase_orders SET status = 'Received & Cataloged', received_at = ? WHERE id = ?",
            (today_iso, po_id),
        )

        # Auto-catalog into inventory if ISBN/title not already present
        existing = None
        if po["isbn_issn"]:
            existing = conn.execute(
                "SELECT id FROM catalog_items WHERE isbn_issn = ?", (po["isbn_issn"],)
            ).fetchone()
        if existing:
            catalog_id = existing["id"]
        else:
            marc = _build_marc_json(
                {
                    "isbn_issn": po["isbn_issn"],
                    "call_number": po["call_number"],
                    "author": po["author"],
                    "title": po["title"],
                    "pub_year": date.today().year,
                    "subjects": po["subjects"],
                }
            )
            cur = conn.execute(
                """
                INSERT INTO catalog_items
                (title, subtitle, author, isbn_issn, material_type, classification_scheme, call_number,
                 subjects, publisher, pub_year, language, edition, description, marc21_json, cover_accent, created_at)
                VALUES (?, '', ?, ?, ?, 'Dewey Decimal', ?, ?, 'Acquisitions Import', ?, 'English', '1st Ed.', ?, ?, '#1e40af', ?)
                """,
                (
                    po["title"],
                    po["author"],
                    po["isbn_issn"],
                    po["material_type"],
                    po["call_number"],
                    po["subjects"],
                    date.today().year,
                    f"Acquired via {po['po_number']} ({po['marc_source']}).",
                    marc,
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
            catalog_id = cur.lastrowid

        for _ in range(int(po["quantity"])):
            barcode = _next_code(conn, "item_copies", "barcode", "LIB-", 5)
            rfid = _next_code(conn, "item_copies", "rfid_tag", "RFID-A", 3)
            acc = _next_code(conn, "item_copies", "accession_no", "ACC-2026-", 3)
            conn.execute(
                """
                INSERT INTO item_copies
                (catalog_id, branch_id, barcode, rfid_tag, accession_no, shelf_location, status, condition, last_audited_at)
                VALUES (?, ?, ?, ?, ?, 'New Arrivals Display', 'Available', 'New', ?)
                """,
                (catalog_id, po["branch_id"], barcode, rfid, acc, today_iso),
            )

        return {
            "message": f"PO {po['po_number']} received! {po['quantity']} copy/copies auto-cataloged and made Available.",
            "catalog_id": catalog_id,
        }

    raise ApiError("Unsupported PO status transition.")


def get_reports_data(conn: sqlite3.Connection) -> dict[str, Any]:
    refresh_overdue_statuses(conn)

    top_titles = rows_to_dicts(
        conn.execute(
            """
            SELECT c.id, c.title, c.author, c.material_type, c.call_number,
                   COUNT(l.id) AS total_loans,
                   SUM(CASE WHEN l.status IN ('Active', 'Overdue') THEN 1 ELSE 0 END) AS currently_out
            FROM catalog_items c
            LEFT JOIN item_copies ic ON ic.catalog_id = c.id
            LEFT JOIN loans l ON l.copy_id = ic.id
            GROUP BY c.id
            ORDER BY total_loans DESC, c.title ASC
            LIMIT 10
            """
        ).fetchall()
    )

    patron_categories = rows_to_dicts(
        conn.execute(
            """
            SELECT p.category,
                   COUNT(DISTINCT p.id) AS members,
                   COUNT(l.id) AS total_loans,
                   ROUND(SUM(DISTINCT p.outstanding_fines), 2) AS unpaid_fines
            FROM patrons p
            LEFT JOIN loans l ON l.patron_id = p.id
            GROUP BY p.category
            ORDER BY total_loans DESC
            """
        ).fetchall()
    )

    overdue_report = rows_to_dicts(
        conn.execute(
            """
            SELECT l.id AS loan_id, p.card_number, p.full_name, p.email, p.category,
                   c.title, ic.barcode, l.checkout_date, l.due_date, l.fine_accrued,
                   CAST(julianday('now') - julianday(l.due_date) AS INTEGER) AS days_overdue
            FROM loans l
            JOIN patrons p ON p.id = l.patron_id
            JOIN item_copies ic ON ic.id = l.copy_id
            JOIN catalog_items c ON c.id = ic.catalog_id
            WHERE l.status = 'Overdue'
            ORDER BY days_overdue DESC
            """
        ).fetchall()
    )

    serials_summary = rows_to_dicts(
        conn.execute(
            """
            SELECT s.title, s.issn, s.frequency, s.annual_cost,
                   COUNT(si.id) AS total_issues,
                   SUM(CASE WHEN si.status = 'Checked In' OR si.status = 'Bound' THEN 1 ELSE 0 END) AS received_issues,
                   SUM(si.claim_count) AS total_claims
            FROM serial_subscriptions s
            LEFT JOIN serial_issues si ON si.subscription_id = s.id
            GROUP BY s.id
            """
        ).fetchall()
    )

    budgets = rows_to_dicts(conn.execute("SELECT * FROM budgets ORDER BY id").fetchall())

    return {
        "top_titles": top_titles,
        "patron_categories": patron_categories,
        "overdue_report": overdue_report,
        "serials_summary": serials_summary,
        "budgets": budgets,
    }


class LMSRequestHandler(BaseHTTPRequestHandler):
    server_version = "LiberoCoreLMS/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        sys.stderr.write(f"[HTTP] {self.address_string()} - {format % args}\n")

    def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _send_csv(self, filename: str, headers: list[str], rows: list[list[Any]]) -> None:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(headers)
        writer.writerows(rows)
        raw = buf.getvalue().encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise ApiError(f"Invalid JSON payload: {exc}") from exc

    def _serve_static(self, rel_path: str) -> None:
        if rel_path in ("", "/"):
            rel_path = "/index.html"
        safe_path = os.path.normpath(os.path.join(STATIC_DIR, rel_path.lstrip("/")))
        if not safe_path.startswith(STATIC_DIR) or not os.path.isfile(safe_path):
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return
        mime, _ = mimetypes.guess_type(safe_path)
        with open(safe_path, "rb") as f:
            content = f.read()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{mime or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        params = parse_qs(parsed.query)

        if not path.startswith("/api/"):
            self._serve_static(path)
            return

        try:
            with db_session() as conn:
                if path == "/api/bootstrap":
                    branches = rows_to_dicts(conn.execute("SELECT * FROM branches ORDER BY id").fetchall())
                    authorities = rows_to_dicts(
                        conn.execute("SELECT * FROM authority_terms ORDER BY term_type, preferred_term").fetchall()
                    )
                    self._send_json(
                        {
                            "branches": branches,
                            "patron_rules": PATRON_CATEGORY_RULES,
                            "authorities": authorities,
                            "dashboard": get_dashboard_summary(conn),
                        }
                    )
                elif path == "/api/dashboard":
                    self._send_json(get_dashboard_summary(conn))
                elif path == "/api/catalog":
                    self._send_json({"items": list_catalog(conn, params)})
                elif path == "/api/authorities":
                    rows = rows_to_dicts(
                        conn.execute("SELECT * FROM authority_terms ORDER BY term_type, preferred_term").fetchall()
                    )
                    self._send_json({"authorities": rows})
                elif path == "/api/circulation":
                    refresh_overdue_statuses(conn)
                    loans = rows_to_dicts(
                        conn.execute(
                            """
                            SELECT l.*, ic.barcode, ic.rfid_tag, c.id AS catalog_id, c.title, c.author, c.call_number,
                                   p.full_name AS patron_name, p.card_number, p.category AS patron_category,
                                   b.name AS branch_name
                            FROM loans l
                            JOIN item_copies ic ON ic.id = l.copy_id
                            JOIN catalog_items c ON c.id = ic.catalog_id
                            JOIN patrons p ON p.id = l.patron_id
                            JOIN branches b ON b.id = ic.branch_id
                            ORDER BY CASE l.status WHEN 'Overdue' THEN 0 WHEN 'Active' THEN 1 ELSE 2 END, l.due_date ASC
                            """
                        ).fetchall()
                    )
                    holds = rows_to_dicts(
                        conn.execute(
                            """
                            SELECT h.*, c.title, c.author, c.call_number,
                                   p.full_name AS patron_name, p.card_number,
                                   b.name AS pickup_branch_name,
                                   ic.barcode AS assigned_barcode
                            FROM holds h
                            JOIN catalog_items c ON c.id = h.catalog_id
                            JOIN patrons p ON p.id = h.patron_id
                            JOIN branches b ON b.id = h.pickup_branch_id
                            LEFT JOIN item_copies ic ON ic.id = h.copy_id
                            ORDER BY CASE h.status WHEN 'Ready for Pickup' THEN 0 WHEN 'Waiting' THEN 1 ELSE 2 END, h.id ASC
                            """
                        ).fetchall()
                    )
                    fines = rows_to_dicts(
                        conn.execute(
                            """
                            SELECT f.*, p.full_name AS patron_name, p.card_number
                            FROM fines f
                            JOIN patrons p ON p.id = f.patron_id
                            ORDER BY CASE f.status WHEN 'Unpaid' THEN 0 ELSE 1 END, f.id DESC
                            """
                        ).fetchall()
                    )
                    notices = rows_to_dicts(
                        conn.execute(
                            """
                            SELECT n.*, p.full_name AS patron_name, p.card_number
                            FROM notices_log n
                            JOIN patrons p ON p.id = n.patron_id
                            ORDER BY n.id DESC LIMIT 30
                            """
                        ).fetchall()
                    )
                    self._send_json({"loans": loans, "holds": holds, "fines": fines, "notices": notices})
                elif path == "/api/patrons":
                    refresh_overdue_statuses(conn)
                    patrons = rows_to_dicts(
                        conn.execute(
                            """
                            SELECT p.*, b.name AS branch_name,
                                   (SELECT COUNT(*) FROM loans l WHERE l.patron_id = p.id AND l.status IN ('Active', 'Overdue')) AS active_loans,
                                   (SELECT COUNT(*) FROM holds h WHERE h.patron_id = p.id AND h.status IN ('Waiting', 'Ready for Pickup')) AS active_holds
                            FROM patrons p
                            JOIN branches b ON b.id = p.branch_id
                            ORDER BY p.id
                            """
                        ).fetchall()
                    )
                    self._send_json({"patrons": patrons})
                elif m := re.fullmatch(r"/api/patrons/(\d+)/portal", path):
                    pid = int(m.group(1))
                    refresh_overdue_statuses(conn)
                    patron = conn.execute(
                        """
                        SELECT p.*, b.name AS branch_name
                        FROM patrons p JOIN branches b ON b.id = p.branch_id
                        WHERE p.id = ?
                        """,
                        (pid,),
                    ).fetchone()
                    if not patron:
                        raise ApiError("Patron not found.", HTTPStatus.NOT_FOUND)
                    loans = rows_to_dicts(
                        conn.execute(
                            """
                            SELECT l.*, ic.barcode, c.title, c.author, c.material_type, c.call_number
                            FROM loans l
                            JOIN item_copies ic ON ic.id = l.copy_id
                            JOIN catalog_items c ON c.id = ic.catalog_id
                            WHERE l.patron_id = ?
                            ORDER BY l.id DESC
                            """,
                            (pid,),
                        ).fetchall()
                    )
                    holds = rows_to_dicts(
                        conn.execute(
                            """
                            SELECT h.*, c.title, c.author, b.name AS pickup_branch_name, ic.barcode AS assigned_barcode
                            FROM holds h
                            JOIN catalog_items c ON c.id = h.catalog_id
                            JOIN branches b ON b.id = h.pickup_branch_id
                            LEFT JOIN item_copies ic ON ic.id = h.copy_id
                            WHERE h.patron_id = ?
                            ORDER BY h.id DESC
                            """,
                            (pid,),
                        ).fetchall()
                    )
                    fines = rows_to_dicts(
                        conn.execute("SELECT * FROM fines WHERE patron_id = ? ORDER BY id DESC", (pid,)).fetchall()
                    )
                    notices = rows_to_dicts(
                        conn.execute("SELECT * FROM notices_log WHERE patron_id = ? ORDER BY id DESC", (pid,)).fetchall()
                    )
                    self._send_json(
                        {
                            "patron": dict(patron),
                            "loans": loans,
                            "holds": holds,
                            "fines": fines,
                            "notices": notices,
                        }
                    )
                elif path == "/api/acquisitions":
                    vendors = rows_to_dicts(conn.execute("SELECT * FROM vendors ORDER BY name").fetchall())
                    budgets = rows_to_dicts(conn.execute("SELECT * FROM budgets ORDER BY id").fetchall())
                    orders = rows_to_dicts(
                        conn.execute(
                            """
                            SELECT po.*, v.name AS vendor_name, b.fund_code, b.name AS budget_name, br.name AS branch_name
                            FROM purchase_orders po
                            JOIN vendors v ON v.id = po.vendor_id
                            JOIN budgets b ON b.id = po.budget_id
                            JOIN branches br ON br.id = po.branch_id
                            ORDER BY po.id DESC
                            """
                        ).fetchall()
                    )
                    self._send_json({"vendors": vendors, "budgets": budgets, "orders": orders})
                elif path == "/api/serials":
                    subs = rows_to_dicts(
                        conn.execute(
                            """
                            SELECT s.*, v.name AS vendor_name, b.name AS branch_name
                            FROM serial_subscriptions s
                            JOIN vendors v ON v.id = s.vendor_id
                            JOIN branches b ON b.id = s.branch_id
                            ORDER BY s.id DESC
                            """
                        ).fetchall()
                    )
                    issues = rows_to_dicts(
                        conn.execute("SELECT * FROM serial_issues ORDER BY expected_date DESC, id DESC").fetchall()
                    )
                    by_sub: dict[int, list[dict[str, Any]]] = {}
                    for iss in issues:
                        by_sub.setdefault(iss["subscription_id"], []).append(iss)
                    for sub in subs:
                        sub["issues"] = by_sub.get(sub["id"], [])
                    self._send_json({"subscriptions": subs})
                elif path == "/api/reports":
                    self._send_json(get_reports_data(conn))
                elif path == "/api/schema":
                    self._send_json(get_schema_metadata(conn))
                elif m := re.fullmatch(r"/api/schema/table/([a-zA-Z0-9_]+)", path):
                    tname = m.group(1)
                    valid = conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name = ? AND name NOT LIKE 'sqlite_%'",
                        (tname,),
                    ).fetchone()
                    if not valid:
                        raise ApiError("Table not found.", HTTPStatus.NOT_FOUND)
                    cols = [r["name"] for r in conn.execute(f"PRAGMA table_info('{tname}')").fetchall()]
                    rows = rows_to_dicts(conn.execute(f"SELECT * FROM '{tname}' LIMIT 50").fetchall())
                    self._send_json({"table": tname, "columns": cols, "rows": rows})
                elif path == "/api/schema/download":
                    schema_file = os.path.join(BASE_DIR, "schema.sql")
                    with open(schema_file, "rb") as sf:
                        raw = sf.read()
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "application/sql; charset=utf-8")
                    self.send_header("Content-Disposition", 'attachment; filename="liberocore_schema.sql"')
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                elif path == "/api/search/global":
                    q = (params.get("q", [""])[0] or "").strip().lower()
                    like = f"%{q}%"
                    books = rows_to_dicts(
                        conn.execute(
                            """
                            SELECT c.id, c.title, c.author, c.call_number, c.material_type
                            FROM catalog_items c
                            WHERE LOWER(c.title) LIKE ? OR LOWER(c.author) LIKE ? OR LOWER(c.isbn_issn) LIKE ? OR LOWER(c.call_number) LIKE ?
                            LIMIT 6
                            """,
                            (like, like, like, like),
                        ).fetchall()
                    )
                    patrons = rows_to_dicts(
                        conn.execute(
                            """
                            SELECT id, card_number, full_name, category, status
                            FROM patrons
                            WHERE LOWER(full_name) LIKE ? OR LOWER(card_number) LIKE ? OR LOWER(email) LIKE ?
                            LIMIT 6
                            """,
                            (like, like, like),
                        ).fetchall()
                    )
                    copies = rows_to_dicts(
                        conn.execute(
                            """
                            SELECT ic.id, ic.barcode, ic.rfid_tag, ic.status, c.title, c.id AS catalog_id
                            FROM item_copies ic JOIN catalog_items c ON c.id = ic.catalog_id
                            WHERE LOWER(ic.barcode) LIKE ? OR LOWER(ic.rfid_tag) LIKE ?
                            LIMIT 6
                            """,
                            (like, like),
                        ).fetchall()
                    )
                    self._send_json({"books": books, "patrons": patrons, "copies": copies})
                elif path == "/api/reports/export":
                    rep_type = (params.get("type", ["overdue"])[0] or "overdue").lower()
                    report = get_reports_data(conn)
                    if rep_type == "overdue":
                        rows = [
                            [
                                r["card_number"], r["full_name"], r["email"], r["title"],
                                r["barcode"], r["due_date"], r["days_overdue"], f"{r['fine_accrued']:.2f}",
                            ]
                            for r in report["overdue_report"]
                        ]
                        self._send_csv(
                            "overdue_report.csv",
                            ["Card Number", "Patron", "Email", "Title", "Barcode", "Due Date", "Days Overdue", "Fine ($)"],
                            rows,
                        )
                    elif rep_type == "top_titles":
                        rows = [
                            [r["title"], r["author"], r["material_type"], r["call_number"], r["total_loans"], r["currently_out"]]
                            for r in report["top_titles"]
                        ]
                        self._send_csv(
                            "top_circulating_titles.csv",
                            ["Title", "Author", "Format", "Call Number", "Total Loans", "Currently Checked Out"],
                            rows,
                        )
                    else:
                        rows = [
                            [b["fund_code"], b["name"], b["fiscal_year"], b["allocated"], b["encumbered"], b["expended"]]
                            for b in report["budgets"]
                        ]
                        self._send_csv(
                            "budgets_report.csv",
                            ["Fund Code", "Fund Name", "Fiscal Year", "Allocated", "Encumbered", "Expended"],
                            rows,
                        )
                else:
                    raise ApiError("Endpoint not found.", HTTPStatus.NOT_FOUND)
        except ApiError as exc:
            self._send_json({"error": exc.message}, exc.status)
        except Exception as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            data = self._read_json_body()
            with db_session() as conn:
                if path == "/api/catalog":
                    self._send_json(create_catalog_item(conn, data), HTTPStatus.CREATED)
                elif path == "/api/copies":
                    cid = int(data.get("catalog_id") or 0)
                    bid = int(data.get("branch_id") or 1)
                    if not cid:
                        raise ApiError("catalog_id is required.")
                    barcode = (data.get("barcode") or "").strip() or _next_code(conn, "item_copies", "barcode", "LIB-", 5)
                    rfid = (data.get("rfid_tag") or "").strip() or _next_code(conn, "item_copies", "rfid_tag", "RFID-A", 3)
                    acc = _next_code(conn, "item_copies", "accession_no", "ACC-2026-", 3)
                    cur = conn.execute(
                        """
                        INSERT INTO item_copies
                        (catalog_id, branch_id, barcode, rfid_tag, accession_no, shelf_location, status, condition, last_audited_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            cid, bid, barcode, rfid, acc,
                            (data.get("shelf_location") or "Main Stacks").strip(),
                            data.get("status") or "Available",
                            data.get("condition") or "Good",
                            date.today().isoformat(),
                        ),
                    )
                    self._send_json({"id": cur.lastrowid, "barcode": barcode, "rfid_tag": rfid, "message": f"Added copy {barcode}."})
                elif path == "/api/authorities":
                    term_type = data.get("term_type") or "Subject"
                    pref = (data.get("preferred_term") or "").strip()
                    if not pref:
                        raise ApiError("Preferred term is required.")
                    conn.execute(
                        "INSERT OR IGNORE INTO authority_terms (term_type, preferred_term, see_also) VALUES (?, ?, ?)",
                        (term_type, pref, (data.get("see_also") or "").strip()),
                    )
                    self._send_json({"message": f"Authority term '{pref}' saved."}, HTTPStatus.CREATED)
                elif path == "/api/circulation/checkout":
                    self._send_json(checkout_copy(conn, data))
                elif path == "/api/circulation/checkin":
                    self._send_json(checkin_copy(conn, data))
                elif path == "/api/circulation/renew":
                    loan_id = int(data.get("loan_id") or 0)
                    if not loan_id:
                        raise ApiError("loan_id is required.")
                    self._send_json(renew_loan(conn, loan_id))
                elif path == "/api/holds":
                    self._send_json(place_hold(conn, data), HTTPStatus.CREATED)
                elif m := re.fullmatch(r"/api/holds/(\d+)/cancel", path):
                    hid = int(m.group(1))
                    hold = conn.execute("SELECT * FROM holds WHERE id = ?", (hid,)).fetchone()
                    if not hold:
                        raise ApiError("Hold not found.", HTTPStatus.NOT_FOUND)
                    conn.execute("UPDATE holds SET status = 'Cancelled' WHERE id = ?", (hid,))
                    if hold["copy_id"] and hold["status"] == "Ready for Pickup":
                        conn.execute("UPDATE item_copies SET status = 'Available' WHERE id = ?", (hold["copy_id"],))
                    self._send_json({"message": "Hold cancelled."})
                elif path == "/api/fines":
                    pid = int(data.get("patron_id") or 0)
                    reason = (data.get("reason") or "").strip()
                    amt = float(data.get("amount") or 0)
                    if not pid or not reason or amt <= 0:
                        raise ApiError("Patron, reason, and positive amount are required.")
                    cur = conn.execute(
                        """
                        INSERT INTO fines (patron_id, loan_id, reason, amount, paid_amount, status, created_at)
                        VALUES (?, NULL, ?, ?, 0.0, 'Unpaid', ?)
                        """,
                        (pid, reason, round(amt, 2), date.today().isoformat()),
                    )
                    refresh_overdue_statuses(conn)
                    self._send_json({"id": cur.lastrowid, "message": f"Assessed fine of ${amt:.2f}."}, HTTPStatus.CREATED)
                elif m := re.fullmatch(r"/api/fines/(\d+)/(pay|waive|partial)", path):
                    fid = int(m.group(1))
                    action = m.group(2)
                    fine = conn.execute("SELECT * FROM fines WHERE id = ?", (fid,)).fetchone()
                    if not fine:
                        raise ApiError("Fine record not found.", HTTPStatus.NOT_FOUND)
                    if fine["status"] != "Unpaid":
                        raise ApiError("Fine is already resolved.")
                    now_iso = date.today().isoformat()
                    if action == "pay":
                        conn.execute(
                            "UPDATE fines SET status = 'Paid', paid_amount = amount, resolved_at = ? WHERE id = ?",
                            (now_iso, fid),
                        )
                        msg = f"Payment of ${fine['amount'] - fine['paid_amount']:.2f} recorded."
                    elif action == "partial":
                        pay_amt = float(data.get("amount") or 0)
                        remaining = round(fine["amount"] - fine["paid_amount"], 2)
                        if pay_amt <= 0 or pay_amt > remaining:
                            raise ApiError(f"Partial payment must be between $0.01 and ${remaining:.2f}.")
                        new_paid = round(fine["paid_amount"] + pay_amt, 2)
                        if new_paid >= fine["amount"]:
                            conn.execute(
                                "UPDATE fines SET status = 'Paid', paid_amount = amount, resolved_at = ? WHERE id = ?",
                                (now_iso, fid),
                            )
                        else:
                            conn.execute("UPDATE fines SET paid_amount = ? WHERE id = ?", (new_paid, fid))
                        msg = f"Partial payment of ${pay_amt:.2f} recorded."
                    else:
                        conn.execute(
                            "UPDATE fines SET status = 'Waived', resolved_at = ? WHERE id = ?",
                            (now_iso, fid),
                        )
                        msg = f"Fine of ${fine['amount']:.2f} waived."
                    refresh_overdue_statuses(conn)
                    rem = conn.execute("SELECT outstanding_fines, status FROM patrons WHERE id = ?", (fine["patron_id"],)).fetchone()
                    if rem and rem["outstanding_fines"] == 0 and rem["status"] == "Suspended":
                        conn.execute("UPDATE patrons SET status = 'Active' WHERE id = ?", (fine["patron_id"],))
                        msg += " Patron account reactivated."
                    self._send_json({"message": msg})
                elif path == "/api/notices/send-overdue":
                    refresh_overdue_statuses(conn)
                    overdue_rows = conn.execute(
                        """
                        SELECT l.id, l.due_date, l.fine_accrued, p.id AS patron_id, p.full_name, c.title, ic.barcode
                        FROM loans l
                        JOIN patrons p ON p.id = l.patron_id
                        JOIN item_copies ic ON ic.id = l.copy_id
                        JOIN catalog_items c ON c.id = ic.catalog_id
                        WHERE l.status = 'Overdue'
                        """
                    ).fetchall()
                    now_iso = datetime.now().isoformat(timespec="seconds")
                    channel = data.get("channel") or "Email"
                    for r in overdue_rows:
                        conn.execute(
                            """
                            INSERT INTO notices_log (patron_id, channel, notice_type, subject, message, sent_at)
                            VALUES (?, ?, 'Overdue Reminder', ?, ?, ?)
                            """,
                            (
                                r["patron_id"],
                                channel,
                                f"Overdue Reminder: {r['title']}",
                                f"Dear {r['full_name']}, '{r['title']}' ({r['barcode']}) was due on {r['due_date']}. Current fine: ${r['fine_accrued']:.2f}.",
                                now_iso,
                            ),
                        )
                    self._send_json({"count": len(overdue_rows), "message": f"Dispatched {len(overdue_rows)} {channel} overdue notice(s)."})
                elif path == "/api/patrons":
                    name = (data.get("full_name") or "").strip()
                    email = (data.get("email") or "").strip()
                    cat = data.get("category") or "Adult"
                    if not name or not email or cat not in PATRON_CATEGORY_RULES:
                        raise ApiError("Valid full name, email, and patron category are required.")
                    rules = PATRON_CATEGORY_RULES[cat]
                    card = (data.get("card_number") or "").strip() or _next_code(conn, "patrons", "card_number", "PAT-2026-", 3)
                    cur = conn.execute(
                        """
                        INSERT INTO patrons
                        (card_number, full_name, email, phone, category, branch_id, borrow_limit, loan_days,
                         daily_fine, status, outstanding_fines, notes, joined_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.0, ?, ?)
                        """,
                        (
                            card, name, email, (data.get("phone") or "").strip(), cat,
                            int(data.get("branch_id") or 1), rules["borrow_limit"], rules["loan_days"],
                            rules["daily_fine"], data.get("status") or "Active",
                            (data.get("notes") or "").strip(), date.today().isoformat(),
                        ),
                    )
                    self._send_json({"id": cur.lastrowid, "card_number": card, "message": f"Registered patron {name} ({card})."}, HTTPStatus.CREATED)
                elif path == "/api/acquisitions/orders":
                    title = (data.get("title") or "").strip()
                    author = (data.get("author") or "").strip()
                    vendor_id = int(data.get("vendor_id") or 0)
                    budget_id = int(data.get("budget_id") or 0)
                    branch_id = int(data.get("branch_id") or 1)
                    qty = int(data.get("quantity") or 1)
                    unit_price = float(data.get("unit_price") or 0)
                    if not title or not author or not vendor_id or not budget_id or qty <= 0 or unit_price <= 0:
                        raise ApiError("Title, Author, Vendor, Budget, Quantity, and Unit Price are required.")
                    total = round(qty * unit_price, 2)
                    budget = conn.execute("SELECT * FROM budgets WHERE id = ?", (budget_id,)).fetchone()
                    available_budget = budget["allocated"] - budget["encumbered"] - budget["expended"]
                    if total > available_budget:
                        raise ApiError(f"Insufficient funds in {budget['fund_code']} (${available_budget:.2f} available).")
                    po_number = _next_code(conn, "purchase_orders", "po_number", "PO-2026-", 3)
                    conn.execute("UPDATE budgets SET encumbered = encumbered + ? WHERE id = ?", (total, budget_id))
                    cur = conn.execute(
                        """
                        INSERT INTO purchase_orders
                        (po_number, vendor_id, budget_id, branch_id, title, author, isbn_issn, material_type,
                         call_number, subjects, quantity, unit_price, total_amount, order_template, marc_source, status, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending Approval', ?)
                        """,
                        (
                            po_number, vendor_id, budget_id, branch_id, title, author,
                            (data.get("isbn_issn") or "").strip(), data.get("material_type") or "Book",
                            (data.get("call_number") or "000.00").strip(), (data.get("subjects") or "").strip(),
                            qty, unit_price, total,
                            data.get("order_template") or "Standard Firm Order",
                            data.get("marc_source") or "Vendor MARC21",
                            date.today().isoformat(),
                        ),
                    )
                    self._send_json({"id": cur.lastrowid, "po_number": po_number, "message": f"Created {po_number} (${total:.2f} encumbered)."}, HTTPStatus.CREATED)
                elif m := re.fullmatch(r"/api/acquisitions/orders/(\d+)/status", path):
                    po_id = int(m.group(1))
                    new_status = data.get("status") or ""
                    self._send_json(update_po_status(conn, po_id, new_status))
                elif path == "/api/acquisitions/vendors":
                    name = (data.get("name") or "").strip()
                    if not name:
                        raise ApiError("Vendor name is required.")
                    cur = conn.execute(
                        "INSERT INTO vendors (name, contact_person, email, phone, lead_time_days, discount_pct) VALUES (?, ?, ?, ?, ?, ?)",
                        (
                            name, (data.get("contact_person") or "").strip(), (data.get("email") or "").strip(),
                            (data.get("phone") or "").strip(), int(data.get("lead_time_days") or 7), float(data.get("discount_pct") or 10.0),
                        ),
                    )
                    self._send_json({"id": cur.lastrowid, "message": f"Added vendor {name}."}, HTTPStatus.CREATED)
                elif path == "/api/acquisitions/budgets":
                    code = (data.get("fund_code") or "").strip().upper()
                    name = (data.get("name") or "").strip()
                    allocated = float(data.get("allocated") or 0)
                    if not code or not name or allocated <= 0:
                        raise ApiError("Fund code, name, and positive allocation are required.")
                    cur = conn.execute(
                        "INSERT INTO budgets (fund_code, name, fiscal_year, allocated, encumbered, expended) VALUES (?, ?, ?, ?, 0, 0)",
                        (code, name, (data.get("fiscal_year") or "FY 2026").strip(), round(allocated, 2)),
                    )
                    self._send_json({"id": cur.lastrowid, "message": f"Created budget fund {code} (${allocated:,.2f})."}, HTTPStatus.CREATED)
                elif m := re.fullmatch(r"/api/acquisitions/budgets/(\d+)/topup", path):
                    bid = int(m.group(1))
                    add_amt = float(data.get("amount") or 0)
                    if add_amt <= 0:
                        raise ApiError("Top-up amount must be positive.")
                    conn.execute("UPDATE budgets SET allocated = allocated + ? WHERE id = ?", (round(add_amt, 2), bid))
                    self._send_json({"message": f"Added ${add_amt:,.2f} to budget allocation."})
                elif path == "/api/serials/subscriptions":
                    title = (data.get("title") or "").strip()
                    issn = (data.get("issn") or "").strip()
                    if not title or not issn:
                        raise ApiError("Title and ISSN are required.")
                    cur = conn.execute(
                        """
                        INSERT INTO serial_subscriptions
                        (title, issn, publisher, vendor_id, branch_id, frequency, annual_cost, routing_list, status, start_date, end_date)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Active', ?, ?)
                        """,
                        (
                            title, issn, (data.get("publisher") or "").strip(),
                            int(data.get("vendor_id") or 3), int(data.get("branch_id") or 1),
                            data.get("frequency") or "Monthly", float(data.get("annual_cost") or 250.0),
                            (data.get("routing_list") or "Periodicals Reading Room").strip(),
                            data.get("start_date") or date.today().isoformat(),
                            data.get("end_date") or (date.today() + timedelta(days=365)).isoformat(),
                        ),
                    )
                    self._send_json({"id": cur.lastrowid, "message": f"Subscription '{title}' added."}, HTTPStatus.CREATED)
                elif path == "/api/serials/issues":
                    sub_id = int(data.get("subscription_id") or 0)
                    vol = (data.get("volume") or "").strip()
                    iss_no = (data.get("issue_number") or "").strip()
                    if not sub_id or not vol or not iss_no:
                        raise ApiError("Subscription, volume, and issue number are required.")
                    cur = conn.execute(
                        """
                        INSERT INTO serial_issues (subscription_id, volume, issue_number, expected_date, status, claim_count, notes)
                        VALUES (?, ?, ?, ?, 'Expected', 0, ?)
                        """,
                        (sub_id, vol, iss_no, data.get("expected_date") or date.today().isoformat(), (data.get("notes") or "").strip()),
                    )
                    self._send_json({"id": cur.lastrowid, "message": f"Scheduled {vol} {iss_no}."}, HTTPStatus.CREATED)
                elif m := re.fullmatch(r"/api/serials/issues/(\d+)/action", path):
                    iss_id = int(m.group(1))
                    action = data.get("action") or ""
                    issue = conn.execute("SELECT * FROM serial_issues WHERE id = ?", (iss_id,)).fetchone()
                    if not issue:
                        raise ApiError("Serial issue not found.", HTTPStatus.NOT_FOUND)
                    today_iso = date.today().isoformat()
                    if action == "checkin":
                        conn.execute(
                            "UPDATE serial_issues SET status = 'Checked In', received_date = ?, notes = 'Checked in & routed' WHERE id = ?",
                            (today_iso, iss_id),
                        )
                        msg = f"Checked in {issue['volume']} {issue['issue_number']}."
                    elif action == "claim":
                        conn.execute(
                            "UPDATE serial_issues SET status = 'Late / Claimed', claim_count = claim_count + 1, notes = 'Vendor claim sent' WHERE id = ?",
                            (iss_id,),
                        )
                        msg = f"Claim sent to vendor for {issue['volume']} {issue['issue_number']}."
                    elif action == "bindery":
                        conn.execute(
                            "UPDATE serial_issues SET status = 'At Bindery', notes = 'Sent for archival binding' WHERE id = ?",
                            (iss_id,),
                        )
                        msg = f"{issue['volume']} {issue['issue_number']} moved to bindery."
                    elif action == "bound":
                        conn.execute(
                            "UPDATE serial_issues SET status = 'Bound', notes = 'Bound & shelved in archive' WHERE id = ?",
                            (iss_id,),
                        )
                        msg = f"{issue['volume']} {issue['issue_number']} marked Bound."
                    else:
                        raise ApiError("Unknown serial issue action.")
                    self._send_json({"message": msg})
                else:
                    raise ApiError("Endpoint not found.", HTTPStatus.NOT_FOUND)
        except ApiError as exc:
            self._send_json({"error": exc.message}, exc.status)
        except sqlite3.IntegrityError as exc:
            self._send_json({"error": f"Database constraint error: {exc}"}, HTTPStatus.CONFLICT)
        except Exception as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_PUT(self) -> None:
        path = urlparse(self.path).path
        try:
            data = self._read_json_body()
            with db_session() as conn:
                if m := re.fullmatch(r"/api/catalog/(\d+)", path):
                    cid = int(m.group(1))
                    marc_json = _build_marc_json(data)
                    conn.execute(
                        """
                        UPDATE catalog_items
                        SET title = ?, subtitle = ?, author = ?, isbn_issn = ?, material_type = ?,
                            classification_scheme = ?, call_number = ?, subjects = ?, publisher = ?,
                            pub_year = ?, edition = ?, description = ?, marc21_json = ?
                        WHERE id = ?
                        """,
                        (
                            data["title"].strip(),
                            (data.get("subtitle") or "").strip(),
                            data["author"].strip(),
                            (data.get("isbn_issn") or "").strip(),
                            data.get("material_type") or "Book",
                            data.get("classification_scheme") or "Dewey Decimal",
                            data["call_number"].strip(),
                            (data.get("subjects") or "").strip(),
                            (data.get("publisher") or "").strip(),
                            int(data.get("pub_year") or date.today().year),
                            (data.get("edition") or "").strip(),
                            (data.get("description") or "").strip(),
                            marc_json,
                            cid,
                        ),
                    )
                    self._send_json({"message": "Catalog record updated."})
                elif m := re.fullmatch(r"/api/patrons/(\d+)", path):
                    pid = int(m.group(1))
                    cat = data.get("category") or "Adult"
                    rules = PATRON_CATEGORY_RULES[cat]
                    conn.execute(
                        """
                        UPDATE patrons
                        SET full_name = ?, email = ?, phone = ?, category = ?, branch_id = ?,
                            borrow_limit = ?, loan_days = ?, daily_fine = ?, status = ?, notes = ?
                        WHERE id = ?
                        """,
                        (
                            data["full_name"].strip(),
                            data["email"].strip(),
                            (data.get("phone") or "").strip(),
                            cat,
                            int(data.get("branch_id") or 1),
                            rules["borrow_limit"],
                            rules["loan_days"],
                            rules["daily_fine"],
                            data.get("status") or "Active",
                            (data.get("notes") or "").strip(),
                            pid,
                        ),
                    )
                    self._send_json({"message": "Patron profile updated."})
                else:
                    raise ApiError("Endpoint not found.", HTTPStatus.NOT_FOUND)
        except ApiError as exc:
            self._send_json({"error": exc.message}, exc.status)
        except Exception as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_PATCH(self) -> None:
        path = urlparse(self.path).path
        try:
            data = self._read_json_body()
            with db_session() as conn:
                if m := re.fullmatch(r"/api/copies/(\d+)", path):
                    cp_id = int(m.group(1))
                    copy = conn.execute("SELECT * FROM item_copies WHERE id = ?", (cp_id,)).fetchone()
                    if not copy:
                        raise ApiError("Copy not found.", HTTPStatus.NOT_FOUND)
                    new_status = data.get("status") or copy["status"]
                    if copy["status"] == "Checked Out" and new_status != "Checked Out":
                        raise ApiError("Check in the active loan before changing copy status.")
                    conn.execute(
                        """
                        UPDATE item_copies
                        SET branch_id = ?, shelf_location = ?, status = ?, condition = ?, last_audited_at = ?
                        WHERE id = ?
                        """,
                        (
                            int(data.get("branch_id") or copy["branch_id"]),
                            data.get("shelf_location") or copy["shelf_location"],
                            new_status,
                            data.get("condition") or copy["condition"],
                            date.today().isoformat(),
                            cp_id,
                        ),
                    )
                    self._send_json({"message": f"Copy {copy['barcode']} updated & audited."})
                elif m := re.fullmatch(r"/api/serials/subscriptions/(\d+)", path):
                    sub_id = int(m.group(1))
                    sub = conn.execute("SELECT * FROM serial_subscriptions WHERE id = ?", (sub_id,)).fetchone()
                    if not sub:
                        raise ApiError("Subscription not found.", HTTPStatus.NOT_FOUND)
                    conn.execute(
                        """
                        UPDATE serial_subscriptions
                        SET status = ?, routing_list = ?, frequency = ?, annual_cost = ?
                        WHERE id = ?
                        """,
                        (
                            data.get("status") or sub["status"],
                            data.get("routing_list") if data.get("routing_list") is not None else sub["routing_list"],
                            data.get("frequency") or sub["frequency"],
                            float(data.get("annual_cost") or sub["annual_cost"]),
                            sub_id,
                        ),
                    )
                    self._send_json({"message": f"Subscription '{sub['title']}' updated."})
                else:
                    raise ApiError("Endpoint not found.", HTTPStatus.NOT_FOUND)
        except ApiError as exc:
            self._send_json({"error": exc.message}, exc.status)
        except Exception as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_DELETE(self) -> None:
        path = urlparse(self.path).path
        try:
            with db_session() as conn:
                if m := re.fullmatch(r"/api/catalog/(\d+)", path):
                    cid = int(m.group(1))
                    active = conn.execute(
                        """
                        SELECT COUNT(*) FROM loans l
                        JOIN item_copies ic ON ic.id = l.copy_id
                        WHERE ic.catalog_id = ? AND l.status IN ('Active', 'Overdue')
                        """,
                        (cid,),
                    ).fetchone()[0]
                    if active > 0:
                        raise ApiError("Cannot delete a title that currently has checked-out copies.")
                    conn.execute("DELETE FROM catalog_items WHERE id = ?", (cid,))
                    self._send_json({"message": "Catalog record deleted."})
                elif m := re.fullmatch(r"/api/authorities/(\d+)", path):
                    aid = int(m.group(1))
                    conn.execute("DELETE FROM authority_terms WHERE id = ?", (aid,))
                    self._send_json({"message": "Authority term removed."})
                else:
                    raise ApiError("Endpoint not found.", HTTPStatus.NOT_FOUND)
        except ApiError as exc:
            self._send_json({"error": exc.message}, exc.status)
        except Exception as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)


def run_server(port: int = 8080) -> None:
    init_db()
    server = ThreadingHTTPServer(("127.0.0.1", port), LMSRequestHandler)
    print(f"LiberoCore LMS running at http://127.0.0.1:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", sys.argv[1] if len(sys.argv) > 1 else 8080))
    run_server(port)
