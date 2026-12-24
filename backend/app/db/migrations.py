# Additive schema changes for tables that already exist. Base.metadata.create_all() creates
# new tables but never adds columns to existing ones, so new columns are added here.
# Safe to run on every startup: only columns that are missing are added.
from sqlalchemy import inspect, text

# table -> [(column, SQL type)] ; types valid on both SQLite and PostgreSQL
ADDED_COLUMNS = {
    "document_requests": [          # Student Services V3: leaving documents
        ("amount", "INTEGER"),          # fee charged for this request (rupees)
        ("payment_id", "INTEGER"),      # payments.id once a fee is involved
        ("fulfilment", "VARCHAR"),      # "generated" (PDF from the portal) | "upload" (Exam Cell uploads it)
        ("issued_file", "VARCHAR"),     # stored name of the uploaded final document
        ("dispatch", "JSON"),           # {"mode", "tracking", "at", "by"} for postal / WES delivery
        ("pilot_run", "VARCHAR"),       # generated pilot data: never a valid certificate
        ("auto", "JSON"),               # automatic checks and the route they chose
        ("revoked", "JSON"),            # a certificate cancelled after it was issued
    ],
    "announcements": [              # Notices for everyone: who a notice is for
        ("audience", "VARCHAR"),        # all | students | staff (NULL on old rows = all)
        ("year", "INTEGER"),
        ("section", "VARCHAR"),
        ("author_name", "VARCHAR"),
        ("pilot_run", "VARCHAR"),
    ],
    "attendance_sessions": [("pilot_run", "VARCHAR")],   # generated pilot data, removable in one go
    "attendance_groups": [("pilot_run", "VARCHAR")],
    "substitutions": [("pilot_run", "VARCHAR")],
    "users": [                      # temporary passwords (created accounts, admin resets) must be changed
        ("must_change_password", "BOOLEAN DEFAULT 0"),
        ("token_version", "INTEGER DEFAULT 0"),   # a password change or reset signs out every older login
        ("totp_enabled", "BOOLEAN DEFAULT FALSE"),   # second login step: authenticator-app codes
        ("totp_secret", "VARCHAR"),
        ("totp_last_step", "INTEGER DEFAULT 0"),
        ("totp_recovery", "VARCHAR"),
    ],
    "admission_documents": [        # joining: the date on a certificate, and copy sets handed in
        ("issued_on", "DATE"),
        ("copies_received", "INTEGER DEFAULT 0"),
    ],
    "obe_courses": [                # NBA SAR 2025: SDGs and complex-problem attributes a course addresses
        ("sdgs", "VARCHAR"),
        ("cep", "VARCHAR"),
    ],
    "obe_questions": [("bloom", "VARCHAR")],                 # Bloom's level of each question (optional sheet row)
    "obe_settings": [("po_direct_weight", "FLOAT DEFAULT 0.8")],
    "student_profiles": [           # what the student wants to be called (greetings), if not their given name
        ("preferred_name", "VARCHAR"),
    ],
}


def ensure_columns(engine) -> list[str]:
    added = []
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table, columns in ADDED_COLUMNS.items():
            if table not in existing_tables:
                continue  # create_all() makes it with every column
            present = {c["name"] for c in inspector.get_columns(table)}
            for name, sql_type in columns:
                if name not in present:
                    conn.execute(text(f'ALTER TABLE {table} ADD COLUMN {name} {sql_type}'))
                    added.append(f"{table}.{name}")
    return added
