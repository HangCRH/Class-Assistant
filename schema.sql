CREATE TABLE IF NOT EXISTS roles (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    code        TEXT    NOT NULL UNIQUE,
    name        TEXT    NOT NULL UNIQUE,
    description TEXT    NOT NULL DEFAULT '',
    is_system   INTEGER NOT NULL DEFAULT 0 CHECK (is_system IN (0, 1)),
    created_at  TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS permissions (
    key         TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    group_name  TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS role_permissions (
    role_id        INTEGER NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
    permission_key TEXT    NOT NULL REFERENCES permissions(key) ON DELETE CASCADE,
    PRIMARY KEY (role_id, permission_key)
);

CREATE TABLE IF NOT EXISTS permission_implications (
    permission_key TEXT NOT NULL REFERENCES permissions(key) ON DELETE CASCADE,
    implied_key    TEXT NOT NULL REFERENCES permissions(key) ON DELETE CASCADE,
    PRIMARY KEY (permission_key, implied_key),
    CHECK (permission_key != implied_key)
);

CREATE TABLE IF NOT EXISTS students (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    student_no  TEXT    NOT NULL UNIQUE,
    name        TEXT    NOT NULL,
    group_name  TEXT    NOT NULL DEFAULT '',
    weight_mult REAL    NOT NULL DEFAULT 1.0,
    active      INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
);

CREATE TABLE IF NOT EXISTS accounts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT    NOT NULL UNIQUE,
    password_hash TEXT    NOT NULL,
    display_name  TEXT    NOT NULL DEFAULT '',
    type          TEXT    NOT NULL CHECK (type IN ('teacher', 'student')),
    role_id       INTEGER NOT NULL REFERENCES roles(id),
    subject       TEXT    NOT NULL DEFAULT '',
    student_id    INTEGER REFERENCES students(id) ON DELETE CASCADE,
    active        INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at    TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS user_sessions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    token        TEXT    NOT NULL UNIQUE,
    account_id   INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    created_at   TEXT    NOT NULL,
    last_seen_at TEXT    NOT NULL,
    expires_at   TEXT,
    ip           TEXT    NOT NULL DEFAULT '',
    user_agent   TEXT    NOT NULL DEFAULT '',
    device_label TEXT    NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS call_records (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    called_at  TEXT    NOT NULL,
    note       TEXT    NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS assignments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT    NOT NULL,
    due_date    TEXT    NOT NULL,
    description TEXT    NOT NULL DEFAULT '',
    subject     TEXT    NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS submissions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    assignment_id INTEGER NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
    student_id    INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    status        TEXT    NOT NULL CHECK (status IN ('submitted', 'late', 'missing', 'exempt')),
    UNIQUE (assignment_id, student_id)
);

CREATE TABLE IF NOT EXISTS subjects (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT    NOT NULL UNIQUE,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT    NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS exams (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT    NOT NULL,
    exam_date    TEXT    NOT NULL DEFAULT '',
    description  TEXT    NOT NULL DEFAULT '',
    status       TEXT    NOT NULL DEFAULT 'draft'
                 CHECK (status IN ('draft', 'published', 'locked')),
    created_by   INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
    created_at   TEXT    NOT NULL DEFAULT '',
    published_at TEXT    NOT NULL DEFAULT '',
    locked_at    TEXT    NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS exam_subjects (
    exam_id    INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    weight     REAL    NOT NULL DEFAULT 1,
    min_score  REAL    NOT NULL DEFAULT 0,
    max_score  REAL    NOT NULL DEFAULT 100,
    bonus_max  REAL    NOT NULL DEFAULT 0,
    PRIMARY KEY (exam_id, subject_id)
);

CREATE TABLE IF NOT EXISTS grade_items (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_id      INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    exam_id         INTEGER REFERENCES exams(id) ON DELETE CASCADE,
    parent_id       INTEGER REFERENCES grade_items(id) ON DELETE CASCADE,
    name            TEXT    NOT NULL,
    tag             TEXT    NOT NULL DEFAULT '',
    weight          REAL    NOT NULL DEFAULT 0,
    min_score       REAL    NOT NULL DEFAULT 0,
    max_score       REAL    NOT NULL DEFAULT 100,
    bonus_max       REAL    NOT NULL DEFAULT 0,
    include_in_total INTEGER NOT NULL DEFAULT 1 CHECK (include_in_total IN (0, 1)),
    sort_order      INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT    NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS grade_entries (
    grade_item_id INTEGER NOT NULL REFERENCES grade_items(id) ON DELETE CASCADE,
    student_id    INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    score         REAL,
    bonus         REAL    NOT NULL DEFAULT 0,
    status        TEXT    NOT NULL DEFAULT 'unset'
                  CHECK (status IN ('normal', 'absent', 'not_applicable', 'unset')),
    note          TEXT    NOT NULL DEFAULT '',
    updated_at    TEXT    NOT NULL DEFAULT '',
    PRIMARY KEY (grade_item_id, student_id)
);

CREATE TABLE IF NOT EXISTS grade_subentries (
    subitem_id INTEGER NOT NULL REFERENCES grade_items(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    score      REAL,
    PRIMARY KEY (subitem_id, student_id)
);

CREATE TABLE IF NOT EXISTS grade_levels (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_id INTEGER REFERENCES subjects(id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    min_score  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_accounts_student_id ON accounts(student_id)
    WHERE student_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_user_sessions_account ON user_sessions(account_id);
CREATE INDEX IF NOT EXISTS idx_user_sessions_token ON user_sessions(token);
CREATE INDEX IF NOT EXISTS idx_user_sessions_expires ON user_sessions(expires_at);

CREATE INDEX IF NOT EXISTS idx_call_records_student ON call_records(student_id);
CREATE INDEX IF NOT EXISTS idx_call_records_called_at ON call_records(called_at);
CREATE INDEX IF NOT EXISTS idx_submissions_student ON submissions(student_id);
CREATE INDEX IF NOT EXISTS idx_grade_items_subject ON grade_items(subject_id);
CREATE INDEX IF NOT EXISTS idx_grade_items_exam ON grade_items(exam_id);
CREATE INDEX IF NOT EXISTS idx_grade_items_parent ON grade_items(parent_id);
CREATE INDEX IF NOT EXISTS idx_grade_entries_student ON grade_entries(student_id);
CREATE INDEX IF NOT EXISTS idx_grade_subentries_student ON grade_subentries(student_id);
CREATE INDEX IF NOT EXISTS idx_grade_levels_subject ON grade_levels(subject_id);
