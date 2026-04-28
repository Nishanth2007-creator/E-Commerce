from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import sqlite3
import os
import random
import smtplib
import requests as http_requests
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime, timedelta
import time
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.secret_key = "rtb_foods_secret_key_2024"

# ── SMTP Configuration ────────────────────────────────────────
SMTP_HOST = os.environ.get('SMTP_HOST', 'smtp.gmail.com')
SMTP_PORT = int(os.environ.get('SMTP_PORT', 587))
SMTP_USER = os.environ.get('SMTP_USER', '')
SMTP_PASS = os.environ.get('SMTP_PASS', '')
DEV_MODE  = os.environ.get('DEV_MODE', 'true').lower() == 'true'

# ── Fast2SMS Configuration (free SMS OTP for India) ───────────
# Sign up free at https://www.fast2sms.com → Dashboard → Dev API
FAST2SMS_API_KEY = os.environ.get('FAST2SMS_API_KEY', '')

UPLOAD_FOLDER    = 'static/uploads'
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
os.makedirs(UPLOAD_FOLDER, exist_ok=True)


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


# ════════════════════════════════════════════════
# DATABASE
# ════════════════════════════════════════════════

def get_db():
    conn = sqlite3.connect('database.db')
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    c = conn.cursor()

    c.execute("""CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        role TEXT DEFAULT 'customer',
        email TEXT,
        phone TEXT,
        alt_phone TEXT,
        address TEXT,
        pincode TEXT
    )""")

    c.execute("""CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        description TEXT,
        image TEXT,
        category TEXT,
        featured INTEGER DEFAULT 0
    )""")

    c.execute("""CREATE TABLE IF NOT EXISTS product_variants (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id INTEGER,
        size TEXT,
        price REAL,
        stock INTEGER DEFAULT 0,
        FOREIGN KEY(product_id) REFERENCES products(id)
    )""")

    c.execute("""CREATE TABLE IF NOT EXISTS cart (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        variant_id INTEGER,
        quantity INTEGER DEFAULT 1,
        FOREIGN KEY(user_id) REFERENCES users(id),
        FOREIGN KEY(variant_id) REFERENCES product_variants(id)
    )""")

    c.execute("""CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        total_price REAL,
        status TEXT DEFAULT 'Pending',
        delivery_address TEXT,
        payment_method TEXT DEFAULT 'COD',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id)
    )""")

    # Add new columns to existing orders table if upgrading
    try:
        c.execute("ALTER TABLE orders ADD COLUMN delivery_address TEXT")
    except Exception:
        pass
    try:
        c.execute("ALTER TABLE orders ADD COLUMN payment_method TEXT DEFAULT 'COD'")
    except Exception:
        pass

    c.execute("""CREATE TABLE IF NOT EXISTS order_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id INTEGER,
        product_id INTEGER,
        variant_id INTEGER,
        quantity INTEGER,
        price REAL,
        FOREIGN KEY(order_id) REFERENCES orders(id)
    )""")

    # Seed admin
    c.execute("SELECT id FROM users WHERE username='admin'")
    if not c.fetchone():
        c.execute(
            "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
            ('admin', generate_password_hash('admin123'), 'admin')
        )

    # Seed sample products
    c.execute("SELECT COUNT(*) FROM products")
    if c.fetchone()[0] == 0:
        sample = [
            ('Turmeric Powder',
             'Pure sun-dried turmeric ground to a fine powder. Rich in curcumin for vibrant colour and health benefits.',
             '', 'Single Spices', 1),
            ('Red Chilli Powder',
             'Bold and fiery red chilli powder made from premium dried chillis. Perfect for curries and marinades.',
             '', 'Single Spices', 1),
            ('Coriander Powder',
             'Freshly ground coriander seeds with a warm, citrusy aroma. A kitchen staple for Indian cooking.',
             '', 'Single Spices', 1),
            ('Garam Masala',
             'An aromatic blend of 12 whole spices hand-mixed to perfection. The soul of Indian cuisine.',
             '', 'Blended Spices', 1),
            ('Cumin Powder',
             'Earthy and warm cumin finely ground for maximum flavour release in dals and rice dishes.',
             '', 'Single Spices', 0),
            ('Chicken Masala',
             'A bold, restaurant-style masala blend crafted for juicy chicken dishes and kebabs.',
             '', 'Blended Spices', 1),
            ('Pav Bhaji Masala',
             "A tangy, spicy blend that captures the street-food magic of Mumbai's iconic Pav Bhaji.",
             '', 'Blended Spices', 0),
            ('Biryani Masala',
             'Fragrant whole-spice masala ground fresh — the secret to a perfect, aromatic biryani.',
             '', 'Blended Spices', 0),
        ]
        c.executemany(
            "INSERT INTO products (name, description, image, category, featured) VALUES (?,?,?,?,?)",
            sample
        )
        c.execute("SELECT id FROM products")
        pids = [r[0] for r in c.fetchall()]
        variants = []
        for pid in pids:
            variants += [
                (pid, '50g',  49.00, 100),
                (pid, '100g', 89.00,  80),
                (pid, '200g', 159.00, 50),
            ]
        c.executemany(
            "INSERT INTO product_variants (product_id, size, price, stock) VALUES (?,?,?,?)",
            variants
        )

    conn.commit()
    conn.close()


init_db()


# ════════════════════════════════════════════════
# OTP HELPERS
# ════════════════════════════════════════════════

def generate_otp():
    return str(random.randint(100000, 999999))


def send_email_otp(to_email: str, otp: str, name: str = '') -> bool:
    """Send OTP via SMTP. Returns True on success."""
    if not SMTP_USER or not SMTP_PASS:
        return False  # Not configured → fallback to DEV mode
    try:
        msg = MIMEMultipart('alternative')
        msg['Subject'] = 'RTB Foods — Your Email Verification OTP'
        msg['From']    = f'RTB Foods <{SMTP_USER}>'
        msg['To']      = to_email

        html = f"""
        <div style="font-family:Inter,sans-serif;max-width:480px;margin:auto;
                    border:1px solid #f0e4ce;border-radius:12px;overflow:hidden;">
          <div style="background:linear-gradient(135deg,#2C1A0E,#5C3A1E);
                      padding:2rem;text-align:center;">
            <h2 style="color:#F5A623;margin:0;font-size:1.4rem;">RTB Foods</h2>
            <p style="color:#FFF8EE;opacity:.7;margin:.25rem 0 0;font-size:.85rem;">
              Daily Fresh · 100% Organics</p>
          </div>
          <div style="padding:2rem;background:#FFF8EE;">
            <h3 style="color:#2C1A0E;">Verify Your Email</h3>
            <p style="color:#5C3A1E;">Hi {name or 'there'}, use the OTP below to verify your email address.</p>
            <div style="background:white;border:2px dashed #C17B24;border-radius:10px;
                        padding:1.5rem;text-align:center;margin:1.5rem 0;">
              <span style="font-size:2.2rem;font-weight:800;
                           letter-spacing:.4rem;color:#C17B24;">{otp}</span>
            </div>
            <p style="color:#9B8B7A;font-size:.8rem;">
              This OTP expires in <strong>10 minutes</strong>.
              If you did not request this, ignore this email.</p>
          </div>
        </div>"""

        msg.attach(MIMEText(html, 'html'))
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASS)
            server.sendmail(SMTP_USER, to_email, msg.as_string())
        return True
    except Exception as e:
        print(f"[SMTP Error] {e}")
        return False


def send_sms_otp(phone: str, otp: str) -> bool:
    """
    Send OTP via Fast2SMS (India-only, free tier).
    Sign up at https://www.fast2sms.com → Dashboard → Dev API → copy key.
    Set env var: FAST2SMS_API_KEY=your_key_here
    """
    if not FAST2SMS_API_KEY:
        return False  # Not configured → fallback to DEV flash display

    # Sanitize: strip country prefix, keep last 10 digits
    clean = ''.join(filter(str.isdigit, phone))
    if clean.startswith('91') and len(clean) == 12:
        clean = clean[2:]
    clean = clean[-10:]

    if len(clean) != 10:
        print(f"[Fast2SMS] Invalid phone after cleanup: {clean}")
        return False

    try:
        resp = http_requests.post(
            'https://www.fast2sms.com/dev/bulkV2',
            headers={'authorization': FAST2SMS_API_KEY},
            json={
                'route':            'otp',
                'variables_values': otp,
                'flash':            0,
                'numbers':          clean,
            },
            timeout=10
        )
        data = resp.json()
        if data.get('return') is True:
            print(f"[Fast2SMS] OTP sent to {clean}")
            return True
        print(f"[Fast2SMS] API error: {data}")
        return False
    except Exception as e:
        print(f"[Fast2SMS Error] {e}")
        return False




def get_cart_count():
    if 'user_id' not in session:
        return 0
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT SUM(quantity) FROM cart WHERE user_id=?", (session['user_id'],))
    result = c.fetchone()[0]
    conn.close()
    return result or 0


def require_customer():
    return session.get('role') == 'customer'


# ════════════════════════════════════════════════
# AUTH — LOGIN
# ════════════════════════════════════════════════

@app.route('/', methods=['GET', 'POST'])
def login():
    # Already logged in → redirect appropriately
    if 'user_id' in session:
        if session.get('role') == 'admin':
            return redirect(url_for('admin'))
        return redirect(url_for('user'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        if not username or not password:
            flash('Please enter both username and password.', 'error')
            return render_template('login.html')

        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT * FROM users WHERE username=?", (username,))
        u = c.fetchone()
        conn.close()

        if u and check_password_hash(u['password'], password):
            session.clear()          # clear any stale session data
            session['user_id']  = u['id']
            session['role']     = u['role']
            session['username'] = u['username']

            if u['role'] == 'admin':
                return redirect(url_for('admin'))
            return redirect(url_for('user'))

        flash('Invalid username or password. Please try again.', 'error')

    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out.', 'info')
    return redirect(url_for('login'))


# ════════════════════════════════════════════════
# AUTH — REGISTER (Step 1: form)
# ════════════════════════════════════════════════

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username    = request.form.get('username', '').strip()
        email       = request.form.get('email', '').strip()
        password    = request.form.get('password', '')
        confirm_pwd = request.form.get('confirm_password', '')
        phone       = request.form.get('phone', '').strip()
        alt_phone   = request.form.get('alt_phone', '').strip()
        address     = request.form.get('address', '').strip()
        pincode     = request.form.get('pincode', '').strip()

        # ── Validation ──────────────────────────────────
        if not all([username, email, password, phone, address, pincode]):
            flash('Please fill in all required fields.', 'error')
            return render_template('register.html')

        if password != confirm_pwd:
            flash('Passwords do not match. Please try again.', 'error')
            return render_template('register.html')

        if len(password) < 6:
            flash('Password must be at least 6 characters.', 'error')
            return render_template('register.html')

        if not pincode.isdigit() or len(pincode) != 6:
            flash('Pincode must be exactly 6 digits.', 'error')
            return render_template('register.html')

        # Check username availability
        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT id FROM users WHERE username=?", (username,))
        if c.fetchone():
            conn.close()
            flash('Username already exists. Please choose another.', 'error')
            return render_template('register.html')
        c.execute("SELECT id FROM users WHERE email=?", (email,))
        if c.fetchone():
            conn.close()
            flash('This email is already registered. Please login.', 'error')
            return render_template('register.html')
        conn.close()

        # ── Generate OTPs ────────────────────────────────
        email_otp = generate_otp()
        phone_otp = generate_otp()
        expiry    = (datetime.now() + timedelta(minutes=10)).isoformat()

        # Store pending registration in session
        session['pending_user'] = {
            'username': username,
            'email':    email,
            'password': generate_password_hash(password),
            'phone':    phone,
            'alt_phone': alt_phone,
            'address':  address,
            'pincode':  pincode,
        }
        session['email_otp']   = email_otp
        session['phone_otp']   = phone_otp
        session['otp_expiry']  = expiry

        # ── Send / Display OTPs ──────────────────────────
        # Email OTP
        sent_email = send_email_otp(email, email_otp, username)
        if sent_email:
            flash(f'✅ Email OTP sent to {email}', 'success')
        else:
            flash(f'📧 [DEV] Email OTP: <strong>{email_otp}</strong> (configure SMTP_USER/SMTP_PASS for real emails)', 'info')

        # Phone/SMS OTP via Fast2SMS
        sent_sms = send_sms_otp(phone, phone_otp)
        if sent_sms:
            flash(f'✅ SMS OTP sent to {phone}', 'success')
        else:
            flash(f'📱 [DEV] Phone OTP: <strong>{phone_otp}</strong> (set FAST2SMS_API_KEY env var for real SMS)', 'info')

        return redirect(url_for('verify_otp'))

    return render_template('register.html')


# ════════════════════════════════════════════════
# AUTH — REGISTER (Step 2: OTP verification)
# ════════════════════════════════════════════════

@app.route('/verify-otp', methods=['GET', 'POST'])
def verify_otp():
    if 'pending_user' not in session:
        return redirect(url_for('register'))

    if request.method == 'POST':
        entered_email_otp = request.form.get('email_otp', '').strip()
        entered_phone_otp = request.form.get('phone_otp', '').strip()

        # Check expiry
        expiry = datetime.fromisoformat(session.get('otp_expiry', datetime.now().isoformat()))
        if datetime.now() > expiry:
            session.pop('pending_user', None)
            session.pop('email_otp', None)
            session.pop('phone_otp', None)
            flash('OTPs have expired. Please register again.', 'error')
            return redirect(url_for('register'))

        email_ok = entered_email_otp == session.get('email_otp')
        phone_ok = entered_phone_otp == session.get('phone_otp')

        if not email_ok:
            flash('Incorrect Email OTP. Please try again.', 'error')
            return render_template('verify_otp.html')

        if not phone_ok:
            flash('Incorrect Phone OTP. Please try again.', 'error')
            return render_template('verify_otp.html')

        # ── Create user account ──────────────────────────
        u = session['pending_user']
        conn = get_db()
        c = conn.cursor()
        try:
            c.execute("""
                INSERT INTO users (username, password, role, email, phone, alt_phone, address, pincode)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (u['username'], u['password'], 'customer',
                  u['email'], u['phone'], u['alt_phone'], u['address'], u['pincode']))
            conn.commit()
        except sqlite3.IntegrityError:
            flash('Account already exists. Please login.', 'error')
            return redirect(url_for('login'))
        finally:
            conn.close()

        # Clear pending OTP data
        for k in ('pending_user', 'email_otp', 'phone_otp', 'otp_expiry'):
            session.pop(k, None)

        flash('🎉 Account created successfully! Please login.', 'success')
        return redirect(url_for('login'))

    return render_template('verify_otp.html')


@app.route('/resend-otp')
def resend_otp():
    if 'pending_user' not in session:
        return redirect(url_for('register'))

    email_otp = generate_otp()
    phone_otp = generate_otp()
    session['email_otp']  = email_otp
    session['phone_otp']  = phone_otp
    session['otp_expiry'] = (datetime.now() + timedelta(minutes=10)).isoformat()

    u = session['pending_user']
    sent = send_email_otp(u['email'], email_otp, u['username'])
    if sent:
        flash(f'📧 New Email OTP sent to {u["email"]}', 'success')
    else:
        flash(f'📧 [DEV] New Email OTP: {email_otp}', 'info')
    flash(f'📱 [DEV] New Phone OTP: {phone_otp}', 'info')

    return redirect(url_for('verify_otp'))


# ════════════════════════════════════════════════
# USER — SHOP
# ════════════════════════════════════════════════

@app.route('/user')
def user():
    if not require_customer():
        return redirect(url_for('login'))

    search   = request.args.get('search', '').strip()
    category = request.args.get('category', '').strip()

    conn = get_db()
    c = conn.cursor()

    query  = "SELECT * FROM products WHERE 1=1"
    params = []
    if search:
        query += " AND name LIKE ?"
        params.append(f'%{search}%')
    if category:
        query += " AND category = ?"
        params.append(category)

    c.execute(query, params)
    products = c.fetchall()

    c.execute("SELECT DISTINCT category FROM products")
    categories = [r[0] for r in c.fetchall()]

    product_prices = {}
    for p in products:
        c.execute("SELECT MIN(price), MAX(price) FROM product_variants WHERE product_id=?", (p['id'],))
        r = c.fetchone()
        product_prices[p['id']] = {'min': r[0] or 0, 'max': r[1] or 0}

    c.execute("SELECT * FROM products WHERE featured=1 LIMIT 6")
    featured = c.fetchall()

    conn.close()

    return render_template('user_home.html',
                           products=products,
                           featured=featured,
                           categories=categories,
                           product_prices=product_prices,
                           cart_count=get_cart_count(),
                           search=search,
                           active_category=category)


@app.route('/product/<int:product_id>')
def product_detail(product_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))

    conn = get_db()
    c = conn.cursor()

    c.execute("SELECT * FROM products WHERE id=?", (product_id,))
    product = c.fetchone()
    if not product:
        conn.close()
        return redirect(url_for('user'))

    c.execute("SELECT * FROM product_variants WHERE product_id=? ORDER BY price", (product_id,))
    variants = c.fetchall()

    c.execute("SELECT * FROM products WHERE id!=? AND category=? LIMIT 4",
              (product_id, product['category']))
    related = c.fetchall()
    conn.close()

    return render_template('product_detail.html',
                           product=product,
                           variants=variants,
                           related=related,
                           cart_count=get_cart_count())


@app.route('/add_to_cart', methods=['POST'])
def add_to_cart():
    if not require_customer():
        return redirect(url_for('login'))

    variant_id = request.form.get('variant_id')
    quantity   = int(request.form.get('quantity', 1))

    conn = get_db()
    c = conn.cursor()

    c.execute("SELECT stock FROM product_variants WHERE id=?", (variant_id,))
    row = c.fetchone()
    if not row:
        conn.close()
        flash('Product variant not found.', 'error')
        return redirect(url_for('user'))

    stock = row['stock']
    if quantity > stock:
        conn.close()
        flash('Not enough stock available.', 'error')
        return redirect(url_for('user'))

    c.execute("SELECT id, quantity FROM cart WHERE user_id=? AND variant_id=?",
              (session['user_id'], variant_id))
    existing = c.fetchone()

    if existing:
        new_qty = existing['quantity'] + quantity
        if new_qty > stock:
            flash('Stock limit exceeded.', 'error')
        else:
            c.execute("UPDATE cart SET quantity=? WHERE id=?", (new_qty, existing['id']))
            flash('Cart updated!', 'success')
    else:
        c.execute("INSERT INTO cart (user_id, variant_id, quantity) VALUES (?,?,?)",
                  (session['user_id'], variant_id, quantity))
        flash('Added to cart!', 'success')

    conn.commit()
    conn.close()
    return redirect(url_for('view_cart'))


@app.route('/cart')
def view_cart():
    if not require_customer():
        return redirect(url_for('login'))

    conn = get_db()
    c = conn.cursor()
    c.execute("""
        SELECT cart.id, products.name, products.image,
               product_variants.size, product_variants.price,
               cart.quantity, product_variants.stock,
               product_variants.id as variant_id
        FROM cart
        JOIN product_variants ON cart.variant_id = product_variants.id
        JOIN products ON product_variants.product_id = products.id
        WHERE cart.user_id=?
    """, (session['user_id'],))
    items    = c.fetchall()
    subtotal = sum(i['price'] * i['quantity'] for i in items)
    shipping = 0 if subtotal >= 500 else 60
    total    = subtotal + shipping
    conn.close()

    return render_template('cart.html',
                           items=items,
                           subtotal=subtotal,
                           shipping=shipping,
                           total=total,
                           cart_count=get_cart_count())


@app.route('/increase/<int:cart_id>')
def increase_quantity(cart_id):
    if not require_customer():
        return redirect(url_for('login'))
    conn = get_db()
    c = conn.cursor()
    c.execute("""SELECT cart.quantity, product_variants.stock
                 FROM cart JOIN product_variants ON cart.variant_id=product_variants.id
                 WHERE cart.id=? AND cart.user_id=?""", (cart_id, session['user_id']))
    r = c.fetchone()
    if r and r['quantity'] < r['stock']:
        c.execute("UPDATE cart SET quantity=quantity+1 WHERE id=?", (cart_id,))
        conn.commit()
    conn.close()
    return redirect(url_for('view_cart'))


@app.route('/decrease/<int:cart_id>')
def decrease_quantity(cart_id):
    if not require_customer():
        return redirect(url_for('login'))
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT quantity FROM cart WHERE id=? AND user_id=?",
              (cart_id, session['user_id']))
    r = c.fetchone()
    if r:
        if r['quantity'] > 1:
            c.execute("UPDATE cart SET quantity=quantity-1 WHERE id=?", (cart_id,))
        else:
            c.execute("DELETE FROM cart WHERE id=?", (cart_id,))
        conn.commit()
    conn.close()
    return redirect(url_for('view_cart'))


@app.route('/remove_from_cart/<int:cart_id>')
def remove_from_cart(cart_id):
    if not require_customer():
        return redirect(url_for('login'))
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM cart WHERE id=? AND user_id=?", (cart_id, session['user_id']))
    conn.commit()
    conn.close()
    flash('Item removed from cart.', 'info')
    return redirect(url_for('view_cart'))


@app.route('/checkout')
def checkout():
    if not require_customer():
        return redirect(url_for('login'))

    user_id = session['user_id']
    conn = get_db()
    c = conn.cursor()

    # Get cart items
    c.execute("""
        SELECT cart.id, products.name, products.image,
               product_variants.size, product_variants.price,
               cart.quantity, product_variants.stock,
               product_variants.id as variant_id
        FROM cart
        JOIN product_variants ON cart.variant_id = product_variants.id
        JOIN products ON product_variants.product_id = products.id
        WHERE cart.user_id=?
    """, (user_id,))
    items = c.fetchall()

    if not items:
        conn.close()
        flash('Your cart is empty.', 'info')
        return redirect(url_for('view_cart'))

    subtotal = sum(i['price'] * i['quantity'] for i in items)
    shipping = 0 if subtotal >= 500 else 60
    total    = subtotal + shipping

    # Pre-fill user profile
    c.execute("SELECT * FROM users WHERE id=?", (user_id,))
    user_profile = c.fetchone()
    conn.close()

    return render_template('checkout.html',
                           items=items,
                           subtotal=subtotal,
                           shipping=shipping,
                           total=total,
                           user=user_profile,
                           cart_count=get_cart_count())


@app.route('/place_order', methods=['POST'])
def place_order():
    if not require_customer():
        return redirect(url_for('login'))

    user_id          = session['user_id']
    full_name        = request.form.get('full_name', '').strip()
    phone            = request.form.get('phone', '').strip()
    address          = request.form.get('address', '').strip()
    city             = request.form.get('city', '').strip()
    pincode          = request.form.get('pincode', '').strip()
    payment_method   = request.form.get('payment_method', 'COD')

    delivery_address = f"{full_name}, {phone}\n{address}, {city} - {pincode}"

    conn = get_db()
    c = conn.cursor()

    c.execute("""
        SELECT cart.variant_id, cart.quantity,
               product_variants.price, product_variants.product_id, product_variants.stock
        FROM cart
        JOIN product_variants ON cart.variant_id = product_variants.id
        WHERE cart.user_id=?
    """, (user_id,))
    cart_items = c.fetchall()

    if not cart_items:
        conn.close()
        return redirect(url_for('view_cart'))

    subtotal = sum(i['quantity'] * i['price'] for i in cart_items)
    shipping = 0 if subtotal >= 500 else 60
    total    = subtotal + shipping

    status = 'Pending'
    if payment_method in ['UPI', 'Net Banking']:
        try:
            rz_client.utility.verify_payment_signature({
                'razorpay_order_id': request.form.get('razorpay_order_id'),
                'razorpay_payment_id': request.form.get('razorpay_payment_id'),
                'razorpay_signature': request.form.get('razorpay_signature')
            })
            status = 'Paid'
        except razorpay.errors.SignatureVerificationError:
            conn.close()
            flash('Payment verification failed. Please try again.', 'error')
            return redirect(url_for('checkout'))
        except Exception as e:
            conn.close()
            flash('An error occurred during payment verification.', 'error')
            return redirect(url_for('checkout'))

    c.execute("""
        INSERT INTO orders (user_id, total_price, status, delivery_address, payment_method)
        VALUES (?,?,?,?,?)
    """, (user_id, total, status, delivery_address, payment_method))
    order_id = c.lastrowid

    for item in cart_items:
        c.execute("""
            INSERT INTO order_items (order_id, product_id, variant_id, quantity, price)
            VALUES (?,?,?,?,?)""",
                  (order_id, item['product_id'], item['variant_id'],
                   item['quantity'], item['price']))
        c.execute("UPDATE product_variants SET stock=stock-? WHERE id=?",
                  (item['quantity'], item['variant_id']))

    c.execute("DELETE FROM cart WHERE user_id=?", (user_id,))
    conn.commit()
    conn.close()

    flash(f'🎉 Order #{order_id} placed successfully! We\'ll deliver to {city}.', 'success')
    return redirect(url_for('orders'))


@app.route('/orders')
def orders():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM orders WHERE user_id=? ORDER BY created_at DESC",
              (session['user_id'],))
    all_orders = c.fetchall()

    order_details = []
    for order in all_orders:
        c.execute("""
            SELECT order_items.*, products.name, products.image, product_variants.size
            FROM order_items
            JOIN products ON order_items.product_id = products.id
            JOIN product_variants ON order_items.variant_id = product_variants.id
            WHERE order_items.order_id=?
        """, (order['id'],))
        order_details.append({'order': order, 'items': c.fetchall()})

    conn.close()
    return render_template('orders.html',
                           order_details=order_details,
                           cart_count=get_cart_count())


# ════════════════════════════════════════════════
# ADMIN
# ════════════════════════════════════════════════

def require_admin():
    return session.get('role') == 'admin'


@app.route('/admin')
def admin():
    if not require_admin():
        flash('Please login as admin.', 'error')
        return redirect(url_for('login'))

    conn = get_db()
    c = conn.cursor()

    c.execute("SELECT * FROM products ORDER BY id DESC")
    products = c.fetchall()

    c.execute("""SELECT pv.*, p.name as product_name
                 FROM product_variants pv
                 JOIN products p ON pv.product_id = p.id
                 ORDER BY p.name""")
    variants = c.fetchall()

    c.execute("SELECT COUNT(*) FROM products");       product_count  = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM orders");          order_count    = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM users WHERE role='customer'"); customer_count = c.fetchone()[0]
    c.execute("SELECT SUM(total_price) FROM orders WHERE status='Delivered'")
    revenue = c.fetchone()[0] or 0

    c.execute("""SELECT orders.*, users.username FROM orders
                 JOIN users ON orders.user_id=users.id
                 ORDER BY created_at DESC LIMIT 10""")
    recent_orders = c.fetchall()

    conn.close()
    return render_template('admin_dashboard.html',
                           products=products, variants=variants,
                           product_count=product_count, order_count=order_count,
                           customer_count=customer_count, revenue=revenue,
                           recent_orders=recent_orders)


@app.route('/add_product', methods=['POST'])
def add_product():
    if not require_admin():
        return redirect(url_for('login'))

    name        = request.form.get('name', '').strip()
    description = request.form.get('description', '').strip()
    category    = request.form.get('category', '').strip()
    featured    = 1 if request.form.get('featured') else 0
    image       = request.files.get('image')

    filename = ''
    if image and image.filename and allowed_file(image.filename):
        filename = secure_filename(image.filename)
        image.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))

    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO products (name, description, image, category, featured) VALUES (?,?,?,?,?)",
              (name, description, filename, category, featured))
    conn.commit()
    conn.close()

    flash(f'Product "{name}" added!', 'success')
    return redirect(url_for('admin'))


# ── EDIT PRODUCT ──────────────────────────────────────────────
@app.route('/edit_product/<int:product_id>', methods=['GET', 'POST'])
def edit_product(product_id):
    if not require_admin():
        return redirect(url_for('login'))

    conn = get_db()
    c = conn.cursor()

    if request.method == 'POST':
        name        = request.form.get('name', '').strip()
        description = request.form.get('description', '').strip()
        category    = request.form.get('category', '').strip()
        featured    = 1 if request.form.get('featured') else 0
        image       = request.files.get('image')

        # Fetch current image
        c.execute("SELECT image FROM products WHERE id=?", (product_id,))
        current = c.fetchone()
        filename = current['image'] if current else ''

        if image and image.filename and allowed_file(image.filename):
            filename = secure_filename(image.filename)
            image.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))

        c.execute("""UPDATE products
                     SET name=?, description=?, image=?, category=?, featured=?
                     WHERE id=?""",
                  (name, description, filename, category, featured, product_id))
        conn.commit()
        conn.close()

        flash(f'Product "{name}" updated!', 'success')
        return redirect(url_for('admin'))

    # GET — show edit form
    c.execute("SELECT * FROM products WHERE id=?", (product_id,))
    product = c.fetchone()
    conn.close()

    if not product:
        flash('Product not found.', 'error')
        return redirect(url_for('admin'))

    return render_template('edit_product.html', product=product)


@app.route('/delete_product/<int:product_id>')
def delete_product(product_id):
    if not require_admin():
        return redirect(url_for('login'))
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM product_variants WHERE product_id=?", (product_id,))
    c.execute("DELETE FROM products WHERE id=?", (product_id,))
    conn.commit()
    conn.close()
    flash('Product deleted.', 'info')
    return redirect(url_for('admin'))


@app.route('/add_variant', methods=['POST'])
def add_variant():
    if not require_admin():
        return redirect(url_for('login'))

    product_id = request.form.get('product_id')
    size       = request.form.get('size')
    price      = float(request.form.get('price', 0))
    stock      = int(request.form.get('stock', 0))

    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO product_variants (product_id, size, price, stock) VALUES (?,?,?,?)",
              (product_id, size, price, stock))
    conn.commit()
    conn.close()

    flash('Variant added!', 'success')
    return redirect(url_for('admin'))


@app.route('/delete_variant/<int:variant_id>')
def delete_variant(variant_id):
    if not require_admin():
        return redirect(url_for('login'))
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM product_variants WHERE id=?", (variant_id,))
    conn.commit()
    conn.close()
    flash('Variant deleted.', 'info')
    return redirect(url_for('admin'))


@app.route('/update_order_status/<int:order_id>', methods=['POST'])
def update_order_status(order_id):
    if not require_admin():
        return redirect(url_for('login'))
    status = request.form.get('status', 'Pending')
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE orders SET status=? WHERE id=?", (status, order_id))
    conn.commit()
    conn.close()
    flash('Order status updated.', 'success')
    return redirect(url_for('admin'))

import razorpay

RAZORPAY_KEY_ID     = os.environ.get('RAZORPAY_KEY_ID', '')
RAZORPAY_KEY_SECRET = os.environ.get('RAZORPAY_KEY_SECRET', '')
rz_client = razorpay.Client(auth=(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET))

@app.route('/create_razorpay_order', methods=['POST'])
def create_razorpay_order():
    data = request.get_json()
    amount_paise = int(data['amount']) * 100  # Razorpay uses paise
    order = rz_client.order.create({
        'amount':   amount_paise,
        'currency': 'INR',
        'receipt':  f'order_{session.get("user_id")}_{int(time.time())}',
        'notes':    {'customer': session.get('username', '')}
    })
    return jsonify({'razorpay_order_id': order['id'],
                    'key': RAZORPAY_KEY_ID,
                    'amount': amount_paise})



if __name__ == '__main__':
    app.run(debug=True)
