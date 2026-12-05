import json
from dataclasses import dataclass


@dataclass(frozen=True)
class SealedBook:
    id: int
    entries: tuple[dict, ...]


def init_register(db):
    db.execute('''CREATE TABLE IF NOT EXISTS handoff_books (
        id INTEGER PRIMARY KEY, snapshot TEXT NOT NULL
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS handed_mounts (
        mount_id INTEGER PRIMARY KEY REFERENCES mounts(id),
        book_id INTEGER NOT NULL REFERENCES handoff_books(id)
    )''')


def append_book(db, entries: list[dict]) -> SealedBook:
    if not db.in_transaction:
        raise RuntimeError('交班册和已交关联必须在同一事务内签存')
    snapshot = json.dumps(entries, ensure_ascii=False)
    cursor = db.execute('INSERT INTO handoff_books (snapshot) VALUES (?)', (snapshot,))
    book_id = cursor.lastrowid
    db.executemany('INSERT INTO handed_mounts (mount_id, book_id) VALUES (?, ?)',
                   [(entry['mount_id'], book_id) for entry in entries])
    return SealedBook(book_id, tuple(json.loads(snapshot)))


def read_book(db, book_id: int) -> SealedBook:
    row = db.execute('SELECT snapshot FROM handoff_books WHERE id = ?', (book_id,)).fetchone()
    if row is None:
        raise KeyError('未知交班号')
    return SealedBook(book_id, tuple(json.loads(row['snapshot'])))


def find_mount_handoff(db, mount_id: int) -> int | None:
    row = db.execute('SELECT book_id FROM handed_mounts WHERE mount_id = ?', (mount_id,)).fetchone()
    return row['book_id'] if row is not None else None
