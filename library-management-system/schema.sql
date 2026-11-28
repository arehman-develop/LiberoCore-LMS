-- LiberoCore LMS Relational Database Schema (SQLite / ANSI SQL compatible)
-- Covers 14 normalized tables across 6 ILS domains:
--   1. Multi-Branch & Authority Control: branches, authority_terms
--   2. Cataloging & Inventory (MARC21 + Barcode/RFID): catalog_items, item_copies
--   3. Patrons & Circulation: patrons, loans, holds, fines, notices_log
--   4. Acquisitions & Fund Accounting: vendors, budgets, purchase_orders
--   5. Serials Management: serial_subscriptions, serial_issues

PRAGMA foreign_keys = ON;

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

-- Indexes for high-frequency lookups
CREATE INDEX IF NOT EXISTS idx_catalog_title_author ON catalog_items(title, author);
CREATE INDEX IF NOT EXISTS idx_catalog_isbn ON catalog_items(isbn_issn);
CREATE INDEX IF NOT EXISTS idx_copies_catalog_branch ON item_copies(catalog_id, branch_id, status);
CREATE INDEX IF NOT EXISTS idx_loans_patron_status ON loans(patron_id, status);
CREATE INDEX IF NOT EXISTS idx_loans_copy_status ON loans(copy_id, status);
CREATE INDEX IF NOT EXISTS idx_holds_catalog_status ON holds(catalog_id, status);
CREATE INDEX IF NOT EXISTS idx_fines_patron_status ON fines(patron_id, status);
CREATE INDEX IF NOT EXISTS idx_po_status ON purchase_orders(status);
CREATE INDEX IF NOT EXISTS idx_serial_issues_sub ON serial_issues(subscription_id, status);
