from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, session as flask_session, send_from_directory
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from config import Config
from models import db, User, Medicine, PharmacyOrder, LabTest, LabBooking, AmbulanceRequest, ChatMessage, seed_data
import json
import random
import os
import hmac
import hashlib
from datetime import datetime, timedelta
from uuid import uuid4
from sqlalchemy import text
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from functools import wraps

app = Flask(__name__)
app.config.from_object(Config)


def _get_prescription_extension(filename):
    return os.path.splitext(secure_filename(filename))[1].lower()


def _is_allowed_prescription_extension(extension):
    return extension in app.config.get('ALLOWED_PRESCRIPTION_EXTENSIONS', {'.pdf', '.jpg', '.jpeg', '.png', '.webp'})


def _ensure_prescription_folder():
    folder = app.config['PRESCRIPTION_UPLOAD_FOLDER']
    os.makedirs(folder, exist_ok=True)
    return folder

db.init_app(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Please log in to access this page.'
login_manager.login_message_category = 'info'

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


def _password_reset_serializer():
    return URLSafeTimedSerializer(app.config['SECRET_KEY'], salt='medifarm-password-reset')


def _make_password_reset_token(user):
    return _password_reset_serializer().dumps({'user_id': user.id, 'email': user.email})


def _load_password_reset_user(token, max_age=1800):
    data = _password_reset_serializer().loads(token, max_age=max_age)
    return User.query.get(data.get('user_id'))


def admin_required(view_func):
    @wraps(view_func)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated:
            flash('Please log in as admin to continue.', 'info')
            return redirect(url_for('admin_login', next=request.path))
        if not current_user.is_admin:
            flash('Admin access required.', 'danger')
            return redirect(url_for('admin_login'))
        return view_func(*args, **kwargs)
    return wrapper


def _is_configured_razorpay_key():
    key_id = app.config.get('RAZORPAY_KEY_ID', '')
    key_secret = app.config.get('RAZORPAY_KEY_SECRET', '')
    return key_id.startswith('rzp_') and 'YOUR_KEY_ID' not in key_id and 'YOUR_RAZORPAY_KEY_SECRET' not in key_secret


def _gateway_mode():
    mode = app.config.get('PAYMENT_GATEWAY', 'auto')
    if mode == 'razorpay':
        return 'razorpay'
    if mode == 'demo':
        return 'demo'
    return 'razorpay' if _is_configured_razorpay_key() else 'demo'


def _build_payment_record(amount, name, description, success_url, cancel_url, metadata):
    return {
        'amount': round(float(amount), 2),
        'name': name,
        'description': description,
        'success_url': success_url,
        'cancel_url': cancel_url,
        'metadata': metadata,
        'created_at': datetime.utcnow().isoformat()
    }


def _mark_payment_paid(order_type, order_id, transaction_id):
    payment_info = {}

    if order_type == 'pharmacy' and order_id:
        rec = PharmacyOrder.query.get(int(order_id))
        if rec:
            rec.payment_status = 'paid'
            rec.status = 'confirmed'
            rec.razorpay_payment_id = transaction_id
            payment_info.update({
                'amount': rec.total_amount,
                'title': 'Medicine Order Confirmed',
                'sub': f'Order #{rec.id} - Delivery by {rec.estimated_delivery}',
                'icon': 'pills',
                'color': 'success'
            })

    elif order_type == 'lab' and order_id:
        rec = LabBooking.query.get(int(order_id))
        if rec:
            rec.payment_status = 'paid'
            rec.status = 'scheduled'
            rec.razorpay_payment_id = transaction_id
            payment_info.update({
                'amount': rec.amount,
                'title': 'Lab Test Booked Successfully',
                'sub': f'{rec.test.name} - {rec.booking_date} at {rec.booking_time}',
                'icon': 'flask',
                'color': 'primary'
            })

    elif order_type == 'ambulance' and order_id:
        rec = AmbulanceRequest.query.get(int(order_id))
        if rec:
            rec.payment_status = 'paid'
            rec.razorpay_payment_id = transaction_id
            payment_info.update({
                'amount': rec.service_charge,
                'title': 'Ambulance Payment Confirmed',
                'sub': f'Driver: {rec.driver_name} - Vehicle: {rec.ambulance_number}',
                'icon': 'ambulance',
                'color': 'danger'
            })

    if payment_info:
        payment_info['session_id'] = transaction_id
        payment_info['status'] = 'paid'
        db.session.commit()

    return payment_info


def _mark_payment_failed(order_type, order_id):
    if order_type == 'pharmacy' and order_id:
        rec = PharmacyOrder.query.get(int(order_id))
        if rec:
            rec.payment_status = 'failed'
            db.session.commit()
    elif order_type == 'lab' and order_id:
        rec = LabBooking.query.get(int(order_id))
        if rec:
            rec.payment_status = 'failed'
            rec.status = 'cancelled'
            db.session.commit()
    elif order_type == 'ambulance' and order_id:
        rec = AmbulanceRequest.query.get(int(order_id))
        if rec:
            rec.payment_status = 'failed'
            db.session.commit()


def ensure_payment_columns():
    """Add payment columns to older local SQLite databases."""
    if not str(db.engine.url).startswith('sqlite'):
        return

    payment_columns = {
        'users': [
            ('is_admin', 'BOOLEAN DEFAULT 0')
        ],
        'pharmacy_orders': [
            ('payment_status', "VARCHAR(30) DEFAULT 'pending'"),
            ('payment_method', "VARCHAR(30) DEFAULT 'online'"),
            ('razorpay_order_id', 'VARCHAR(200)'),
            ('razorpay_payment_id', 'VARCHAR(200)')
            ,('prescription_file', 'VARCHAR(255)')
        ],
        'lab_bookings': [
            ('payment_status', "VARCHAR(30) DEFAULT 'pending'"),
            ('razorpay_order_id', 'VARCHAR(200)'),
            ('razorpay_payment_id', 'VARCHAR(200)')
        ],
        'ambulance_requests': [
            ('payment_status', "VARCHAR(30) DEFAULT 'pending'"),
            ('razorpay_order_id', 'VARCHAR(200)'),
            ('razorpay_payment_id', 'VARCHAR(200)'),
            ('service_charge', 'FLOAT DEFAULT 500.0')
        ]
    }

    with db.engine.begin() as conn:
        for table_name, columns in payment_columns.items():
            existing = {
                row[1] for row in conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
            }
            for column_name, column_type in columns:
                if column_name not in existing:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}"))


def ensure_default_admin():
    """Create or promote the default admin user for local project use."""
    admin_email = os.environ.get('ADMIN_EMAIL', 'admin@medifarm.com').strip().lower()
    admin_password = os.environ.get('ADMIN_PASSWORD', 'admin123')
    admin_name = os.environ.get('ADMIN_NAME', 'MediFarm Admin')

    user = User.query.filter_by(email=admin_email).first()
    if user:
        if not user.is_admin:
            user.is_admin = True
            db.session.commit()
        return

    admin = User(
        name=admin_name,
        email=admin_email,
        phone='',
        password_hash=generate_password_hash(admin_password),
        is_admin=True
    )
    db.session.add(admin)
    db.session.commit()


# ─────────────────────────────────────────────
# HOME
# ─────────────────────────────────────────────
@app.route('/')
def index():
    return render_template('index.html')


# ─────────────────────────────────────────────
# AUTH
# ─────────────────────────────────────────────
@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        name    = request.form.get('name', '').strip()
        email   = request.form.get('email', '').strip().lower()
        phone   = request.form.get('phone', '').strip()
        password = request.form.get('password', '')
        confirm  = request.form.get('confirm_password', '')

        if not name or not email or not password:
            flash('All fields are required.', 'danger')
            return render_template('signup.html')
        if phone:
            if not phone.isdigit() or len(phone) != 10:
                flash('Phone number must be valid.', 'danger')
                return render_template('signup.html')
        if password != confirm:
            flash('Passwords do not match.', 'danger')
            return render_template('signup.html')
        if len(password) < 6:
            flash('Password must be at least 6 characters.', 'danger')
            return render_template('signup.html')
        if User.query.filter_by(email=email).first():
            flash('Email already registered. Please log in.', 'warning')
            return redirect(url_for('login'))

        user = User(name=name, email=email, phone=phone,
                    password_hash=generate_password_hash(password))
        db.session.add(user)
        db.session.commit()
        login_user(user)
        flash(f'Welcome to MEDIFARM, {name}!', 'success')
        return redirect(url_for('dashboard'))

    return render_template('signup.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        email    = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        remember = request.form.get('remember') == 'on'

        user = User.query.filter_by(email=email).first()
        if user and check_password_hash(user.password_hash, password):
            login_user(user, remember=remember)
            next_page = request.args.get('next')
            flash(f'Welcome back, {user.name}!', 'success')
            return redirect(next_page or url_for('dashboard'))
        flash('Invalid email or password.', 'danger')

    return render_template('login.html')


@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if current_user.is_authenticated and current_user.is_admin:
        return redirect(url_for('admin_dashboard'))

    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        user = User.query.filter_by(email=email).first()

        if user and user.is_admin and check_password_hash(user.password_hash, password):
            login_user(user)
            flash(f'Welcome to the admin panel, {user.name}!', 'success')
            next_page = request.args.get('next')
            return redirect(next_page or url_for('admin_dashboard'))

        flash('Invalid admin email or password.', 'danger')

    return render_template('admin_login.html')


@app.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))

    reset_link = None
    email = ''

    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        user = User.query.filter_by(email=email).first()

        if user:
            token = _make_password_reset_token(user)
            reset_link = url_for('reset_password', token=token, _external=True)
            flash('Password reset link generated. Use it within 30 minutes.', 'success')
        else:
            flash('No account found with that email address.', 'warning')

    return render_template('forgot_password.html', reset_link=reset_link, email=email)


@app.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))

    try:
        user = _load_password_reset_user(token)
    except SignatureExpired:
        flash('This password reset link has expired. Please request a new one.', 'warning')
        return redirect(url_for('forgot_password'))
    except BadSignature:
        flash('Invalid password reset link.', 'danger')
        return redirect(url_for('forgot_password'))

    if not user:
        flash('Invalid password reset link.', 'danger')
        return redirect(url_for('forgot_password'))

    if request.method == 'POST':
        password = request.form.get('password', '')
        confirm = request.form.get('confirm_password', '')

        if len(password) < 6:
            flash('Password must be at least 6 characters.', 'danger')
            return render_template('reset_password.html', token=token, email=user.email)
        if password != confirm:
            flash('Passwords do not match.', 'danger')
            return render_template('reset_password.html', token=token, email=user.email)

        user.password_hash = generate_password_hash(password)
        db.session.commit()
        flash('Password updated successfully. Please log in with your new password.', 'success')
        return redirect(url_for('login'))

    return render_template('reset_password.html', token=token, email=user.email)


@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('index'))


# ─────────────────────────────────────────────
# DASHBOARD
# ─────────────────────────────────────────────
@app.route('/dashboard')
@login_required
def dashboard():
    orders     = PharmacyOrder.query.filter_by(user_id=current_user.id).order_by(PharmacyOrder.created_at.desc()).limit(5).all()
    bookings   = LabBooking.query.filter_by(user_id=current_user.id).order_by(LabBooking.created_at.desc()).limit(5).all()
    ambulances = AmbulanceRequest.query.filter_by(user_id=current_user.id).order_by(AmbulanceRequest.created_at.desc()).limit(3).all()
    chats      = ChatMessage.query.filter_by(user_id=current_user.id).order_by(ChatMessage.created_at.desc()).limit(5).all()
    return render_template('dashboard.html',
                           orders=orders, bookings=bookings,
                           ambulances=ambulances, chats=chats)


# ─────────────────────────────────────────────
# AI CHATBOT
# ─────────────────────────────────────────────
@app.route('/admin')
@admin_required
def admin_dashboard():
    stats = {
        'users': User.query.count(),
        'medicines': Medicine.query.count(),
        'orders': PharmacyOrder.query.count(),
        'lab_bookings': LabBooking.query.count(),
        'ambulances': AmbulanceRequest.query.count(),
        'pending_orders': PharmacyOrder.query.filter(PharmacyOrder.status.in_(['pending', 'confirmed'])).count(),
        'cod_orders': PharmacyOrder.query.filter_by(payment_status='cod_pending').count(),
        'low_stock': Medicine.query.filter(Medicine.stock <= 10).count(),
        'pending_bookings': LabBooking.query.filter(LabBooking.status.in_(['pending_payment', 'scheduled'])).count(),
        'active_ambulances': AmbulanceRequest.query.filter_by(status='dispatched').count(),
        'revenue': db.session.query(db.func.coalesce(db.func.sum(PharmacyOrder.total_amount), 0)).filter(
            PharmacyOrder.payment_status.in_(['paid', 'cod_pending'])
        ).scalar()
    }
    recent_orders = PharmacyOrder.query.order_by(PharmacyOrder.created_at.desc()).limit(8).all()
    recent_bookings = LabBooking.query.order_by(LabBooking.created_at.desc()).limit(6).all()
    recent_ambulances = AmbulanceRequest.query.order_by(AmbulanceRequest.created_at.desc()).limit(6).all()
    return render_template('admin_dashboard.html', stats=stats, recent_orders=recent_orders,
                           recent_bookings=recent_bookings, recent_ambulances=recent_ambulances)


@app.route('/admin/users')
@admin_required
def admin_users():
    users = User.query.order_by(User.created_at.desc()).all()
    return render_template('admin_users.html', users=users)


@app.route('/admin/users/<int:user_id>/toggle-admin', methods=['POST'])
@admin_required
def admin_toggle_user_admin(user_id):
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        flash('You cannot remove your own admin access.', 'warning')
        return redirect(url_for('admin_users'))
    user.is_admin = not user.is_admin
    db.session.commit()
    flash('User admin access updated.', 'success')
    return redirect(url_for('admin_users'))


@app.route('/admin/orders')
@admin_required
def admin_orders():
    orders = PharmacyOrder.query.order_by(PharmacyOrder.created_at.desc()).all()
    bookings = LabBooking.query.order_by(LabBooking.created_at.desc()).all()
    ambulances = AmbulanceRequest.query.order_by(AmbulanceRequest.created_at.desc()).all()
    return render_template('admin_orders.html', orders=orders, bookings=bookings, ambulances=ambulances)


@app.route('/admin/orders/<int:order_id>/prescription')
@admin_required
def admin_prescription_file(order_id):
    order = PharmacyOrder.query.get_or_404(order_id)
    if not order.prescription_file:
        flash('No prescription was uploaded for this order.', 'warning')
        return redirect(url_for('admin_orders'))
    return send_from_directory(app.config['PRESCRIPTION_UPLOAD_FOLDER'], order.prescription_file, as_attachment=False)


@app.route('/admin/orders/<int:order_id>/status', methods=['POST'])
@admin_required
def admin_update_order_status(order_id):
    order = PharmacyOrder.query.get_or_404(order_id)
    status = request.form.get('status', order.status)
    payment_status = request.form.get('payment_status', order.payment_status)
    if status in ('pending', 'confirmed', 'shipped', 'delivered', 'cancelled'):
        order.status = status
    if payment_status in ('pending', 'paid', 'cod_pending', 'failed'):
        order.payment_status = payment_status
    db.session.commit()
    flash('Pharmacy order updated.', 'success')
    return redirect(url_for('admin_orders'))


@app.route('/admin/lab-bookings/<int:booking_id>/status', methods=['POST'])
@admin_required
def admin_update_lab_status(booking_id):
    booking = LabBooking.query.get_or_404(booking_id)
    status = request.form.get('status', booking.status)
    payment_status = request.form.get('payment_status', booking.payment_status)
    if status in ('pending_payment', 'scheduled', 'completed', 'cancelled'):
        booking.status = status
    if payment_status in ('pending', 'paid', 'failed'):
        booking.payment_status = payment_status
    db.session.commit()
    flash('Lab booking updated.', 'success')
    return redirect(url_for('admin_orders'))


@app.route('/admin/ambulances/<int:request_id>/status', methods=['POST'])
@admin_required
def admin_update_ambulance_status(request_id):
    ambulance = AmbulanceRequest.query.get_or_404(request_id)
    status = request.form.get('status', ambulance.status)
    payment_status = request.form.get('payment_status', ambulance.payment_status)
    if status in ('dispatched', 'completed', 'cancelled'):
        ambulance.status = status
    if payment_status in ('pending', 'paid', 'failed'):
        ambulance.payment_status = payment_status
    db.session.commit()
    flash('Ambulance request updated.', 'success')
    return redirect(url_for('admin_orders'))


@app.route('/admin/medicines', methods=['GET', 'POST'])
@admin_required
def admin_medicines():
    if request.method == 'POST':
        med = Medicine(
            name=request.form.get('name', '').strip(),
            brand=request.form.get('brand', '').strip(),
            category=request.form.get('category', '').strip(),
            description=request.form.get('description', '').strip(),
            price=float(request.form.get('price') or 0),
            stock=int(request.form.get('stock') or 0),
            requires_prescription=request.form.get('requires_prescription') == 'on'
        )
        if not med.name or med.price <= 0:
            flash('Medicine name and valid price are required.', 'danger')
        else:
            db.session.add(med)
            db.session.commit()
            flash('Medicine added successfully.', 'success')
        return redirect(url_for('admin_medicines'))

    medicines = Medicine.query.order_by(Medicine.category, Medicine.name).all()
    return render_template('admin_medicines.html', medicines=medicines)


@app.route('/admin/medicines/<int:medicine_id>/delete', methods=['POST'])
@admin_required
def admin_delete_medicine(medicine_id):
    medicine = Medicine.query.get_or_404(medicine_id)
    db.session.delete(medicine)
    db.session.commit()
    flash('Medicine deleted.', 'success')
    return redirect(url_for('admin_medicines'))


@app.route('/admin/medicines/<int:medicine_id>/stock', methods=['POST'])
@admin_required
def admin_update_medicine_stock(medicine_id):
    medicine = Medicine.query.get_or_404(medicine_id)
    try:
        stock = int(request.form.get('stock', medicine.stock))
    except (TypeError, ValueError):
        flash('Stock must be a whole number.', 'danger')
        return redirect(url_for('admin_medicines'))
    if stock < 0:
        flash('Stock cannot be negative.', 'danger')
        return redirect(url_for('admin_medicines'))
    medicine.stock = stock
    db.session.commit()
    flash(f'{medicine.name} stock updated.', 'success')
    return redirect(url_for('admin_medicines'))


@app.route('/admin/lab-tests', methods=['GET', 'POST'])
@admin_required
def admin_lab_tests():
    if request.method == 'POST':
        test = LabTest(
            name=request.form.get('name', '').strip(),
            category=request.form.get('category', '').strip(),
            description=request.form.get('description', '').strip(),
            price=float(request.form.get('price') or 0),
            duration=request.form.get('duration', '').strip(),
            home_collection=request.form.get('home_collection') == 'on',
            fasting_required=request.form.get('fasting_required') == 'on'
        )
        if not test.name or test.price <= 0:
            flash('Test name and valid price are required.', 'danger')
        else:
            db.session.add(test)
            db.session.commit()
            flash('Lab test added successfully.', 'success')
        return redirect(url_for('admin_lab_tests'))

    tests = LabTest.query.order_by(LabTest.category, LabTest.name).all()
    return render_template('admin_lab_tests.html', tests=tests)


@app.route('/admin/lab-tests/<int:test_id>/delete', methods=['POST'])
@admin_required
def admin_delete_lab_test(test_id):
    test = LabTest.query.get_or_404(test_id)
    db.session.delete(test)
    db.session.commit()
    flash('Lab test deleted.', 'success')
    return redirect(url_for('admin_lab_tests'))


@app.route('/chatbot')
def chatbot():
    return render_template('chatbot.html')


@app.route('/api/chat', methods=['POST'])
def api_chat():
    data = request.get_json()
    user_message = data.get('message', '').strip()
    if not user_message:
        return jsonify({'error': 'Empty message'}), 400

    try:
        import requests as http_requests

        api_key = app.config['GEMINI_API_KEY']
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"gemini-2.0-flash:generateContent?key={api_key}"
        )

        system_prompt = (
            "You are MediBot, a helpful AI medical assistant for MEDIFARM Healthcare Platform. "
            "You provide general medical information, symptom guidance, and health advice. "
            "Always remind users to consult a qualified doctor for diagnosis and treatment. "
            "Be empathetic, clear, and professional. Keep answers concise and helpful. "
            "For emergencies, always direct users to call emergency services or use our ambulance service. "
            "Do NOT prescribe specific medications. You can suggest consulting a doctor."
        )

        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": f"{system_prompt}\n\nUser: {user_message}\nMediBot:"}
                    ]
                }
            ],
            "generationConfig": {
                "temperature": 0.7,
                "maxOutputTokens": 800
            }
        }

        resp = http_requests.post(url, json=payload, timeout=20)
        resp_json = resp.json()

        if resp.status_code == 200:
            bot_reply = resp_json["candidates"][0]["content"]["parts"][0]["text"]
        elif resp.status_code == 400:
            bot_reply = "⚠️ **API Key Error:** Your Gemini API key is invalid. Get a new key from https://aistudio.google.com/app/apikey and update your .env file, then restart."
        elif resp.status_code == 429:
            bot_reply = "⚠️ **Quota Exceeded:** You've hit the free tier limit. Please wait a minute and try again."
        else:
            error_detail = resp_json.get('error', {}).get('message', 'Unknown error')
            bot_reply = f"⚠️ **API Error {resp.status_code}:** {error_detail}"

    except http_requests.exceptions.Timeout:
        bot_reply = "⚠️ **Timeout:** The AI service took too long to respond. Please try again."
    except http_requests.exceptions.ConnectionError:
        bot_reply = "⚠️ **No Internet:** Could not connect to the AI service. Please check your internet connection."
    except Exception as e:
        bot_reply = f"⚠️ **Error:** {str(e)[:200]}"

    if current_user.is_authenticated:
        msg = ChatMessage(user_id=current_user.id, message=user_message, response=bot_reply)
        db.session.add(msg)
        db.session.commit()

    return jsonify({'reply': bot_reply})


# ─────────────────────────────────────────────
# PHARMACY
# ─────────────────────────────────────────────
@app.route('/pharmacy')
def pharmacy():
    category = request.args.get('category', '')
    search   = request.args.get('search', '')
    query    = Medicine.query
    if category:
        query = query.filter_by(category=category)
    if search:
        query = query.filter(Medicine.name.ilike(f'%{search}%'))
    medicines  = query.all()
    categories = [c[0] for c in db.session.query(Medicine.category).distinct().all()]
    return render_template('pharmacy.html', medicines=medicines, categories=categories,
                           selected_category=category, search=search)


@app.route('/pharmacy/order', methods=['POST'])
@login_required
def place_order():
    items_json = request.form.get('items', '{}')
    address    = request.form.get('address', '').strip()
    payment_method = request.form.get('payment_method', 'online').strip().lower()

    if payment_method not in ('upi', 'card', 'cod'):
        payment_method = 'upi'

    if not address:
        flash('Please provide a delivery address.', 'danger')
        return redirect(url_for('pharmacy'))

    try:
        items = json.loads(items_json)
        if not items:
            flash('Your cart is empty.', 'warning')
            return redirect(url_for('pharmacy'))
    except Exception:
        flash('Invalid cart data.', 'danger')
        return redirect(url_for('pharmacy'))

    normalized_items = {}
    prescription_required = False
    total = 0

    for med_id, item in items.items():
        medicine = Medicine.query.get(int(med_id))
        if not medicine:
            continue

        qty = max(1, int(item.get('qty', 1)))
        if qty > medicine.stock:
            flash(f'Only {medicine.stock} units of {medicine.name} are available.', 'warning')
            return redirect(url_for('pharmacy'))

        prescription_required = prescription_required or medicine.requires_prescription

        normalized_items[str(medicine.id)] = {
            'name': medicine.name,
            'price': medicine.price,
            'qty': qty
        }
        total += medicine.price * qty

    if not normalized_items:
        flash('Your cart is empty or the selected medicines are unavailable.', 'warning')
        return redirect(url_for('pharmacy'))

    prescription = request.files.get('prescription')
    prescription_filename = None
    if prescription and prescription.filename:
        extension = _get_prescription_extension(prescription.filename)
        if not _is_allowed_prescription_extension(extension):
            flash('Upload a prescription as PDF, JPG, PNG, or WEBP.', 'danger')
            return redirect(url_for('pharmacy'))
        prescription_folder = _ensure_prescription_folder()
        prescription_filename = f"{uuid4().hex}{extension}"
        prescription.save(os.path.join(prescription_folder, prescription_filename))
    elif prescription_required:
        flash('A prescription is required for one or more medicines in your cart.', 'warning')
        return redirect(url_for('pharmacy'))

    items_json = json.dumps(normalized_items)
    delivery_days = random.randint(1, 3)
    delivery_date = (datetime.now() + timedelta(days=delivery_days)).strftime('%d %b %Y')

    # Save order as pending payment
    order = PharmacyOrder(
        user_id=current_user.id,
        items=items_json,
        total_amount=total,
        delivery_address=address,
        status='confirmed' if payment_method == 'cod' else 'pending',
        estimated_delivery=delivery_date,
        payment_status='cod_pending' if payment_method == 'cod' else 'pending',
        payment_method=payment_method,
        prescription_file=prescription_filename,
        razorpay_order_id=f"cod_{uuid4().hex[:18]}" if payment_method == 'cod' else None
    )
    db.session.add(order)
    db.session.commit()

    if payment_method == 'cod':
        payment_info = {
            'amount': total,
            'session_id': order.razorpay_order_id,
            'status': 'cod_pending',
            'title': 'Medicine Order Confirmed',
            'sub': f'Order #{order.id} - Cash on delivery - Delivery by {delivery_date}',
            'icon': 'truck',
            'color': 'success'
        }
        return render_template('payment_success.html', payment_info=payment_info, is_cod=True)

    # Store order id in flask session for retrieval after payment
    flask_session['pending_order_id']   = order.id
    flask_session['pending_order_type'] = 'pharmacy'

    # Create Stripe Checkout Session
    return _create_razorpay_order(
        amount=total,
        name='MEDIFARM — Medicine Order',
        description=f'Order #{order.id} · {len(items)} item(s) · Delivery by {delivery_date}',
        success_url=url_for('payment_success', _external=True),
        cancel_url=url_for('payment_cancel', _external=True),
        metadata={'order_type': 'pharmacy', 'order_id': str(order.id)},
        payment_method=payment_method
    )


# ─────────────────────────────────────────────
# LAB TESTS
# ─────────────────────────────────────────────
@app.route('/lab')
def lab():
    category = request.args.get('category', '')
    query = LabTest.query
    if category:
        query = query.filter_by(category=category)
    tests      = query.all()
    categories = [c[0] for c in db.session.query(LabTest.category).distinct().all()]
    return render_template('lab.html', tests=tests, categories=categories, selected_category=category)


@app.route('/lab/book', methods=['POST'])
@login_required
def book_lab():
    test_id         = request.form.get('test_id')
    booking_date    = request.form.get('booking_date')
    booking_time    = request.form.get('booking_time')
    collection_type = request.form.get('collection_type', 'home')
    address         = request.form.get('address', '')

    test = LabTest.query.get_or_404(test_id)

    # Save booking as pending payment
    booking = LabBooking(
        user_id=current_user.id,
        test_id=test.id,
        booking_date=booking_date,
        booking_time=booking_time,
        collection_type=collection_type,
        address=address,
        amount=test.price,
        status='pending_payment',
        payment_status='pending'
    )
    db.session.add(booking)
    db.session.commit()

    flask_session['pending_order_id']   = booking.id
    flask_session['pending_order_type'] = 'lab'

    return _create_razorpay_order(
        amount=test.price,
        name=f'MEDIFARM — {test.name}',
        description=f'Lab test on {booking_date} at {booking_time} · {collection_type.title()} collection',
        success_url=url_for('payment_success', _external=True),
        cancel_url=url_for('payment_cancel', _external=True),
        metadata={'order_type': 'lab', 'order_id': str(booking.id)}
    )


# ─────────────────────────────────────────────
# AMBULANCE
# ─────────────────────────────────────────────
@app.route('/ambulance')
def ambulance():
    return render_template('ambulance.html')


@app.route('/ambulance/request', methods=['POST'])
def request_ambulance():
    patient_name   = request.form.get('patient_name', '').strip()
    contact        = request.form.get('contact', '').strip()
    address        = request.form.get('address', '').strip()
    emergency_type = request.form.get('emergency_type', 'General Emergency')

    if not patient_name or not contact or not address:
        flash('Please fill in all required fields.', 'danger')
        return redirect(url_for('ambulance'))

    drivers = [
        ('Rajesh Kumar', 'AMB-KOL-001', '9831012345'),
        ('Suresh Das',   'AMB-KOL-002', '9831023456'),
        ('Amit Singh',   'AMB-KOL-003', '9831034567'),
    ]
    driver = random.choice(drivers)

    req = AmbulanceRequest(
        user_id=current_user.id if current_user.is_authenticated else None,
        patient_name=patient_name,
        contact_number=contact,
        pickup_address=address,
        emergency_type=emergency_type,
        status='dispatched',
        ambulance_number=driver[1],
        driver_name=driver[0],
        driver_contact=driver[2],
        payment_status='pending',
        service_charge=500.0
    )
    db.session.add(req)
    db.session.commit()

    flask_session['pending_order_id']   = req.id
    flask_session['pending_order_type'] = 'ambulance'

    return _create_razorpay_order(
        amount=500.0,
        name='MEDIFARM — Emergency Ambulance',
        description=f'Patient: {patient_name} · {emergency_type} · Driver: {driver[0]} ({driver[1]})',
        success_url=url_for('payment_success', _external=True),
        cancel_url=url_for('payment_cancel', _external=True),
        metadata={'order_type': 'ambulance', 'order_id': str(req.id)}
    )


# ─────────────────────────────────────────────
# RAZORPAY HELPERS & PAYMENT ROUTES
# ─────────────────────────────────────────────
def _set_razorpay_order_id(order_type, order_id, razorpay_order_id):
    model = {'pharmacy': PharmacyOrder, 'lab': LabBooking, 'ambulance': AmbulanceRequest}.get(order_type)
    if model and order_id:
        record = model.query.get(int(order_id))
        if record:
            record.razorpay_order_id = razorpay_order_id
            db.session.commit()


def _create_razorpay_order(amount, name, description, success_url, cancel_url, metadata, payment_method='upi'):
    """Create a Razorpay order and open Standard Checkout, or demo checkout without keys."""
    payment = _build_payment_record(amount, name, description, success_url, cancel_url, metadata)
    payment['amount_paise'] = int(round(float(amount) * 100))
    payment['key_id'] = app.config['RAZORPAY_KEY_ID']
    payment['prefill'] = {
        'name': current_user.name if current_user.is_authenticated else '',
        'email': current_user.email if current_user.is_authenticated else '',
        'contact': current_user.phone if current_user.is_authenticated and current_user.phone else ''
    }

    if _gateway_mode() == 'demo':
        payment['demo'] = True
        payment['razorpay_order_id'] = f"demo_order_{uuid4().hex[:18]}"
    else:
        try:
            import requests
            response = requests.post(
                'https://api.razorpay.com/v1/orders',
                auth=(app.config['RAZORPAY_KEY_ID'], app.config['RAZORPAY_KEY_SECRET']),
                json={'amount': payment['amount_paise'], 'currency': 'INR',
                      'receipt': f"medifarm_{metadata['order_type']}_{metadata['order_id']}", 'notes': metadata},
                timeout=20
            )
            response.raise_for_status()
            payment['razorpay_order_id'] = response.json()['id']
            payment['demo'] = False
        except Exception:
            flash('Unable to start Razorpay payment. Please try again shortly.', 'danger')
            return redirect(url_for('dashboard') if current_user.is_authenticated else url_for('index'))

    _set_razorpay_order_id(metadata.get('order_type'), metadata.get('order_id'), payment['razorpay_order_id'])
    payment_id = f"payment_{uuid4().hex}"
    flask_session['checkout_payment_id'] = payment_id
    flask_session['checkout_payment'] = payment
    flask_session['pending_order_id'] = metadata.get('order_id')
    flask_session['pending_order_type'] = metadata.get('order_type')
    return redirect(url_for('payment_checkout', payment_id=payment_id))


@app.route('/payment/checkout/<payment_id>')
def payment_checkout(payment_id):
    payment = flask_session.get('checkout_payment')
    if payment_id != flask_session.get('checkout_payment_id') or not payment:
        flash('Payment session expired. Please start checkout again.', 'warning')
        return redirect(url_for('dashboard') if current_user.is_authenticated else url_for('index'))

    return render_template('payment_checkout.html', payment=payment, payment_id=payment_id)


@app.route('/payment/demo/confirm', methods=['POST'])
def payment_demo_confirm():
    payment_id = request.form.get('payment_id')
    payment = flask_session.get('checkout_payment')

    if payment_id != flask_session.get('checkout_payment_id') or not payment or not payment.get('demo'):
        flash('Payment session expired. Please start checkout again.', 'warning')
        return redirect(url_for('dashboard') if current_user.is_authenticated else url_for('index'))

    transaction_id = f"demo_txn_{uuid4().hex[:18]}"
    order_type = payment['metadata'].get('order_type')
    order_id = payment['metadata'].get('order_id')
    flask_session['demo_payment_info'] = _mark_payment_paid(order_type, order_id, transaction_id)

    flask_session.pop('checkout_payment', None)
    flask_session.pop('checkout_payment_id', None)
    return redirect(url_for('payment_success', demo='1'))


@app.route('/payment/razorpay/verify', methods=['POST'])
def payment_razorpay_verify():
    payment = flask_session.get('checkout_payment')
    if not payment or payment.get('demo'):
        return jsonify({'ok': False, 'message': 'Payment session expired.'}), 400

    razorpay_payment_id = request.form.get('razorpay_payment_id', '')
    razorpay_order_id = request.form.get('razorpay_order_id', '')
    razorpay_signature = request.form.get('razorpay_signature', '')
    expected_order_id = payment.get('razorpay_order_id', '')
    signed_data = f'{expected_order_id}|{razorpay_payment_id}'
    expected_signature = hmac.new(
        app.config['RAZORPAY_KEY_SECRET'].encode(), signed_data.encode(), hashlib.sha256
    ).hexdigest()
    if razorpay_order_id != expected_order_id or not hmac.compare_digest(expected_signature, razorpay_signature):
        return jsonify({'ok': False, 'message': 'Payment verification failed. Please contact support if money was deducted.'}), 400

    flask_session['razorpay_payment_info'] = _mark_payment_paid(
        payment['metadata'].get('order_type'), payment['metadata'].get('order_id'), razorpay_payment_id
    )
    flask_session.pop('checkout_payment', None)
    flask_session.pop('checkout_payment_id', None)
    return jsonify({'ok': True, 'redirect_url': url_for('payment_success', razorpay='1')})


@app.route('/payment/success')
def payment_success():
    if request.args.get('demo') == '1' or request.args.get('razorpay') == '1':
        payment_info = (flask_session.pop('demo_payment_info', {})
                        if request.args.get('demo') == '1'
                        else flask_session.pop('razorpay_payment_info', {}))
        flask_session.pop('pending_order_id', None)
        flask_session.pop('pending_order_type', None)
        return render_template('payment_success.html', payment_info=payment_info)

    flash('Please complete payment through Razorpay checkout.', 'info')
    return redirect(url_for('dashboard') if current_user.is_authenticated else url_for('index'))

    session_id = request.args.get('session_id')
    order_type = flask_session.get('pending_order_type')
    order_id   = flask_session.get('pending_order_id')

    payment_info = {}

    if session_id:
        try:
            stripe.api_key = app.config['STRIPE_SECRET_KEY']
            checkout_session = stripe.checkout.Session.retrieve(session_id)

            # Use metadata if flask session is missing
            if not order_type:
                order_type = checkout_session.metadata.get('order_type')
            if not order_id:
                order_id = checkout_session.metadata.get('order_id')

            amount_paid = checkout_session.amount_total / 100  # convert from paise
            payment_info = {
                'amount':     amount_paid,
                'session_id': session_id,
                'status':     checkout_session.payment_status,
            }

            # Update the right record
            if order_type == 'pharmacy' and order_id:
                rec = PharmacyOrder.query.get(int(order_id))
                if rec:
                    rec.payment_status = 'paid'
                    rec.status = 'confirmed'
                    rec.stripe_session_id = session_id
                    payment_info['title']   = 'Medicine Order Confirmed'
                    payment_info['sub']     = f'Order #{rec.id} · Delivery by {rec.estimated_delivery}'
                    payment_info['icon']    = 'pills'
                    payment_info['color']   = 'success'

            elif order_type == 'lab' and order_id:
                rec = LabBooking.query.get(int(order_id))
                if rec:
                    rec.payment_status = 'paid'
                    rec.status = 'scheduled'
                    rec.stripe_session_id = session_id
                    payment_info['title'] = 'Lab Test Booked Successfully'
                    payment_info['sub']   = f'{rec.test.name} · {rec.booking_date} at {rec.booking_time}'
                    payment_info['icon']  = 'flask'
                    payment_info['color'] = 'primary'

            elif order_type == 'ambulance' and order_id:
                rec = AmbulanceRequest.query.get(int(order_id))
                if rec:
                    rec.payment_status = 'paid'
                    rec.stripe_session_id = session_id
                    payment_info['title'] = 'Ambulance Payment Confirmed'
                    payment_info['sub']   = f'Driver: {rec.driver_name} · Vehicle: {rec.ambulance_number}'
                    payment_info['icon']  = 'ambulance'
                    payment_info['color'] = 'danger'

            db.session.commit()

        except Exception as e:
            flash(f'Could not verify payment: {str(e)}', 'warning')

    # Clear flask session
    flask_session.pop('pending_order_id',   None)
    flask_session.pop('pending_order_type', None)

    return render_template('payment_success.html', payment_info=payment_info)


@app.route('/payment/cancel')
def payment_cancel():
    order_type = flask_session.get('pending_order_type', '')
    order_id   = flask_session.get('pending_order_id')

    # Mark as failed/cancelled
    if order_type == 'pharmacy' and order_id:
        rec = PharmacyOrder.query.get(order_id)
        if rec:
            rec.payment_status = 'failed'
            db.session.commit()
    elif order_type == 'lab' and order_id:
        rec = LabBooking.query.get(order_id)
        if rec:
            rec.payment_status = 'failed'
            rec.status = 'cancelled'
            db.session.commit()
    elif order_type == 'ambulance' and order_id:
        rec = AmbulanceRequest.query.get(order_id)
        if rec:
            rec.payment_status = 'failed'
            db.session.commit()

    flask_session.pop('pending_order_id',   None)
    flask_session.pop('pending_order_type', None)
    flask_session.pop('checkout_payment_id', None)
    flask_session.pop('checkout_payment', None)

    return render_template('payment_cancel.html', order_type=order_type)


# ─────────────────────────────────────────────
# INIT DB & RUN
# ─────────────────────────────────────────────
if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        ensure_payment_columns()
        ensure_default_admin()
        seed_data(db)
    app.run(debug=True, port=5000)
