"""
Smart Canteen Ordering System
Flask + SQLite web application.

Modules (as per project presentation):
  1. User module              - register/login, view menu, cart, order food, track, feedback
  2. Admin module             - add/edit/delete menu items, prices, availability, sales dashboard
  3. Order management module  - live kitchen display, status updates, notifications
  4. Payment module           - cashless payment (UPI / canteen wallet) - SIMULATED gateway
"""
import csv
import io
import os
import re
import secrets
import sqlite3
from datetime import datetime, timedelta
from functools import wraps

from flask import (Flask, Response, abort, flash, g, jsonify, redirect,
                   render_template, request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.environ.get("CANTEEN_DB", os.path.join(BASE_DIR, "canteen.db"))

CATEGORIES = ["Breakfast", "Meals", "Snacks", "Beverages"]
NEXT_STATUS = {"Placed": "Preparing", "Preparing": "Ready", "Ready": "Completed"}
ACTIVE = ("Placed", "Preparing", "Ready")


def load_secret_key():
    env = os.environ.get("SECRET_KEY")
    if env:
        return env
    path = os.path.join(BASE_DIR, ".secret_key")
    if os.path.exists(path):
        with open(path) as f:
            return f.read().strip()
    key = secrets.token_hex(32)
    with open(path, "w") as f:
        f.write(key)
    return key


app = Flask(__name__)
app.secret_key = load_secret_key()
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

# --------------------------------------------------------------------------
# Database
# --------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'student' CHECK (role IN ('student','admin')),
    usn TEXT,
    wallet INTEGER NOT NULL DEFAULT 0 CHECK (wallet >= 0),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS menu_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    price INTEGER NOT NULL CHECK (price > 0),
    emoji TEXT NOT NULL DEFAULT '🍽️',
    is_veg INTEGER NOT NULL DEFAULT 1,
    available INTEGER NOT NULL DEFAULT 1,
    description TEXT NOT NULL DEFAULT '',
    prep_minutes INTEGER NOT NULL DEFAULT 5
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    token INTEGER NOT NULL,
    order_date TEXT NOT NULL,
    total INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'Placed',
    payment_method TEXT NOT NULL,
    payment_status TEXT NOT NULL,
    txn_id TEXT,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    UNIQUE (order_date, token)
);
CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    item_id INTEGER REFERENCES menu_items(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    price INTEGER NOT NULL,
    qty INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    message TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL UNIQUE REFERENCES orders(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id),
    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
"""

SEED_MENU = [
    # name, category, price (Rs), emoji, veg, description, prep minutes
    ("Idli Vada", "Breakfast", 30, "🍘", 1, "2 soft idlis and 1 crispy vada with sambar & chutney", 5),
    ("Masala Dosa", "Breakfast", 45, "🥞", 1, "Crispy dosa with potato palya, chutney & sambar", 8),
    ("Poori Bhaji", "Breakfast", 40, "🫓", 1, "2 puris with potato bhaji", 8),
    ("Khara Bath", "Breakfast", 25, "🍚", 1, "Spicy rava upma with vegetables", 5),
    ("Kesari Bath", "Breakfast", 20, "🍮", 1, "Sweet rava kesari with ghee", 4),
    ("Veg Meals", "Meals", 70, "🍛", 1, "Rice, sambar, rasam, palya, chapati, curd & pickle", 8),
    ("Curd Rice", "Meals", 35, "🥣", 1, "Cool curd rice with pickle", 4),
    ("Veg Biryani", "Meals", 60, "🍲", 1, "Aromatic biryani with raita", 12),
    ("Egg Biryani", "Meals", 75, "🥚", 0, "Biryani with boiled egg & raita", 12),
    ("Chicken Biryani", "Meals", 100, "🍗", 0, "Hyderabadi style chicken biryani with raita", 15),
    ("Samosa", "Snacks", 15, "🥟", 1, "Crispy samosa with chutney", 3),
    ("Veg Puff", "Snacks", 20, "🥐", 1, "Baked puff with spicy veg filling", 3),
    ("Mirchi Bajji", "Snacks", 20, "🌶️", 1, "Hot mirchi bajji (2 pieces)", 5),
    ("Veg Sandwich", "Snacks", 35, "🥪", 1, "Grilled sandwich with veggies & cheese", 7),
    ("Pav Bhaji", "Snacks", 50, "🍞", 1, "Buttery bhaji with 2 pav", 10),
    ("Gobi Manchurian", "Snacks", 55, "🥦", 1, "Indo-Chinese crispy gobi", 10),
    ("Tea (Chai)", "Beverages", 10, "☕", 1, "Hot masala chai", 3),
    ("Coffee", "Beverages", 15, "☕", 1, "Filter coffee", 3),
    ("Cold Coffee", "Beverages", 35, "🥤", 1, "Chilled coffee with ice cream", 5),
    ("Lime Soda", "Beverages", 20, "🍋", 1, "Fresh lime soda - sweet or salt", 3),
    ("Buttermilk", "Beverages", 15, "🥛", 1, "Spiced masala buttermilk", 2),
]


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH, timeout=10)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Create tables and insert starter data on first run."""
    db = sqlite3.connect(DB_PATH)
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA)
    if db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        admin_pw = os.environ.get("ADMIN_PASSWORD", "admin123")
        db.execute(
            "INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,'admin')",
            ("Canteen Admin", "admin@canteen.com", generate_password_hash(admin_pw)))
        db.execute(
            "INSERT INTO users(name,email,password_hash,role,usn,wallet) VALUES(?,?,?,?,?,?)",
            ("Demo Student", "student@canteen.com", generate_password_hash("student123"),
             "student", "3GN23IS000", 200))
    if db.execute("SELECT COUNT(*) FROM menu_items").fetchone()[0] == 0:
        db.executemany(
            "INSERT INTO menu_items(name,category,price,emoji,is_veg,description,prep_minutes)"
            " VALUES(?,?,?,?,?,?,?)", SEED_MENU)
    db.commit()
    db.close()


# --------------------------------------------------------------------------
# Helpers: security, templates, auth
# --------------------------------------------------------------------------
def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token


@app.template_filter("inr")
def inr(value):
    return f"₹{int(value or 0)}"


@app.template_filter("dt")
def fmt_dt(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").strftime("%d %b, %I:%M %p")
    except (TypeError, ValueError):
        return value or ""


@app.context_processor
def inject_globals():
    cart = session.get("cart", {})
    return {"cart_count": sum(cart.values()), "CATEGORIES": CATEGORIES}


@app.before_request
def load_user_and_check_csrf():
    if request.endpoint == "static":
        return
    g.user = None
    uid = session.get("uid")
    if uid:
        g.user = get_db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if g.user is None:
            session.clear()
    if request.method == "POST":
        sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token") or ""
        if not secrets.compare_digest(sent, session.get("_csrf", "")):
            abort(400, "Invalid or missing security token. Please go back, refresh the page and try again.")


def role_required(role):
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            if g.user is None:
                if request.path.startswith("/api/"):
                    return jsonify(error="Login required"), 401
                return redirect(url_for("login", next=request.path))
            if g.user["role"] != role:
                if request.path.startswith("/api/"):
                    return jsonify(error="Forbidden"), 403
                abort(403)
            return f(*args, **kwargs)
        return wrapper
    return decorator


student_required = role_required("student")
admin_required = role_required("admin")


def notify(db, user_id, message):
    db.execute("INSERT INTO notifications(user_id,message) VALUES(?,?)", (user_id, message))


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
def http_error(err):
    return render_template("error.html", code=err.code, message=err.description), err.code


# --------------------------------------------------------------------------
# Authentication
# --------------------------------------------------------------------------
@app.route("/")
def index():
    if g.user is None:
        return redirect(url_for("login"))
    return redirect(url_for("admin_dashboard" if g.user["role"] == "admin" else "menu"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        usn = request.form.get("usn", "").strip().upper()[:20]
        password = request.form.get("password", "")
        error = None
        if not name or len(name) > 60:
            error = "Please enter your name (max 60 characters)."
        elif not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            error = "Please enter a valid email address."
        elif len(password) < 6:
            error = "Password must be at least 6 characters."
        if error is None:
            db = get_db()
            try:
                db.execute(
                    "INSERT INTO users(name,email,password_hash,role,usn) VALUES(?,?,?,'student',?)",
                    (name, email, generate_password_hash(password), usn))
                db.commit()
            except sqlite3.IntegrityError:
                error = "An account with this email already exists."
        if error:
            flash(error, "error")
            return render_template("register.html", form=request.form)
        flash("Account created! Please log in.", "success")
        return redirect(url_for("login"))
    return render_template("register.html", form={})


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = get_db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["uid"] = user["id"]
            nxt = request.args.get("next", "")
            if nxt.startswith("/") and not nxt.startswith("//"):
                return redirect(nxt)
            return redirect(url_for("index"))
        flash("Invalid email or password.", "error")
    return render_template("login.html")


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# --------------------------------------------------------------------------
# User module: menu, cart
# --------------------------------------------------------------------------
@app.route("/menu")
@student_required
def menu():
    items = get_db().execute(
        "SELECT * FROM menu_items ORDER BY available DESC, category, name").fetchall()
    return render_template("menu.html", items=items)


def cart_details(db):
    cart = session.get("cart", {})
    lines, total, changed = [], 0, False
    for sid, qty in list(cart.items()):
        row = db.execute("SELECT * FROM menu_items WHERE id=? AND available=1", (sid,)).fetchone()
        if row is None:
            del cart[sid]
            changed = True
            continue
        sub = row["price"] * qty
        total += sub
        lines.append({"item": row, "qty": qty, "sub": sub})
    if changed:
        session["cart"] = cart
    return lines, total


@app.post("/cart/add")
@student_required
def cart_add():
    item_id = request.form.get("item_id", type=int)
    item = get_db().execute(
        "SELECT * FROM menu_items WHERE id=? AND available=1", (item_id,)).fetchone()
    if item is None:
        return jsonify(ok=False, error="This item is not available right now."), 400
    cart = session.get("cart", {})
    key = str(item_id)
    if cart.get(key, 0) >= 10:
        return jsonify(ok=False, error="Maximum 10 of one item per order."), 400
    cart[key] = cart.get(key, 0) + 1
    session["cart"] = cart
    return jsonify(ok=True, count=sum(cart.values()), name=item["name"])


@app.route("/cart")
@student_required
def cart():
    lines, total = cart_details(get_db())
    return render_template("cart.html", lines=lines, total=total)


@app.post("/cart/update")
@student_required
def cart_update():
    action = request.form.get("action")
    key = str(request.form.get("item_id", type=int))
    cart = session.get("cart", {})
    if action == "clear":
        cart = {}
    elif key in cart:
        if action == "inc":
            cart[key] = min(cart[key] + 1, 10)
        elif action == "dec":
            cart[key] -= 1
            if cart[key] <= 0:
                del cart[key]
        elif action == "remove":
            del cart[key]
    session["cart"] = cart
    return redirect(url_for("cart"))


# --------------------------------------------------------------------------
# Payment module + order placement
# --------------------------------------------------------------------------
def estimate_minutes(db, order):
    """Rough waiting time: longest item prep time + 2 min per order ahead in the queue."""
    if order["status"] not in ("Placed", "Preparing"):
        return 0
    prep = db.execute(
        "SELECT COALESCE(MAX(m.prep_minutes),5) FROM order_items oi "
        "LEFT JOIN menu_items m ON m.id=oi.item_id WHERE oi.order_id=?", (order["id"],)).fetchone()[0]
    ahead = db.execute(
        "SELECT COUNT(*) FROM orders WHERE status IN ('Placed','Preparing') "
        "AND order_date=? AND id<?", (order["order_date"], order["id"])).fetchone()[0]
    return prep + 2 * ahead


def fake_txn(prefix):
    return prefix + "".join(secrets.choice("0123456789") for _ in range(10))


@app.route("/checkout", methods=["GET", "POST"])
@student_required
def checkout():
    db = get_db()
    lines, total = cart_details(db)
    if not lines:
        flash("Your cart is empty.", "error")
        return redirect(url_for("menu"))
    if request.method == "GET":
        return render_template("checkout.html", lines=lines, total=total)

    method = request.form.get("method")
    note = request.form.get("note", "").strip()[:200]
    txn, pay_status = None, "Pending"
    if method == "wallet":
        if g.user["wallet"] < total:
            flash(f"Not enough wallet balance (you have ₹{g.user['wallet']}). Add money or use UPI.", "error")
            return redirect(url_for("checkout"))
        txn, pay_status = fake_txn("WLT"), "Paid"
    elif method == "upi":
        upi_id = request.form.get("upi_id", "").strip()
        if not re.match(r"^[\w.\-]{2,}@[A-Za-z]{2,}$", upi_id):
            flash("Enter a valid UPI ID, e.g. name@okaxis", "error")
            return redirect(url_for("checkout"))
        txn, pay_status = fake_txn("UPI"), "Paid"   # SIMULATED - no real money moves
    elif method == "cash":
        pay_status = "Pending"                      # collected at the counter on pickup
    else:
        flash("Please choose a payment method.", "error")
        return redirect(url_for("checkout"))

    order_id = token = None
    for _ in range(5):       # retry if two students get the same token at the same instant
        try:
            today = db.execute("SELECT date('now','localtime')").fetchone()[0]
            token = db.execute(
                "SELECT COALESCE(MAX(token),0)+1 FROM orders WHERE order_date=?", (today,)).fetchone()[0]
            cur = db.execute(
                "INSERT INTO orders(user_id,token,order_date,total,status,payment_method,"
                "payment_status,txn_id,note) VALUES(?,?,?,?,'Placed',?,?,?,?)",
                (g.user["id"], token, today, total, method, pay_status, txn, note))
            order_id = cur.lastrowid
            break
        except sqlite3.IntegrityError:
            db.rollback()
    if order_id is None:
        flash("Could not place the order. Please try again.", "error")
        return redirect(url_for("checkout"))

    db.executemany(
        "INSERT INTO order_items(order_id,item_id,name,price,qty) VALUES(?,?,?,?,?)",
        [(order_id, l["item"]["id"], l["item"]["name"], l["item"]["price"], l["qty"]) for l in lines])
    if method == "wallet":
        cur = db.execute("UPDATE users SET wallet=wallet-? WHERE id=? AND wallet>=?",
                         (total, g.user["id"], total))
        if cur.rowcount == 0:
            db.rollback()
            flash("Not enough wallet balance.", "error")
            return redirect(url_for("checkout"))
    notify(db, g.user["id"], f"Order #{token} placed successfully. Total ₹{total}.")
    db.commit()
    session["cart"] = {}
    flash(f"Order placed! Your token number is #{token}.", "success")
    return redirect(url_for("order_detail", order_id=order_id))


@app.route("/wallet", methods=["GET", "POST"])
@student_required
def wallet():
    db = get_db()
    if request.method == "POST":
        amount = request.form.get("amount", type=int)
        if not amount or amount < 10 or amount > 2000:
            flash("Enter an amount between ₹10 and ₹2000.", "error")
        else:
            # SIMULATED top-up. A real app would redirect to a payment gateway here.
            db.execute("UPDATE users SET wallet=wallet+? WHERE id=?", (amount, g.user["id"]))
            notify(db, g.user["id"], f"₹{amount} added to your canteen wallet (demo top-up).")
            db.commit()
            flash(f"₹{amount} added to your wallet.", "success")
        return redirect(url_for("wallet"))
    return render_template("wallet.html")


# --------------------------------------------------------------------------
# Orders: list, tracking, cancel, feedback
# --------------------------------------------------------------------------
def get_own_order(db, order_id):
    order = db.execute("SELECT * FROM orders WHERE id=? AND user_id=?",
                       (order_id, g.user["id"])).fetchone()
    if order is None:
        abort(404, "Order not found.")
    return order


@app.route("/orders")
@student_required
def orders():
    rows = get_db().execute(
        "SELECT o.*, (SELECT GROUP_CONCAT(qty||' x '||name, ', ') FROM order_items "
        "WHERE order_id=o.id) AS summary FROM orders o WHERE user_id=? ORDER BY id DESC",
        (g.user["id"],)).fetchall()
    return render_template("orders.html", orders=rows)


@app.route("/orders/<int:order_id>")
@student_required
def order_detail(order_id):
    db = get_db()
    order = get_own_order(db, order_id)
    items = db.execute("SELECT * FROM order_items WHERE order_id=?", (order_id,)).fetchall()
    fb = db.execute("SELECT * FROM feedback WHERE order_id=?", (order_id,)).fetchone()
    return render_template("order_detail.html", order=order, items=items, fb=fb,
                           eta=estimate_minutes(db, order))


def cancel_order(db, order, by_admin=False):
    db.execute("UPDATE orders SET status='Cancelled', updated_at=datetime('now','localtime') "
               "WHERE id=?", (order["id"],))
    msg = f"Order #{order['token']} was cancelled" + (" by the canteen." if by_admin else ".")
    if order["payment_status"] == "Paid":
        db.execute("UPDATE users SET wallet=wallet+? WHERE id=?", (order["total"], order["user_id"]))
        db.execute("UPDATE orders SET payment_status='Refunded' WHERE id=?", (order["id"],))
        msg += f" ₹{order['total']} refunded to your canteen wallet."
    else:
        db.execute("UPDATE orders SET payment_status='Void' WHERE id=?", (order["id"],))
    notify(db, order["user_id"], msg)


@app.post("/orders/<int:order_id>/cancel")
@student_required
def order_cancel(order_id):
    db = get_db()
    order = get_own_order(db, order_id)
    if order["status"] != "Placed":
        flash("The kitchen has already started this order, so it can't be cancelled.", "error")
    else:
        cancel_order(db, order)
        db.commit()
        flash("Order cancelled.", "success")
    return redirect(url_for("order_detail", order_id=order_id))


@app.post("/orders/<int:order_id>/feedback")
@student_required
def order_feedback(order_id):
    db = get_db()
    order = get_own_order(db, order_id)
    rating = request.form.get("rating", type=int)
    comment = request.form.get("comment", "").strip()[:300]
    if order["status"] != "Completed":
        flash("You can rate an order after it is completed.", "error")
    elif rating not in (1, 2, 3, 4, 5):
        flash("Please choose a rating from 1 to 5.", "error")
    else:
        try:
            db.execute("INSERT INTO feedback(order_id,user_id,rating,comment) VALUES(?,?,?,?)",
                       (order_id, g.user["id"], rating, comment))
            db.commit()
            flash("Thanks for your feedback!", "success")
        except sqlite3.IntegrityError:
            flash("You have already rated this order.", "error")
    return redirect(url_for("order_detail", order_id=order_id))


# --------------------------------------------------------------------------
# JSON APIs used for real-time updates (polling)
# --------------------------------------------------------------------------
@app.get("/api/orders/<int:order_id>")
@student_required
def api_order(order_id):
    db = get_db()
    order = get_own_order(db, order_id)
    return jsonify(status=order["status"], payment_status=order["payment_status"],
                   eta=estimate_minutes(db, order))


@app.get("/api/notifications")
@student_required
def api_notifications():
    db = get_db()
    rows = db.execute("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 10",
                      (g.user["id"],)).fetchall()
    unread = db.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND is_read=0",
                        (g.user["id"],)).fetchone()[0]
    return jsonify(unread=unread, items=[
        {"id": r["id"], "message": r["message"], "time": fmt_dt(r["created_at"]),
         "is_read": bool(r["is_read"])} for r in rows])


@app.post("/api/notifications/read")
@student_required
def api_notifications_read():
    db = get_db()
    db.execute("UPDATE notifications SET is_read=1 WHERE user_id=?", (g.user["id"],))
    db.commit()
    return jsonify(ok=True)


# --------------------------------------------------------------------------
# Admin module: menu management
# --------------------------------------------------------------------------
def parse_item_form(form):
    name = form.get("name", "").strip()
    category = form.get("category", "")
    price = form.get("price", type=int)
    prep = form.get("prep_minutes", type=int) or 5
    emoji = form.get("emoji", "").strip()[:4] or "🍽️"
    desc = form.get("description", "").strip()[:120]
    if not name or len(name) > 60:
        return None, "Item name is required (max 60 characters)."
    if category not in CATEGORIES:
        return None, "Choose a valid category."
    if price is None or not (1 <= price <= 5000):
        return None, "Price must be a whole number between ₹1 and ₹5000."
    if not (1 <= prep <= 60):
        return None, "Preparation time must be between 1 and 60 minutes."
    return {"name": name, "category": category, "price": price, "emoji": emoji,
            "is_veg": 1 if form.get("is_veg") else 0,
            "available": 1 if form.get("available") else 0,
            "description": desc, "prep_minutes": prep}, None


@app.route("/admin/menu")
@admin_required
def admin_menu():
    items = get_db().execute("SELECT * FROM menu_items ORDER BY category, name").fetchall()
    return render_template("admin_menu.html", items=items)


@app.route("/admin/menu/new", methods=["GET", "POST"])
@admin_required
def admin_menu_new():
    if request.method == "POST":
        data, error = parse_item_form(request.form)
        if error:
            flash(error, "error")
            return render_template("admin_item_form.html", item=request.form, is_new=True)
        db = get_db()
        db.execute("INSERT INTO menu_items(name,category,price,emoji,is_veg,available,description,"
                   "prep_minutes) VALUES(:name,:category,:price,:emoji,:is_veg,:available,"
                   ":description,:prep_minutes)", data)
        db.commit()
        flash(f"'{data['name']}' added to the menu.", "success")
        return redirect(url_for("admin_menu"))
    return render_template("admin_item_form.html",
                           item={"available": 1, "is_veg": 1, "emoji": "🍽️", "prep_minutes": 5},
                           is_new=True)


@app.route("/admin/menu/<int:item_id>/edit", methods=["GET", "POST"])
@admin_required
def admin_menu_edit(item_id):
    db = get_db()
    item = db.execute("SELECT * FROM menu_items WHERE id=?", (item_id,)).fetchone()
    if item is None:
        abort(404, "Menu item not found.")
    if request.method == "POST":
        data, error = parse_item_form(request.form)
        if error:
            flash(error, "error")
            return render_template("admin_item_form.html", item=request.form, is_new=False,
                                   item_id=item_id)
        data["id"] = item_id
        db.execute("UPDATE menu_items SET name=:name,category=:category,price=:price,emoji=:emoji,"
                   "is_veg=:is_veg,available=:available,description=:description,"
                   "prep_minutes=:prep_minutes WHERE id=:id", data)
        db.commit()
        flash("Menu item updated.", "success")
        return redirect(url_for("admin_menu"))
    return render_template("admin_item_form.html", item=dict(item), is_new=False, item_id=item_id)


@app.post("/admin/menu/<int:item_id>/toggle")
@admin_required
def admin_menu_toggle(item_id):
    db = get_db()
    db.execute("UPDATE menu_items SET available = 1 - available WHERE id=?", (item_id,))
    db.commit()
    return redirect(url_for("admin_menu"))


@app.post("/admin/menu/<int:item_id>/delete")
@admin_required
def admin_menu_delete(item_id):
    db = get_db()
    db.execute("DELETE FROM menu_items WHERE id=?", (item_id,))   # past orders keep name/price copy
    db.commit()
    flash("Menu item deleted.", "success")
    return redirect(url_for("admin_menu"))


# --------------------------------------------------------------------------
# Order management module: kitchen display
# --------------------------------------------------------------------------
@app.route("/admin/orders")
@admin_required
def admin_orders():
    return render_template("admin_orders.html")


def order_to_dict(db, o):
    items = db.execute("SELECT name, qty FROM order_items WHERE order_id=?", (o["id"],)).fetchall()
    return {"id": o["id"], "token": o["token"], "status": o["status"], "total": o["total"],
            "customer": o["customer"], "note": o["note"], "time": fmt_dt(o["created_at"]),
            "payment_method": o["payment_method"], "payment_status": o["payment_status"],
            "items": [{"name": i["name"], "qty": i["qty"]} for i in items]}


@app.get("/api/admin/orders")
@admin_required
def api_admin_orders():
    db = get_db()
    base = ("SELECT o.*, u.name AS customer FROM orders o JOIN users u ON u.id=o.user_id ")
    active = db.execute(base + "WHERE o.status IN ('Placed','Preparing','Ready') ORDER BY o.id").fetchall()
    recent = db.execute(base + "WHERE o.status IN ('Completed','Cancelled') "
                        "ORDER BY o.updated_at DESC, o.id DESC LIMIT 8").fetchall()
    return jsonify(active=[order_to_dict(db, o) for o in active],
                   recent=[order_to_dict(db, o) for o in recent])


STATUS_MESSAGES = {
    "Preparing": "Order #{t} is now being prepared 👨‍🍳",
    "Ready": "Order #{t} is READY! Please collect it from the counter 🎉",
    "Completed": "Order #{t} completed. Enjoy your meal! Do rate your experience.",
}


@app.post("/admin/orders/<int:order_id>/status")
@admin_required
def admin_order_status(order_id):
    db = get_db()
    order = db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    if order is None:
        return jsonify(ok=False, error="Order not found"), 404
    new, cur = request.form.get("status"), order["status"]
    if new == "Cancelled" and cur in ("Placed", "Preparing"):
        cancel_order(db, order, by_admin=True)
    elif NEXT_STATUS.get(cur) == new:
        db.execute("UPDATE orders SET status=?, updated_at=datetime('now','localtime') WHERE id=?",
                   (new, order_id))
        if new == "Completed" and order["payment_status"] == "Pending":
            db.execute("UPDATE orders SET payment_status='Paid' WHERE id=?", (order_id,))  # cash collected
        notify(db, order["user_id"], STATUS_MESSAGES[new].format(t=order["token"]))
    else:
        return jsonify(ok=False, error=f"Cannot change {cur} order to {new}"), 400
    db.commit()
    return jsonify(ok=True)


# --------------------------------------------------------------------------
# Admin dashboard / reports
# --------------------------------------------------------------------------
@app.route("/admin")
@admin_required
def admin_dashboard():
    db = get_db()
    today = db.execute("SELECT date('now','localtime')").fetchone()[0]
    t = db.execute(
        "SELECT COUNT(*) c, COALESCE(SUM(CASE WHEN payment_status='Paid' THEN total END),0) paid, "
        "COALESCE(SUM(CASE WHEN payment_status='Pending' THEN total END),0) pending "
        "FROM orders WHERE order_date=? AND status!='Cancelled'", (today,)).fetchone()
    active = db.execute("SELECT COUNT(*) FROM orders WHERE status IN ('Placed','Preparing','Ready')"
                        ).fetchone()[0]
    students = db.execute("SELECT COUNT(*) FROM users WHERE role='student'").fetchone()[0]

    days = []
    for i in range(6, -1, -1):
        d = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=i)).strftime("%Y-%m-%d")
        row = db.execute(
            "SELECT COUNT(*) c, COALESCE(SUM(total),0) s FROM orders "
            "WHERE order_date=? AND status!='Cancelled'", (d,)).fetchone()
        days.append({"label": datetime.strptime(d, "%Y-%m-%d").strftime("%a %d"),
                     "orders": row["c"], "sales": row["s"]})
    max_sales = max([d["sales"] for d in days] + [1])

    popular = db.execute(
        "SELECT oi.name, SUM(oi.qty) qty, SUM(oi.qty*oi.price) revenue FROM order_items oi "
        "JOIN orders o ON o.id=oi.order_id WHERE o.status!='Cancelled' "
        "AND o.order_date >= date('now','localtime','-30 day') "
        "GROUP BY oi.name ORDER BY qty DESC LIMIT 8").fetchall()
    max_qty = max([p["qty"] for p in popular] + [1])

    rating = db.execute("SELECT ROUND(AVG(rating),1) a, COUNT(*) c FROM feedback").fetchone()
    reviews = db.execute(
        "SELECT f.*, u.name, o.token FROM feedback f JOIN users u ON u.id=f.user_id "
        "JOIN orders o ON o.id=f.order_id ORDER BY f.id DESC LIMIT 6").fetchall()
    return render_template("admin_dashboard.html", t=t, active=active, students=students,
                           days=days, max_sales=max_sales, popular=popular, max_qty=max_qty,
                           rating=rating, reviews=reviews)


@app.route("/admin/export.csv")
@admin_required
def admin_export():
    rows = get_db().execute(
        "SELECT o.id, o.order_date, o.token, u.name, u.usn, o.total, o.status, o.payment_method, "
        "o.payment_status, o.created_at, (SELECT GROUP_CONCAT(qty||' x '||name, '; ') "
        "FROM order_items WHERE order_id=o.id) items FROM orders o JOIN users u ON u.id=o.user_id "
        "ORDER BY o.id").fetchall()
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Order ID", "Date", "Token", "Customer", "USN", "Total (Rs)", "Status",
                "Payment method", "Payment status", "Placed at", "Items"])
    for r in rows:
        w.writerow(list(r))
    return Response(out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=canteen_orders.csv"})


init_db()

if __name__ == "__main__":
    print("\n  Smart Canteen running at http://127.0.0.1:5000")
    print("  Admin  : admin@canteen.com / (ADMIN_PASSWORD env var, default admin123)")
    print("  Student: student@canteen.com / student123\n")
    app.run(host="127.0.0.1", port=5000, debug=os.environ.get("FLASK_DEBUG") == "1")
