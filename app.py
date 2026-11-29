import os
import csv
import io
import sqlite3
from datetime import date
from functools import wraps
from pathlib import Path

from flask import (
    Flask, render_template, request, redirect, url_for,
    session, flash, send_from_directory, abort
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "loan_crm.db"
UPLOAD_DIR = BASE_DIR / "uploads"
ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg", "doc", "docx"}

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-this-secret")
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024  # 10 MB upload limit
UPLOAD_DIR.mkdir(exist_ok=True)


def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_db()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('admin','staff')),
        daily_target INTEGER NOT NULL DEFAULT 100,
        active INTEGER NOT NULL DEFAULT 1
    );

    CREATE TABLE IF NOT EXISTS leads (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        customer_name TEXT NOT NULL,
        phone TEXT,
        email TEXT,
        loan_type TEXT,
        loan_amount REAL,
        assigned_to INTEGER,
        status TEXT NOT NULL DEFAULT 'New',
        remarks TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (assigned_to) REFERENCES users(id)
    );

    CREATE TABLE IF NOT EXISTS call_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lead_id INTEGER NOT NULL,
        staff_id INTEGER NOT NULL,
        call_status TEXT NOT NULL,
        remarks TEXT,
        call_date TEXT DEFAULT CURRENT_TIMESTAMP,
        follow_up_date TEXT,
        FOREIGN KEY (lead_id) REFERENCES leads(id),
        FOREIGN KEY (staff_id) REFERENCES users(id)
    );

    CREATE TABLE IF NOT EXISTS documents (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lead_id INTEGER NOT NULL,
        document_type TEXT NOT NULL,
        filename TEXT NOT NULL,
        original_filename TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'Pending',
        uploaded_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (lead_id) REFERENCES leads(id)
    );

    CREATE TABLE IF NOT EXISTS schemes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        bank_name TEXT NOT NULL,
        scheme_name TEXT NOT NULL,
        interest_rate REAL,
        max_amount REAL,
        description TEXT,
        active INTEGER NOT NULL DEFAULT 1
    );

    CREATE TABLE IF NOT EXISTS applications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lead_id INTEGER NOT NULL,
        scheme_id INTEGER,
        amount REAL,
        status TEXT NOT NULL DEFAULT 'Submitted',
        remarks TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (lead_id) REFERENCES leads(id),
        FOREIGN KEY (scheme_id) REFERENCES schemes(id)
    );
    """)

    # Ensure demo accounts exist. Existing accounts are not overwritten.
    conn.execute("""
        INSERT OR IGNORE INTO users (name,email,password,role,daily_target)
        VALUES (?,?,?,?,?)
    """, ("Admin", "admin@loancrm.com",
          generate_password_hash("Admin@123"), "admin", 100))
    conn.execute("""
        INSERT OR IGNORE INTO users (name,email,password,role,daily_target)
        VALUES (?,?,?,?,?)
    """, ("Staff Member", "staff@loancrm.com",
          generate_password_hash("Staff@123"), "staff", 100))
    conn.commit()
    conn.close()


def login_required(role=None):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if "user_id" not in session:
                return redirect(url_for("login"))
            if role and session.get("role") != role:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


@app.route("/")
def home():
    if session.get("role") == "admin":
        return redirect(url_for("admin"))
    if session.get("role") == "staff":
        return redirect(url_for("staff"))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        conn = get_db()
        user = conn.execute(
            "SELECT * FROM users WHERE email=? AND active=1", (email,)
        ).fetchone()
        conn.close()
        if user and check_password_hash(user["password"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["name"] = user["name"]
            session["role"] = user["role"]
            return redirect(url_for("home"))
        flash("Invalid email or password.", "danger")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/admin")
@login_required("admin")
def admin():
    conn = get_db()
    stats = {
        "total_leads": conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0],
        "total_staff": conn.execute(
            "SELECT COUNT(*) FROM users WHERE role='staff' AND active=1"
        ).fetchone()[0],
        "total_calls": conn.execute(
            "SELECT COUNT(*) FROM call_logs WHERE date(call_date)=date('now','localtime')"
        ).fetchone()[0],
        "applications": conn.execute(
            "SELECT COUNT(*) FROM applications"
        ).fetchone()[0],
        "pending_docs": conn.execute(
            "SELECT COUNT(*) FROM documents WHERE status='Pending'"
        ).fetchone()[0],
        "followups": conn.execute(
            "SELECT COUNT(*) FROM call_logs WHERE follow_up_date=date('now','localtime')"
        ).fetchone()[0]
    }
    recent = conn.execute("""
        SELECT l.*, u.name AS staff_name
        FROM leads l LEFT JOIN users u ON l.assigned_to=u.id
        ORDER BY l.id DESC LIMIT 8
    """).fetchall()
    conn.close()
    return render_template("admin.html", stats=stats, recent=recent, mobile=False)


@app.route("/admin-mobile")
@login_required("admin")
def mobile_admin():
    conn = get_db()
    stats = {
        "total_leads": conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0],
        "total_staff": conn.execute(
            "SELECT COUNT(*) FROM users WHERE role='staff' AND active=1"
        ).fetchone()[0],
        "total_calls": conn.execute(
            "SELECT COUNT(*) FROM call_logs WHERE date(call_date)=date('now','localtime')"
        ).fetchone()[0],
        "applications": conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0],
        "pending_docs": conn.execute(
            "SELECT COUNT(*) FROM documents WHERE status='Pending'"
        ).fetchone()[0],
        "followups": conn.execute(
            "SELECT COUNT(*) FROM call_logs WHERE follow_up_date=date('now','localtime')"
        ).fetchone()[0]
    }
    recent = conn.execute("""
        SELECT l.*, u.name AS staff_name FROM leads l
        LEFT JOIN users u ON l.assigned_to=u.id ORDER BY l.id DESC LIMIT 5
    """).fetchall()
    conn.close()
    return render_template("admin.html", stats=stats, recent=recent, mobile=True)


@app.route("/staff")
@login_required("staff")
def staff():
    conn = get_db()
    leads = conn.execute("""
        SELECT * FROM leads WHERE assigned_to=? ORDER BY id DESC
    """, (session["user_id"],)).fetchall()
    calls = conn.execute("""
        SELECT COUNT(*) FROM call_logs
        WHERE staff_id=? AND date(call_date)=date('now','localtime')
    """, (session["user_id"],)).fetchone()[0]
    target = conn.execute(
        "SELECT daily_target FROM users WHERE id=?", (session["user_id"],)
    ).fetchone()["daily_target"]
    conn.close()
    return render_template("staff.html", leads=leads, calls=calls, target=target)


@app.route("/leads", methods=["GET", "POST"])
@login_required("admin")
def leads():
    conn = get_db()
    if request.method == "POST":
        name = request.form.get("customer_name", "").strip()
        if not name:
            flash("Customer name is required.", "danger")
        else:
            assigned = request.form.get("assigned_to") or None
            if assigned:
                valid = conn.execute(
                    "SELECT id FROM users WHERE id=? AND role='staff' AND active=1",
                    (assigned,)
                ).fetchone()
                if not valid:
                    flash("Please choose a valid active staff member.", "danger")
                    conn.close()
                    return redirect(url_for("leads"))
            amount = request.form.get("loan_amount") or None
            try:
                amount = float(amount) if amount else None
                conn.execute("""
                    INSERT INTO leads
                    (customer_name,phone,email,loan_type,loan_amount,assigned_to)
                    VALUES (?,?,?,?,?,?)
                """, (name, request.form.get("phone","").strip(),
                      request.form.get("email","").strip(),
                      request.form.get("loan_type","").strip(),
                      amount, assigned))
                conn.commit()
                flash("Lead added successfully.", "success")
            except ValueError:
                flash("Loan amount must be a number.", "danger")
    search = request.args.get("search", "").strip()
    staff_list = conn.execute("""
        SELECT id,name FROM users WHERE role='staff' AND active=1 ORDER BY name
    """).fetchall()
    lead_rows = conn.execute("""
        SELECT l.*, u.name AS staff_name FROM leads l
        LEFT JOIN users u ON l.assigned_to=u.id
        WHERE l.customer_name LIKE ? OR l.phone LIKE ? OR l.email LIKE ?
        ORDER BY l.id DESC
    """, (f"%{search}%", f"%{search}%", f"%{search}%")).fetchall()
    conn.close()
    return render_template("leads.html", leads=lead_rows, staff=staff_list, search=search)


@app.route("/leads/bulk-upload", methods=["POST"])
@login_required("admin")
def bulk_upload():
    file = request.files.get("csv_file")
    if not file or not file.filename.lower().endswith(".csv"):
        flash("Choose a CSV file.", "danger")
        return redirect(url_for("leads"))
    try:
        content = file.stream.read().decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(content))
        conn = get_db()
        count = 0
        for row in reader:
            name = (row.get("customer_name") or row.get("name") or "").strip()
            if not name:
                continue
            try:
                amount = float(row.get("loan_amount") or 0) or None
            except ValueError:
                amount = None
            conn.execute("""
                INSERT INTO leads (customer_name,phone,email,loan_type,loan_amount)
                VALUES (?,?,?,?,?)
            """, (name, row.get("phone",""), row.get("email",""),
                  row.get("loan_type",""), amount))
            count += 1
        conn.commit()
        conn.close()
        flash(f"Imported {count} lead(s). Assign staff from the lead list.", "success")
    except Exception:
        flash("Could not read the CSV. Check its column headings and encoding.", "danger")
    return redirect(url_for("leads"))


@app.route("/employees", methods=["GET", "POST"])
@login_required("admin")
def employees():
    conn = get_db()
    if request.method == "POST":
        name = request.form.get("name","").strip()
        email = request.form.get("email","").strip().lower()
        password = request.form.get("password","")
        try:
            target = int(request.form.get("daily_target") or 100)
            if not name or not email or len(password) < 6 or target < 1:
                raise ValueError
            conn.execute("""
                INSERT INTO users (name,email,password,role,daily_target)
                VALUES (?,?,?,?,?)
            """, (name,email,generate_password_hash(password),"staff",target))
            conn.commit()
            flash("Staff account created.", "success")
        except sqlite3.IntegrityError:
            flash("That email address already exists.", "danger")
        except ValueError:
            flash("Enter valid details. Password must be at least 6 characters.", "danger")
    staff_rows = conn.execute(
        "SELECT id,name,email,daily_target,active FROM users WHERE role='staff' ORDER BY name"
    ).fetchall()
    conn.close()
    return render_template("employees.html", employees=staff_rows)


@app.route("/employees/<int:user_id>/toggle", methods=["POST"])
@login_required("admin")
def toggle_employee(user_id):
    conn = get_db()
    conn.execute("""
        UPDATE users SET active=CASE WHEN active=1 THEN 0 ELSE 1 END
        WHERE id=? AND role='staff'
    """, (user_id,))
    conn.commit()
    conn.close()
    flash("Employee access updated.", "success")
    return redirect(url_for("employees"))


@app.route("/record-call/<int:lead_id>", methods=["POST"])
@login_required("staff")
def record_call(lead_id):
    status = request.form.get("call_status","")
    allowed = {"Interested","Not Interested","No Answer","Busy"}
    if status not in allowed:
        flash("Choose a valid call status.", "danger")
        return redirect(url_for("staff"))
    conn = get_db()
    lead = conn.execute(
        "SELECT id FROM leads WHERE id=? AND assigned_to=?",
        (lead_id,session["user_id"])
    ).fetchone()
    if not lead:
        conn.close()
        abort(404)
    remarks = request.form.get("remarks","").strip()
    follow_up = request.form.get("follow_up_date") or None
    conn.execute("""
        INSERT INTO call_logs (lead_id,staff_id,call_status,remarks,follow_up_date)
        VALUES (?,?,?,?,?)
    """, (lead_id,session["user_id"],status,remarks,follow_up))
    conn.execute("UPDATE leads SET status=?,remarks=? WHERE id=?",
                 (status,remarks,lead_id))
    conn.commit()
    conn.close()
    flash("Call details saved.", "success")
    return redirect(url_for("staff"))


@app.route("/calls")
@login_required("admin")
def calls():
    conn = get_db()
    rows = conn.execute("""
        SELECT c.*, l.customer_name, u.name AS staff_name
        FROM call_logs c JOIN leads l ON c.lead_id=l.id
        JOIN users u ON c.staff_id=u.id
        ORDER BY c.id DESC LIMIT 300
    """).fetchall()
    conn.close()
    return render_template("calls.html", calls=rows)


@app.route("/followups")
@login_required("admin")
def followups():
    conn = get_db()
    rows = conn.execute("""
        SELECT c.*, l.customer_name,l.phone,u.name AS staff_name
        FROM call_logs c JOIN leads l ON c.lead_id=l.id
        JOIN users u ON c.staff_id=u.id
        WHERE c.follow_up_date IS NOT NULL
        ORDER BY c.follow_up_date ASC
    """).fetchall()
    conn.close()
    return render_template("followups.html", followups=rows)


@app.route("/documents", methods=["GET","POST"])
@login_required("admin")
def documents():
    conn = get_db()
    if request.method == "POST":
        lead_id = request.form.get("lead_id")
        doc_type = request.form.get("document_type","").strip()
        file = request.files.get("document")
        lead = conn.execute("SELECT id FROM leads WHERE id=?", (lead_id,)).fetchone()
        if not lead or not doc_type or not file or not file.filename:
            flash("Select a customer, document type and file.", "danger")
        elif not allowed_file(file.filename):
            flash("Allowed formats: PDF, PNG, JPG, DOC and DOCX.", "danger")
        else:
            safe_name = secure_filename(file.filename)
            stored_name = f"{date.today().isoformat()}_{os.urandom(6).hex()}_{safe_name}"
            file.save(UPLOAD_DIR / stored_name)
            conn.execute("""
                INSERT INTO documents (lead_id,document_type,filename,original_filename)
                VALUES (?,?,?,?)
            """, (lead_id,doc_type,stored_name,file.filename))
            conn.commit()
            flash("Document uploaded for verification.", "success")
    leads_list = conn.execute("SELECT id,customer_name FROM leads ORDER BY customer_name").fetchall()
    docs = conn.execute("""
        SELECT d.*,l.customer_name FROM documents d
        JOIN leads l ON d.lead_id=l.id ORDER BY d.id DESC
    """).fetchall()
    conn.close()
    return render_template("documents.html", leads=leads_list, documents=docs)


@app.route("/documents/<int:doc_id>/<action>", methods=["POST"])
@login_required("admin")
def verify_document(doc_id, action):
    if action not in {"Verified","Rejected"}:
        abort(400)
    conn = get_db()
    conn.execute("UPDATE documents SET status=? WHERE id=?", (action,doc_id))
    conn.commit()
    conn.close()
    flash(f"Document marked {action.lower()}.", "success")
    return redirect(url_for("documents"))


@app.route("/uploads/<path:filename>")
@login_required("admin")
def uploaded_file(filename):
    return send_from_directory(UPLOAD_DIR, filename, as_attachment=True)


@app.route("/schemes", methods=["GET","POST"])
@login_required("admin")
def schemes():
    conn = get_db()
    if request.method == "POST":
        bank = request.form.get("bank_name","").strip()
        scheme = request.form.get("scheme_name","").strip()
        try:
            rate = float(request.form.get("interest_rate") or 0)
            maximum = float(request.form.get("max_amount") or 0)
            if not bank or not scheme or rate < 0 or maximum < 0:
                raise ValueError
            conn.execute("""
                INSERT INTO schemes (bank_name,scheme_name,interest_rate,max_amount,description)
                VALUES (?,?,?,?,?)
            """, (bank,scheme,rate,maximum,request.form.get("description","").strip()))
            conn.commit()
            flash("Loan scheme added.", "success")
        except ValueError:
            flash("Enter valid bank, scheme, interest rate and maximum amount.", "danger")
    rows = conn.execute("SELECT * FROM schemes ORDER BY id DESC").fetchall()
    conn.close()
    return render_template("schemes.html", schemes=rows)


@app.route("/applications", methods=["GET","POST"])
@login_required("admin")
def applications():
    conn = get_db()
    if request.method == "POST":
        lead_id = request.form.get("lead_id")
        scheme_id = request.form.get("scheme_id") or None
        try:
            amount = float(request.form.get("amount") or 0)
            lead = conn.execute("SELECT id FROM leads WHERE id=?", (lead_id,)).fetchone()
            if not lead or amount <= 0:
                raise ValueError
            conn.execute("""
                INSERT INTO applications (lead_id,scheme_id,amount,remarks)
                VALUES (?,?,?,?)
            """, (lead_id,scheme_id,amount,request.form.get("remarks","").strip()))
            conn.commit()
            flash("Loan application created.", "success")
        except (ValueError, TypeError):
            flash("Select a customer and enter a valid amount.", "danger")
    lead_rows = conn.execute("SELECT id,customer_name FROM leads ORDER BY customer_name").fetchall()
    scheme_rows = conn.execute("SELECT id,bank_name,scheme_name FROM schemes WHERE active=1").fetchall()
    app_rows = conn.execute("""
        SELECT a.*,l.customer_name,s.bank_name,s.scheme_name
        FROM applications a JOIN leads l ON a.lead_id=l.id
        LEFT JOIN schemes s ON a.scheme_id=s.id ORDER BY a.id DESC
    """).fetchall()
    conn.close()
    return render_template("applications.html", leads=lead_rows, schemes=scheme_rows, applications=app_rows)


@app.route("/applications/<int:app_id>/status", methods=["POST"])
@login_required("admin")
def update_application(app_id):
    status = request.form.get("status")
    allowed = {"Submitted","Under Review","Approved","Rejected","Closed"}
    if status not in allowed:
        abort(400)
    conn = get_db()
    conn.execute("""
        UPDATE applications SET status=?,updated_at=CURRENT_TIMESTAMP WHERE id=?
    """, (status,app_id))
    conn.commit()
    conn.close()
    flash("Application status updated.", "success")
    return redirect(url_for("applications"))


@app.route("/reports")
@login_required("admin")
def reports():
    conn = get_db()
    staff_stats = conn.execute("""
        SELECT u.name,u.daily_target,
        (SELECT COUNT(*) FROM call_logs c WHERE c.staff_id=u.id
         AND date(c.call_date)=date('now','localtime')) AS calls_today,
        (SELECT COUNT(*) FROM leads l WHERE l.assigned_to=u.id) AS assigned_leads
        FROM users u WHERE u.role='staff' AND u.active=1 ORDER BY u.name
    """).fetchall()
    status_stats = conn.execute("""
        SELECT status,COUNT(*) AS total FROM leads GROUP BY status ORDER BY total DESC
    """).fetchall()
    app_stats = conn.execute("""
        SELECT status,COUNT(*) AS total FROM applications GROUP BY status ORDER BY total DESC
    """).fetchall()
    conn.close()
    return render_template("reports.html", staff_stats=staff_stats,
                           status_stats=status_stats, app_stats=app_stats)


@app.errorhandler(403)
def forbidden(_error):
    return render_template("error.html", code=403, message="You do not have permission to view this page."), 403


@app.errorhandler(404)
def not_found(_error):
    return render_template("error.html", code=404, message="The page or record was not found."), 404


#if __name__ == "__main__":
 #   init_db()
  #  app.run(debug=True)

# Initialize database when the application starts
init_db()

if __name__ == "__main__":
    app.run(debug=True)