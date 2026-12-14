import hashlib
import hmac
import os
import re
import sqlite3
import uuid
from datetime import datetime
DATABASE_FILE = os.environ.get("AUMC_DB_PATH", "aumc_cafeteria.db")
PASSWORD_ITERATIONS = 180_000
FOOD_ITEMS = [
    ("Chicken Biryani", 250, "🍛", "Aromatic rice with chicken"),
    ("Zinger Burger", 200, "🍔", "Crispy chicken burger"),
    ("Club Sandwich", 220, "🥪", "Fresh layered sandwich"),
    ("French Fries", 120, "🍟", "Golden crispy fries"),
    ("Chicken Roll", 150, "🌯", "Chicken roll with sauce"),
    ("Cold Drink", 80, "🥤", "Chilled soft drink"),
]
ORDER_STATUSES = ["Order Received", "Preparing", "Ready for Pickup"]
# DATABASE LAYER
def get_connection(db_path=DATABASE_FILE):
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection
def initialize_database(db_path=DATABASE_FILE):
    with get_connection(db_path) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS food_menu (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                price INTEGER NOT NULL CHECK(price >= 0),
                icon TEXT NOT NULL,
                description TEXT NOT NULL,
                available INTEGER NOT NULL DEFAULT 1
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_code TEXT NOT NULL UNIQUE,
                user_id INTEGER NOT NULL,
                total INTEGER NOT NULL CHECK(total >= 0),
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL,
                food_id INTEGER NOT NULL,
                food_name TEXT NOT NULL,
                unit_price INTEGER NOT NULL,
                quantity INTEGER NOT NULL CHECK(quantity > 0),
                line_total INTEGER NOT NULL,
                FOREIGN KEY(order_id) REFERENCES orders(id) ON DELETE CASCADE,
                FOREIGN KEY(food_id) REFERENCES food_menu(id)
            )
        """)
        count = connection.execute("SELECT COUNT(*) FROM food_menu").fetchone()[0]
        if count == 0:
            connection.executemany(
                "INSERT INTO food_menu(name, price, icon, description) VALUES (?, ?, ?, ?)",
                FOOD_ITEMS,
            )
# VALIDATION & AUTHENTICATION
def validate_email(email):
    if not isinstance(email, str):
        return False
    return bool(re.fullmatch(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", email.strip()))
def validate_password(password):
    return isinstance(password, str) and len(password) >= 8
def validate_required_fields(*values):
    return all(isinstance(value, str) and value.strip() for value in values)
def hash_password(password, salt=None):
    if not isinstance(password, str) or not password:
        raise ValueError("Password cannot be empty.")
    salt_bytes = bytes.fromhex(salt) if isinstance(salt, str) else (salt or os.urandom(16))
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt_bytes, PASSWORD_ITERATIONS
    )
    return salt_bytes.hex() + ":" + digest.hex()
def verify_password(password, stored_hash):
    try:
        salt_hex, digest_hex = stored_hash.split(":", 1)
        candidate = hash_password(password, bytes.fromhex(salt_hex)).split(":", 1)[1]
        return hmac.compare_digest(candidate, digest_hex)
    except (ValueError, TypeError, AttributeError):
        return False
def register_user(name, email, password, db_path=DATABASE_FILE):
    if not validate_required_fields(name, email, password):
        return False, "Please complete every field.", None
    if not validate_email(email):
        return False, "Enter a valid email address.", None
    if not validate_password(password):
        return False, "Password must contain at least 8 characters.", None
    try:
        with get_connection(db_path) as connection:
            cursor = connection.execute(
                "INSERT INTO users(name, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
                (
                    name.strip(),
                    email.strip().lower(),
                    hash_password(password),
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
            user_row = connection.execute(
                "SELECT * FROM users WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
            return True, "Account created successfully.", dict(user_row)
    except sqlite3.IntegrityError:
        return False, "An account with this email already exists.", None
    except sqlite3.Error:
        return False, "Database error. Please try again.", None
def authenticate_user(email, password, db_path=DATABASE_FILE):
    if not validate_required_fields(email, password) or not validate_email(email):
        return None
    with get_connection(db_path) as connection:
        user = connection.execute(
            "SELECT * FROM users WHERE email = ?", (email.strip().lower(),)
        ).fetchone()
    if user and verify_password(password, user["password_hash"]):
        return dict(user)
    return None
def get_user_by_id(user_id, db_path=DATABASE_FILE):
    with get_connection(db_path) as connection:
        user = connection.execute(
            "SELECT * FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    return dict(user) if user else None
def update_profile(user_id, name, email, db_path=DATABASE_FILE):
    if not validate_required_fields(name, email) or not validate_email(email):
        return False, "Enter a name and a valid email address."
    try:
        with get_connection(db_path) as connection:
            connection.execute(
                "UPDATE users SET name = ?, email = ? WHERE id = ?",
                (name.strip(), email.strip().lower(), user_id),
            )
        return True, "Profile updated successfully."
    except sqlite3.IntegrityError:
        return False, "That email address is already registered."
    except sqlite3.Error:
        return False, "Could not update the profile."

# MENU, CART & ORDERS
def get_menu(db_path=DATABASE_FILE):
    with get_connection(db_path) as connection:
        rows = connection.execute(
            "SELECT * FROM food_menu WHERE available = 1 ORDER BY id"
        ).fetchall()
    return [dict(row) for row in rows]

def add_to_cart(cart, food_id, quantity=1):
    if not isinstance(quantity, int) or quantity < 1:
        raise ValueError("Quantity must be a positive whole number.")
    updated = dict(cart)
    updated[food_id] = updated.get(food_id, 0) + quantity
    return updated

def set_cart_quantity(cart, food_id, quantity):
    if not isinstance(quantity, int) or quantity < 0:
        raise ValueError("Quantity must be a non-negative whole number.")
    updated = dict(cart)
    if quantity == 0:
        updated.pop(food_id, None)
    else:
        updated[food_id] = quantity
    return updated
def calculate_cart_total(cart, menu_items):
    prices = {item["id"]: item["price"] for item in menu_items}
    total = 0
    for food_id, quantity in cart.items():
        if food_id not in prices:
            raise ValueError("Cart contains an unknown menu item.")
        if not isinstance(quantity, int) or quantity < 1:
            raise ValueError("Cart quantities must be positive whole numbers.")
        total += prices[food_id] * quantity
    return total

def place_order(user_id, cart, db_path=DATABASE_FILE):
    if not cart:
        raise ValueError("Your cart is empty.")
    with get_connection(db_path) as connection:
        menu_rows = connection.execute(
            "SELECT * FROM food_menu WHERE available = 1"
        ).fetchall()
        menu_by_id = {row["id"]: row for row in menu_rows}
        order_lines = []
        total = 0
        for food_id, quantity in cart.items():
            if food_id not in menu_by_id:
                raise ValueError("A selected food item is no longer available.")
            if not isinstance(quantity, int) or quantity < 1:
                raise ValueError("Cart quantities must be positive whole numbers.")
            item = menu_by_id[food_id]
            line_total = item["price"] * quantity
            total += line_total
            order_lines.append((item, quantity, line_total))

        order_code = "AUMC" + uuid.uuid4().hex[:8].upper()
        cursor = connection.execute(
            "INSERT INTO orders(order_code, user_id, total, status, created_at) VALUES (?, ?, ?, ?, ?)",
            (order_code, user_id, total, ORDER_STATUSES[0], datetime.now().isoformat(timespec="seconds")),
        )
        order_db_id = cursor.lastrowid
        for item, quantity, line_total in order_lines:
            connection.execute(
                """INSERT INTO order_items
                   (order_id, food_id, food_name, unit_price, quantity, line_total)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (order_db_id, item["id"], item["name"], item["price"], quantity, line_total),
            )
    return order_code, total

def get_order(order_code, user_id, db_path=DATABASE_FILE):
    with get_connection(db_path) as connection:
        order = connection.execute(
            "SELECT * FROM orders WHERE order_code = ? AND user_id = ?",
            (order_code, user_id),
        ).fetchone()
        if not order:
            return None
        items = connection.execute(
            "SELECT * FROM order_items WHERE order_id = ? ORDER BY id",
            (order["id"],),
        ).fetchall()
    result = dict(order)
    result["items"] = [dict(item) for item in items]
    return result

def get_user_orders(user_id, db_path=DATABASE_FILE):
    with get_connection(db_path) as connection:
        rows = connection.execute(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC", (user_id,)
        ).fetchall()
    return [dict(row) for row in rows]

def advance_order_status(order_code, user_id, db_path=DATABASE_FILE):
    with get_connection(db_path) as connection:
        order = connection.execute(
            "SELECT status FROM orders WHERE order_code = ? AND user_id = ?",
            (order_code, user_id),
        ).fetchone()
        if not order:
            return False, "Order not found."
        current_index = ORDER_STATUSES.index(order["status"])
        if current_index >= len(ORDER_STATUSES) - 1:
            return False, "This order is already ready for pickup."
        next_status = ORDER_STATUSES[current_index + 1]
        connection.execute(
            "UPDATE orders SET status = ? WHERE order_code = ?",
            (next_status, order_code),
        )
    return True, next_status

# STREAMLIT USER INTERFACE
def render_cart(user_id, key_prefix):
    import streamlit as st

    menu = {item["id"]: item for item in get_menu()}
    cart = st.session_state.cart
    if not cart:
        st.info("Your cart is empty. Add something from today's menu.")
        return

    for food_id, quantity in list(cart.items()):
        item = menu.get(food_id)
        if not item:
            continue
        col1, col2, col3 = st.columns([4, 2, 2])
        col1.write(f"{item['icon']} **{item['name']}**")
        col1.caption(f"Rs. {item['price']} each")
        new_qty = col2.number_input("Qty", 0, 30, quantity, key=f"{key_prefix}_qty_{food_id}")
        if new_qty != quantity:
            st.session_state.cart = set_cart_quantity(st.session_state.cart, food_id, int(new_qty))
            st.rerun()
        col3.write(f"**Rs. {item['price'] * quantity:,}**")

    st.divider()
    total = calculate_cart_total(st.session_state.cart, list(menu.values()))
    st.subheader(f"Total: Rs. {total:,}")

    if st.button("Place Order →", type="primary", use_container_width=True, key=f"{key_prefix}_checkout"):
        try:
            code, order_total = place_order(user_id, st.session_state.cart)
            st.session_state.last_order = code
            st.session_state.cart = {}
            st.session_state.page = "Track Your Order"
            st.session_state.flash_msg = f"Order {code} placed successfully! Total: Rs. {order_total:,}"
            st.rerun()
        except (ValueError, sqlite3.Error) as error:
            st.error(str(error))

def main():
    import streamlit as st

    st.set_page_config(page_title="AUMC Cafeteria", page_icon="🍽️", layout="wide")
    initialize_database()

    st.markdown("""
    <style>
      @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700;800&display=swap');
      html, body, [class*="css"] {font-family:'DM Sans',sans-serif;}
      .stApp {background:#F7F8F3; color:#24352B;}
      [data-testid="stSidebar"] {background:#EAF0E7;}
      .hero {background:linear-gradient(120deg,#174B37,#287653);padding:24px 28px;
             border-radius:18px;color:white;margin-bottom:20px;}
      .hero h1 {color:#fff;font-size:28px;margin:0;}
      .hero p {color:#E3EEE5;margin:6px 0 0;}
      .food-card {background:#fff;border:1px solid #E4E8DE;border-radius:16px;
                  padding:16px;box-shadow:0 4px 14px #183d2610;margin-bottom:8px;}
      .food-icon {font-size:36px;}
      .food-name {font-size:17px;font-weight:700;color:#24352B;}
      .food-desc {font-size:12px;color:#78847A;min-height:20px;}
      .food-price {font-size:18px;font-weight:800;color:#287653;margin-top:6px;}
      div.stButton>button[kind="primary"] {background:#287653;border-color:#287653;color:white;}
      div.stButton>button {border-radius:10px;}
      h1,h2,h3 {color:#214C37;}
    </style>
    """, unsafe_allow_html=True)

    defaults = {"user": None, "cart": {}, "page": "Home", "last_order": None, "flash_msg": None}
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value

    # Restore login session across page refresh via URL query parameter (?uid=...)
    if not st.session_state.user and "uid" in st.query_params:
        try:
            saved_user = get_user_by_id(int(st.query_params["uid"]))
            if saved_user:
                st.session_state.user = saved_user
        except (ValueError, TypeError):
            st.query_params.clear()

    st.markdown(
        '<div class="hero"><h1>🍽️ AUMC Cafeteria</h1><p>Fresh food · Easy ordering · Campus convenience</p></div>',
        unsafe_allow_html=True,
    )

    # Authentication screen (Sign In & Sign Up)
    if not st.session_state.user:
        left, right = st.columns([1, 1.05], gap="large")
        with left:
            st.markdown(
                '<div class="hero" style="min-height:300px;text-align:center;padding-top:55px">'
                '<div style="font-size:72px">☕</div><h1>Eat Smart</h1>'
                '<p>Your campus food, just a few clicks away.</p>'
                '<div style="font-size:50px;margin-top:25px">🌿 🍃 🌿</div></div>',
                unsafe_allow_html=True,
            )
        with right:
            st.subheader("Welcome to AUMC Cafeteria")
            tab_signin, tab_signup = st.tabs(["Sign In", "Sign Up"])

            with tab_signin:
                with st.form("signin_form"):
                    email = st.text_input("Email address")
                    password = st.text_input("Password", type="password")
                    submitted = st.form_submit_button("Sign In →", type="primary", use_container_width=True)
                if submitted:
                    user = authenticate_user(email, password)
                    if user:
                        st.session_state.user = user
                        st.session_state.page = "Home"
                        st.query_params["uid"] = str(user["id"])
                        st.rerun()
                    else:
                        st.error("Invalid email or password.")

            with tab_signup:
                with st.form("signup_form"):
                    name = st.text_input("Full name")
                    email = st.text_input("Email address")
                    password = st.text_input("Password (at least 8 characters)", type="password")
                    confirm = st.text_input("Confirm password", type="password")
                    submitted = st.form_submit_button("Create Account →", type="primary", use_container_width=True)
                if submitted:
                    if password != confirm:
                        st.error("Passwords do not match.")
                    else:
                        ok, message, new_user = register_user(name, email, password)
                        if ok and new_user:
                            st.session_state.user = new_user
                            st.session_state.page = "Home"
                            st.query_params["uid"] = str(new_user["id"])
                            st.rerun()
                        else:
                            st.error(message)
        st.stop()

    # Authenticated navigation
    user = st.session_state.user
    if st.session_state.flash_msg:
        st.success(st.session_state.flash_msg)
        st.session_state.flash_msg = None

    with st.sidebar:
        st.markdown("## ☕ AUMC Cafeteria")
        st.caption(f"Hello, {user['name']}")
        st.divider()
        pages = ["Home", "Track Your Order", "Profile"]
        st.session_state.page = st.radio(
            "MENU",
            pages,
            index=pages.index(st.session_state.page) if st.session_state.page in pages else 0,
        )
        st.divider()
        st.write(f"🛒 **{sum(st.session_state.cart.values())}** item(s)")
        st.write(f"**Rs. {calculate_cart_total(st.session_state.cart, get_menu()):,}**")
        if st.button("Log Out", use_container_width=True):
            st.session_state.user = None
            st.session_state.cart = {}
            st.session_state.last_order = None
            st.query_params.clear()
            st.rerun()

    page = st.session_state.page

    # Home & Cart
    if page == "Home":
        st.subheader("Today's Menu")
        st.caption("Choose your favourites and add them to your cart.")
        menu = get_menu()
        for start in range(0, len(menu), 3):
            cols = st.columns(3, gap="medium")
            for col, item in zip(cols, menu[start:start + 3]):
                with col:
                    st.markdown(
                        f"""<div class="food-card"><div class="food-icon">{item['icon']}</div>
                        <div class="food-name">{item['name']}</div><div class="food-desc">{item['description']}</div>
                        <div class="food-price">Rs. {item['price']}</div></div>""",
                        unsafe_allow_html=True,
                    )
                    qty = st.number_input("Quantity", 1, 10, 1, key=f"menu_qty_{item['id']}")
                    if st.button("＋ Add to Cart", key=f"add_btn_{item['id']}", use_container_width=True):
                        st.session_state.cart = add_to_cart(st.session_state.cart, item["id"], int(qty))
                        st.rerun()

        st.divider()
        st.subheader("🛒 Your Cart")
        render_cart(user["id"], key_prefix="home")

    # Track Your Order
    elif page == "Track Your Order":
        st.subheader("📦 Track Your Order")
        orders = get_user_orders(user["id"])
        if not orders:
            st.info("No orders yet. Visit Home to order food.")
        else:
            codes = [order["order_code"] for order in orders]
            default = st.session_state.last_order if st.session_state.last_order in codes else codes[0]
            code = st.selectbox("Choose an order", codes, index=codes.index(default))
            order = get_order(code, user["id"])
            st.markdown(f"### Order #{code}")
            st.caption(f"Placed: {order['created_at'].replace('T', ' ')}")
            for item in order["items"]:
                st.write(f"🍽️ **{item['food_name']}** × {item['quantity']} — Rs. {item['line_total']:,}")
            st.subheader(f"Total: Rs. {order['total']:,}")
            current = ORDER_STATUSES.index(order["status"])
            st.progress((current + 1) / len(ORDER_STATUSES))
            st.write("  →  ".join(("✅ " if i <= current else "◯ ") + s for i, s in enumerate(ORDER_STATUSES)))
            if current < len(ORDER_STATUSES) - 1:
                if st.button("Advance Order Status", type="primary"):
                    ok, msg = advance_order_status(code, user["id"])
                    if ok:
                        st.rerun()
                    else:
                        st.error(msg)
            else:
                st.success("Your order is ready for pickup!")

    # Profile
    elif page == "Profile":
        st.subheader("👤 My Profile")
        st.write(f"**{user['name']}**  ·  {user['email']}")
        with st.expander("Edit Profile"):
            with st.form("profile_form"):
                name = st.text_input("Full name", user["name"])
                email = st.text_input("Email address", user["email"])
                saved = st.form_submit_button("Save Changes", type="primary")
            if saved:
                ok, msg = update_profile(user["id"], name, email)
                if ok:
                    st.session_state.user = get_user_by_id(user["id"])
                    st.session_state.flash_msg = msg
                    st.rerun()
                else:
                    st.error(msg)

        with st.expander("🛒 My Cart", expanded=True):
            render_cart(user["id"], key_prefix="profile")

        with st.expander("📦 My Orders"):
            history = get_user_orders(user["id"])
            if history:
                st.dataframe(
                    [{"Order": o["order_code"], "Total (Rs.)": o["total"], "Status": o["status"]} for o in history],
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.write("No previous orders.")

    st.divider()
    st.caption("AUMC Cafeteria Management System · Streamlit + SQLite")

if __name__ == "__main__":
    main()