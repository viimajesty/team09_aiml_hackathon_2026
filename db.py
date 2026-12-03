import sqlite3
from pathlib import Path
from werkzeug.security import generate_password_hash

DB_PATH = Path(__file__).resolve().parent / "department_hub.db"

def get_db():
    db=sqlite3.connect(DB_PATH)
    db.row_factory=sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db

def init_db():
    db=get_db()
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users(
      id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
      password_hash TEXT NOT NULL, role TEXT NOT NULL, roll_no TEXT,
      created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS documents(
      id INTEGER PRIMARY KEY AUTOINCREMENT, original_name TEXT NOT NULL,
      stored_name TEXT NOT NULL, sha256 TEXT NOT NULL, extracted_text TEXT,
      category TEXT NOT NULL, group_name TEXT NOT NULL, confidence REAL DEFAULT 0,
      doc_date TEXT, names TEXT, roll_no TEXT, reference_no TEXT, amount TEXT,
      metadata_json TEXT, uploaded_by TEXT, created_at TEXT NOT NULL,
      needs_review INTEGER DEFAULT 0, archived INTEGER DEFAULT 0, deleted INTEGER DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS document_versions(
      id INTEGER PRIMARY KEY AUTOINCREMENT, document_id INTEGER NOT NULL,
      version_no INTEGER NOT NULL, stored_name TEXT NOT NULL, sha256 TEXT NOT NULL,
      uploaded_by TEXT, created_at TEXT NOT NULL,
      FOREIGN KEY(document_id) REFERENCES documents(id)
    );
    CREATE TABLE IF NOT EXISTS audit_logs(
      id INTEGER PRIMARY KEY AUTOINCREMENT, actor TEXT NOT NULL, action TEXT NOT NULL,
      document_id INTEGER, details TEXT, created_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_docs_category ON documents(category);
    CREATE INDEX IF NOT EXISTS idx_docs_date ON documents(doc_date);
    CREATE INDEX IF NOT EXISTS idx_docs_hash ON documents(sha256);
    """)
    # SQLite FTS5 index; triggers keep it in sync.
    try:
        db.executescript("""
        CREATE VIRTUAL TABLE IF NOT EXISTS document_search USING fts5(
          original_name, extracted_text, category, reference_no, roll_no,
          content='documents', content_rowid='id'
        );
        CREATE TRIGGER IF NOT EXISTS docs_ai AFTER INSERT ON documents BEGIN
          INSERT INTO document_search(rowid,original_name,extracted_text,category,reference_no,roll_no)
          VALUES(new.id,new.original_name,new.extracted_text,new.category,new.reference_no,new.roll_no);
        END;
        CREATE TRIGGER IF NOT EXISTS docs_au AFTER UPDATE ON documents BEGIN
          INSERT INTO document_search(document_search,rowid,original_name,extracted_text,category,reference_no,roll_no)
          VALUES('delete',old.id,old.original_name,old.extracted_text,old.category,old.reference_no,old.roll_no);
          INSERT INTO document_search(rowid,original_name,extracted_text,category,reference_no,roll_no)
          VALUES(new.id,new.original_name,new.extracted_text,new.category,new.reference_no,new.roll_no);
        END;
        """)
    except sqlite3.OperationalError:
        pass
    if not db.execute("SELECT id FROM users WHERE username='admin'").fetchone():
        db.execute("INSERT INTO users(username,password_hash,role,created_at) VALUES(?,?,?,?)",
                   ("admin",generate_password_hash("ChangeMe123!"),"Admin","bootstrap"))
    db.commit(); db.close()
