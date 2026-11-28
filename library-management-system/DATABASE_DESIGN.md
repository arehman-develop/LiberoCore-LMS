# LiberoCore LMS — Relational Database Design

The database (`library.db`, SQLite with `PRAGMA foreign_keys = ON`) uses **14 normalized tables** organized across five Integrated Library System (ILS) domains inspired by [Libero LMS](https://liberolms.com/understanding-the-library-management-system/).

## Entity-Relationship Diagram

```mermaid
erDiagram
    branches ||--o{ item_copies : "houses"
    branches ||--o{ patrons : "home_branch"
    branches ||--o{ holds : "pickup_branch"
    branches ||--o{ purchase_orders : "receives"
    branches ||--o{ serial_subscriptions : "subscribes"

    catalog_items ||--o{ item_copies : "has_copies"
    catalog_items ||--o{ holds : "reserved_in"

    patrons ||--o{ loans : "borrows"
    patrons ||--o{ holds : "places"
    patrons ||--o{ fines : "owes"
    patrons ||--o{ notices_log : "receives"

    item_copies ||--o{ loans : "circulates"
    item_copies ||--o{ holds : "assigned_to"
    loans ||--o{ fines : "accrues"

    vendors ||--o{ purchase_orders : "fulfills"
    vendors ||--o{ serial_subscriptions : "supplies"
    budgets ||--o{ purchase_orders : "funds"

    serial_subscriptions ||--o{ serial_issues : "tracks"
```

## Domain Tables

1. **Multi-Branch & Authority Control**
   - `branches` (`id`, `code`, `name`, `address`, `phone`)
   - `authority_terms` (`id`, `term_type` [`Author|Subject|Series`], `preferred_term`, `see_also`)
2. **Cataloging & Inventory (MARC21 + Barcode/RFID)**
   - `catalog_items` (`id`, `title`, `subtitle`, `author`, `isbn_issn`, `material_type`, `classification_scheme`, `call_number`, `subjects`, `publisher`, `pub_year`, `language`, `edition`, `description`, `marc21_json`, `cover_accent`, `created_at`)
   - `item_copies` (`id`, `catalog_id` FK, `branch_id` FK, `barcode` UNIQUE, `rfid_tag` UNIQUE, `accession_no` UNIQUE, `shelf_location`, `status`, `condition`, `last_audited_at`)
3. **Patrons, Circulation, Holds, Fines & Notices**
   - `patrons` (`id`, `card_number` UNIQUE, `full_name`, `email`, `phone`, `category`, `branch_id` FK, `borrow_limit`, `loan_days`, `daily_fine`, `status`, `outstanding_fines`, `notes`, `joined_at`)
   - `loans` (`id`, `copy_id` FK, `patron_id` FK, `checkout_date`, `due_date`, `return_date`, `renewal_count`, `status`, `fine_accrued`)
   - `holds` (`id`, `catalog_id` FK, `patron_id` FK, `pickup_branch_id` FK, `copy_id` FK, `request_date`, `expiry_date`, `status`)
   - `fines` (`id`, `patron_id` FK, `loan_id` FK, `reason`, `amount`, `paid_amount`, `status`, `created_at`, `resolved_at`)
   - `notices_log` (`id`, `patron_id` FK, `channel` [`Email|SMS`], `notice_type`, `subject`, `message`, `sent_at`)
4. **Acquisitions & Fund Accounting**
   - `vendors` (`id`, `name`, `contact_person`, `email`, `phone`, `lead_time_days`, `discount_pct`)
   - `budgets` (`id`, `fund_code` UNIQUE, `name`, `fiscal_year`, `allocated`, `encumbered`, `expended`)
   - `purchase_orders` (`id`, `po_number` UNIQUE, `vendor_id` FK, `budget_id` FK, `branch_id` FK, `title`, `author`, `isbn_issn`, `material_type`, `call_number`, `subjects`, `quantity`, `unit_price`, `total_amount`, `order_template`, `marc_source`, `status`, `created_at`, `received_at`)
5. **Serials & Periodicals**
   - `serial_subscriptions` (`id`, `title`, `issn`, `publisher`, `vendor_id` FK, `branch_id` FK, `frequency`, `annual_cost`, `routing_list`, `status`, `start_date`, `end_date`)
   - `serial_issues` (`id`, `subscription_id` FK, `volume`, `issue_number`, `expected_date`, `received_date`, `status`, `claim_count`, `notes`)

See [schema.sql](file:///C:/Users/Rehman%202007/.gemini/antigravity/scratch/library-management-system/schema.sql) for complete DDL and performance indexes.
