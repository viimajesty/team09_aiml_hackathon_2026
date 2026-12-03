import os, csv, io, json, hashlib, uuid, random
from pathlib import Path
from datetime import datetime, timezone
from functools import wraps

from flask import Flask, request, redirect, url_for, render_template, flash, session, send_from_directory, Response, abort
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

from db import init_db, get_db
from services.ocr import extract_text
from services.extractor import extract_metadata
from services.classifier import classify_document, CATEGORIES, GROUPS

ROOT = Path(__file__).resolve().parent
UPLOAD_DIR = ROOT / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)
ALLOWED = {"pdf", "png", "jpg", "jpeg", "tif", "tiff", "webp"}
MAX_FILE_SIZE = 20 * 1024 * 1024
MAX_BATCH_FILES=20
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "CHANGE-THIS-SECRET-KEY-BEFORE-DEPLOYMENT")
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024
init_db()

def now():
    return datetime.now(timezone.utc).isoformat()

def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    db = get_db()
    user = db.execute("SELECT id, username, role, roll_no FROM users WHERE id=?", (uid,)).fetchone()
    db.close()
    return user

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            return redirect(url_for("login", next=request.path))
        return fn(*args, **kwargs)
    return wrapper

def roles_required(*roles):
    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user:
                return redirect(url_for("login"))
            if user["role"] not in roles:
                abort(403)
            return fn(*args, **kwargs)
        return wrapper
    return deco

def can_view(user, doc):
    role = user["role"]
    if role == "Admin":
        return True
    if role == "Student":
        allowed = {"Internship", "Scholarship", "BTech Project"}
        return doc["category"] in allowed and bool(user["roll_no"]) and doc["roll_no"] == user["roll_no"]
    if role == "Faculty":
        return doc["group_name"] in {"Faculty", "Students"}
    if role == "Staff":
        return doc["group_name"] != "Restricted"
    if role == "Viewer":
        return doc["group_name"] != "Restricted" and doc["category"] != "UFM"
    return False

def audit(db, actor, action, doc_id=None, details=None):
    db.execute(
        "INSERT INTO audit_logs(actor, action, document_id, details, created_at) VALUES(?,?,?,?,?)",
        (actor["username"] if actor else "system", action, doc_id, json.dumps(details or {}, ensure_ascii=False), now())
    )

@app.context_processor
def inject_globals():
    return {"logged_in_user": current_user(), "categories": CATEGORIES}

@app.route("/")
def index():
    if not current_user():
        return redirect(url_for("login"))
    db = get_db()
    user = current_user()
    if user["role"] == "Student":
        rows = db.execute("SELECT * FROM documents ORDER BY created_at DESC LIMIT 100").fetchall()
        docs = [d for d in rows if can_view(user, d)]
    else:
        docs = db.execute("SELECT * FROM documents ORDER BY created_at DESC LIMIT 100").fetchall()
        docs = [d for d in docs if can_view(user, d)]
    counts = db.execute("SELECT category, COUNT(*) n FROM documents WHERE archived=0 GROUP BY category").fetchall()
    pending = db.execute("SELECT COUNT(*) n FROM documents WHERE needs_review=1 AND archived=0").fetchone()["n"]
    db.close()
    return render_template("dashboard.html", docs=docs[:10], counts=counts, pending=pending)

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        captcha = request.form.get("captcha", "").strip()
        expected = session.get("captcha_answer")
        if expected is None or captcha != str(expected):
            flash("Incorrect captcha answer.", "error")
        else:
            db = get_db()
            user = db.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
            db.close()
            if user and check_password_hash(user["password_hash"], password):
                session.clear()
                session["user_id"] = user["id"]
                return redirect(request.args.get("next") or url_for("index"))
            flash("Invalid username or password.", "error")
    a, b = random.randint(10, 50), random.randint(1, 30)
    session["captcha_answer"] = a + b
    return render_template("login.html", captcha_question=f"{a} + {b} = ?")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/upload", methods=["GET", "POST"])
@login_required
def upload():
    user = current_user()
    if user["role"] not in {"Admin", "Faculty", "Staff"}:
        abort(403)
    results, errors = [], []
    if request.method == "POST":
        files = [f for f in request.files.getlist("documents") if f and f.filename]
        if len(files) > MAX_BATCH_FILES:
            errors.append(f"Too many files selected ({len(files)}). Maximum {MAX_BATCH_FILES} files per batch.")
            files = []
        for f in files:
    #if request.method == "POST":
        #for f in request.files.getlist("documents"):
            if not f or not f.filename:
                continue
            original = secure_filename(f.filename)
            ext = Path(original).suffix.lower()
            if ext[1:] not in ALLOWED:
                errors.append(f"Unsupported format: {original}")
                continue
            raw = f.read()
            if len(raw) > MAX_FILE_SIZE:
                errors.append(f"{original}: exceeds 20 MB.")
                continue
            digest = hashlib.sha256(raw).hexdigest()
            db = get_db()
            duplicate = db.execute("SELECT id FROM documents WHERE sha256=? AND archived=0", (digest,)).fetchone()
            if duplicate:
                errors.append(f"{original}: duplicate of document #{duplicate['id']}.")
                db.close()
                continue
            stored = uuid.uuid4().hex + ext
            path = UPLOAD_DIR / stored
            path.write_bytes(raw)
            try:
                text = extract_text(path)
                meta = extract_metadata(text)
                category, confidence = classify_document(text)
                group_name = GROUPS.get(category, "Department")
                needs_review = int(
    confidence < 0.35 or meta.get("needs_review", False)
)
                cur = db.execute("""INSERT INTO documents
                    (original_name, stored_name, sha256, extracted_text, category, group_name,
                     confidence, doc_date, names, roll_no, reference_no, amount, metadata_json,
                     uploaded_by, created_at, needs_review)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (original, stored, digest, text, category, group_name, confidence,
                     (meta.get("dates") or [""])[0],
                     json.dumps(meta.get("names", [])), (meta.get("roll_numbers") or [""])[0],
                     (meta.get("reference_numbers") or [""])[0],
                     (meta.get("amounts") or [""])[0], json.dumps(meta, ensure_ascii=False),
                     user["username"], now(), needs_review))
                doc_id = cur.lastrowid
                db.execute("INSERT INTO document_versions(document_id, version_no, stored_name, sha256, uploaded_by, created_at) VALUES(?,?,?,?,?,?)",
                           (doc_id, 1, stored, digest, user["username"], now()))
                audit(db, user, "DOCUMENT_UPLOADED", doc_id, {"filename": original, "category": category})
                audit(db, user, "OCR_COMPLETED", doc_id, {"characters": len(text)})
                db.commit()
                results.append({"id": doc_id, "filename": original, "category": category, "confidence": round(confidence, 2), "needs_review": needs_review, "metadata": meta})
            except Exception as e:
                path.unlink(missing_ok=True)
                errors.append(f"{original}: processing failed ({type(e).__name__}).")
            finally:
                db.close()
    return render_template("upload.html", results=results, errors=errors)

@app.route("/documents")
@login_required
def documents():
    q = request.args.get("q", "").strip()
    category = request.args.get("category", "")
    group_name = request.args.get("group", "")
    start = request.args.get("start", "")
    end = request.args.get("end", "")
    user = current_user()
    uploaded_by = request.args.get("uploaded_by", "").strip() if user["role"] == "Admin" else ""
    db = get_db()
    uploaders = []
    if user["role"] == "Admin":
        uploaders = [
            r["uploaded_by"]
            for r in db.execute(
                "SELECT DISTINCT uploaded_by FROM documents WHERE archived=0 AND uploaded_by IS NOT NULL AND uploaded_by != '' ORDER BY uploaded_by"
            ).fetchall()
        ]
    sql = "SELECT * FROM documents WHERE archived=0"
    args = []
    if category:
        sql += " AND category=?"; args.append(category)
    if group_name:
        sql += " AND group_name=?"; args.append(group_name)
    if start:
        sql += " AND doc_date >= ?"; args.append(start)
    if end:
        sql += " AND doc_date <= ?"; args.append(end)
    if uploaded_by:
        sql += " AND uploaded_by=?"; args.append(uploaded_by)
    if q:
        sql += " AND (original_name LIKE ? OR extracted_text LIKE ? OR reference_no LIKE ? OR roll_no LIKE ?)"
        like = f"%{q}%"; args += [like, like, like, like]
    sql += " ORDER BY created_at DESC"
    rows = db.execute(sql, args).fetchall()
    docs = [d for d in rows if can_view(user, d)]
    db.close()
    return render_template("documents.html", docs=docs, q=q, category=category, group_name=group_name, start=start, end=end, uploaded_by=uploaded_by, uploaders=uploaders, groups=["Faculty","Department","Students","Restricted"])

# @app.route("/documents")
# @login_required
# def documents():
#     q = request.args.get("q", "").strip()
#     category = request.args.get("category", "")
#     group_name = request.args.get("group", "")
#     start = request.args.get("start", "")
#     end = request.args.get("end", "")
#     user = current_user()
#     uploaded_by = request.args.get("uploaded_by", "").strip() if user["role"] == "Admin" else ""
#     db = get_db()
#     sql = "SELECT * FROM documents WHERE archived=0"
#     args = []
#     if category:
#         sql += " AND category=?"; args.append(category)
#     if group_name:
#         sql += " AND group_name=?"; args.append(group_name)
#     if start:
#         sql += " AND doc_date >= ?"; args.append(start)
#     if end:
#         sql += " AND doc_date <= ?"; args.append(end)
#     if uploaded_by:
#         sql += " AND uploaded_by LIKE ?"; args.append(f"%{uploaded_by}%")
#     if q:
#         sql += " AND (original_name LIKE ? OR extracted_text LIKE ? OR reference_no LIKE ? OR roll_no LIKE ?)"
#         like = f"%{q}%"; args += [like, like, like, like]
#     sql += " ORDER BY created_at DESC"
#     rows = db.execute(sql, args).fetchall()
#     docs = [d for d in rows if can_view(user, d)]
#     db.close()
#     return render_template("documents.html", docs=docs, q=q, category=category, group_name=group_name, start=start, end=end, uploaded_by=uploaded_by, groups=["Faculty","Department","Students","Restricted"])
# @app.route("/documents")
# @login_required
# def documents():
#     q = request.args.get("q", "").strip()
#     category = request.args.get("category", "")
#     group_name = request.args.get("group", "")
#     start = request.args.get("start", "")
#     end = request.args.get("end", "")
#     db = get_db()
#     sql = "SELECT * FROM documents WHERE archived=0"
#     args = []
#     if category:
#         sql += " AND category=?"; args.append(category)
#     if group_name:
#         sql += " AND group_name=?"; args.append(group_name)
#     if start:
#         sql += " AND doc_date >= ?"; args.append(start)
#     if end:
#         sql += " AND doc_date <= ?"; args.append(end)
#     if q:
#         sql += " AND (original_name LIKE ? OR extracted_text LIKE ? OR reference_no LIKE ? OR roll_no LIKE ?)"
#         like = f"%{q}%"; args += [like, like, like, like]
#     sql += " ORDER BY created_at DESC"
#     rows = db.execute(sql, args).fetchall()
#     user = current_user()
#     docs = [d for d in rows if can_view(user, d)]
#     db.close()
#     return render_template("documents.html", docs=docs, q=q, category=category, group_name=group_name, start=start, end=end, groups=["Faculty","Department","Students","Restricted"])

@app.route("/document/<int:doc_id>")
@login_required
def document_detail(doc_id):
    db = get_db()
    doc = db.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    if not doc:
        db.close(); abort(404)
    if not can_view(current_user(), doc):
        db.close(); abort(403)
    versions = db.execute("SELECT * FROM document_versions WHERE document_id=? ORDER BY version_no DESC", (doc_id,)).fetchall()
    db.close()
    return render_template("detail.html", doc=doc, versions=versions, metadata=json.loads(doc["metadata_json"] or "{}"))

@app.route("/file/<stored_name>")
@login_required
def file_view(stored_name):
    db = get_db()
    doc = db.execute("SELECT * FROM documents WHERE stored_name=? AND archived=0", (stored_name,)).fetchone()
    if not doc or not can_view(current_user(), doc):
        db.close(); abort(404)
    db.close()
    return send_from_directory(UPLOAD_DIR, stored_name, as_attachment=False)

@app.route("/document/<int:doc_id>/review", methods=["POST"])
@roles_required("Admin", "Faculty", "Staff")
def review(doc_id):
    db = get_db(); user = current_user()
    doc = db.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    if not doc: db.close(); abort(404)
    category = request.form.get("category", doc["category"])
    if category not in CATEGORIES: db.close(); abort(400)
    old = {"category": doc["category"], "doc_date": doc["doc_date"], "roll_no": doc["roll_no"]}
    new_date = request.form.get("doc_date", doc["doc_date"])
    new_roll = request.form.get("roll_no", doc["roll_no"])
    new_group = GROUPS.get(category, "Department")
    db.execute("UPDATE documents SET category=?, group_name=?, doc_date=?, roll_no=?, needs_review=0 WHERE id=?",
               (category, new_group, new_date, new_roll, doc_id))
    audit(db, user, "METADATA_EDITED", doc_id, {"old": old, "new": {"category":category,"doc_date":new_date,"roll_no":new_roll}})
    db.commit(); db.close()
    flash("Document metadata updated.", "success")
    return redirect(url_for("document_detail", doc_id=doc_id))

@app.route("/document/<int:doc_id>/version", methods=["POST"])
@roles_required("Admin", "Faculty", "Staff")
def new_version(doc_id):
    f = request.files.get("document")
    if not f or not f.filename: abort(400)
    original = secure_filename(f.filename); ext = Path(original).suffix.lower()
    if ext[1:] not in ALLOWED: abort(400)
    raw = f.read()
    if len(raw) > MAX_FILE_SIZE: abort(413)
    digest = hashlib.sha256(raw).hexdigest()
    stored = uuid.uuid4().hex + ext
    path = UPLOAD_DIR / stored; path.write_bytes(raw)
    try:
        text = extract_text(path); meta = extract_metadata(text)
        category, confidence = classify_document(text)
        db = get_db(); user = current_user()
        doc = db.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        if not doc: db.close(); path.unlink(missing_ok=True); abort(404)
        version = db.execute("SELECT COALESCE(MAX(version_no),0)+1 n FROM document_versions WHERE document_id=?", (doc_id,)).fetchone()["n"]
        db.execute("INSERT INTO document_versions(document_id,version_no,stored_name,sha256,uploaded_by,created_at) VALUES(?,?,?,?,?,?)",
                   (doc_id, version, stored, digest, user["username"], now()))
        db.execute("""UPDATE documents SET stored_name=?, sha256=?, extracted_text=?, doc_date=?, names=?,
                   roll_no=?, reference_no=?, amount=?, metadata_json=?, confidence=?, needs_review=? WHERE id=?""",
                   (stored,digest,text,(meta.get("dates") or [""])[0],json.dumps(meta.get("names",[])),
                    (meta.get("roll_numbers") or [""])[0],(meta.get("reference_numbers") or [""])[0],
                    (meta.get("amounts") or [""])[0],json.dumps(meta),confidence,int(confidence < 0.35 or meta.get("needs_review", False)),doc_id))
        audit(db,user,"VERSION_UPLOADED",doc_id,{"version":version,"old_category":doc["category"],"new_category":category})
        db.commit(); db.close()
    except Exception:
        path.unlink(missing_ok=True); raise
    flash(f"Uploaded version {version}. Previous versions are retained.", "success")
    return redirect(url_for("document_detail", doc_id=doc_id))

@app.route("/document/<int:doc_id>/archive", methods=["POST"])
@login_required
def archive(doc_id):
    db=get_db(); user=current_user()
    if user["role"] not in {"Admin","Faculty","Staff"}: db.close(); abort(403)
    db.execute("UPDATE documents SET archived=1 WHERE id=?",(doc_id,))
    audit(db,user,"DOCUMENT_ARCHIVED",doc_id); db.commit(); db.close()
    return redirect(url_for("documents"))

@app.route("/document/<int:doc_id>/restore", methods=["POST"])
@roles_required("Admin","Faculty","Staff")
def restore(doc_id):
    db=get_db(); user=current_user()
    db.execute("UPDATE documents SET archived=0 WHERE id=?",(doc_id,))
    audit(db,user,"DOCUMENT_RESTORED",doc_id); db.commit(); db.close()
    return redirect(url_for("document_detail",doc_id=doc_id))

@app.route("/document/<int:doc_id>/delete", methods=["POST"])
@roles_required("Admin")
def delete_document(doc_id):
    db=get_db(); user=current_user()
    doc=db.execute("SELECT * FROM documents WHERE id=?",(doc_id,)).fetchone()
    if not doc: db.close(); abort(404)
    audit(db,user,"DOCUMENT_DELETED",doc_id,{"filename":doc["original_name"]})
    db.execute("UPDATE documents SET archived=1, deleted=1 WHERE id=?",(doc_id,))
    db.commit(); db.close()
    return redirect(url_for("documents"))

@app.route("/export.csv")
@login_required
def export_csv():
    db=get_db(); user=current_user()
    rows=db.execute("SELECT * FROM documents WHERE archived=0 ORDER BY created_at DESC").fetchall()
    rows=[r for r in rows if can_view(user,r)]
    db.close()
    output=io.StringIO(); writer=csv.writer(output)
    writer.writerow(["id","filename","category","group","date","roll_no","reference_no","amount","confidence","needs_review","uploaded_by","created_at"])
    for r in rows:
        writer.writerow([r["id"],r["original_name"],r["category"],r["group_name"],r["doc_date"],r["roll_no"],r["reference_no"],r["amount"],r["confidence"],r["needs_review"],r["uploaded_by"],r["created_at"]])
    return Response(output.getvalue(), mimetype="text/csv", headers={"Content-Disposition":"attachment; filename=documents.csv"})

@app.route("/audit")
@roles_required("Admin","Staff")
def audit_page():
    db=get_db(); rows=db.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 500").fetchall(); db.close()
    return render_template("audit.html", rows=rows)

@app.route("/audit.csv")
@roles_required("Admin","Staff")
def audit_csv():
    db=get_db(); rows=db.execute("SELECT * FROM audit_logs ORDER BY id DESC").fetchall(); db.close()
    out=io.StringIO(); w=csv.writer(out); w.writerow(["id","actor","action","document_id","details","created_at"])
    for r in rows: w.writerow([r["id"],r["actor"],r["action"],r["document_id"],r["details"],r["created_at"]])
    return Response(out.getvalue(),mimetype="text/csv",headers={"Content-Disposition":"attachment; filename=audit.csv"})

@app.route("/users", methods=["GET","POST"])
@roles_required("Admin")
def users():
    db=get_db()
    if request.method=="POST":
        username=request.form["username"].strip()
        password=request.form["password"]
        role=request.form["role"]
        roll_no=request.form.get("roll_no","").strip() or None
        if role not in {"Admin","Faculty","Staff","Viewer","Student"}:
            db.close(); abort(400)
        if len(password)<8:
            flash("Password must be at least 8 characters.","error")
        else:
            try:
                db.execute("INSERT INTO users(username,password_hash,role,roll_no,created_at) VALUES(?,?,?,?,?)",
                           (username,generate_password_hash(password),role,roll_no,now()))
                audit(db,current_user(),"USER_CREATED",None,{"username":username,"role":role})
                db.commit(); flash("User created.","success")
            except Exception:
                flash("Could not create user. Username may already exist.","error")
    rows=db.execute("SELECT id,username,role,roll_no,created_at FROM users ORDER BY id").fetchall()
    db.close()
    return render_template("users.html", users=rows)
@app.route("/users/<int:user_id>/password", methods=["POST"])
@roles_required("Admin")
def change_user_password(user_id):
    password = request.form.get("password", "")
    if len(password) < 8:
        flash("Password must be at least 8 characters.", "error")
        return redirect(url_for("users"))
    db = get_db()
    target = db.execute("SELECT id, username FROM users WHERE id=?", (user_id,)).fetchone()
    if not target:
        db.close(); abort(404)
    db.execute("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(password), user_id))
    audit(db, current_user(), "PASSWORD_CHANGED", None, {"username": target["username"]})
    db.commit(); db.close()
    flash(f"Password updated for {target['username']}.", "success")
    return redirect(url_for("users"))
@app.errorhandler(403)
def forbidden(e): return render_template("error.html", message="You do not have permission to access this resource."),403
@app.errorhandler(404)
def not_found(e): return render_template("error.html", message="Document or page not found."),404

if __name__=="__main__":
    app.run(port=8080, debug=os.environ.get("FLASK_DEBUG","0")=="1")
