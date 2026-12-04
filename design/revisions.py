from design.drafts import Draft, label


def init_revisions(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS revisions (
            edition INTEGER PRIMARY KEY, class_id TEXT NOT NULL, revision_id TEXT NOT NULL,
            red INTEGER, blue INTEGER, source TEXT NOT NULL,
            temporary INTEGER NOT NULL DEFAULT 0, retired INTEGER NOT NULL DEFAULT 0,
            UNIQUE (class_id, revision_id)
        );
        CREATE TABLE IF NOT EXISTS current_revisions (
            class_id TEXT PRIMARY KEY, revision_id TEXT NOT NULL,
            FOREIGN KEY (class_id, revision_id) REFERENCES revisions (class_id, revision_id)
        );
    ''')
    columns = {row[1] for row in db.execute('PRAGMA table_info(revisions)')}
    if 'temporary' not in columns:
        db.execute('ALTER TABLE revisions ADD COLUMN temporary INTEGER NOT NULL DEFAULT 0')
    if 'retired' not in columns:
        db.execute('ALTER TABLE revisions ADD COLUMN retired INTEGER NOT NULL DEFAULT 0')


def _row_to_draft(row, key):
    red, blue, source, edition, temporary, retired = row
    return Draft(*key, {'red': red, 'blue': blue}, source, edition,
                 temporary=bool(temporary), retired=bool(retired))


def load_revision(db, class_id, revision_id):
    key = (label(class_id, '班次'), label(revision_id, '稿号'))
    row = db.execute('SELECT red, blue, source, edition, temporary, retired FROM revisions '
                     'WHERE class_id=? AND revision_id=?', key).fetchone()
    if row is None:
        raise LookupError('该班没有指定修订')
    return _row_to_draft(row, key)


def load_current_revision(db, class_id):
    row = db.execute('SELECT revision_id FROM current_revisions WHERE class_id=?',
                     (label(class_id, '班次'),)).fetchone()
    if row is None:
        raise LookupError('班次没有现行稿')
    return load_revision(db, class_id, row[0])


def load_current_revision_id(db, class_id):
    row = db.execute('SELECT revision_id FROM current_revisions WHERE class_id=?',
                     (label(class_id, '班次'),)).fetchone()
    return row[0] if row else None


def has_temporary_revision(db, class_id):
    """该班是否发行过临时稿（含已退档的临时稿）。"""
    return db.execute('SELECT 1 FROM revisions WHERE class_id=? AND temporary=1 LIMIT 1',
                      (label(class_id, '班次'),)).fetchone() is not None


def save_revision(db, draft):
    exists = db.execute('SELECT 1 FROM revisions WHERE class_id=? AND revision_id=?',
                        (draft.class_id, draft.revision_id)).fetchone()
    if exists:
        raise ValueError('稿号已经使用')
    db.execute('''INSERT INTO revisions
                 (class_id, revision_id, red, blue, source, temporary, retired)
                 VALUES (?, ?, ?, ?, ?, ?, ?)''',
               (draft.class_id, draft.revision_id, draft.positions['red'],
                draft.positions['blue'], draft.source, int(draft.temporary),
                int(draft.retired)))
    return load_revision(db, draft.class_id, draft.revision_id)


def mark_revision_retired(db, class_id, revision_id):
    cursor = db.execute('UPDATE revisions SET retired=1 '
                        'WHERE class_id=? AND revision_id=? AND temporary=1',
                        (label(class_id, '班次'), label(revision_id, '稿号')))
    if cursor.rowcount == 0:
        raise LookupError('该班没有指定临时稿')


def set_current_revision(db, draft):
    db.execute('INSERT INTO current_revisions VALUES (?, ?) ON CONFLICT(class_id) '
               'DO UPDATE SET revision_id=excluded.revision_id', (draft.class_id, draft.revision_id))
