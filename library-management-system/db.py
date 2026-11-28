"""SQLite database initialization, seeding, and business-logic helpers for LiberoCore LMS."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from typing import Any, Iterator

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "library.db")

PATRON_CATEGORY_RULES: dict[str, dict[str, Any]] = {
    "Adult": {"borrow_limit": 8, "loan_days": 21, "daily_fine": 0.50, "max_renewals": 2},
    "Student": {"borrow_limit": 10, "loan_days": 14, "daily_fine": 0.25, "max_renewals": 2},
    "Faculty": {"borrow_limit": 25, "loan_days": 60, "daily_fine": 0.25, "max_renewals": 3},
    "Senior": {"borrow_limit": 10, "loan_days": 28, "daily_fine": 0.15, "max_renewals": 3},
    "Child": {"borrow_limit": 5, "loan_days": 14, "daily_fine": 0.10, "max_renewals": 2},
}


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def db_session() -> Iterator[sqlite3.Connection]:
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(row) for row in rows]


def init_db() -> None:
    with db_session() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS branches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                address TEXT NOT NULL,
                phone TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS authority_terms (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                term_type TEXT NOT NULL CHECK(term_type IN ('Author', 'Subject', 'Series')),
                preferred_term TEXT NOT NULL,
                see_also TEXT DEFAULT '',
                UNIQUE(term_type, preferred_term)
            );

            CREATE TABLE IF NOT EXISTS catalog_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                subtitle TEXT DEFAULT '',
                author TEXT NOT NULL,
                isbn_issn TEXT DEFAULT '',
                material_type TEXT NOT NULL CHECK(material_type IN ('Book', 'E-Book', 'Audiobook', 'DVD', 'Journal', 'Digital Media')),
                classification_scheme TEXT NOT NULL DEFAULT 'Dewey Decimal',
                call_number TEXT NOT NULL,
                subjects TEXT DEFAULT '',
                publisher TEXT DEFAULT '',
                pub_year INTEGER,
                language TEXT DEFAULT 'English',
                edition TEXT DEFAULT '',
                description TEXT DEFAULT '',
                marc21_json TEXT DEFAULT '{}',
                cover_accent TEXT DEFAULT '#1e3a5f',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS item_copies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                catalog_id INTEGER NOT NULL REFERENCES catalog_items(id) ON DELETE CASCADE,
                branch_id INTEGER NOT NULL REFERENCES branches(id),
                barcode TEXT NOT NULL UNIQUE,
                rfid_tag TEXT NOT NULL UNIQUE,
                accession_no TEXT NOT NULL UNIQUE,
                shelf_location TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Available'
                    CHECK(status IN ('Available', 'Checked Out', 'On Hold', 'In Processing', 'Lost', 'Damaged')),
                condition TEXT NOT NULL DEFAULT 'Good',
                last_audited_at TEXT
            );

            CREATE TABLE IF NOT EXISTS patrons (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                card_number TEXT NOT NULL UNIQUE,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL,
                phone TEXT DEFAULT '',
                category TEXT NOT NULL CHECK(category IN ('Adult', 'Student', 'Faculty', 'Senior', 'Child')),
                branch_id INTEGER NOT NULL REFERENCES branches(id),
                borrow_limit INTEGER NOT NULL DEFAULT 8,
                loan_days INTEGER NOT NULL DEFAULT 21,
                daily_fine REAL NOT NULL DEFAULT 0.50,
                status TEXT NOT NULL DEFAULT 'Active' CHECK(status IN ('Active', 'Suspended', 'Expired')),
                outstanding_fines REAL NOT NULL DEFAULT 0.0,
                notes TEXT DEFAULT '',
                joined_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS loans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                copy_id INTEGER NOT NULL REFERENCES item_copies(id),
                patron_id INTEGER NOT NULL REFERENCES patrons(id),
                checkout_date TEXT NOT NULL,
                due_date TEXT NOT NULL,
                return_date TEXT,
                renewal_count INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL CHECK(status IN ('Active', 'Returned', 'Overdue')),
                fine_accrued REAL NOT NULL DEFAULT 0.0
            );

            CREATE TABLE IF NOT EXISTS holds (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                catalog_id INTEGER NOT NULL REFERENCES catalog_items(id) ON DELETE CASCADE,
                patron_id INTEGER NOT NULL REFERENCES patrons(id),
                pickup_branch_id INTEGER NOT NULL REFERENCES branches(id),
                copy_id INTEGER REFERENCES item_copies(id),
                request_date TEXT NOT NULL,
                expiry_date TEXT,
                status TEXT NOT NULL CHECK(status IN ('Waiting', 'Ready for Pickup', 'Fulfilled', 'Cancelled'))
            );

            CREATE TABLE IF NOT EXISTS fines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                patron_id INTEGER NOT NULL REFERENCES patrons(id),
                loan_id INTEGER REFERENCES loans(id),
                reason TEXT NOT NULL,
                amount REAL NOT NULL,
                paid_amount REAL NOT NULL DEFAULT 0.0,
                status TEXT NOT NULL CHECK(status IN ('Unpaid', 'Paid', 'Waived')),
                created_at TEXT NOT NULL,
                resolved_at TEXT
            );

            CREATE TABLE IF NOT EXISTS notices_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                patron_id INTEGER NOT NULL REFERENCES patrons(id),
                channel TEXT NOT NULL CHECK(channel IN ('Email', 'SMS')),
                notice_type TEXT NOT NULL,
                subject TEXT NOT NULL,
                message TEXT NOT NULL,
                sent_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS vendors (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                contact_person TEXT NOT NULL,
                email TEXT NOT NULL,
                phone TEXT DEFAULT '',
                lead_time_days INTEGER NOT NULL DEFAULT 10,
                discount_pct REAL NOT NULL DEFAULT 15.0
            );

            CREATE TABLE IF NOT EXISTS budgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fund_code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                fiscal_year TEXT NOT NULL,
                allocated REAL NOT NULL,
                encumbered REAL NOT NULL DEFAULT 0.0,
                expended REAL NOT NULL DEFAULT 0.0
            );

            CREATE TABLE IF NOT EXISTS purchase_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                po_number TEXT NOT NULL UNIQUE,
                vendor_id INTEGER NOT NULL REFERENCES vendors(id),
                budget_id INTEGER NOT NULL REFERENCES budgets(id),
                branch_id INTEGER NOT NULL REFERENCES branches(id),
                title TEXT NOT NULL,
                author TEXT NOT NULL,
                isbn_issn TEXT DEFAULT '',
                material_type TEXT NOT NULL DEFAULT 'Book',
                call_number TEXT DEFAULT '000.00',
                subjects TEXT DEFAULT '',
                quantity INTEGER NOT NULL DEFAULT 1,
                unit_price REAL NOT NULL,
                total_amount REAL NOT NULL,
                order_template TEXT DEFAULT 'Standard Firm Order',
                marc_source TEXT DEFAULT 'Vendor MARC21',
                status TEXT NOT NULL CHECK(status IN ('Pending Approval', 'Ordered', 'Received & Cataloged', 'Cancelled')),
                created_at TEXT NOT NULL,
                received_at TEXT
            );

            CREATE TABLE IF NOT EXISTS serial_subscriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                issn TEXT NOT NULL,
                publisher TEXT NOT NULL,
                vendor_id INTEGER NOT NULL REFERENCES vendors(id),
                branch_id INTEGER NOT NULL REFERENCES branches(id),
                frequency TEXT NOT NULL CHECK(frequency IN ('Weekly', 'Monthly', 'Quarterly', 'Bi-Annual')),
                annual_cost REAL NOT NULL,
                routing_list TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'Active' CHECK(status IN ('Active', 'Paused', 'Expired')),
                start_date TEXT NOT NULL,
                end_date TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS serial_issues (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subscription_id INTEGER NOT NULL REFERENCES serial_subscriptions(id) ON DELETE CASCADE,
                volume TEXT NOT NULL,
                issue_number TEXT NOT NULL,
                expected_date TEXT NOT NULL,
                received_date TEXT,
                status TEXT NOT NULL CHECK(status IN ('Expected', 'Checked In', 'Late / Claimed', 'At Bindery', 'Bound')),
                claim_count INTEGER NOT NULL DEFAULT 0,
                notes TEXT DEFAULT ''
            );

            CREATE INDEX IF NOT EXISTS idx_catalog_title_author ON catalog_items(title, author);
            CREATE INDEX IF NOT EXISTS idx_catalog_isbn ON catalog_items(isbn_issn);
            CREATE INDEX IF NOT EXISTS idx_copies_catalog_branch ON item_copies(catalog_id, branch_id, status);
            CREATE INDEX IF NOT EXISTS idx_loans_patron_status ON loans(patron_id, status);
            CREATE INDEX IF NOT EXISTS idx_loans_copy_status ON loans(copy_id, status);
            CREATE INDEX IF NOT EXISTS idx_holds_catalog_status ON holds(catalog_id, status);
            CREATE INDEX IF NOT EXISTS idx_fines_patron_status ON fines(patron_id, status);
            CREATE INDEX IF NOT EXISTS idx_po_status ON purchase_orders(status);
            CREATE INDEX IF NOT EXISTS idx_serial_issues_sub ON serial_issues(subscription_id, status);
            """
        )

        existing_branches = conn.execute("SELECT COUNT(*) FROM branches").fetchone()[0]
        if existing_branches == 0:
            seed_data(conn)


def _marc(isbn: str, dewey: str, author: str, title: str, publisher: str, year: int, subject: str) -> str:
    return json.dumps(
        {
            "020": f"$a {isbn}",
            "082": f"$a {dewey}",
            "100": f"$a {author}",
            "245": f"$a {title}",
            "260": f"$b {publisher} $c {year}",
            "650": f"$a {subject}",
        }
    )


def seed_data(conn: sqlite3.Connection) -> None:
    today = date.today()
    now_iso = datetime.now().isoformat(timespec="seconds")

    # 1. Branches
    branches = [
        ("MAIN", "Central City Library", "100 Civic Plaza, Downtown", "(555) 234-1000"),
        ("ACAD", "Northside Academic Branch", "420 University Ave", "(555) 234-2200"),
        ("WEST", "Westgate Community Branch", "88 Oakridge Blvd", "(555) 234-3400"),
    ]
    conn.executemany("INSERT INTO branches (code, name, address, phone) VALUES (?, ?, ?, ?)", branches)

    # 2. Authority Terms
    authorities = [
        ("Author", "Martin, Robert C.", "Uncle Bob"),
        ("Author", "Kleppmann, Martin", ""),
        ("Author", "Frankl, Viktor E.", ""),
        ("Author", "Herbert, Frank", ""),
        ("Author", "Morrison, Toni", ""),
        ("Author", "Harari, Yuval Noah", ""),
        ("Author", "Norman, Don", ""),
        ("Author", "Sagan, Carl", ""),
        ("Subject", "Software Architecture", "Computer Science; Systems Design"),
        ("Subject", "Distributed Systems", "Databases; Cloud Computing"),
        ("Subject", "Science Fiction", "Speculative Fiction"),
        ("Subject", "Psychology & Philosophy", "Existentialism; Logotherapy"),
        ("Subject", "Library & Information Science", "Cataloging; Metadata"),
        ("Subject", "Human-Computer Interaction", "Usability; Design"),
        ("Subject", "World History", "Anthropology; Civilization"),
    ]
    conn.executemany(
        "INSERT INTO authority_terms (term_type, preferred_term, see_also) VALUES (?, ?, ?)",
        authorities,
    )

    # 3. Catalog Items (12 rich titles across multiple formats)
    catalog_seed = [
        ("Designing Data-Intensive Applications", "The Big Ideas Behind Reliable, Scalable, and Maintainable Systems", "Kleppmann, Martin", "978-1449373320", "Book", "Dewey Decimal", "005.74 KLE", "Distributed Systems; Databases", "O'Reilly Media", 2017, "English", "1st Ed.", "Foundational guide to modern distributed data architectures, consensus, and stream processing.", "#1e3a8a"),
        ("Clean Architecture", "A Craftsman's Guide to Software Structure and Design", "Martin, Robert C.", "978-0134494166", "Book", "Dewey Decimal", "005.12 MAR", "Software Architecture; Engineering", "Pearson", 2017, "English", "1st Ed.", "Universal rules of software architecture that dramatically improve developer productivity.", "#0f766e"),
        ("Dune", "Book One of the Dune Chronicles", "Herbert, Frank", "978-0441172719", "Book", "Dewey Decimal", "813.54 HER", "Science Fiction; Classics", "Ace Books", 1965, "English", "50th Anniversary", "Epic science fiction saga set on the desert planet Arrakis.", "#b45309"),
        ("The Design of Everyday Things", "Revised and Expanded Edition", "Norman, Don", "978-0465050659", "Book", "Dewey Decimal", "745.2 NOR", "Human-Computer Interaction; Design", "Basic Books", 2013, "English", "Revised Ed.", "Classic exploration of human-centered design, affordances, and signifiers.", "#4338ca"),
        ("Sapiens", "A Brief History of Humankind", "Harari, Yuval Noah", "978-0062316097", "Audiobook", "Dewey Decimal", "909 HAR", "World History; Anthropology", "HarperAudio", 2015, "English", "Unabridged", "Sweeping narrative of human evolution from the Stone Age to the twenty-first century.", "#7c2d12"),
        ("Cosmos", "A Personal Voyage", "Sagan, Carl", "978-0345539434", "DVD", "Library of Congress", "QB44.2 .S23", "Astronomy; Science", "Cosmos Studios", 2000, "English", "Collector's Ed.", "Thirteen-part landmark documentary series exploring the universe and scientific discovery.", "#312e81"),
        ("Beloved", "A Novel", "Morrison, Toni", "978-1400033416", "Book", "Dewey Decimal", "813.54 MOR", "American Literature; Historical Fiction", "Vintage", 2004, "English", "Reprint", "Pulitzer Prize-winning exploration of memory, freedom, and resilience.", "#831843"),
        ("Man's Search for Meaning", "Classic Edition", "Frankl, Viktor E.", "978-0807014271", "E-Book", "Dewey Decimal", "150.19 FRA", "Psychology & Philosophy; Memoir", "Beacon Press", 2006, "English", "Digital License", "Psychiatrist Viktor Frankl's memoir and introduction to logotherapy.", "#047857"),
        ("Metadata and Digital Libraries", "MARC21, RDA, and Linked Data Standards", "Taylor, Arlene G.", "978-1598849127", "Book", "Library of Congress", "Z666.7 .T39", "Library & Information Science; Cataloging", "Libraries Unlimited", 2020, "English", "4th Ed.", "Comprehensive reference on bibliographic organization, MARC21, and authority control.", "#1d4ed8"),
        ("The Pragmatic Programmer", "Your Journey to Mastery", "Thomas, David & Hunt, Andrew", "978-0135957059", "E-Book", "Dewey Decimal", "005.1 THO", "Software Architecture; Career", "Addison-Wesley", 2019, "English", "20th Anniversary", "Timeless software engineering practices for adaptable and maintainable code.", "#0f172a"),
        ("Atomic Habits", "An Easy & Proven Way to Build Good Habits", "Clear, James", "978-0735211292", "Audiobook", "Dewey Decimal", "158.1 CLE", "Psychology & Philosophy; Self-Improvement", "Penguin Audio", 2018, "English", "Unabridged", "Practical framework for habit formation and continuous improvement.", "#be123c"),
        ("Journal of Library Innovation", "Open Access Quarterly Archive", "Association of Research Libraries", "2154-8420", "Journal", "Library of Congress", "Z671 .J68", "Library & Information Science", "ARL Press", 2025, "English", "Vol. 16", "Peer-reviewed journal on modern ILS technology, OPAC discovery, and digital preservation.", "#0369a1"),
    ]

    catalog_ids: list[int] = []
    for item in catalog_seed:
        title, sub, author, isbn, mtype, scheme, call_no, subj, pub, yr, lang, ed, desc, color = item
        marc = _marc(isbn, call_no, author, title, pub, yr, subj)
        cur = conn.execute(
            """
            INSERT INTO catalog_items
            (title, subtitle, author, isbn_issn, material_type, classification_scheme, call_number,
             subjects, publisher, pub_year, language, edition, description, marc21_json, cover_accent, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (title, sub, author, isbn, mtype, scheme, call_no, subj, pub, yr, lang, ed, desc, marc, color, now_iso),
        )
        catalog_ids.append(cur.lastrowid)

    # 4. Item Copies (24 physical/digital copies across 3 branches)
    copies_seed = [
        (catalog_ids[0], 1, "LIB-10001", "RFID-A001", "ACC-2026-001", "Floor 2 • Tech Bay A", "Checked Out", "Good"),
        (catalog_ids[0], 2, "LIB-10002", "RFID-A002", "ACC-2026-002", "STEM Reference • S4", "Available", "Like New"),
        (catalog_ids[0], 3, "LIB-10003", "RFID-A003", "ACC-2026-003", "Main Stacks • B2", "Available", "Good"),
        (catalog_ids[1], 1, "LIB-10004", "RFID-A004", "ACC-2026-004", "Floor 2 • Tech Bay A", "Checked Out", "Good"),
        (catalog_ids[1], 2, "LIB-10005", "RFID-A005", "ACC-2026-005", "STEM Reference • S4", "Available", "Good"),
        (catalog_ids[2], 1, "LIB-10006", "RFID-A006", "ACC-2026-006", "Fiction Wing • F12", "Checked Out", "Fair"),
        (catalog_ids[2], 3, "LIB-10007", "RFID-A007", "ACC-2026-007", "Fiction Wing • F1", "On Hold", "Good"),
        (catalog_ids[3], 1, "LIB-10008", "RFID-A008", "ACC-2026-008", "Arts & Design • D3", "Available", "Good"),
        (catalog_ids[3], 2, "LIB-10009", "RFID-A009", "ACC-2026-009", "Design Studio • D1", "Available", "Like New"),
        (catalog_ids[4], 1, "LIB-10010", "RFID-A010", "ACC-2026-010", "Audio Alcove • AV2", "Checked Out", "Good"),
        (catalog_ids[4], 3, "LIB-10011", "RFID-A011", "ACC-2026-011", "Media Rack • M1", "Available", "Good"),
        (catalog_ids[5], 1, "LIB-10012", "RFID-A012", "ACC-2026-012", "Media Vault • DVD4", "Available", "Good"),
        (catalog_ids[6], 1, "LIB-10013", "RFID-A013", "ACC-2026-013", "Literature • L8", "Available", "Good"),
        (catalog_ids[6], 3, "LIB-10014", "RFID-A014", "ACC-2026-014", "Literature • L2", "Checked Out", "Fair"),
        (catalog_ids[7], 1, "LIB-10015", "RFID-E001", "ACC-2026-015", "OverDrive Digital Cloud", "Available", "Digital"),
        (catalog_ids[7], 2, "LIB-10016", "RFID-E002", "ACC-2026-016", "OverDrive Digital Cloud", "Available", "Digital"),
        (catalog_ids[8], 2, "LIB-10017", "RFID-A017", "ACC-2026-017", "LIS Reference • R1", "Available", "Like New"),
        (catalog_ids[8], 1, "LIB-10018", "RFID-A018", "ACC-2026-018", "Staff & LIS • R2", "In Processing", "New"),
        (catalog_ids[9], 1, "LIB-10019", "RFID-E003", "ACC-2026-019", "Cloud E-Shelf • E5", "Available", "Digital"),
        (catalog_ids[10], 1, "LIB-10020", "RFID-A020", "ACC-2026-020", "Audio Alcove • AV5", "Checked Out", "Good"),
        (catalog_ids[10], 3, "LIB-10021", "RFID-A021", "ACC-2026-021", "Media Rack • M3", "Available", "Good"),
        (catalog_ids[11], 2, "LIB-10022", "RFID-A022", "ACC-2026-022", "Periodicals Reading Room", "Available", "Good"),
    ]
    copy_ids: list[int] = []
    for c in copies_seed:
        cur = conn.execute(
            """
            INSERT INTO item_copies
            (catalog_id, branch_id, barcode, rfid_tag, accession_no, shelf_location, status, condition, last_audited_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (*c, (today - timedelta(days=12)).isoformat()),
        )
        copy_ids.append(cur.lastrowid)

    # 5. Patrons
    patrons_seed = [
        ("PAT-2026-001", "Elena Vance", "elena.vance@example.edu", "(555) 401-1101", "Faculty", 2, "Active", 0.0, "Computer Science Dept"),
        ("PAT-2026-002", "Marcus Thorne", "m.thorne@example.com", "(555) 401-2204", "Adult", 1, "Active", 3.50, "Avid sci-fi & history reader"),
        ("PAT-2026-003", "Amina Patel", "amina.patel@example.edu", "(555) 401-3309", "Student", 2, "Active", 0.0, "Graduate researcher"),
        ("PAT-2026-004", "Arthur Pendelton", "arthur.p@example.com", "(555) 401-4412", "Senior", 3, "Active", 0.0, "Large print & audiobooks"),
        ("PAT-2026-005", "Liam Chen", "liam.chen@example.com", "(555) 401-5518", "Student", 1, "Active", 2.25, "High school honors program"),
        ("PAT-2026-006", "Sofia Rodriguez", "sofia.r@example.com", "(555) 401-6620", "Adult", 3, "Suspended", 18.50, "Suspended pending overdue fine settlement"),
        ("PAT-2026-007", "Maya Lin", "maya.lin@example.com", "(555) 401-7731", "Child", 1, "Active", 0.0, "Guardian: David Lin"),
    ]
    patron_ids: list[int] = []
    for card, name, email, phone, cat, br_id, st, fines_bal, notes in patrons_seed:
        rules = PATRON_CATEGORY_RULES[cat]
        cur = conn.execute(
            """
            INSERT INTO patrons
            (card_number, full_name, email, phone, category, branch_id, borrow_limit, loan_days,
             daily_fine, status, outstanding_fines, notes, joined_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                card, name, email, phone, cat, br_id,
                rules["borrow_limit"], rules["loan_days"], rules["daily_fine"],
                st, fines_bal, notes, (today - timedelta(days=180)).isoformat(),
            ),
        )
        patron_ids.append(cur.lastrowid)

    # 6. Loans (active, overdue, and historical)
    loans_seed = [
        # copy_id, patron_id, checkout, due, return, renewals, status, fine
        (copy_ids[0], patron_ids[0], (today - timedelta(days=10)).isoformat(), (today + timedelta(days=50)).isoformat(), None, 0, "Active", 0.0),
        (copy_ids[3], patron_ids[2], (today - timedelta(days=6)).isoformat(), (today + timedelta(days=8)).isoformat(), None, 1, "Active", 0.0),
        (copy_ids[5], patron_ids[1], (today - timedelta(days=28)).isoformat(), (today - timedelta(days=7)).isoformat(), None, 0, "Overdue", 3.50),
        (copy_ids[9], patron_ids[4], (today - timedelta(days=23)).isoformat(), (today - timedelta(days=9)).isoformat(), None, 0, "Overdue", 2.25),
        (copy_ids[13], patron_ids[5], (today - timedelta(days=58)).isoformat(), (today - timedelta(days=37)).isoformat(), None, 0, "Overdue", 18.50),
        (copy_ids[19], patron_ids[3], (today - timedelta(days=5)).isoformat(), (today + timedelta(days=23)).isoformat(), None, 0, "Active", 0.0),
        # Historical returned loans for analytics
        (copy_ids[1], patron_ids[0], (today - timedelta(days=45)).isoformat(), (today - timedelta(days=15)).isoformat(), (today - timedelta(days=20)).isoformat(), 0, "Returned", 0.0),
        (copy_ids[7], patron_ids[2], (today - timedelta(days=35)).isoformat(), (today - timedelta(days=21)).isoformat(), (today - timedelta(days=22)).isoformat(), 0, "Returned", 0.0),
        (copy_ids[11], patron_ids[1], (today - timedelta(days=30)).isoformat(), (today - timedelta(days=9)).isoformat(), (today - timedelta(days=10)).isoformat(), 1, "Returned", 0.0),
        (copy_ids[14], patron_ids[3], (today - timedelta(days=25)).isoformat(), (today - timedelta(days=4)).isoformat(), (today - timedelta(days=6)).isoformat(), 0, "Returned", 0.0),
    ]
    loan_ids: list[int] = []
    for l in loans_seed:
        cur = conn.execute(
            """
            INSERT INTO loans (copy_id, patron_id, checkout_date, due_date, return_date, renewal_count, status, fine_accrued)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            l,
        )
        loan_ids.append(cur.lastrowid)

    # 7. Holds
    holds_seed = [
        (catalog_ids[2], patron_ids[2], 3, copy_ids[6], (today - timedelta(days=3)).isoformat(), (today + timedelta(days=4)).isoformat(), "Ready for Pickup"),
        (catalog_ids[0], patron_ids[4], 1, None, (today - timedelta(days=2)).isoformat(), None, "Waiting"),
        (catalog_ids[1], patron_ids[1], 1, None, (today - timedelta(days=1)).isoformat(), None, "Waiting"),
    ]
    conn.executemany(
        """
        INSERT INTO holds (catalog_id, patron_id, pickup_branch_id, copy_id, request_date, expiry_date, status)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        holds_seed,
    )

    # 8. Fines
    fines_seed = [
        (patron_ids[1], loan_ids[2], "Overdue Item: Dune (7 days late)", 3.50, 0.0, "Unpaid", today.isoformat(), None),
        (patron_ids[4], loan_ids[3], "Overdue Item: Sapiens (9 days late)", 2.25, 0.0, "Unpaid", today.isoformat(), None),
        (patron_ids[5], loan_ids[4], "Overdue Item: Beloved (37 days late)", 18.50, 0.0, "Unpaid", today.isoformat(), None),
        (patron_ids[0], loan_ids[6], "Late Return Fee (Settled)", 1.50, 1.50, "Paid", (today - timedelta(days=20)).isoformat(), (today - timedelta(days=19)).isoformat()),
    ]
    conn.executemany(
        """
        INSERT INTO fines (patron_id, loan_id, reason, amount, paid_amount, status, created_at, resolved_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        fines_seed,
    )

    # 9. Automated Notices Log
    notices_seed = [
        (patron_ids[1], "Email", "Overdue Notice", "Overdue Library Material: Dune", "Dear Marcus Thorne, your loan for 'Dune' (LIB-10006) was due 7 days ago. Accrued fine: $3.50.", now_iso),
        (patron_ids[2], "SMS", "Hold Ready", "Hold Ready for Pickup: Dune", "Hi Amina, your reserved copy of 'Dune' is ready at Westgate Community Branch until " + (today + timedelta(days=4)).isoformat(), now_iso),
        (patron_ids[5], "Email", "Final Overdue Warning", "Account Suspended - Overdue Balance $18.50", "Dear Sofia Rodriguez, please return 'Beloved' (LIB-10014) and settle $18.50 in fines.", now_iso),
    ]
    conn.executemany(
        "INSERT INTO notices_log (patron_id, channel, notice_type, subject, message, sent_at) VALUES (?, ?, ?, ?, ?, ?)",
        notices_seed,
    )

    # 10. Vendors
    vendors_seed = [
        ("Baker & Taylor Library Services", "Claire Donovan", "orders@bt-library.example", "(800) 555-0192", 7, 18.0),
        ("Ingram Content Group", "David Mercer", "academic@ingram.example", "(800) 555-0147", 5, 16.5),
        ("EBSCO Information Services", "Priya Nair", "serials@ebsco.example", "(800) 555-0188", 14, 10.0),
        ("OverDrive Digital Supply", "Jordan Blake", "licensing@overdrive.example", "(800) 555-0163", 1, 5.0),
    ]
    conn.executemany(
        "INSERT INTO vendors (name, contact_person, email, phone, lead_time_days, discount_pct) VALUES (?, ?, ?, ?, ?, ?)",
        vendors_seed,
    )

    # 11. Budgets
    budgets_seed = [
        ("FICT-2026", "Fiction & Popular Collection", "FY 2026", 45000.00, 3250.00, 18420.50),
        ("STEM-2026", "STEM & Academic Reference", "FY 2026", 62000.00, 4800.00, 29150.00),
        ("DIGI-2026", "E-Books & Digital Media Licenses", "FY 2026", 38000.00, 1500.00, 21400.00),
        ("SERL-2026", "Periodicals & Serial Subscriptions", "FY 2026", 28000.00, 0.00, 19850.00),
    ]
    conn.executemany(
        "INSERT INTO budgets (fund_code, name, fiscal_year, allocated, encumbered, expended) VALUES (?, ?, ?, ?, ?, ?)",
        budgets_seed,
    )

    # 12. Purchase Orders
    po_seed = [
        ("PO-2026-101", 2, 2, 2, "Foundations of AI Engineering", "Chip Huyen", "978-1098166304", "Book", "006.3 HUY", "Artificial Intelligence; Software Architecture", 4, 54.99, 219.96, "Academic Approval Plan", "Vendor MARC21", "Ordered", (today - timedelta(days=5)).isoformat(), None),
        ("PO-2026-102", 1, 1, 1, "Orbital", "Samantha Harvey", "978-0802163622", "Book", "823.92 HAR", "Literary Fiction", 3, 26.00, 78.00, "Popular Standing Order", "Vendor MARC21", "Pending Approval", (today - timedelta(days=2)).isoformat(), None),
        ("PO-2026-103", 4, 3, 1, "The Creative Act (Digital)", "Rick Rubin", "978-0593652886", "E-Book", "701.15 RUB", "Creativity; Arts", 2, 19.99, 39.98, "Digital Patron-Driven", "ONIX / MARC21", "Received & Cataloged", (today - timedelta(days=20)).isoformat(), (today - timedelta(days=18)).isoformat()),
    ]
    conn.executemany(
        """
        INSERT INTO purchase_orders
        (po_number, vendor_id, budget_id, branch_id, title, author, isbn_issn, material_type,
         call_number, subjects, quantity, unit_price, total_amount, order_template, marc_source, status, created_at, received_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        po_seed,
    )

    # 13. Serial Subscriptions & Issues
    serials_seed = [
        ("Nature", "0028-0836", "Springer Nature", 3, 2, "Weekly", 4250.00, "Dr. E. Vance -> Biology Dept -> Reading Room", "Active", "2026-01-01", "2026-12-31"),
        ("Library Journal", "0363-0277", "Media Source Inc.", 3, 1, "Monthly", 480.00, "Chief Librarian -> Cataloging Team -> Reference Desk", "Active", "2026-01-01", "2026-12-31"),
        ("MIT Technology Review", "1099-274X", "MIT Press", 3, 1, "Bi-Annual", 195.00, "Tech Innovation Lab -> Main Periodicals", "Active", "2026-01-01", "2026-12-31"),
        ("The Economist", "0013-0613", "The Economist Group", 3, 3, "Weekly", 620.00, "Westgate Reading Lounge", "Active", "2026-01-01", "2026-12-31"),
    ]
    sub_ids: list[int] = []
    for s in serials_seed:
        cur = conn.execute(
            """
            INSERT INTO serial_subscriptions
            (title, issn, publisher, vendor_id, branch_id, frequency, annual_cost, routing_list, status, start_date, end_date)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            s,
        )
        sub_ids.append(cur.lastrowid)

    issues_seed = [
        (sub_ids[0], "Vol. 635", "Issue 8041", (today - timedelta(days=14)).isoformat(), (today - timedelta(days=13)).isoformat(), "Checked In", 0, "Routed to STEM Reading Room"),
        (sub_ids[0], "Vol. 635", "Issue 8042", (today - timedelta(days=7)).isoformat(), None, "Late / Claimed", 1, "Claim #1 emailed to EBSCO"),
        (sub_ids[0], "Vol. 635", "Issue 8043", (today + timedelta(days=1)).isoformat(), None, "Expected", 0, ""),
        (sub_ids[1], "Vol. 151", "No. 10 (Oct)", (today - timedelta(days=30)).isoformat(), (today - timedelta(days=29)).isoformat(), "At Bindery", 0, "Batch #B-2026-09"),
        (sub_ids[1], "Vol. 151", "No. 11 (Nov)", (today - timedelta(days=3)).isoformat(), None, "Expected", 0, "Awaiting courier delivery"),
        (sub_ids[2], "Vol. 129", "No. 2", (today - timedelta(days=40)).isoformat(), (today - timedelta(days=39)).isoformat(), "Bound", 0, "Shelved in Archive"),
        (sub_ids[3], "Vol. 453", "Issue 9421", (today - timedelta(days=5)).isoformat(), (today - timedelta(days=4)).isoformat(), "Checked In", 0, "Westgate lounge display"),
    ]
    conn.executemany(
        """
        INSERT INTO serial_issues (subscription_id, volume, issue_number, expected_date, received_date, status, claim_count, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        issues_seed,
    )


def refresh_overdue_statuses(conn: sqlite3.Connection) -> None:
    """Ensure active loans past due_date are marked Overdue and fines are synchronized."""
    today = date.today()
    rows = conn.execute(
        """
        SELECT l.id, l.due_date, l.patron_id, l.status, l.fine_accrued,
               p.daily_fine, c.title
        FROM loans l
        JOIN patrons p ON p.id = l.patron_id
        JOIN item_copies ic ON ic.id = l.copy_id
        JOIN catalog_items c ON c.id = ic.catalog_id
        WHERE l.status IN ('Active', 'Overdue')
        """
    ).fetchall()

    for row in rows:
        due = date.fromisoformat(row["due_date"])
        if today > due:
            overdue_days = (today - due).days
            accrued = round(overdue_days * row["daily_fine"], 2)
            conn.execute(
                "UPDATE loans SET status = 'Overdue', fine_accrued = ? WHERE id = ?",
                (accrued, row["id"]),
            )
            existing_fine = conn.execute(
                "SELECT id, status FROM fines WHERE loan_id = ?", (row["id"],)
            ).fetchone()
            reason = f"Overdue Item: {row['title']} ({overdue_days} days late)"
            if existing_fine is None:
                conn.execute(
                    """
                    INSERT INTO fines (patron_id, loan_id, reason, amount, paid_amount, status, created_at)
                    VALUES (?, ?, ?, ?, 0.0, 'Unpaid', ?)
                    """,
                    (row["patron_id"], row["id"], reason, accrued, today.isoformat()),
                )
            elif existing_fine["status"] == "Unpaid":
                conn.execute(
                    "UPDATE fines SET amount = ?, reason = ? WHERE id = ?",
                    (accrued, reason, existing_fine["id"]),
                )

    # Recompute each patron's outstanding_fines from unpaid fines
    conn.execute(
        """
        UPDATE patrons
        SET outstanding_fines = COALESCE(
            (SELECT ROUND(SUM(amount - paid_amount), 2)
             FROM fines WHERE fines.patron_id = patrons.id AND fines.status = 'Unpaid'),
            0.0
        )
        """
    )


def get_dashboard_summary(conn: sqlite3.Connection) -> dict[str, Any]:
    refresh_overdue_statuses(conn)

    total_titles = conn.execute("SELECT COUNT(*) FROM catalog_items").fetchone()[0]
    total_copies = conn.execute("SELECT COUNT(*) FROM item_copies").fetchone()[0]
    available_copies = conn.execute("SELECT COUNT(*) FROM item_copies WHERE status = 'Available'").fetchone()[0]
    active_loans = conn.execute("SELECT COUNT(*) FROM loans WHERE status IN ('Active', 'Overdue')").fetchone()[0]
    overdue_loans = conn.execute("SELECT COUNT(*) FROM loans WHERE status = 'Overdue'").fetchone()[0]
    ready_holds = conn.execute("SELECT COUNT(*) FROM holds WHERE status = 'Ready for Pickup'").fetchone()[0]
    waiting_holds = conn.execute("SELECT COUNT(*) FROM holds WHERE status = 'Waiting'").fetchone()[0]
    total_patrons = conn.execute("SELECT COUNT(*) FROM patrons").fetchone()[0]
    unpaid_fines = conn.execute(
        "SELECT COALESCE(ROUND(SUM(amount - paid_amount), 2), 0.0) FROM fines WHERE status = 'Unpaid'"
    ).fetchone()[0]
    late_serials = conn.execute("SELECT COUNT(*) FROM serial_issues WHERE status = 'Late / Claimed'").fetchone()[0]

    by_material = rows_to_dicts(
        conn.execute(
            """
            SELECT c.material_type AS label, COUNT(ic.id) AS count
            FROM catalog_items c
            LEFT JOIN item_copies ic ON ic.catalog_id = c.id
            GROUP BY c.material_type
            ORDER BY count DESC
            """
        ).fetchall()
    )

    by_branch = rows_to_dicts(
        conn.execute(
            """
            SELECT b.name AS branch, b.code,
                   COUNT(ic.id) AS total_copies,
                   SUM(CASE WHEN ic.status = 'Available' THEN 1 ELSE 0 END) AS available_copies,
                   SUM(CASE WHEN ic.status = 'Checked Out' THEN 1 ELSE 0 END) AS checked_out
            FROM branches b
            LEFT JOIN item_copies ic ON ic.branch_id = b.id
            GROUP BY b.id
            """
        ).fetchall()
    )

    budgets = rows_to_dicts(conn.execute("SELECT * FROM budgets ORDER BY id").fetchall())

    recent_loans = rows_to_dicts(
        conn.execute(
            """
            SELECT l.id, l.checkout_date, l.due_date, l.status, l.fine_accrued,
                   ic.barcode, c.title, p.full_name AS patron_name, p.card_number
            FROM loans l
            JOIN item_copies ic ON ic.id = l.copy_id
            JOIN catalog_items c ON c.id = ic.catalog_id
            JOIN patrons p ON p.id = l.patron_id
            ORDER BY l.id DESC LIMIT 6
            """
        ).fetchall()
    )

    return {
        "kpis": {
            "total_titles": total_titles,
            "total_copies": total_copies,
            "available_copies": available_copies,
            "active_loans": active_loans,
            "overdue_loans": overdue_loans,
            "ready_holds": ready_holds,
            "waiting_holds": waiting_holds,
            "total_patrons": total_patrons,
            "unpaid_fines": unpaid_fines,
            "late_serials": late_serials,
        },
        "by_material": by_material,
        "by_branch": by_branch,
        "budgets": budgets,
        "recent_loans": recent_loans,
    }


def get_schema_metadata(conn: sqlite3.Connection) -> dict[str, Any]:
    """Introspect live SQLite tables, columns, foreign keys, indexes, and row counts."""
    tables = rows_to_dicts(
        conn.execute(
            """
            SELECT name, sql FROM sqlite_master
            WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
            ORDER BY name
            """
        ).fetchall()
    )
    enriched: list[dict[str, Any]] = []
    relationships: list[dict[str, str]] = []

    for tbl in tables:
        name = tbl["name"]
        cols = rows_to_dicts(conn.execute(f"PRAGMA table_info('{name}')").fetchall())
        fks = rows_to_dicts(conn.execute(f"PRAGMA foreign_key_list('{name}')").fetchall())
        idxs = rows_to_dicts(conn.execute(f"PRAGMA index_list('{name}')").fetchall())
        row_count = conn.execute(f"SELECT COUNT(*) FROM '{name}'").fetchone()[0]
        for fk in fks:
            relationships.append(
                {
                    "from_table": name,
                    "from_col": fk["from"],
                    "to_table": fk["table"],
                    "to_col": fk["to"],
                }
            )
        enriched.append(
            {
                "name": name,
                "row_count": row_count,
                "columns": cols,
                "foreign_keys": fks,
                "indexes": idxs,
                "sql": tbl["sql"],
            }
        )

    return {"tables": enriched, "relationships": relationships}

