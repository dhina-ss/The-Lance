import os
import json
import time
import hmac
import hashlib
import base64
from flask import Flask, jsonify, request, send_from_directory, g
from flask_cors import CORS
from dotenv import load_dotenv

# Load DATABASE_URL (and any other secrets) from backend/.env locally. In
# production (Render) these come from the service's environment variables.
load_dotenv(os.path.join(os.path.dirname(__file__), '.env'))

# Determine static folder path for frontend/dist
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
FRONTEND_DIST = os.path.abspath(os.path.join(BASE_DIR, '..', 'frontend', 'dist'))

if os.path.exists(FRONTEND_DIST):
    app = Flask(__name__, static_folder=FRONTEND_DIST, static_url_path='')
else:
    app = Flask(__name__)

CORS(app)

SECRET_KEY = os.environ.get('SECRET_KEY', 'the-lance-secret-key-2026-secure-auth-token')

def generate_token(user_data):
    payload = {
        'id': user_data.get('id'),
        'email': user_data.get('email'),
        'type': user_data.get('type', 'own'),
        'exp': int(time.time()) + 86400 * 30  # 30 days expiration
    }
    payload_b64 = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode()
    sig = hmac.new(SECRET_KEY.encode(), payload_b64.encode(), hashlib.sha256).hexdigest()
    return f"{payload_b64}.{sig}"

def verify_token(token_str):
    if not token_str:
        return None
    try:
        if token_str.startswith('Bearer '):
            token_str = token_str[7:]
        token_str = token_str.strip()
        if '.' not in token_str:
            return None
        payload_b64, sig = token_str.rsplit('.', 1)
        expected_sig = hmac.new(SECRET_KEY.encode(), payload_b64.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        payload_bytes = base64.urlsafe_b64decode(payload_b64)
        payload = json.loads(payload_bytes.decode())
        if payload.get('exp', 0) < int(time.time()):
            return None
        return payload
    except Exception:
        return None

@app.errorhandler(Exception)
def handle_error(err):
    """Ensure API routes always answer with JSON, even on an unhandled error.
    Without this, Flask returns an HTML error page for a 500, and the frontend
    fetch()/JSON.parse fails with 'Unexpected token <' instead of a usable
    message. Non-API routes keep Flask's default (HTML) behaviour."""
    from werkzeug.exceptions import HTTPException
    code = err.code if isinstance(err, HTTPException) else 500
    if request.path.startswith('/api/'):
        return jsonify({'error': type(err).__name__, 'message': str(err)}), code
    raise err


@app.before_request
def authenticate_request():
    if request.method == 'OPTIONS':
        return None

    path = request.path

    if not path.startswith('/api/'):
        return None

    PUBLIC_API_ROUTES = [
        '/api/health',
        '/api/auth/login',
        '/api/licenses/validate',
        '/api/devices/register',
        '/api/devices/unregister',
        '/api/contact/contact',
        # The installer download is gated by a valid license key (checked in the
        # handler), not the session token — the browser fetches it as a plain
        # navigation with no Authorization header.
        '/api/download-file',
    ]

    if path in PUBLIC_API_ROUTES:
        return None

    auth_header = request.headers.get('Authorization') or request.headers.get('X-Auth-Token') or ''
    device_token = request.headers.get('X-Device-Token') or ''

    if device_token:
        return None

    token_payload = verify_token(auth_header)
    if not token_payload:
        return jsonify({
            'error': 'Unauthorized. Valid authentication token required.',
            'code': 'UNAUTHORIZED'
        }), 401

    g.user = token_payload

# In-memory platform data
PRODUCTS_DATA = [
    {
        "id": "ems",
        "name": "Endpoint Management System",
        "tagline": "Unified device & policy control at scale",
        "description": "Centralize control over all your organization's endpoints — desktops, servers, and mobile devices — with real-time monitoring, policy enforcement, automated patching, and compliance reporting from a single pane of glass.",
        "iconName": "Server",
        "accentColor": "text-accent",
        "bgColor": "bg-accent/10",
        "borderColor": "border-accent/20",
        "dotColor": "bg-accent",
        "badge": "Enterprise",
        "features": [
            "Real-time device monitoring",
            "Automated patch management",
            "Policy enforcement & compliance",
            "Threat detection & response"
        ],
        "stats": [
            {"label": "Endpoints", "value": "2,400+", "iconName": "Globe"},
            {"label": "Uptime", "value": "99.98%", "iconName": "Zap"},
            {"label": "Policies Active", "value": "84", "iconName": "Shield"}
        ],
        "href": "/dashboard/products/ems"
    },
    {
        "id": "tickets",
        "name": "Ticket Management",
        "tagline": "Streamlined support & issue resolution",
        "description": "A powerful helpdesk platform built for modern teams. Manage support tickets, track SLA compliance, collaborate across departments, and deliver faster resolutions through smart routing, automation, and rich analytics.",
        "iconName": "TicketCheck",
        "accentColor": "text-emerald-500",
        "bgColor": "bg-emerald-500/10",
        "borderColor": "border-emerald-500/20",
        "dotColor": "bg-emerald-500",
        "badge": "Pro",
        "features": [
            "Intelligent ticket routing",
            "SLA tracking & alerts",
            "Multi-channel support (email, chat)",
            "Detailed analytics & reporting"
        ],
        "stats": [
            {"label": "Open Tickets", "value": "138", "iconName": "TicketCheck"},
            {"label": "Avg. Resolution", "value": "4.2h", "iconName": "Clock"},
            {"label": "Agents", "value": "32", "iconName": "Users"}
        ],
        "href": "/dashboard/products/tickets"
    }
]

DATABASE_URL = os.environ.get('DATABASE_URL', '')
if not DATABASE_URL:
    raise RuntimeError(
        'DATABASE_URL is not set. Add it to backend/.env (local) or the '
        'service environment (production).'
    )

def get_db_connection():
    import psycopg2
    return psycopg2.connect(DATABASE_URL)

def _db_host():
    """Host portion of DATABASE_URL, for diagnostics (never exposes the password)."""
    import re
    m = re.search(r'@([^/:?]+)', DATABASE_URL or '')
    return m.group(1) if m else 'unknown'


@app.route('/api/health', methods=['GET'])
def health_check():
    db_status = "connected"
    tables_ok = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        # Confirm the console tables exist in THIS database (a deploy pointed at
        # the wrong Neon DB connects fine but is missing these).
        cur.execute("SELECT to_regclass('public.devices') IS NOT NULL, "
                    "to_regclass('public.app_users') IS NOT NULL;")
        d, u = cur.fetchone()
        tables_ok = bool(d and u)
        cur.close()
        conn.close()
    except Exception as e:
        db_status = f"error: {str(e)}"

    return jsonify({
        "status": "healthy",
        "database": db_status,
        "dbHost": _db_host(),
        "consoleTablesPresent": tables_ok,
        "message": "The Lance Flask API server is running smoothly",
        "version": "1.0.0"
    })

def _ensure_app_users_columns(cur):
    try:
        cur.execute("""
            DO $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM information_schema.columns 
                    WHERE table_name = 'app_users' AND column_name = 'role'
                ) THEN
                    ALTER TABLE app_users ADD COLUMN "role" VARCHAR(100) DEFAULT 'Super Admin';
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM information_schema.columns 
                    WHERE table_name = 'app_users' AND column_name = 'rules'
                ) THEN
                    ALTER TABLE app_users ADD COLUMN "rules" JSONB DEFAULT '[]'::jsonb;
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_name = 'app_users' AND column_name = 'screenshot_interval_minutes'
                ) THEN
                    ALTER TABLE app_users ADD COLUMN screenshot_interval_minutes INTEGER DEFAULT NULL;
                END IF;
            END $$;
        """)
    except Exception:
        pass


_SCREENSHOT_SCHEMA_READY = False


def _ensure_screenshot_tables(cur):
    """Create device_screenshots table and devices.screenshot_interval_minutes column if missing."""
    global _SCREENSHOT_SCHEMA_READY
    if _SCREENSHOT_SCHEMA_READY:
        return
    try:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS device_screenshots (
                id              BIGSERIAL PRIMARY KEY,
                device_id       TEXT NOT NULL,
                captured_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                image_b64       TEXT NOT NULL,
                file_size       INTEGER,
                img_width       INTEGER,
                img_height      INTEGER
            );
        """)
        cur.execute("""
            CREATE INDEX IF NOT EXISTS idx_screenshots_device_time
                ON device_screenshots (device_id, captured_at DESC);
        """)
        cur.execute("""
            DO $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_name = 'devices' AND column_name = 'screenshot_interval_minutes'
                ) THEN
                    ALTER TABLE devices ADD COLUMN screenshot_interval_minutes INTEGER DEFAULT NULL;
                END IF;
            END $$;
        """)
        _SCREENSHOT_SCHEMA_READY = True
    except Exception:
        pass


def _cleanup_old_screenshots(cur):
    """Delete screenshots older than 7 days."""
    try:
        cur.execute("""
            DELETE FROM device_screenshots
            WHERE captured_at < NOW() - INTERVAL '7 days';
        """)
    except Exception:
        pass

@app.route('/api/auth/login', methods=['POST'])
def auth_login():
    data = request.get_json() or {}
    email = data.get('email', '').strip().lower()
    password = data.get('password', '').strip()
    employee_code = (data.get('employeeCode') or '').strip()

    # Agent activation (step 2): an employee signs in with their code/password.
    # The response shape matches what the agent expects: success/message/username/email.
    if employee_code:
        if not password:
            return jsonify({'success': False, 'message': 'Enter your employee code and password.'}), 200
        try:
            device_id = (data.get('deviceId') or '').strip()
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute(
                'SELECT "Id", "Username", "Email", "PasswordHash", "DeviceId" FROM app_users '
                'WHERE LOWER("EmployeeCode") = LOWER(%s) '
                '   OR LOWER("Email") = LOWER(%s) '
                '   OR LOWER("Username") = LOWER(%s) LIMIT 1;',
                (employee_code, employee_code, employee_code))
            row = cur.fetchone()
            if row and (row[3] or '') == password:
                # One device per user: if this account is already active on a
                # different device that still exists, refuse the activation.
                bound_device = row[4]
                if bound_device and device_id and bound_device != device_id:
                    cur.execute('SELECT "DeviceName" FROM devices WHERE "DeviceId" = %s;', (bound_device,))
                    other = cur.fetchone()
                    if other:
                        cur.close()
                        conn.close()
                        other_name = other[0] or 'another device'
                        return jsonify({
                            'success': False,
                            'message': f'This account is already active on {other_name}. '
                                       'A user can be signed in on only one device. Contact your '
                                       'administrator to release the other device first.',
                        }), 200
                # Device sign-in -> session log (login at ...).
                dev_id = device_id or row[4]
                record_session_event(cur, dev_id, 'login', row[1])
                conn.commit()
                cur.close()
                conn.close()
                return jsonify({
                    'success': True,
                    'message': 'Login successful',
                    'username': row[1],
                    'email': row[2],
                }), 200
            cur.close()
            conn.close()
            return jsonify({'success': False, 'message': 'Invalid employee code or password.'}), 200
        except Exception as e:
            import traceback
            traceback.print_exc()
            return jsonify({'success': False, 'message': f'Server error: {str(e)}'}), 200

    if not email or not password:
        return jsonify({'error': 'Email and password are required'}), 400

    try:
        conn = get_db_connection()
        cur = conn.cursor()

        # 1. Check primary users table (superadmin / software owner)
        cur.execute('SELECT id, name, email, phone, type FROM users WHERE LOWER(email) = %s AND password = %s;', (email, password))
        user = cur.fetchone()

        if user:
            user_data = {
                'id': user[0],
                'name': user[1],
                'email': user[2],
                'phone': user[3],
                'type': user[4] or 'own',
                'role': 'Super Admin' if (user[4] or '').lower() in ['own', 'owner', 'superadmin'] else 'Admin',
                'rules': []
            }
            token = generate_token(user_data)
            cur.close()
            conn.close()
            return jsonify({
                'success': True,
                'token': token,
                'user': user_data
            }), 200

        # 2. Check app_users table (tenant product dashboard users, e.g. HR Manager)
        _ensure_app_users_columns(cur)
        cur.execute("""
            SELECT "Id", "Username", "Email", "user_type", "role", "rules"
            FROM app_users
            WHERE LOWER("Email") = %s AND "PasswordHash" = %s
            LIMIT 1;
        """, (email, password))
        app_user = cur.fetchone()

        if app_user:
            import json as _json
            rules_raw = app_user[5]
            if isinstance(rules_raw, str):
                try:
                    rules_val = _json.loads(rules_raw)
                except Exception:
                    rules_val = []
            elif isinstance(rules_raw, list):
                rules_val = rules_raw
            else:
                rules_val = []

            user_role = app_user[4] or 'HR Manager'
            user_data = {
                'id': app_user[0],
                'name': app_user[1],
                'email': app_user[2],
                'phone': '',
                'type': 'ems',
                'userType': app_user[3] or 'Dashboard User',
                'role': user_role,
                'rules': rules_val
            }
            token = generate_token(user_data)
            cur.close()
            conn.close()
            return jsonify({
                'success': True,
                'token': token,
                'user': user_data
            }), 200

        cur.close()
        conn.close()
        return jsonify({'error': 'Invalid email or password'}), 401
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/licenses/validate', methods=['POST'])
def licenses_validate():
    """Agent activation (step 1): validate a tenant license key. Public."""
    data = request.get_json() or {}
    key = (data.get('licenseKey') or '').strip()
    if not key:
        return jsonify({'valid': False, 'message': 'Enter your license key.'}), 200
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('SELECT id, tenant_name, status, expiry_date, feature_modules FROM tenants WHERE LOWER(license_key) = LOWER(%s) LIMIT 1;', (key,))
        row = cur.fetchone()
        cur.close()
        conn.close()
        if not row:
            return jsonify({'valid': False, 'message': 'Invalid license key.'}), 200
        tid, tname, status, expiry, modules_raw = row
        # Tenant module "Login When Device Turn On" -> require sign-in each startup.
        # feature_modules may be a list of enabled names or a {name: bool} dict.
        if isinstance(modules_raw, (list, dict)):
            modules = modules_raw
        elif isinstance(modules_raw, str) and modules_raw:
            modules = json.loads(modules_raw)
        else:
            modules = []
        if isinstance(modules, list):
            require_login = 'Login When Device Turn On' in modules
        else:
            require_login = bool((modules or {}).get('Login When Device Turn On', False))
        if (status or '').lower() != 'active':
            return jsonify({'valid': False, 'message': f'This license is {(status or "inactive").lower()}. Contact your administrator.',
                            'tenantId': str(tid), 'tenantName': tname}), 200
        if expiry:
            import datetime
            for fmt in ('%Y-%m-%d', '%d-%m-%Y', '%m/%d/%Y', '%Y/%m/%d', '%d/%m/%Y'):
                try:
                    d = datetime.datetime.strptime(str(expiry).strip(), fmt).date()
                    if d < datetime.date.today():
                        return jsonify({'valid': False, 'message': f'This license expired on {d.isoformat()}. Contact your administrator.',
                                        'tenantId': str(tid), 'tenantName': tname}), 200
                    break
                except ValueError:
                    continue
        return jsonify({'valid': True, 'message': 'License verified.', 'tenantId': str(tid),
                        'tenantName': tname, 'requireLoginEachStartup': require_login}), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'valid': False, 'message': 'License validation is unavailable. Try again later.'}), 200


@app.route('/api/db/users', methods=['GET'])
def get_db_users():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('SELECT id, name, email, phone, type, created_at FROM users ORDER BY id ASC;')
        rows = cur.fetchall()
        cur.close()
        conn.close()

        users = [
            {
                'id': r[0],
                'name': r[1],
                'email': r[2],
                'phone': r[3],
                'type': r[4] or 'own',
                'created_at': r[5].isoformat() if r[5] else None
            }
            for r in rows
        ]
        return jsonify(users), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/products', methods=['GET'])
def get_products():
    return jsonify(PRODUCTS_DATA)

@app.route('/api/products', methods=['POST'])
def add_product():
    data = request.get_json() or {}
    name = data.get("name", "").strip()
    tagline = data.get("tagline", "").strip()
    description = data.get("description", "").strip()

    if not name or not tagline:
        return jsonify({"error": "Name and tagline are required"}), 400

    product_id = data.get("id") or name.lower().replace(" ", "-")

    new_product = {
        "id": product_id,
        "name": name,
        "tagline": tagline,
        "description": description or f"{name} provides unified platform controls and monitoring.",
        "iconName": data.get("iconName", "Server"),
        "accentColor": "text-accent",
        "bgColor": "bg-accent/10",
        "borderColor": "border-accent/20",
        "dotColor": "bg-accent",
        "badge": data.get("badge", "Enterprise"),
        "features": data.get("features", ["Automated provisioning", "Role-based access", "Telemetry"]),
        "stats": [
            {"label": "Active Tenants", "value": "1", "iconName": "Globe"},
            {"label": "Uptime", "value": "99.99%", "iconName": "Zap"},
            {"label": "Policies", "value": "12", "iconName": "Shield"}
        ],
        "href": f"/dashboard/tenants/{product_id}"
    }

    PRODUCTS_DATA.insert(0, new_product)
    return jsonify(new_product), 201

# ── INVOICES API ENDPOINTS (NEON DB) ──
@app.route('/api/invoices', methods=['GET'])
def get_invoices():
    try:
        import json
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT id, billed_to, client_name, date, udhayam_reg_no, tax, subtotal, total, status, items FROM invoices ORDER BY created_at DESC;")
        rows = cur.fetchall()
        cur.close()
        conn.close()

        invoices_list = []
        for r in rows:
            invoices_list.append({
                'id': r[0],
                'billedTo': r[1],
                'clientName': r[2],
                'date': r[3],
                'udhayamRegNo': r[4],
                'tax': float(r[5] or 0),
                'subtotal': float(r[6] or 0),
                'total': float(r[7] or 0),
                'status': r[8] or 'Pending',
                'items': r[9] if isinstance(r[9], list) else (json.loads(r[9]) if r[9] else [])
            })
        return jsonify(invoices_list), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/invoices', methods=['POST'])
def create_invoice():
    try:
        import json
        data = request.get_json() or {}
        inv_id = data.get('id')
        billed_to = data.get('billedTo', '')
        client_name = data.get('clientName', '')
        date_str = data.get('date', '')
        udhayam_reg_no = data.get('udhayamRegNo', 'UDYAM-TN-22-0125179')
        tax = float(data.get('tax', 0))
        subtotal = float(data.get('subtotal', 0))
        total = float(data.get('total', 0))
        status = data.get('status', 'Pending')
        items = data.get('items', [])

        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO invoices (id, billed_to, client_name, date, udhayam_reg_no, tax, subtotal, total, status, items)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                billed_to = EXCLUDED.billed_to,
                client_name = EXCLUDED.client_name,
                date = EXCLUDED.date,
                udhayam_reg_no = EXCLUDED.udhayam_reg_no,
                tax = EXCLUDED.tax,
                subtotal = EXCLUDED.subtotal,
                total = EXCLUDED.total,
                status = EXCLUDED.status,
                items = EXCLUDED.items,
                updated_at = CURRENT_TIMESTAMP;
        """, (inv_id, billed_to, client_name, date_str, udhayam_reg_no, tax, subtotal, total, status, json.dumps(items)))

        cur.execute("DELETE FROM invoice_items WHERE invoice_id = %s;", (inv_id,))
        for item in items:
            cur.execute("""
                INSERT INTO invoice_items (invoice_id, item_id, description, rate, qty)
                VALUES (%s, %s, %s, %s, %s);
            """, (inv_id, str(item.get('id', '')), item.get('description', ''), float(item.get('rate', 0)), int(item.get('qty', 1))))

        conn.commit()
        cur.close()
        conn.close()

        return jsonify({'success': True, 'invoice': data}), 201
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/invoices/<invoice_id>', methods=['PUT'])
def update_invoice(invoice_id):
    try:
        import json
        data = request.get_json() or {}
        billed_to = data.get('billedTo', '')
        client_name = data.get('clientName', '')
        date_str = data.get('date', '')
        udhayam_reg_no = data.get('udhayamRegNo', 'UDYAM-TN-22-0125179')
        tax = float(data.get('tax', 0))
        subtotal = float(data.get('subtotal', 0))
        total = float(data.get('total', 0))
        status = data.get('status', 'Pending')
        items = data.get('items', [])

        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("""
            UPDATE invoices SET
                billed_to = %s,
                client_name = %s,
                date = %s,
                udhayam_reg_no = %s,
                tax = %s,
                subtotal = %s,
                total = %s,
                status = %s,
                items = %s,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = %s;
        """, (billed_to, client_name, date_str, udhayam_reg_no, tax, subtotal, total, status, json.dumps(items), invoice_id))

        cur.execute("DELETE FROM invoice_items WHERE invoice_id = %s;", (invoice_id,))
        for item in items:
            cur.execute("""
                INSERT INTO invoice_items (invoice_id, item_id, description, rate, qty)
                VALUES (%s, %s, %s, %s, %s);
            """, (invoice_id, str(item.get('id', '')), item.get('description', ''), float(item.get('rate', 0)), int(item.get('qty', 1))))

        conn.commit()
        cur.close()
        conn.close()

        return jsonify({'success': True, 'invoice': data}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/invoices/<invoice_id>', methods=['DELETE'])
def delete_invoice(invoice_id):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("DELETE FROM invoices WHERE id = %s;", (invoice_id,))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'success': True, 'message': f'Invoice {invoice_id} deleted successfully'}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ── TENANTS API ENDPOINTS (NEON DB) ──
DEFAULT_EMS_MODULES = {
    'USB Blocking': True,
    'Installed Applications': True,
    'Used Applications': True,
    'Website Blocking': True,
    'Install / Uninstall Apps': True,
    'Location Tracking': True,
    'Login When Device Turn On': True,
    'Screenshots': True
}

@app.route('/api/tenants', methods=['GET'])
def get_tenants():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT id, tenant_name, product_name, expiry_date, plan_type, subscription_type, has_trial, tenant_mail, admin_mail, status, address, mobile_number, max_users, feature_modules, license_key, admin_name FROM tenants ORDER BY id DESC;")
        rows = cur.fetchall()
        cur.close()
        conn.close()

        tenants_list = []
        for r in rows:
            raw_modules = r[13]
            feature_modules = raw_modules if isinstance(raw_modules, (list, dict)) else (json.loads(raw_modules) if isinstance(raw_modules, str) else None)
            if feature_modules is None:
                feature_modules = DEFAULT_EMS_MODULES

            tenants_list.append({
                'id': r[0],
                'tenantName': r[1],
                'productName': r[2],
                'expiryDate': r[3],
                'planType': r[4],
                'subscriptionType': r[5] or 'Annual Recurring',
                'hasTrial': r[6] or 'None',
                'tenantMail': r[7],
                'adminMail': r[8],
                'status': r[9] or 'Active',
                'address': r[10] or '',
                'mobileNumber': r[11] or '',
                'maxUsers': r[12] if r[12] is not None else 100,
                'featureModules': feature_modules,
                'licenseKey': r[14] or '',
                'adminName': r[15] or ''
            })
        return jsonify(tenants_list), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/tenants/<tenant_id>', methods=['GET'])
def get_single_tenant(tenant_id):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        t_id_str = str(tenant_id).lower()
        cur.execute("""
            SELECT id, tenant_name, product_name, expiry_date, plan_type, subscription_type, has_trial, tenant_mail, admin_mail, status, address, mobile_number, max_users, feature_modules, license_key, admin_name
            FROM tenants
            WHERE id::text = %s
               OR LOWER(tenant_name) = %s 
               OR REPLACE(LOWER(tenant_name), ' ', '-') = %s 
               OR REPLACE(LOWER(tenant_name), '-', ' ') = %s;
        """, (t_id_str, t_id_str, t_id_str, t_id_str))
        
        r = cur.fetchone()
        cur.close()
        conn.close()

        if r:
            raw_modules = r[13]
            feature_modules = raw_modules if isinstance(raw_modules, (list, dict)) else (json.loads(raw_modules) if isinstance(raw_modules, str) else None)
            if feature_modules is None:
                feature_modules = DEFAULT_EMS_MODULES

            return jsonify({
                'id': r[0],
                'tenantName': r[1],
                'productName': r[2],
                'expiryDate': r[3],
                'planType': r[4],
                'subscriptionType': r[5] or 'Annual Recurring',
                'hasTrial': r[6] or 'None',
                'tenantMail': r[7],
                'adminMail': r[8],
                'status': r[9] or 'Active',
                'address': r[10] or '',
                'mobileNumber': r[11] or '',
                'maxUsers': r[12] if r[12] is not None else 100,
                'featureModules': feature_modules,
                'licenseKey': r[14] or '',
                'adminName': r[15] or ''
            }), 200
        return jsonify({'error': 'Tenant not found'}), 404
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/tenants', methods=['POST'])
def create_tenant():
    try:
        data = request.json or {}
        tenant_name = data.get('tenantName', '')
        product_name = data.get('productName', 'EMS')
        expiry_date = data.get('expiryDate', '')
        plan_type = data.get('planType', 'Enterprise')
        subscription_type = data.get('subscriptionType', 'Annual Recurring')
        has_trial = data.get('hasTrial', 'None')
        tenant_mail = data.get('tenantMail', '')
        admin_mail = data.get('adminMail', '')
        admin_name = data.get('adminName', '')
        status = data.get('status', 'Active')
        address = data.get('address', '')
        mobile_number = data.get('mobileNumber', '')
        max_users = int(data.get('maxUsers', 100))
        license_key = data.get('licenseKey', '')
        feature_modules = data.get('featureModules', DEFAULT_EMS_MODULES)
        modules_json = json.dumps(feature_modules)

        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO tenants (tenant_name, product_name, expiry_date, plan_type, subscription_type, has_trial, tenant_mail, admin_mail, admin_name, status, address, mobile_number, max_users, feature_modules, license_key)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id;
        """, (tenant_name, product_name, expiry_date, plan_type, subscription_type, has_trial, tenant_mail, admin_mail, admin_name, status, address, mobile_number, max_users, modules_json, license_key))
        new_id = cur.fetchone()[0]
        conn.commit()
        cur.close()
        conn.close()

        data['id'] = new_id
        return jsonify({'success': True, 'tenant': data}), 201
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/tenants/<tenant_id>', methods=['PUT'])
def update_tenant(tenant_id):
    try:
        data = request.json or {}
        tenant_name = data.get('tenantName', '')
        product_name = data.get('productName', 'EMS')
        expiry_date = data.get('expiryDate', '')
        plan_type = data.get('planType', 'Enterprise')
        subscription_type = data.get('subscriptionType', 'Annual Recurring')
        has_trial = data.get('hasTrial', 'None')
        tenant_mail = data.get('tenantMail', '')
        admin_mail = data.get('adminMail', '')
        admin_name = data.get('adminName', '')
        status = data.get('status', 'Active')
        address = data.get('address', '')
        mobile_number = data.get('mobileNumber', '')
        max_users = int(data.get('maxUsers', 100))

        t_id_str = str(tenant_id).lower()
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("""
            UPDATE tenants SET
                tenant_name = %s,
                product_name = %s,
                expiry_date = %s,
                plan_type = %s,
                subscription_type = %s,
                has_trial = %s,
                tenant_mail = %s,
                admin_mail = %s,
                admin_name = %s,
                status = %s,
                address = %s,
                mobile_number = %s,
                max_users = %s,
                updated_at = CURRENT_TIMESTAMP
            WHERE id::text = %s
               OR LOWER(tenant_name) = %s
               OR REPLACE(LOWER(tenant_name), ' ', '-') = %s
               OR REPLACE(LOWER(tenant_name), '-', ' ') = %s;
        """, (tenant_name, product_name, expiry_date, plan_type, subscription_type, has_trial, tenant_mail, admin_mail, admin_name, status, address, mobile_number, max_users, t_id_str, t_id_str, t_id_str, t_id_str))

        conn.commit()
        cur.close()
        conn.close()

        return jsonify({'success': True, 'tenant': data}), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/tenants/<tenant_id>/modules', methods=['PUT'])
def update_tenant_modules(tenant_id):
    try:
        data = request.json or {}
        feature_modules = data.get('featureModules', {})
        modules_json = json.dumps(feature_modules)

        t_id_str = str(tenant_id).lower()
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("""
            UPDATE tenants SET feature_modules = %s, updated_at = CURRENT_TIMESTAMP 
            WHERE id::text = %s 
               OR LOWER(tenant_name) = %s 
               OR REPLACE(LOWER(tenant_name), ' ', '-') = %s 
               OR REPLACE(LOWER(tenant_name), '-', ' ') = %s;
        """, (modules_json, t_id_str, t_id_str, t_id_str, t_id_str))

        conn.commit()
        cur.close()
        conn.close()

        return jsonify({'success': True, 'featureModules': feature_modules}), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/tenants/<int:tenant_id>', methods=['DELETE'])
def delete_tenant(tenant_id):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("DELETE FROM tenants WHERE id = %s;", (tenant_id,))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'success': True, 'message': f'Tenant {tenant_id} deleted successfully'}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

def to_iso(val):
    if val is None:
        return None
    if hasattr(val, 'isoformat'):
        return val.isoformat()
    return str(val)


def reverse_geocode(lat, lon):
    """lat/lon -> (city, region, country) via OpenStreetMap Nominatim with BigDataCloud fallback."""
    import urllib.request
    try:
        url = (f'https://nominatim.openstreetmap.org/reverse?format=json'
               f'&lat={lat}&lon={lon}&zoom=12&addressdetails=1')
        req = urllib.request.Request(url, headers={'User-Agent': 'TheLanceEndpoint/1.0'})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode())
        addr = data.get('address', {}) or {}
        city = (addr.get('city') or addr.get('town') or addr.get('village')
                or addr.get('municipality') or addr.get('state_district') or addr.get('county'))
        region = addr.get('state')
        country = addr.get('country')
        if city or country:
            return city, region, country
    except Exception as e:
        print(f'reverse_geocode nominatim failed: {e}')

    # Fallback: BigDataCloud free reverse-geocode API (does not rate-limit datacenter IPs)
    try:
        url = (f'https://api.bigdatacloud.net/data/reverse-geocode-client'
               f'?latitude={lat}&longitude={lon}&localityLanguage=en')
        req = urllib.request.Request(url, headers={'User-Agent': 'TheLanceEndpoint/1.0'})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode())
        city = data.get('city') or data.get('locality')
        region = data.get('principalSubdivision')
        country = data.get('countryName')
        if city or country:
            return city, region, country
    except Exception as e:
        print(f'reverse_geocode bigdatacloud failed: {e}')
    return None, None, None


COUNTRY_CODE_NAMES = {
    'IN': 'India', 'US': 'United States', 'GB': 'United Kingdom', 'CA': 'Canada',
    'AU': 'Australia', 'DE': 'Germany', 'FR': 'France', 'SG': 'Singapore',
    'AE': 'United Arab Emirates', 'JP': 'Japan', 'NL': 'Netherlands', 'SE': 'Sweden',
    'CH': 'Switzerland', 'MY': 'Malaysia', 'ID': 'Indonesia', 'PH': 'Philippines',
}


_ip_geo_cache = {}  # ip -> (expires_at, (city, region, country, lat, lon))


def _valid_public_ip(candidate):
    import ipaddress
    if not candidate:
        return None
    try:
        ip = ipaddress.ip_address(str(candidate).strip())
        if not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast):
            return str(ip)
    except ValueError:
        pass
    return None


def ip_geolocate(ip):
    """Public IP -> (city, region, country, lat, lon).
    Tries api.ip.sb first (accurate city resolution for Indian ISPs like Airtel),
    then falls back to ipinfo.io, ipwho.is, and ip-api.com. Caches per IP for 30 min."""
    import urllib.request
    if not ip:
        return None, None, None, None, None

    now_ts = time.time()
    cached = _ip_geo_cache.get(ip)
    if cached and cached[0] > now_ts:
        return cached[1]

    result = None

    # 1) api.ip.sb (HTTPS, MaxMind-backed city resolution)
    try:
        url = f'https://api.ip.sb/geoip/{ip}'
        req = urllib.request.Request(url, headers={'User-Agent': 'TheLanceEndpoint/1.0'})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode())
        if data.get('city') or data.get('latitude') is not None:
            result = (
                data.get('city'),
                data.get('region'),
                data.get('country'),
                data.get('latitude'),
                data.get('longitude'),
            )
    except Exception as e:
        print(f'ip_geolocate api.ip.sb failed: {e}')

    # 2) Fallback: ipinfo.io (HTTPS)
    if not result:
        try:
            url = f'https://ipinfo.io/{ip}/json'
            req = urllib.request.Request(url, headers={'User-Agent': 'TheLanceEndpoint/1.0'})
            with urllib.request.urlopen(req, timeout=6) as resp:
                data = json.loads(resp.read().decode())
            loc_str = data.get('loc') or ''
            lat = lon = None
            if ',' in loc_str:
                parts = loc_str.split(',', 1)
                try:
                    lat, lon = float(parts[0]), float(parts[1])
                except ValueError:
                    lat = lon = None
            country_raw = (data.get('country') or '').strip()
            country = COUNTRY_CODE_NAMES.get(country_raw.upper(), country_raw) if country_raw else None
            if data.get('city') or lat is not None:
                result = (data.get('city'), data.get('region'), country, lat, lon)
        except Exception as e:
            print(f'ip_geolocate ipinfo.io failed: {e}')

    # 3) Fallback: ipwho.is (HTTPS, no key required)
    if not result:
        try:
            url = f'https://ipwho.is/{ip}'
            req = urllib.request.Request(url, headers={'User-Agent': 'TheLanceEndpoint/1.0'})
            with urllib.request.urlopen(req, timeout=6) as resp:
                data = json.loads(resp.read().decode())
            if data.get('success'):
                result = (data.get('city'), data.get('region'), data.get('country'),
                          data.get('latitude'), data.get('longitude'))
        except Exception as e:
            print(f'ip_geolocate ipwho.is failed: {e}')

    # 4) Fallback: ip-api.com (HTTP only)
    if not result:
        try:
            url = f'http://ip-api.com/json/{ip}?fields=status,city,regionName,country,lat,lon'
            req = urllib.request.Request(url, headers={'User-Agent': 'TheLanceEndpoint/1.0'})
            with urllib.request.urlopen(req, timeout=6) as resp:
                data = json.loads(resp.read().decode())
            if data.get('status') == 'success':
                result = (data.get('city'), data.get('regionName'), data.get('country'),
                          data.get('lat'), data.get('lon'))
        except Exception as e:
            print(f'ip_geolocate ip-api failed: {e}')

    if result:
        if len(_ip_geo_cache) > 1000:
            _ip_geo_cache.clear()
        _ip_geo_cache[ip] = (now_ts + 1800, result)
        return result
    return None, None, None, None, None


import datetime as _dt
_SERVER_STARTED_AT = _dt.datetime.now(_dt.timezone.utc)
LOCATION_REFRESH_SECONDS = 3600  # Re-check location once every 1 hour


def _ensure_location_history_table(cur):
    cur.execute("""
        CREATE TABLE IF NOT EXISTS device_location_history (
            id SERIAL PRIMARY KEY,
            device_id TEXT NOT NULL,
            recorded_date DATE NOT NULL DEFAULT CURRENT_DATE,
            city TEXT,
            region TEXT,
            country TEXT,
            location_label TEXT,
            source TEXT,
            ip_address TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (device_id, recorded_date)
        );
    """)


def _record_device_location_history(cur, device_id):
    try:
        _ensure_location_history_table(cur)
        cur.execute("""
            SELECT COALESCE("GpsCity", "LocationCity") AS city,
                   "LocationRegion" AS region,
                   COALESCE("GpsCountry", "LocationCountry") AS country,
                   CASE WHEN "GpsLatitude" IS NOT NULL THEN 'GPS'
                        WHEN "Latitude" IS NOT NULL THEN 'IP'
                        ELSE NULL END AS source,
                   COALESCE("PublicIPAddress", "IPAddress") AS ip_address
            FROM devices WHERE "DeviceId" = %s LIMIT 1;
        """, (device_id,))
        row = cur.fetchone()
        if not row:
            return
        city, region, country, source, ip_addr = row
        parts = [p for p in (city, region, country) if p]
        label = ', '.join(parts) if parts else None
        if not label:
            return
        cur.execute("""
            INSERT INTO device_location_history (device_id, recorded_date, city, region, country, location_label, source, ip_address, updated_at)
            VALUES (%s, CURRENT_DATE, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
            ON CONFLICT (device_id, recorded_date) DO UPDATE SET
                city = EXCLUDED.city,
                region = EXCLUDED.region,
                country = EXCLUDED.country,
                location_label = EXCLUDED.location_label,
                source = EXCLUDED.source,
                ip_address = EXCLUDED.ip_address,
                updated_at = CURRENT_TIMESTAMP;
        """, (device_id, city, region, country, label, source, ip_addr))
    except Exception:
        pass


# Heartbeat gap thresholds:
#   > 1 min (60s) without heartbeat -> considered Sleep
#   > 5 min (300s) without heartbeat (and not OS-suspended) -> considered Shutdown / Offline
SLEEP_GAP_SECONDS = 60
SHUTDOWN_GAP_SECONDS = 300


def _human_duration(seconds):
    """Compact human duration, e.g. '45m', '2h 15m', '1d 3h'. Used for the
    'shutdown' entry (how long the device was off)."""
    seconds = int(max(0, seconds))
    m = seconds // 60
    if m < 60:
        return f'{m}m'
    h, m = divmod(m, 60)
    if h < 24:
        return f'{h}h {m}m' if m else f'{h}h'
    d, h = divmod(h, 24)
    return f'{d}d {h}h' if h else f'{d}d'


def record_session_event(cur, device_id, event_type, detail=None, occurred_at=None):
    """Append a device session event (login / device_on / sleep / wake / lock / shutdown)
    and prune anything older than 30 days. When occurred_at is given it is used verbatim (e.g. the
    moment a device went offline); otherwise the current time is used.
    Best-effort: never raise into the caller's request."""
    if not device_id:
        return
    import datetime
    try:
        # Avoid duplicate events within a 30-second freshness window when occurred_at is None
        if occurred_at is None:
            cur.execute('SELECT event_type, occurred_at FROM device_session_events '
                        'WHERE device_id=%s ORDER BY occurred_at DESC LIMIT 1;', (device_id,))
            last_ev = cur.fetchone()
            if last_ev and last_ev[0] == event_type and last_ev[1] is not None:
                diff = (datetime.datetime.now(datetime.timezone.utc) - last_ev[1]).total_seconds()
                if diff < 30:
                    return

        if occurred_at is not None:
            cur.execute('INSERT INTO device_session_events (device_id, event_type, detail, occurred_at) '
                        'VALUES (%s,%s,%s,%s);', (device_id, event_type, detail, occurred_at))
        else:
            cur.execute('INSERT INTO device_session_events (device_id, event_type, detail) VALUES (%s,%s,%s);',
                        (device_id, event_type, detail))
        cur.execute("DELETE FROM device_session_events "
                    "WHERE occurred_at < CURRENT_TIMESTAMP - INTERVAL '30 days';")
    except Exception as e:
        print(f'record_session_event failed: {e}')


def send_email(to_addr, subject, body_html):
    """Best-effort transactional email via SMTP. Reads connection details from
    the environment (SMTP_HOST / SMTP_PORT / SMTP_USER / SMTP_PASS / SMTP_FROM /
    SMTP_USE_TLS), configured server-side by the software provider. Returns
    (ok, message); never raises into the caller."""
    import os, smtplib, ssl
    from email.message import EmailMessage
    host = os.environ.get('SMTP_HOST', '').strip()
    user = os.environ.get('SMTP_USER', '').strip()
    password = os.environ.get('SMTP_PASS', '')
    if not host or not to_addr:
        return False, 'SMTP not configured' if not host else 'No recipient'
    sender = os.environ.get('SMTP_FROM', '').strip() or user
    port = int(os.environ.get('SMTP_PORT', '587') or 587)
    use_tls = (os.environ.get('SMTP_USE_TLS', 'true').strip().lower() != 'false')
    try:
        msg = EmailMessage()
        msg['Subject'] = subject
        msg['From'] = sender
        msg['To'] = to_addr
        msg.set_content('This message requires an HTML-capable email client.')
        msg.add_alternative(body_html, subtype='html')
        if port == 465:
            with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=20) as s:
                if user:
                    s.login(user, password)
                s.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=20) as s:
                if use_tls:
                    s.starttls(context=ssl.create_default_context())
                if user:
                    s.login(user, password)
                s.send_message(msg)
        return True, 'sent'
    except Exception as e:
        print(f'send_email failed: {e}')
        return False, str(e)


def _tenant_inactivity(cur, tenant_id=None):
    """(lock_minutes, alert_minutes) for the deployment's tenant, defaulting to
    5 / 10 when unset."""
    try:
        if tenant_id is not None:
            cur.execute('SELECT COALESCE(inactivity_lock_minutes, 5), '
                        'COALESCE(inactivity_alert_minutes, 10) FROM tenants WHERE id=%s LIMIT 1;', (tenant_id,))
        else:
            cur.execute('SELECT COALESCE(inactivity_lock_minutes, 5), '
                        'COALESCE(inactivity_alert_minutes, 10) FROM tenants ORDER BY updated_at DESC NULLS LAST, id LIMIT 1;')
        row = cur.fetchone()
        if row:
            return int(row[0] or 5), int(row[1] or 10)
    except Exception as e:
        print(f'_tenant_inactivity failed: {e}')
    return 5, 10


def _is_tenant_module_enabled(cur, module_name, default=True):
    """Check whether a feature module is enabled on the deployment's tenant."""
    try:
        cur.execute('SELECT feature_modules FROM tenants ORDER BY updated_at DESC NULLS LAST, id LIMIT 1;')
        row = cur.fetchone()
        if not row or row[0] is None:
            return default
        raw = row[0]
        modules = raw if isinstance(raw, (list, dict)) else json.loads(raw)
        if isinstance(modules, dict):
            return bool(modules.get(module_name, default))
        if isinstance(modules, list):
            # Legacy tenant rows created before 'Screenshots' existed store a
            # list of the original 7 modules; treat 'Screenshots' as default
            # enabled unless explicitly disabled in a feature_modules dict.
            if module_name == 'Screenshots' and module_name not in modules:
                return default
            return module_name in modules
    except Exception:
        pass
    return default


def client_public_ip():
    """The caller's public IP: CF-Connecting-IP / True-Client-IP / first public IP
    in X-Forwarded-For, else remote_addr. Returns None for private/loopback addresses."""
    import ipaddress
    candidates = []
    for h in ('CF-Connecting-IP', 'True-Client-IP'):
        v = request.headers.get(h, '').strip()
        if v:
            candidates.append(v)
    fwd = request.headers.get('X-Forwarded-For', '')
    if fwd:
        candidates.extend(part.strip() for part in fwd.split(',') if part.strip())
    if request.remote_addr:
        candidates.append(request.remote_addr.strip())

    for candidate in candidates:
        try:
            ip = ipaddress.ip_address(candidate)
            if not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast):
                return candidate
        except ValueError:
            continue
    return None


# The device counts as "locked" (Sleep) while its LockedAt has been refreshed
# within this window. The agent re-sends the idle-lock beacon while the screen
# stays auto-locked; once the user unlocks it stops, LockedAt goes stale, and the
# status returns to Online on its own - no separate unlock signal needed.
LOCK_FRESH_SECONDS = 45


def compute_status(last_heartbeat, suspended_at, locked_at=None):
    """Online if a heartbeat arrived < 1 min ago (unless locked/suspended);
    Sleep when 1–5 min without heartbeat (or OS-suspended / fresh screen lock);
    Offline when > 5 min without heartbeat and not explicitly suspended."""
    import datetime
    now = datetime.datetime.now(datetime.timezone.utc)
    if suspended_at is not None and (last_heartbeat is None or suspended_at >= last_heartbeat):
        return 'Sleep'
    if last_heartbeat is not None:
        try:
            elapsed = (now - last_heartbeat).total_seconds()
            if elapsed < SLEEP_GAP_SECONDS:
                # On and heartbeating - but an auto-locked screen shows as Sleep.
                if locked_at is not None:
                    try:
                        if (now - locked_at).total_seconds() < LOCK_FRESH_SECONDS:
                            return 'Sleep'
                    except Exception:
                        pass
                return 'Online'
            if elapsed < SHUTDOWN_GAP_SECONDS:
                return 'Sleep'
        except Exception:
            pass
    if suspended_at is not None:
        return 'Sleep'
    return 'Offline'


_last_status_sweep_ts = 0.0
_status_sweep_lock = None
_AUTO_SLEEP_DETAIL = 'Device entered sleep / idle (> 1m)'


def sweep_stale_device_statuses(cur=None, force=False):
    """Background 1-minute status detector:
    - > 1 min (60s) and <= 5 min without heartbeat (not suspended/shutdown): record 'sleep'.
    - > 5 min (300s) without heartbeat (not suspended): upgrade any >1m auto-sleep marker
      or insert a 'shutdown' event at LastHeartbeatTime.
    Throttled every 45s on read paths unless forced by the 60s background thread."""
    global _last_status_sweep_ts
    now_mono = time.monotonic()
    if not force and (now_mono - _last_status_sweep_ts) < 45:
        return
    _last_status_sweep_ts = now_mono

    own_conn = None
    try:
        if cur is None:
            own_conn = get_db_connection()
            cur = own_conn.cursor()

        cur.execute("SELECT to_regclass('public.device_session_events');")
        if cur.fetchone()[0] is None:
            if own_conn is not None:
                cur.close()
                own_conn.close()
            return

        # 1) Devices inactive > 5 min (and not explicitly suspended): upgrade auto-sleep -> shutdown
        cur.execute("""
            UPDATE device_session_events e
            SET event_type = 'shutdown',
                detail = 'Device powered off / offline (> 5m)'
            FROM devices d
            WHERE e.device_id = d."DeviceId"
              AND e.event_type = 'sleep'
              AND e.detail = %s
              AND d."LastHeartbeatTime" IS NOT NULL
              AND d."LastHeartbeatTime" < CURRENT_TIMESTAMP - INTERVAL '300 seconds'
              AND d."SuspendedAt" IS NULL
              AND e.occurred_at >= d."LastHeartbeatTime" - INTERVAL '60 seconds'
              AND NOT EXISTS (
                  SELECT 1 FROM device_session_events e2
                  WHERE e2.device_id = d."DeviceId"
                    AND e2.event_type = 'shutdown'
                    AND e2.occurred_at >= d."LastHeartbeatTime" - INTERVAL '60 seconds'
              );
        """, (_AUTO_SLEEP_DETAIL,))

        # 2) Devices inactive > 5 min with no shutdown record yet -> insert shutdown
        cur.execute("""
            INSERT INTO device_session_events (device_id, event_type, detail, occurred_at)
            SELECT d."DeviceId", 'shutdown', 'Device powered off / offline (> 5m)', d."LastHeartbeatTime"
            FROM devices d
            WHERE d."LastHeartbeatTime" IS NOT NULL
              AND d."LastHeartbeatTime" < CURRENT_TIMESTAMP - INTERVAL '300 seconds'
              AND d."SuspendedAt" IS NULL
              AND NOT EXISTS (
                  SELECT 1 FROM device_session_events e
                  WHERE e.device_id = d."DeviceId"
                    AND e.event_type = 'shutdown'
                    AND e.occurred_at >= d."LastHeartbeatTime" - INTERVAL '60 seconds'
              );
        """)

        # 3) Devices inactive between > 1 min and <= 5 min -> record auto-sleep once
        cur.execute("""
            INSERT INTO device_session_events (device_id, event_type, detail, occurred_at)
            SELECT d."DeviceId", 'sleep', %s, d."LastHeartbeatTime"
            FROM devices d
            WHERE d."LastHeartbeatTime" IS NOT NULL
              AND d."LastHeartbeatTime" < CURRENT_TIMESTAMP - INTERVAL '60 seconds'
              AND d."LastHeartbeatTime" >= CURRENT_TIMESTAMP - INTERVAL '300 seconds'
              AND d."SuspendedAt" IS NULL
              AND NOT EXISTS (
                  SELECT 1 FROM device_session_events e
                  WHERE e.device_id = d."DeviceId"
                    AND e.event_type IN ('sleep', 'shutdown')
                    AND e.occurred_at >= d."LastHeartbeatTime" - INTERVAL '60 seconds'
              );
        """, (_AUTO_SLEEP_DETAIL,))

        if own_conn is not None:
            own_conn.commit()
    except Exception:
        if own_conn is not None:
            try:
                own_conn.rollback()
            except Exception:
                pass
    finally:
        if own_conn is not None:
            try:
                cur.close()
                own_conn.close()
            except Exception:
                pass

# ── DEVICES API ENDPOINTS (NEON DB) ──
@app.route('/api/devices/register', methods=['POST'])
def register_device():
    """
    Agent registration: upserts the device from its inventory and links it to
    the activating employee (app_users.DeviceId) so the console shows the user
    as connected. First call is anonymous (no token yet) -> public route.
    Returns {success, message, deviceId, token} as the agent expects.
    """
    import secrets
    data = request.get_json() or {}
    device_id = (data.get('deviceId') or '').strip()
    if not device_id:
        return jsonify({'success': False, 'message': 'deviceId is required'}), 400
    activated_by = (data.get('activatedBy') or '').strip()
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        # Resolve the activating employee (by code / email / username).
        user_id = None
        user_name = None
        if activated_by:
            cur.execute(
                'SELECT "Id", "Username" FROM app_users WHERE LOWER("EmployeeCode") = LOWER(%s) '
                '   OR LOWER("Email") = LOWER(%s) OR LOWER("Username") = LOWER(%s) LIMIT 1;',
                (activated_by, activated_by, activated_by))
            r = cur.fetchone()
            if r:
                user_id = r[0]
                user_name = r[1]

        cur.execute("""
            INSERT INTO devices ("DeviceId","DeviceName","SerialNumber","Manufacturer","Model",
                "Processor","RamSize","StorageSize","OSVersion","OSBuildNumber","IPAddress",
                "MACAddress","Username","LastBootTime","CreatedDate","UpdatedDate","LastSeen",
                "ActivatedByUserId","ActivatedAt")
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,%s,CURRENT_TIMESTAMP)
            ON CONFLICT ("DeviceId") DO UPDATE SET
                "DeviceName"=EXCLUDED."DeviceName","SerialNumber"=EXCLUDED."SerialNumber",
                "Manufacturer"=EXCLUDED."Manufacturer","Model"=EXCLUDED."Model",
                "Processor"=EXCLUDED."Processor","RamSize"=EXCLUDED."RamSize",
                "StorageSize"=EXCLUDED."StorageSize","OSVersion"=EXCLUDED."OSVersion",
                "OSBuildNumber"=EXCLUDED."OSBuildNumber","IPAddress"=EXCLUDED."IPAddress",
                "MACAddress"=EXCLUDED."MACAddress","Username"=EXCLUDED."Username",
                "LastBootTime"=EXCLUDED."LastBootTime","UpdatedDate"=CURRENT_TIMESTAMP,
                "LastSeen"=CURRENT_TIMESTAMP,
                "ActivatedByUserId"=COALESCE(EXCLUDED."ActivatedByUserId", devices."ActivatedByUserId"),
                "ActivatedAt"=COALESCE(devices."ActivatedAt", CURRENT_TIMESTAMP);
        """, (device_id, data.get('deviceName'), data.get('serialNumber'), data.get('manufacturer'),
              data.get('model'), data.get('processor'), data.get('ramSize'), data.get('storageSize'),
              data.get('osVersion'), data.get('osBuildNumber'), data.get('ipAddress'),
              data.get('macAddress'), data.get('username'), data.get('lastBootTime'),
              str(user_id) if user_id is not None else None))

        # Link the employee to this device -> the console shows "Connected".
        # One device per user: only (re)bind when the user is free or already on
        # this device, so an account can't be moved onto a second machine.
        if user_id is not None:
            cur.execute('SELECT "DeviceId" FROM app_users WHERE "Id" = %s;', (user_id,))
            bound = cur.fetchone()
            existing_device = bound[0] if bound else None
            if not existing_device or existing_device == device_id:
                cur.execute('UPDATE app_users SET "DeviceId" = %s WHERE "Id" = %s;', (device_id, user_id))

        # Record initial login / device_on event if this is a fresh registration or first activation
        cur.execute("SELECT id FROM device_session_events WHERE device_id=%s AND event_type IN ('login', 'device_on') LIMIT 1;", (device_id,))
        if not cur.fetchone():
            record_session_event(cur, device_id, 'device_on', detail=f"Endpoint activated: {data.get('deviceName') or 'Device'}")
            if user_id is not None:
                record_session_event(cur, device_id, 'login', detail=user_name or activated_by)

        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'success': True, 'message': 'Device registered successfully',
                        'deviceId': device_id, 'token': secrets.token_hex(32)}), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'message': str(e)}), 500


def _purge_device(cur, device_id):
    """Delete a device and everything reported for it, and unlink any user bound
    to it. Shared by the agent uninstaller, the dashboard delete button, and the
    user-deletion cascade. Returns the number of device rows removed."""
    if not device_id:
        return 0
    _ensure_screenshot_tables(cur)
    for t in ('device_metrics', 'installed_applications', 'app_usage_records',
              'network_usage_records', 'work_session_records', 'device_threats',
              'blocked_websites', 'device_commands', 'device_session_events',
              'device_screenshots'):
        cur.execute('DELETE FROM %s WHERE device_id = %%s;' % t, (device_id,))
    cur.execute('UPDATE app_users SET "DeviceId" = NULL WHERE "DeviceId" = %s;', (device_id,))
    cur.execute('DELETE FROM devices WHERE "DeviceId" = %s;', (device_id,))
    return cur.rowcount


@app.route('/api/devices/unregister', methods=['POST'])
def unregister_device():
    """
    Called by the agent's uninstaller: removes this device's record and all its
    reported data, and unlinks the user (so the console shows it disconnected).
    Public - identified by the X-Device-Id header.
    """
    device_id = (request.headers.get('X-Device-Id') or '').strip()
    if not device_id:
        return jsonify({'error': 'device id required'}), 400
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        removed = _purge_device(cur, device_id)
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'success': True, 'removed': removed}), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/<device_id>', methods=['DELETE'])
def delete_device(device_id):
    """Dashboard: remove a device and all its data (e.g. a machine whose agent
    was uninstalled while offline, so it never reported the uninstall)."""
    device_id = (device_id or '').strip()
    if not device_id:
        return jsonify({'error': 'device id required'}), 400
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        removed = _purge_device(cur, device_id)
        conn.commit()
        cur.close()
        conn.close()
        if removed == 0:
            return jsonify({'success': False, 'message': 'Device not found.'}), 404
        return jsonify({'success': True, 'removed': removed}), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/heartbeat', methods=['POST'])
def device_heartbeat():
    """
    Agent heartbeat: refresh LastSeen, store the latest live metrics, accumulate
    today's network usage, auto-expire USB blocking, and return the device's
    live policies (USB / store gating / login policy / blocked websites).
    """
    import datetime
    device_id = (request.headers.get('X-Device-Id') or '').strip()
    data = request.get_json() or {}
    metrics = data.get('metrics') or {}
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        public_ip = client_public_ip() or _valid_public_ip(data.get('publicIpAddress'))
        # Detect a power-off / offline gap or wake from sleep:
        # If the device was suspended, log the wake event.
        # If it was shut down/offline, log the shutdown at the moment it went offline
        # AND log the device_on event when it powers back on.
        cur.execute('SELECT "LastHeartbeatTime", "SuspendedAt", "PublicIPAddress", "LocationCity", "Latitude", '
                    '"LocationUpdatedAt", "GpsLatitude", "GpsLongitude", "GpsCity" '
                    'FROM devices WHERE "DeviceId"=%s;', (device_id,))
        _prev = cur.fetchone()
        prev_public_ip = _prev[2] if _prev else None
        prev_loc_city = _prev[3] if _prev else None
        prev_lat = _prev[4] if _prev else None
        prev_loc_updated = _prev[5] if _prev else None
        gps_lat = _prev[6] if _prev else None
        gps_lon = _prev[7] if _prev else None
        gps_city = _prev[8] if _prev else None
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        if _prev and _prev[0] is not None:
            gap = (now_utc - _prev[0]).total_seconds()
            was_suspended = _prev[1] is not None
            if was_suspended:
                sleep_dur = (now_utc - _prev[1]).total_seconds() if _prev[1] else gap
                dur_label = _human_duration(max(gap, sleep_dur)) if max(gap, sleep_dur) >= 60 else f"{int(max(0, max(gap, sleep_dur)))}s"
                record_session_event(cur, device_id, 'wake',
                                     detail=f'Device woke from sleep (asleep for {dur_label})')
            elif gap >= SHUTDOWN_GAP_SECONDS:
                cur.execute(
                    "SELECT id, event_type, detail FROM device_session_events "
                    "WHERE device_id=%s AND event_type IN ('shutdown', 'sleep') "
                    "  AND occurred_at >= %s - INTERVAL '60 seconds' "
                    "  AND occurred_at <= %s + INTERVAL '60 seconds' "
                    "ORDER BY occurred_at DESC LIMIT 1;",
                    (device_id, _prev[0], _prev[0]),
                )
                existing_ev = cur.fetchone()
                if existing_ev and (existing_ev[1] == 'shutdown' or existing_ev[2] == _AUTO_SLEEP_DETAIL):
                    cur.execute(
                        "UPDATE device_session_events SET event_type='shutdown', detail=%s WHERE id=%s;",
                        (_human_duration(gap), existing_ev[0]),
                    )
                else:
                    record_session_event(cur, device_id, 'shutdown',
                                         detail=_human_duration(gap), occurred_at=_prev[0])
                record_session_event(cur, device_id, 'device_on',
                                     detail=f'Device powered on (after {_human_duration(gap)} offline)')
            elif gap >= SLEEP_GAP_SECONDS:
                cur.execute(
                    "SELECT id FROM device_session_events "
                    "WHERE device_id=%s AND event_type IN ('sleep', 'shutdown') "
                    "  AND occurred_at >= %s - INTERVAL '60 seconds' "
                    "  AND occurred_at <= %s + INTERVAL '60 seconds' "
                    "ORDER BY occurred_at DESC LIMIT 1;",
                    (device_id, _prev[0], _prev[0]),
                )
                if not cur.fetchone():
                    record_session_event(cur, device_id, 'sleep',
                                         detail=_AUTO_SLEEP_DETAIL, occurred_at=_prev[0])
                record_session_event(cur, device_id, 'wake',
                                     detail=f'Device woke from sleep (asleep for {_human_duration(gap)})')
        elif not _prev or _prev[0] is None:
            record_session_event(cur, device_id, 'device_on', detail='Endpoint powered on / online')
        cur.execute(
            'UPDATE devices SET "LastSeen"=CURRENT_TIMESTAMP, "LastHeartbeatTime"=CURRENT_TIMESTAMP, '
            '"IPAddress"=COALESCE(%s,"IPAddress"), "Username"=COALESCE(%s,"Username"), '
            '"PublicIPAddress"=COALESCE(%s,"PublicIPAddress"), "SuspendedAt"=NULL '
            'WHERE "DeviceId"=%s;',
            (data.get('ipAddress'), data.get('username'), public_ip, device_id))

        # City/region/country/lat/lon from the public IP: update when the public IP
        # changed, when IP location hasn't been resolved yet, once after server
        # restart/deploy (for IP-only devices), or every 1 hour.
        loc_stale = (prev_loc_updated is None or
                     (gps_lat is None and prev_loc_updated < _SERVER_STARTED_AT) or
                     (now_utc - prev_loc_updated).total_seconds() >= LOCATION_REFRESH_SECONDS)
        if public_ip and (public_ip != prev_public_ip or not prev_loc_city or prev_lat is None or loc_stale):
            gcity, gregion, gcountry, glat, glon = ip_geolocate(public_ip)
            if gcity or gcountry or glat is not None:
                cur.execute(
                    'UPDATE devices SET "LocationCity"=COALESCE(%s,"LocationCity"), '
                    '"LocationRegion"=COALESCE(%s,"LocationRegion"), '
                    '"LocationCountry"=COALESCE(%s,"LocationCountry"), '
                    '"Latitude"=COALESCE(%s,"Latitude"), '
                    '"Longitude"=COALESCE(%s,"Longitude"), '
                    '"LocationUpdatedAt"=CURRENT_TIMESTAMP '
                    'WHERE "DeviceId"=%s;',
                    (gcity, gregion, gcountry, glat, glon, device_id))

        # Backfill GPS city/country if GPS coords exist but reverse-geocode previously failed.
        if gps_lat is not None and gps_lon is not None and not gps_city:
            rcity, rregion, rcountry = reverse_geocode(gps_lat, gps_lon)
            if rcity or rcountry:
                cur.execute(
                    'UPDATE devices SET "GpsCity"=COALESCE(%s,"GpsCity"), '
                    '"GpsCountry"=COALESCE(%s,"GpsCountry"), '
                    '"LocationRegion"=COALESCE(%s,"LocationRegion") WHERE "DeviceId"=%s;',
                    (rcity, rcountry, rregion, device_id))

        _record_device_location_history(cur, device_id)

        # Auto-expire timed USB blocking.
        cur.execute('UPDATE devices SET "UsbBlockingEnabled"=false, "UsbBlockingUntil"=NULL '
                    'WHERE "DeviceId"=%s AND "UsbBlockingEnabled"=true AND "UsbBlockingUntil" IS NOT NULL '
                    'AND "UsbBlockingUntil" <= CURRENT_TIMESTAMP;', (device_id,))

        # Latest live metrics (one row per device).
        if metrics:
            cur.execute("""
                INSERT INTO device_metrics (device_id, collected_at, cpu_percent, mem_used_mb, mem_total_mb,
                    mem_percent, disk_used_gb, disk_total_gb, disk_percent, uptime_seconds, has_battery,
                    battery_percent, battery_charging, net_sent_kbps, net_recv_kbps, agent_version)
                VALUES (%s, CURRENT_TIMESTAMP, %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (device_id) DO UPDATE SET collected_at=CURRENT_TIMESTAMP,
                    cpu_percent=EXCLUDED.cpu_percent, mem_used_mb=EXCLUDED.mem_used_mb,
                    mem_total_mb=EXCLUDED.mem_total_mb, mem_percent=EXCLUDED.mem_percent,
                    disk_used_gb=EXCLUDED.disk_used_gb, disk_total_gb=EXCLUDED.disk_total_gb,
                    disk_percent=EXCLUDED.disk_percent, uptime_seconds=EXCLUDED.uptime_seconds,
                    has_battery=EXCLUDED.has_battery, battery_percent=EXCLUDED.battery_percent,
                    battery_charging=EXCLUDED.battery_charging, net_sent_kbps=EXCLUDED.net_sent_kbps,
                    net_recv_kbps=EXCLUDED.net_recv_kbps, agent_version=EXCLUDED.agent_version;
            """, (device_id, metrics.get('cpuUsagePercent'), metrics.get('memoryUsedMb'),
                  metrics.get('memoryTotalMb'), metrics.get('memoryUsagePercent'), metrics.get('diskUsedGb'),
                  metrics.get('diskTotalGb'), metrics.get('diskUsagePercent'), metrics.get('uptimeSeconds'),
                  metrics.get('hasBattery'), metrics.get('batteryPercent'), metrics.get('batteryCharging'),
                  metrics.get('networkSentKbps'), metrics.get('networkReceivedKbps'), data.get('agentVersion')))

            sent = int(metrics.get('networkBytesSentDelta') or 0)
            recv = int(metrics.get('networkBytesReceivedDelta') or 0)
            if sent > 0 or recv > 0:
                cur.execute("""
                    INSERT INTO network_usage_records (device_id, usage_date, bytes_sent, bytes_received, last_updated)
                    VALUES (%s, CURRENT_DATE, %s, %s, CURRENT_TIMESTAMP)
                    ON CONFLICT (device_id, usage_date) DO UPDATE SET
                        bytes_sent = network_usage_records.bytes_sent + EXCLUDED.bytes_sent,
                        bytes_received = network_usage_records.bytes_received + EXCLUDED.bytes_received,
                        last_updated = CURRENT_TIMESTAMP;
                """, (device_id, sent, recv))

        _ensure_screenshot_tables(cur)
        _ensure_app_users_columns(cur)
        cur.execute('SELECT "UsbBlockingEnabled","StoreGatingEnabled","RequireLoginEachStartup",screenshot_interval_minutes,"ActivatedByUserId" FROM devices WHERE "DeviceId"=%s;', (device_id,))
        row = cur.fetchone()
        cur.execute('SELECT domain FROM blocked_websites WHERE device_id=%s;', (device_id,))
        blocked = sorted({d for d in (normalize_domain(r[0]) for r in cur.fetchall()) if d})
        dev_ss_interval = row[3] if row else None
        activated_uid = row[4] if row else None
        cur.execute(
            'SELECT screenshot_interval_minutes FROM app_users WHERE "DeviceId"=%s OR "Id"::text=%s LIMIT 1;',
            (device_id, str(activated_uid or ''))
        )
        ss_row = cur.fetchone()
        screenshot_interval = dev_ss_interval if dev_ss_interval is not None else (ss_row[0] if ss_row else None)
        if not _is_tenant_module_enabled(cur, 'Screenshots', default=True):
            screenshot_interval = None
        lock_min, alert_min = _tenant_inactivity(cur)
        update_info = get_latest_installer_metadata(cur)
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({
            'success': True,
            'message': 'Heartbeat received',
            'serverTime': datetime.datetime.utcnow().isoformat() + 'Z',
            'usbBlockingEnabled': bool(row[0]) if row else False,
            'storeGatingEnabled': bool(row[1]) if row else False,
            'requireLoginEachStartup': bool(row[2]) if row else False,
            'inactivityLockSeconds': lock_min * 60,
            'inactivityAlertSeconds': alert_min * 60,
            'screenshotIntervalMinutes': screenshot_interval,
            'screenshotQuality': 'medium',
            'screenshotRetentionDays': 7,
            'blockedWebsites': blocked,
            'latestAgentVersion': update_info.get('version'),
            'updateDownloadUrl': update_info.get('downloadUrl'),
            'updateSha256': update_info.get('sha256'),
        }), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/devices/security-status', methods=['POST'])
def report_security_status():
    """Agent report: Microsoft Defender status + threat history (replace-all)."""
    device_id = (request.headers.get('X-Device-Id') or '').strip()
    if not device_id:
        return jsonify({'error': 'device id required'}), 400
    data = request.get_json() or {}
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("""
            UPDATE devices SET "DefenderRealtimeProtectionEnabled"=%s, "DefenderAntivirusEnabled"=%s,
                "DefenderLastQuickScan"=%s, "DefenderLastFullScan"=%s, "DefenderSignatureVersion"=%s,
                "DefenderSignatureAgeDays"=%s, "DefenderEngineVersion"=%s, "SecurityStatusUpdatedAt"=CURRENT_TIMESTAMP
            WHERE "DeviceId"=%s;
        """, (data.get('realtimeProtectionEnabled'), data.get('antivirusEnabled'), data.get('lastQuickScan'),
              data.get('lastFullScan'), data.get('signatureVersion'), data.get('signatureAgeDays'),
              data.get('engineVersion'), device_id))
        cur.execute('DELETE FROM device_threats WHERE device_id=%s;', (device_id,))
        for t in (data.get('threats') or []):
            name = (t.get('name') or '').strip()
            if not name:
                continue
            cur.execute('INSERT INTO device_threats (device_id, name, severity, detected_at, remediated, resource) '
                        'VALUES (%s,%s,%s,%s,%s,%s);',
                        (device_id, name[:400], t.get('severity'), t.get('detectedAt'),
                         bool(t.get('remediated')), (t.get('resource') or None)))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'success': True}), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/work-time', methods=['POST'])
def report_work_time():
    """Agent report: increment per-day worked-seconds by the reported deltas."""
    device_id = (request.headers.get('X-Device-Id') or '').strip()
    if not device_id:
        return jsonify({'error': 'device id required'}), 400
    data = request.get_json() or {}
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        for s in (data.get('sessions') or []):
            work_date = s.get('workDate')
            delta = int(s.get('secondsDelta') or 0)
            if not work_date or delta <= 0:
                continue
            cur.execute("""
                INSERT INTO work_session_records (device_id, work_date, worked_seconds, last_updated)
                VALUES (%s, %s, %s, CURRENT_TIMESTAMP)
                ON CONFLICT (device_id, work_date) DO UPDATE SET
                    worked_seconds = work_session_records.worked_seconds + EXCLUDED.worked_seconds,
                    last_updated = CURRENT_TIMESTAMP;
            """, (device_id, work_date, delta))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'success': True}), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/power-state', methods=['POST'])
def report_power_state():
    """Agent beacon: mark the device as suspended (drives the Sleep status)."""
    import datetime
    device_id = (request.headers.get('X-Device-Id') or '').strip()
    data = request.get_json() or {}
    suspended = bool(data.get('suspended'))
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        if suspended:
            # Marks the Sleep status and records sleep timeline event
            cur.execute('UPDATE devices SET "SuspendedAt"=CURRENT_TIMESTAMP WHERE "DeviceId"=%s;', (device_id,))
            record_session_event(cur, device_id, 'sleep', detail='Device entered sleep mode')
        else:
            # Device resuming / wake from sleep
            cur.execute('SELECT "SuspendedAt" FROM devices WHERE "DeviceId"=%s;', (device_id,))
            s_row = cur.fetchone()
            dur_str = ''
            if s_row and s_row[0]:
                sleep_gap = (datetime.datetime.now(datetime.timezone.utc) - s_row[0]).total_seconds()
                dur_str = f' (asleep for {_human_duration(sleep_gap)})'
            cur.execute('UPDATE devices SET "SuspendedAt"=NULL WHERE "DeviceId"=%s;', (device_id,))
            record_session_event(cur, device_id, 'wake', detail=f'Device woke from sleep{dur_str}')
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'success': True}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/idle-lock', methods=['POST'])
def report_idle_lock():
    """Agent beacon: the workstation is auto-locked after inactivity. Sets the
    LockedAt marker so the device shows as Sleep (the agent re-sends this while
    the screen stays locked to keep it fresh). Records the 'lock' session event
    only on the first beacon of a lock (dedup via the freshness window), so a
    long lock produces a single timeline entry, not one per refresh."""
    device_id = (request.headers.get('X-Device-Id') or '').strip()
    if not device_id:
        return jsonify({'error': 'device id required'}), 400
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        # Was the device already fresh-locked? If so this is just a refresh.
        cur.execute('SELECT "LockedAt" FROM devices WHERE "DeviceId"=%s;', (device_id,))
        row = cur.fetchone()
        import datetime
        already_locked = bool(
            row and row[0] is not None
            and (datetime.datetime.now(datetime.timezone.utc) - row[0]).total_seconds() < LOCK_FRESH_SECONDS)
        cur.execute('UPDATE devices SET "LockedAt"=CURRENT_TIMESTAMP WHERE "DeviceId"=%s;', (device_id,))
        if not already_locked:
            record_session_event(cur, device_id, 'lock')
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'success': True}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/session-event', methods=['POST'])
def report_session_event():
    """Agent beacon: record a Windows Service SCM session lifecycle event
    (login, logoff, lock, unlock, sleep, wake, device_on, shutdown)."""
    device_id = (request.headers.get('X-Device-Id') or '').strip()
    if not device_id:
        return jsonify({'error': 'device id required'}), 400
    data = request.get_json() or {}
    event_type = (data.get('type') or '').strip().lower()
    detail = (data.get('detail') or '').strip() or None
    if event_type not in ('login', 'logoff', 'lock', 'unlock', 'sleep', 'wake', 'device_on', 'shutdown'):
        return jsonify({'error': 'invalid event type'}), 400
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        if event_type == 'lock':
            cur.execute('UPDATE devices SET "LockedAt"=CURRENT_TIMESTAMP WHERE "DeviceId"=%s;', (device_id,))
        elif event_type == 'shutdown':
            cur.execute('UPDATE devices SET "LockedAt"=NULL, "SuspendedAt"=NULL WHERE "DeviceId"=%s;', (device_id,))
        elif event_type in ('unlock', 'login'):
            cur.execute('SELECT "SuspendedAt" FROM devices WHERE "DeviceId"=%s;', (device_id,))
            susp_row = cur.fetchone()
            was_suspended = bool(susp_row and susp_row[0] is not None)
            if detail:
                cur.execute(
                    'UPDATE devices SET "LockedAt"=NULL, "SuspendedAt"=NULL, "Username"=%s WHERE "DeviceId"=%s;',
                    (detail, device_id),
                )
            else:
                cur.execute(
                    'UPDATE devices SET "LockedAt"=NULL, "SuspendedAt"=NULL WHERE "DeviceId"=%s;',
                    (device_id,),
                )
            if was_suspended:
                record_session_event(cur, device_id, 'wake',
                                     detail=f'Device woke up ({detail})' if detail else 'Device woke up')
        record_session_event(cur, device_id, event_type, detail=detail)
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'success': True}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/idle-alert', methods=['POST'])
def report_idle_alert():
    """Agent beacon: the device stayed locked past the alert window without the
    user returning. Emails the device user's assigned manager and records an
    'alert' session event."""
    device_id = (request.headers.get('X-Device-Id') or '').strip()
    if not device_id:
        return jsonify({'error': 'device id required'}), 400
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        # device -> activating (device) user -> that user's manager (dashboard user)
        cur.execute("""
            SELECT d."DeviceName", du."Username", du."EmployeeCode",
                   mu."Username", mu."Email"
            FROM devices d
            LEFT JOIN app_users du ON du."Id"::text = d."ActivatedByUserId"
            LEFT JOIN app_users mu ON mu."Id" = du."manager_user_id"
            WHERE d."DeviceId" = %s;
        """, (device_id,))
        row = cur.fetchone()
        device_name = (row[0] if row else None) or device_id
        emp_name = (row[1] if row else None) or 'the assigned employee'
        emp_code = (row[2] if row else None) or ''
        mgr_name = (row[3] if row else None)
        mgr_email = (row[4] if row else None)
        _lock_min, alert_min = _tenant_inactivity(cur)
        record_session_event(cur, device_id, 'alert', mgr_email or None)
        conn.commit()
        cur.close()
        conn.close()

        if not mgr_email:
            return jsonify({'success': True, 'emailed': False,
                            'reason': 'no manager assigned'}), 200

        who = f"{emp_name}" + (f" ({emp_code})" if emp_code else "")
        subject = f"Inactivity alert: {device_name} idle for {alert_min}+ minutes"
        body = f"""<div style="font-family:Segoe UI,Arial,sans-serif;color:#0f172a">
  <p>Hi {mgr_name or 'there'},</p>
  <p><strong>{device_name}</strong>, used by <strong>{who}</strong>, was locked
  after inactivity and has not been woken for more than <strong>{alert_min} minutes</strong>.</p>
  <p>You are listed as this user's manager, so we're letting you know.</p>
  <p style="color:#64748b;font-size:12px">Sent automatically by The Lance Endpoint.</p>
</div>"""
        ok, msg = send_email(mgr_email, subject, body)
        return jsonify({'success': True, 'emailed': ok,
                        'manager': mgr_email, 'detail': msg}), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/location', methods=['POST'])
def report_location():
    """Agent report: precise GPS fix -> device GPS columns + reverse geocode."""
    device_id = (request.headers.get('X-Device-Id') or '').strip()
    data = request.get_json() or {}
    lat, lon = data.get('latitude'), data.get('longitude')
    city, region, country = (reverse_geocode(lat, lon) if lat is not None and lon is not None else (None, None, None))
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('UPDATE devices SET "GpsLatitude"=%s, "GpsLongitude"=%s, "GpsAccuracyMeters"=%s, '
                    '"GpsUpdatedAt"=CURRENT_TIMESTAMP, '
                    '"GpsCity"=%s, "GpsCountry"=%s, '
                    '"LocationRegion"=COALESCE(%s,"LocationRegion") WHERE "DeviceId"=%s;',
                    (lat, lon, data.get('accuracyMeters'), city, country, region, device_id))
        _record_device_location_history(cur, device_id)
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'success': True}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/<device_id>/refresh-location', methods=['POST'])
def refresh_device_location(device_id):
    """Console action: re-run IP geolocation and GPS reverse-geocoding for a device."""
    key = _resolve_device_key(device_id) or device_id
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('SELECT "DeviceId", "PublicIPAddress", "GpsLatitude", "GpsLongitude" '
                    'FROM devices WHERE "DeviceId"=%s OR "Id"::text=%s LIMIT 1;', (key, str(device_id)))
        row = cur.fetchone()
        if not row:
            cur.close(); conn.close()
            return jsonify({'error': 'Device not found'}), 404
        dev_id, pub_ip, gps_lat, gps_lon = row

        if pub_ip:
            gcity, gregion, gcountry, glat, glon = ip_geolocate(pub_ip)
            if gcity or gcountry or glat is not None:
                cur.execute(
                    'UPDATE devices SET "LocationCity"=COALESCE(%s,"LocationCity"), '
                    '"LocationRegion"=COALESCE(%s,"LocationRegion"), '
                    '"LocationCountry"=COALESCE(%s,"LocationCountry"), '
                    '"Latitude"=COALESCE(%s,"Latitude"), '
                    '"Longitude"=COALESCE(%s,"Longitude"), '
                    '"LocationUpdatedAt"=CURRENT_TIMESTAMP WHERE "DeviceId"=%s;',
                    (gcity, gregion, gcountry, glat, glon, dev_id))

        if gps_lat is not None and gps_lon is not None:
            rcity, rregion, rcountry = reverse_geocode(gps_lat, gps_lon)
            if rcity or rcountry:
                cur.execute(
                    'UPDATE devices SET "GpsCity"=COALESCE(%s,"GpsCity"), '
                    '"GpsCountry"=COALESCE(%s,"GpsCountry"), '
                    '"LocationRegion"=COALESCE(%s,"LocationRegion") WHERE "DeviceId"=%s;',
                    (rcity, rcountry, rregion, dev_id))

        _record_device_location_history(cur, dev_id)
        conn.commit()
        cur.execute('SELECT "LocationCity","LocationRegion","LocationCountry","Latitude","Longitude",'
                    '"LocationUpdatedAt","GpsCity","GpsCountry","GpsLatitude","GpsLongitude",'
                    '"GpsAccuracyMeters","GpsUpdatedAt","PublicIPAddress" FROM devices WHERE "DeviceId"=%s;',
                    (dev_id,))
        u = cur.fetchone()
        cur.close(); conn.close()
        is_gps = u[8] is not None
        return jsonify({
            'locationSource': 'GPS' if is_gps else ('IP' if u[3] is not None else None),
            'city': u[6] or u[0],
            'region': u[1],
            'country': u[7] or u[2],
            'latitude': u[8] if is_gps else u[3],
            'longitude': u[9] if is_gps else u[4],
            'gpsAccuracyMeters': u[10],
            'locationUpdatedAt': to_iso(u[11] or u[5]),
            'publicIp': u[12],
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/commands/pending', methods=['GET'])
def get_pending_commands():
    """Agent poll: pending commands for the calling device; marked Dispatched."""
    import psycopg2.extras
    device_id = (request.headers.get('X-Device-Id') or '').strip()
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute("""
            SELECT c.id, c.type, c.target_app_name, c.target_app_version, c.target_is_store_app,
                   c.package_id, p.file_name AS package_file_name, p.silent_args
            FROM device_commands c LEFT JOIN installer_packages p ON c.package_id = p.id
            WHERE c.device_id=%s AND c.status='Pending' ORDER BY c.created_at;
        """, (device_id,))
        rows = cur.fetchall()
        ids = [r['id'] for r in rows]
        if ids:
            cur.execute('UPDATE device_commands SET status=%s, updated_at=CURRENT_TIMESTAMP WHERE id::text = ANY(%s);',
                        ('Dispatched', [str(i) for i in ids]))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify([{
            'id': str(r['id']), 'type': r['type'], 'targetAppName': r['target_app_name'],
            'targetAppVersion': r['target_app_version'], 'targetIsStoreApp': bool(r['target_is_store_app']),
            'packageId': str(r['package_id']) if r['package_id'] else None,
            'packageFileName': r['package_file_name'], 'silentArgs': r['silent_args']
        } for r in rows]), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/commands/<command_id>/result', methods=['POST'])
def report_command_result(command_id):
    """Agent report: outcome of a dispatched command."""
    data = request.get_json() or {}
    success = bool(data.get('success'))
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('UPDATE device_commands SET status=%s, result_code=%s, result_message=%s, '
                    "updated_at=CURRENT_TIMESTAMP WHERE id::text=%s AND status <> 'Cancelled';",
                    ('Succeeded' if success else 'Failed', data.get('resultCode'),
                     (data.get('message') or '')[:2000], str(command_id)))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'success': True}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/commands/<command_id>/status', methods=['GET'])
def get_command_status(command_id):
    """Agent poll: current status of a single command it is executing, so it can
    abort promptly when the console cancels it (device-auth passthrough)."""
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('SELECT status FROM device_commands WHERE id::text=%s;', (str(command_id),))
        row = cur.fetchone()
        cur.close()
        conn.close()
        if not row:
            return jsonify({'status': 'NotFound'}), 404
        return jsonify({'status': row[0]}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/commands/<command_id>/cancel', methods=['POST'])
def cancel_device_command(command_id):
    """Console: cancel a queued install/uninstall that has not finished yet.

    Only commands still in flight (Pending/Dispatched) can be cancelled. A
    Pending command is dropped before the agent ever polls it; a Dispatched one
    is marked Cancelled so it disappears from the queue, though the agent may
    already be mid-execution (best-effort)."""
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("UPDATE device_commands SET status='Cancelled', updated_at=CURRENT_TIMESTAMP "
                    "WHERE id::text=%s AND status IN ('Pending','Dispatched');", (str(command_id),))
        changed = cur.rowcount
        conn.commit()
        cur.close()
        conn.close()
        if changed == 0:
            return jsonify({'success': False, 'message': 'Command already finished or not found.'}), 409
        return jsonify({'success': True}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/installers', methods=['GET'])
def get_installer_info():
    """Super-admin: metadata for the current agent installer (no bytes)."""
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT to_regclass('public.app_installers');")
        if cur.fetchone()[0] is None:
            cur.close(); conn.close()
            return jsonify({'installer': None}), 200
        cur.execute('SELECT file_name, version, size_bytes, uploaded_at '
                    'FROM app_installers ORDER BY uploaded_at DESC LIMIT 1;')
        r = cur.fetchone()
        cur.close(); conn.close()
        if not r:
            return jsonify({'installer': None}), 200
        return jsonify({'installer': {
            'fileName': r[0], 'version': r[1], 'sizeBytes': r[2], 'uploadedAt': to_iso(r[3])
        }}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/installers', methods=['POST'])
def upload_installer():
    """Super-admin: upload a new agent installer (.exe). Replaces the current
    one so tenants always download the latest build. Streams through a temp
    file to minimize RAM on constrained hosts (e.g. Render 512MB)."""
    import gc
    import tempfile
    import psycopg2
    global _installer_meta_cache
    f = request.files.get('file')
    if not f:
        return jsonify({'message': 'A file is required.'}), 400
    filename = (f.filename or '').strip()
    if not filename.lower().endswith('.exe'):
        return jsonify({'message': 'The installer must be a .exe file.'}), 400
    version = (request.form.get('version') or '').strip() or None

    tmp_fd, tmp_path = tempfile.mkstemp(prefix='upload_installer_', suffix='.exe')
    os.close(tmp_fd)
    try:
        f.save(tmp_path)
        try:
            f.stream.close()
        except Exception:
            pass

        size_bytes = os.path.getsize(tmp_path)
        if size_bytes == 0:
            return jsonify({'message': 'The uploaded file is empty.'}), 400

        h = hashlib.sha256()
        with open(tmp_path, 'rb') as fp:
            while True:
                chunk = fp.read(1024 * 1024)
                if not chunk:
                    break
                h.update(chunk)
        sha256_hex = h.hexdigest()

        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('''CREATE TABLE IF NOT EXISTS app_installers (
          id serial PRIMARY KEY, file_name varchar(300), version varchar(50),
          content bytea, size_bytes integer, sha256 varchar(64),
          uploaded_at timestamptz DEFAULT CURRENT_TIMESTAMP);''')
        cur.execute('ALTER TABLE app_installers ADD COLUMN IF NOT EXISTS sha256 varchar(64);')
        # Upload in 4 MB chunks into a temp table so psycopg2 never builds a
        # 100+ MB hex query string in Python RAM (keeps Render < 512 MB).
        cur.execute('CREATE TEMP TABLE _inst_chunks (idx integer PRIMARY KEY, chunk bytea) ON COMMIT DROP;')
        CHUNK_SIZE = 4 * 1024 * 1024
        idx = 0
        with open(tmp_path, 'rb') as fp:
            while True:
                chunk = fp.read(CHUNK_SIZE)
                if not chunk:
                    break
                cur.execute('INSERT INTO _inst_chunks (idx, chunk) VALUES (%s, %s);',
                            (idx, psycopg2.Binary(chunk)))
                del chunk
                idx += 1

        cur.execute('DELETE FROM app_installers;')  # keep only the latest
        cur.execute(
            "INSERT INTO app_installers (file_name, version, content, size_bytes, sha256) "
            "SELECT %s, %s, string_agg(chunk, ''::bytea ORDER BY idx), %s, %s FROM _inst_chunks "
            "RETURNING uploaded_at;",
            ('TheLanceEMSSetup.exe', version, size_bytes, sha256_hex)
        )
        uploaded_at = cur.fetchone()[0]
        conn.commit()
        cur.close(); conn.close()

        # Keep the verified disk copy so downloads need zero DB blob reads
        cache_path = _installer_disk_path(f"{size_bytes}|{uploaded_at}")
        try:
            _cleanup_old_installer_files(keep_path=cache_path)
            os.replace(tmp_path, cache_path)
            tmp_path = None
        except Exception:
            pass

        _installer_meta_cache = {
            'key': f"{size_bytes}|{uploaded_at}",
            'name': 'TheLanceEMSSetup.exe',
            'version': version,
            'sha256': sha256_hex,
            'size_bytes': size_bytes,
            'checked_at': time.time(),
        }
        gc.collect()
        return jsonify({'success': True, 'fileName': 'TheLanceEMSSetup.exe',
                        'version': version, 'sizeBytes': size_bytes}), 201
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'message': str(e)}), 500
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass


@app.route('/api/packages/<package_id>/content', methods=['GET'])
def get_package_content(package_id):
    """Agent download: raw installer bytes for an Install/Update command."""
    from flask import send_file
    import io
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('SELECT file_name, content FROM installer_packages WHERE id::text=%s;', (str(package_id),))
        row = cur.fetchone()
        cur.close()
        conn.close()
        if not row or row[1] is None:
            return jsonify({'error': 'Package not found'}), 404
        return send_file(io.BytesIO(bytes(row[1])), as_attachment=True,
                         download_name=row[0] or 'package.bin', mimetype='application/octet-stream')
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/packages', methods=['GET'])
def list_packages():
    import psycopg2.extras
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute('SELECT id, file_name, display_name, silent_args, created_at FROM installer_packages ORDER BY created_at DESC;')
        rows = cur.fetchall()
        cur.close()
        conn.close()
        return jsonify([{'id': str(r['id']), 'fileName': r['file_name'], 'displayName': r['display_name'],
                         'silentArgs': r['silent_args'], 'createdAt': to_iso(r['created_at'])} for r in rows]), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/packages', methods=['POST'])
def upload_package():
    import hashlib
    import psycopg2
    f = request.files.get('file')
    if not f:
        return jsonify({'message': 'A file is required'}), 400
    content = f.read()
    display_name = (request.form.get('displayName') or f.filename or 'package').strip()
    silent_args = (request.form.get('silentArgs') or '').strip() or None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('INSERT INTO installer_packages (file_name, display_name, silent_args, sha256, content) '
                    'VALUES (%s,%s,%s,%s,%s) RETURNING id;',
                    (f.filename or 'package', display_name, silent_args,
                     hashlib.sha256(content).hexdigest(), psycopg2.Binary(content)))
        pid = cur.fetchone()[0]
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'id': str(pid), 'fileName': f.filename, 'displayName': display_name}), 201
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'message': str(e)}), 500


@app.route('/api/devices', methods=['GET'])
def get_devices():
    try:
        import psycopg2.extras
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        _ensure_screenshot_tables(cur)
        _ensure_app_users_columns(cur)
        sweep_stale_device_statuses(cur)
        conn.commit()
        cur.execute("""
            SELECT d.*,
                   u."Username" AS "ActivatedByName",
                   u."Email" AS "ActivatedByEmail",
                   u."EmployeeCode" AS "ActivatedByEmployeeCode",
                   COALESCE(d.screenshot_interval_minutes, u.screenshot_interval_minutes) AS "EffectiveScreenshotInterval",
                   m.has_battery AS "HasBattery",
                   m.agent_version AS "AgentVersion"
            FROM devices d
            LEFT JOIN app_users u ON u."Id"::text = d."ActivatedByUserId"
            LEFT JOIN device_metrics m ON m.device_id = d."DeviceId"
            ORDER BY d."Id" ASC;
        """)
        rows = cur.fetchall()
        cur.close()
        conn.close()

        devices = []
        for r in rows:
            devices.append({
                'id': str(r['Id']),
                'deviceId': r.get('DeviceId'),
                'deviceName': r.get('DeviceName'),
                'serialNumber': r.get('SerialNumber'),
                'manufacturer': r.get('Manufacturer'),
                'model': r.get('Model'),
                'hasBattery': r.get('HasBattery'),
                'agentVersion': r.get('AgentVersion'),
                'processor': r.get('Processor'),
                'ramSize': r.get('RamSize'),
                'storageSize': r.get('StorageSize'),
                'osVersion': r.get('OSVersion'),
                'osBuildNumber': r.get('OSBuildNumber'),
                'ipAddress': r.get('IPAddress'),
                'macAddress': r.get('MACAddress'),
                'username': r.get('Username'),
                'activatedByName': r.get('ActivatedByName') or r.get('Username'),
                'activatedByEmail': r.get('ActivatedByEmail'),
                'activatedByEmployeeCode': r.get('ActivatedByEmployeeCode'),
                'lastBootTime': to_iso(r.get('LastBootTime')),
                'createdDate': to_iso(r.get('CreatedDate')),
                'updatedDate': to_iso(r.get('UpdatedDate')),
                'lastSeen': to_iso(r.get('LastSeen')),
                'lastHeartbeatTime': to_iso(r.get('LastHeartbeatTime')),
                'usbBlockingEnabled': bool(r.get('UsbBlockingEnabled')),
                'usbBlockingUntil': to_iso(r.get('UsbBlockingUntil')),
                'storeGatingEnabled': bool(r.get('StoreGatingEnabled')),
                'requireLoginEachStartup': bool(r.get('RequireLoginEachStartup')),
                'screenshotIntervalMinutes': r.get('EffectiveScreenshotInterval'),
                'activatedAt': to_iso(r.get('ActivatedAt')),
                'activatedByUserId': r.get('ActivatedByUserId'),
                'suspendedAt': to_iso(r.get('SuspendedAt')),
                # Effective location: prefer a GPS fix, else IP.
                'locationSource': 'GPS' if r.get('GpsLatitude') is not None else ('IP' if r.get('Latitude') is not None else None),
                'latitude': r.get('GpsLatitude') if r.get('GpsLatitude') is not None else r.get('Latitude'),
                'longitude': r.get('GpsLongitude') if r.get('GpsLatitude') is not None else r.get('Longitude'),
                'locationCity': r.get('GpsCity') or r.get('LocationCity'),
                'locationCountry': r.get('GpsCountry') or r.get('LocationCountry'),
                'locationRegion': r.get('LocationRegion'),
                'locationUpdatedAt': to_iso(r.get('GpsUpdatedAt') or r.get('LocationUpdatedAt')),
                'publicIPAddress': r.get('PublicIPAddress'),
                'gpsAccuracyMeters': r.get('GpsAccuracyMeters'),
                'gpsCity': r.get('GpsCity'),
                'gpsCountry': r.get('GpsCountry'),
                'gpsLatitude': r.get('GpsLatitude'),
                'gpsLongitude': r.get('GpsLongitude'),
                'gpsUpdatedAt': to_iso(r.get('GpsUpdatedAt')),
                'defenderAntivirusEnabled': bool(r.get('DefenderAntivirusEnabled')),
                'defenderEngineVersion': r.get('DefenderEngineVersion'),
                'defenderLastFullScan': to_iso(r.get('DefenderLastFullScan')),
                'defenderLastQuickScan': to_iso(r.get('DefenderLastQuickScan')),
                'defenderRealtimeProtectionEnabled': bool(r.get('DefenderRealtimeProtectionEnabled')),
                'defenderSignatureAgeDays': r.get('DefenderSignatureAgeDays'),
                'defenderSignatureVersion': r.get('DefenderSignatureVersion'),
                'securityStatusUpdatedAt': to_iso(r.get('SecurityStatusUpdatedAt')),
                'status': compute_status(r.get('LastHeartbeatTime'), r.get('SuspendedAt'), r.get('LockedAt'))
            })
        return jsonify(devices), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/devices/<device_id>/metrics', methods=['GET'])
def get_device_metrics(device_id):
    import psycopg2.extras
    key = _resolve_device_key(device_id) or device_id
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        # Live status from heartbeat recency (online < 3 min, sleep if suspended).
        cur.execute('SELECT "LastHeartbeatTime","SuspendedAt","LockedAt" FROM devices WHERE "DeviceId"=%s OR "Id"::text=%s;', (key, str(device_id)))
        d = cur.fetchone()
        status = compute_status(d['LastHeartbeatTime'], d['SuspendedAt'], d['LockedAt']) if d else 'Offline'
        cur.execute('SELECT * FROM device_metrics WHERE device_id=%s;', (key,))
        m = cur.fetchone()
        cur.close()
        conn.close()
        if not m:
            return jsonify({'status': status}), 200
        return jsonify({
            'status': status,
            'collectedAt': to_iso(m['collected_at']),
            'cpuUsagePercent': m['cpu_percent'],
            'memoryUsedMb': m['mem_used_mb'],
            'memoryTotalMb': m['mem_total_mb'],
            'memoryUsagePercent': m['mem_percent'],
            'diskUsedGb': m['disk_used_gb'],
            'diskTotalGb': m['disk_total_gb'],
            'diskUsagePercent': m['disk_percent'],
            'uptimeSeconds': m['uptime_seconds'],
            'hasBattery': m['has_battery'],
            'batteryPercent': m['battery_percent'],
            'batteryCharging': m['battery_charging'],
            'agentVersion': m['agent_version'],
        }), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

def _resolve_device_key(id_or_device_id):
    """Map an internal device Id (what the console passes) or a DeviceId string
    to the DeviceId used as the key in installed_applications/app_usage_records."""
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('SELECT "DeviceId" FROM devices WHERE "Id"::text = %s OR "DeviceId" = %s LIMIT 1;',
                    (str(id_or_device_id), str(id_or_device_id)))
        row = cur.fetchone()
        cur.close()
        conn.close()
        return row[0] if row else None
    except Exception:
        return None


@app.route('/api/devices/installed-apps', methods=['POST'])
def report_installed_apps():
    """Agent report: replace this device's installed-application inventory."""
    device_id = (request.headers.get('X-Device-Id') or '').strip()
    if not device_id:
        return jsonify({'error': 'device id required'}), 400
    data = request.get_json() or {}
    apps = data.get('applications', []) or []
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        def cap(v, n):
            return v[:n] if isinstance(v, str) and len(v) > n else v
        cur.execute('DELETE FROM installed_applications WHERE device_id = %s;', (device_id,))
        for a in apps:
            name = (a.get('name') or '').strip()
            if not name:
                continue
            # Truncate every field to its column limit so one over-length value
            # (e.g. a Store app's long certificate-subject publisher) can't fail
            # the whole batch.
            cur.execute(
                'INSERT INTO installed_applications (device_id, name, version, publisher, executable_name, is_store_app) '
                'VALUES (%s, %s, %s, %s, %s, %s);',
                (device_id, cap(name, 300), cap(a.get('version') or None, 100),
                 cap(a.get('publisher') or None, 200), cap(a.get('executableName') or None, 260),
                 bool(a.get('isStoreApp'))))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'success': True, 'count': len(apps)}), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/<device_id>/installed-apps', methods=['GET'])
def get_device_installed_apps(device_id):
    key = _resolve_device_key(device_id) or device_id
    try:
        import psycopg2.extras
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute('SELECT id, name, version, publisher, executable_name, is_store_app '
                    'FROM installed_applications WHERE device_id = %s ORDER BY name;', (key,))
        rows = cur.fetchall()
        cur.close()
        conn.close()
        return jsonify([{
            'id': str(r['id']), 'name': r['name'], 'version': r['version'],
            'publisher': r['publisher'], 'executableName': r['executable_name'],
            'isStoreApp': r['is_store_app']
        } for r in rows]), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/app-usage', methods=['POST'])
def report_app_usage():
    """Agent report: add today's foreground-time deltas per application."""
    import datetime
    device_id = (request.headers.get('X-Device-Id') or '').strip()
    if not device_id:
        return jsonify({'error': 'device id required'}), 400
    data = request.get_json() or {}
    records = data.get('usageRecords', []) or []
    today = datetime.date.today()
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        for rec in records:
            name = (rec.get('applicationName') or '').strip()
            secs = int(rec.get('durationSeconds') or 0)
            if not name or secs <= 0 or 'lockapp' in name.lower():
                continue
            cur.execute(
                'INSERT INTO app_usage_records (device_id, application_name, usage_date, duration_seconds, last_updated) '
                'VALUES (%s, %s, %s, %s, CURRENT_TIMESTAMP) '
                'ON CONFLICT (device_id, application_name, usage_date) DO UPDATE SET '
                'duration_seconds = app_usage_records.duration_seconds + EXCLUDED.duration_seconds, '
                'last_updated = CURRENT_TIMESTAMP;',
                (device_id, name[:300], today, secs))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'success': True, 'count': len(records)}), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/<device_id>/app-usage', methods=['GET'])
def get_device_app_usage(device_id):
    import datetime
    key = _resolve_device_key(device_id) or device_id
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('SELECT application_name, duration_seconds FROM app_usage_records '
                    'WHERE device_id = %s AND usage_date = %s AND LOWER(application_name) NOT LIKE %s '
                    'ORDER BY duration_seconds DESC;',
                    (key, datetime.date.today(), '%lockapp%'))
        rows = cur.fetchall()
        cur.close()
        conn.close()
        return jsonify([{'applicationName': r[0], 'durationSeconds': r[1]} for r in rows]), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/devices/<device_id>/network-usage', methods=['GET'])
def get_device_network_usage(device_id):
    key = _resolve_device_key(device_id) or device_id
    days = int(request.args.get('days', 7))
    try:
        conn = get_db_connection(); cur = conn.cursor()
        cur.execute('SELECT usage_date, bytes_sent, bytes_received FROM network_usage_records '
                    'WHERE device_id=%s AND usage_date >= CURRENT_DATE - %s::int ORDER BY usage_date;', (key, days))
        rows = cur.fetchall(); cur.close(); conn.close()
        return jsonify([{'date': r[0].isoformat(), 'bytesSent': int(r[1] or 0), 'bytesReceived': int(r[2] or 0)} for r in rows]), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/<device_id>/work-time', methods=['GET'])
def get_device_work_time(device_id):
    key = _resolve_device_key(device_id) or device_id
    days = int(request.args.get('days', 7))
    try:
        conn = get_db_connection(); cur = conn.cursor()
        cur.execute('SELECT work_date, worked_seconds FROM work_session_records '
                    'WHERE device_id=%s AND work_date >= CURRENT_DATE - %s::int ORDER BY work_date;', (key, days))
        rows = cur.fetchall(); cur.close(); conn.close()
        return jsonify([{'date': r[0].isoformat(), 'workedSeconds': int(r[1] or 0)} for r in rows]), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


def _os_group(os_version):
    v = (os_version or '').lower()
    if 'windows' in v or 'microsoft' in v:
        return 'windows'
    if 'mac' in v or 'darwin' in v or 'os x' in v:
        return 'macos'
    if any(k in v for k in ('ubuntu', 'linux', 'debian', 'fedora', 'centos', 'red hat', 'redhat')):
        return 'linux'
    return 'other'


@app.route('/api/overview', methods=['GET'])
def get_overview():
    """Live aggregate data for the tenant dashboard overview: OS distribution,
    current per-device resource usage, recent activity, and security alerts."""
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        # --- OS distribution (grouped by OS version) ---
        cur.execute('SELECT COALESCE(NULLIF("OSVersion", \'\'), \'Unknown\') AS os, COUNT(*) '
                    'FROM devices GROUP BY os ORDER BY COUNT(*) DESC;')
        os_rows = cur.fetchall()
        os_total = sum(r[1] for r in os_rows) or 1
        os_distribution = [{
            'name': r[0], 'count': r[1],
            'percentage': round(r[1] * 100 / os_total),
            'group': _os_group(r[0]),
        } for r in os_rows]

        # --- Current per-device resource usage (latest snapshot) ---
        cur.execute('SELECT d."DeviceName", m.cpu_percent, m.mem_percent, m.disk_percent '
                    'FROM device_metrics m JOIN devices d ON d."DeviceId" = m.device_id '
                    'ORDER BY m.cpu_percent DESC NULLS LAST LIMIT 8;')
        performance = [{
            'label': r[0] or '—',
            'cpu': round(float(r[1])) if r[1] is not None else 0,
            'memory': round(float(r[2])) if r[2] is not None else 0,
            'disk': round(float(r[3])) if r[3] is not None else 0,
        } for r in cur.fetchall()]

        # --- Recent activity: install/uninstall commands + device registrations/activations ---
        activity = []
        cur.execute('SELECT c.type, c.target_app_name, c.status, c.created_at, d."DeviceName" '
                    'FROM device_commands c LEFT JOIN devices d ON d."DeviceId" = c.device_id '
                    'ORDER BY c.created_at DESC LIMIT 8;')
        for r in cur.fetchall():
            activity.append({'type': f'{r[0]} App', 'subject': r[1] or '—',
                             'actor': r[4] or '—', 'timestamp': to_iso(r[3]),
                             'status': r[2] or 'Pending', 'category': 'command'})
        cur.execute('SELECT "DeviceName", "CreatedDate", "ActivatedAt" FROM devices '
                    'ORDER BY "CreatedDate" DESC NULLS LAST LIMIT 5;')
        for r in cur.fetchall():
            if r[2]:
                activity.append({'type': 'Device Activation', 'subject': r[0] or '—',
                                 'actor': r[0] or '—', 'timestamp': to_iso(r[2]),
                                 'status': 'Activated', 'category': 'activation'})
            activity.append({'type': 'Device Registration', 'subject': r[0] or '—',
                             'actor': r[0] or '—', 'timestamp': to_iso(r[1]),
                             'status': 'Registered', 'category': 'registration'})
        activity = sorted([a for a in activity if a['timestamp']],
                          key=lambda a: a['timestamp'], reverse=True)[:8]

        # --- Security alerts (threats), if the table exists ---
        alerts = []
        cur.execute("SELECT to_regclass('public.device_threats');")
        if cur.fetchone()[0] is not None:
            cur.execute('SELECT t.id, t.name, t.severity, t.detected_at, t.remediated, d."DeviceName" '
                        'FROM device_threats t LEFT JOIN devices d ON d."DeviceId" = t.device_id '
                        'WHERE COALESCE(t.remediated, false) = false '
                        'ORDER BY t.detected_at DESC NULLS LAST LIMIT 8;')
            def _sev_label(s):
                try:
                    s = int(s)
                except (TypeError, ValueError):
                    return 'Medium'
                return 'Severe' if s >= 5 else 'High' if s == 4 else 'Medium' if s >= 2 else 'Low'
            for r in cur.fetchall():
                alerts.append({'id': str(r[0]), 'title': r[1] or 'Threat detected',
                               'severity': _sev_label(r[2]), 'detectedAt': to_iso(r[3]),
                               'device': r[5] or 'Unknown device', 'remediated': bool(r[4])})

        # --- Antivirus (Windows Defender) protection summary ---
        cur.execute('SELECT COUNT(*), '
                    'COUNT(*) FILTER (WHERE "DefenderRealtimeProtectionEnabled" IS TRUE '
                    '   AND "DefenderAntivirusEnabled" IS TRUE '
                    '   AND COALESCE("DefenderSignatureAgeDays", 999) <= 7) '
                    'FROM devices;')
        total_dev, protected_dev = cur.fetchone()
        total_dev = total_dev or 0
        protected_dev = protected_dev or 0
        threats_removed = 0
        active_threats = 0
        cur.execute("SELECT to_regclass('public.device_threats');")
        if cur.fetchone()[0] is not None:
            cur.execute('SELECT COUNT(*) FILTER (WHERE COALESCE(remediated, false) IS TRUE), '
                        'COUNT(*) FILTER (WHERE COALESCE(remediated, false) IS FALSE) '
                        'FROM device_threats;')
            threats_removed, active_threats = cur.fetchone()
        if total_dev == 0:
            av_status = 'No Devices'
        elif active_threats > 0:
            av_status = 'At Risk'
        elif protected_dev < total_dev:
            av_status = 'At Risk'
        else:
            av_status = 'Protected'
        antivirus = {
            'status': av_status,
            'totalDevices': total_dev,
            'protectedDevices': protected_dev,
            'threatsRemoved': threats_removed or 0,
            'activeThreats': active_threats or 0,
        }

        cur.close()
        conn.close()
        return jsonify({
            'osDistribution': os_distribution,
            'performance': performance,
            'activity': activity,
            'alerts': alerts,
            'antivirus': antivirus,
        }), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/<device_id>/session-events', methods=['GET'])
def get_device_session_events(device_id):
    """Login / sleep / wake history for a device (last 30 days), newest first."""
    key = _resolve_device_key(device_id) or device_id
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        sweep_stale_device_statuses(cur)
        conn.commit()
        cur.execute("SELECT to_regclass('public.device_session_events');")
        if cur.fetchone()[0] is None:
            cur.close(); conn.close()
            return jsonify([]), 200
        cur.execute("SELECT event_type, occurred_at, detail FROM device_session_events "
                    "WHERE device_id=%s AND occurred_at >= CURRENT_TIMESTAMP - INTERVAL '30 days' "
                    "ORDER BY occurred_at DESC LIMIT 200;", (key,))
        rows = cur.fetchall()
        cur.close(); conn.close()
        return jsonify([{'type': r[0], 'at': to_iso(r[1]), 'detail': r[2]} for r in rows]), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/users/<int:user_id>/session-events', methods=['GET'])
@app.route('/api/users/<int:user_id>/logs', methods=['GET'])
def get_user_session_events(user_id):
    """Activity and session logs for a specific user (last 30 days), newest first."""
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        sweep_stale_device_statuses(cur)
        conn.commit()
        cur.execute('SELECT "Id", "Username", "Email", "EmployeeCode", "DeviceId", "CreatedDate" FROM app_users WHERE "Id" = %s;', (user_id,))
        user_row = cur.fetchone()
        if not user_row:
            cur.close()
            conn.close()
            return jsonify({'error': 'User not found'}), 404

        username = user_row[1]
        device_id = user_row[4]
        created_date = user_row[5]

        if not device_id:
            cur.execute('SELECT "DeviceId" FROM devices WHERE "ActivatedByUserId"=%s LIMIT 1;', (str(user_id),))
            d_row = cur.fetchone()
            if d_row:
                device_id = d_row[0]

        events = []
        cur.execute("SELECT to_regclass('public.device_session_events');")
        if cur.fetchone()[0] is not None and device_id:
            dev_key = _resolve_device_key(device_id) or device_id
            cur.execute("SELECT event_type, occurred_at, detail FROM device_session_events "
                        "WHERE device_id=%s AND occurred_at >= CURRENT_TIMESTAMP - INTERVAL '30 days' "
                        "ORDER BY occurred_at DESC LIMIT 300;", (dev_key,))
            rows = cur.fetchall()
            for r in rows:
                events.append({'type': r[0], 'at': to_iso(r[1]), 'detail': r[2]})

        if created_date:
            events.append({
                'type': 'account_created',
                'at': to_iso(created_date),
                'detail': f'User account enrolled ({user_row[3] or username})'
            })

        cur.close()
        conn.close()
        return jsonify(events), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/api/reports/user-logs', methods=['GET'])
def get_all_user_logs_report():
    """Unified session & activity logs across all users/devices (default last 30 days)."""
    try:
        days = max(1, min(365, int(request.args.get('days', 30) or 30)))
        limit = max(1, min(5000, int(request.args.get('limit', 1000) or 1000)))
        start_date = request.args.get('start_date')
        end_date = request.args.get('end_date')
        conn = get_db_connection()
        cur = conn.cursor()
        sweep_stale_device_statuses(cur)
        conn.commit()
        cur.execute("SELECT to_regclass('public.device_session_events');")
        if cur.fetchone()[0] is None:
            cur.close()
            conn.close()
            return jsonify([]), 200

        if start_date and end_date:
            cur.execute("""
                SELECT e.id, e.device_id, e.event_type, e.detail, e.occurred_at,
                       d."DeviceName", d."Username" AS os_username,
                       u."Id" AS user_id, u."Username" AS user_name,
                       u."Email" AS user_email, u."EmployeeCode" AS emp_code
                FROM device_session_events e
                LEFT JOIN devices d ON d."DeviceId" = e.device_id
                LEFT JOIN LATERAL (
                    SELECT "Id", "Username", "Email", "EmployeeCode"
                    FROM app_users
                    WHERE "Id"::text = d."ActivatedByUserId" OR "DeviceId" = e.device_id
                    ORDER BY CASE WHEN "Id"::text = d."ActivatedByUserId" THEN 0 ELSE 1 END
                    LIMIT 1
                ) u ON true
                WHERE e.occurred_at >= %s::timestamp AND e.occurred_at < (%s::date + interval '1 day')
                ORDER BY e.occurred_at DESC, e.id DESC
                LIMIT %s;
            """, (start_date, end_date, limit))
        else:
            cur.execute("""
                SELECT e.id, e.device_id, e.event_type, e.detail, e.occurred_at,
                       d."DeviceName", d."Username" AS os_username,
                       u."Id" AS user_id, u."Username" AS user_name,
                       u."Email" AS user_email, u."EmployeeCode" AS emp_code
                FROM device_session_events e
                LEFT JOIN devices d ON d."DeviceId" = e.device_id
                LEFT JOIN LATERAL (
                    SELECT "Id", "Username", "Email", "EmployeeCode"
                    FROM app_users
                    WHERE "Id"::text = d."ActivatedByUserId" OR "DeviceId" = e.device_id
                    ORDER BY CASE WHEN "Id"::text = d."ActivatedByUserId" THEN 0 ELSE 1 END
                    LIMIT 1
                ) u ON true
                WHERE e.occurred_at >= CURRENT_TIMESTAMP - (%s || ' days')::interval
                ORDER BY e.occurred_at DESC, e.id DESC
                LIMIT %s;
            """, (str(days), limit))
        rows = cur.fetchall()
        cur.close()
        conn.close()
        return jsonify([
            {
                'id': r[0],
                'deviceId': r[1],
                'type': r[2],
                'detail': r[3],
                'at': to_iso(r[4]),
                'deviceName': r[5],
                'osUsername': r[6],
                'userId': r[7],
                'userName': r[8],
                'userEmail': r[9],
                'empCode': r[10],
            }
            for r in rows
        ]), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/api/reports/location-history', methods=['GET'])
def get_location_history_report():
    """Date-wise location history per device across a date range."""
    try:
        start_date = request.args.get('start_date')
        end_date = request.args.get('end_date')
        conn = get_db_connection()
        cur = conn.cursor()
        _ensure_location_history_table(cur)
        conn.commit()
        if start_date and end_date:
            cur.execute("""
                SELECT device_id, recorded_date::text, city, region, country, location_label, source, ip_address
                FROM device_location_history
                WHERE recorded_date >= %s::date AND recorded_date <= %s::date
                ORDER BY recorded_date ASC, device_id ASC;
            """, (start_date, end_date))
        else:
            cur.execute("""
                SELECT device_id, recorded_date::text, city, region, country, location_label, source, ip_address
                FROM device_location_history
                WHERE recorded_date >= CURRENT_DATE - INTERVAL '30 days'
                ORDER BY recorded_date ASC, device_id ASC;
            """)
        rows = cur.fetchall()
        cur.close()
        conn.close()
        return jsonify([
            {
                'deviceId': r[0],
                'date': r[1],
                'city': r[2],
                'region': r[3],
                'country': r[4],
                'locationLabel': r[5],
                'source': r[6],
                'ipAddress': r[7],
            }
            for r in rows
        ]), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/<device_id>/threats', methods=['GET'])
def get_device_threats(device_id):
    key = _resolve_device_key(device_id) or device_id
    try:
        conn = get_db_connection(); cur = conn.cursor()
        cur.execute('SELECT id, name, severity, detected_at, remediated, resource FROM device_threats '
                    'WHERE device_id=%s ORDER BY detected_at DESC NULLS LAST;', (key,))
        rows = cur.fetchall(); cur.close(); conn.close()
        return jsonify([{'id': str(r[0]), 'name': r[1], 'severity': r[2], 'detectedAt': to_iso(r[3]),
                         'remediated': bool(r[4]), 'resource': r[5]} for r in rows]), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/<device_id>/commands', methods=['GET'])
def get_device_commands(device_id):
    key = _resolve_device_key(device_id) or device_id
    try:
        conn = get_db_connection(); cur = conn.cursor()
        cur.execute('SELECT c.id, c.type, c.target_app_name, c.status, c.result_message, c.created_at, c.updated_at, '
                    'COALESCE(p.display_name, p.file_name) '
                    'FROM device_commands c LEFT JOIN installer_packages p ON c.package_id = p.id '
                    'WHERE c.device_id=%s ORDER BY c.created_at DESC LIMIT 50;', (key,))
        rows = cur.fetchall(); cur.close(); conn.close()
        return jsonify([{'id': str(r[0]), 'type': r[1], 'targetAppName': r[2], 'status': r[3],
                         'resultMessage': r[4], 'createdAt': to_iso(r[5]), 'updatedAt': to_iso(r[6]),
                         'packageName': r[7]} for r in rows]), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/<device_id>/commands', methods=['POST'])
def queue_install_command(device_id):
    key = _resolve_device_key(device_id) or device_id
    cmd_type = 'Update' if (request.args.get('type', '').lower() == 'update') else 'Install'
    data = request.json or {}
    package_id = data.get('packageId')
    if not package_id:
        return jsonify({'message': 'packageId is required'}), 400
    try:
        conn = get_db_connection(); cur = conn.cursor()
        cur.execute("INSERT INTO device_commands (device_id, type, package_id, status) VALUES (%s,%s,%s,'Pending') RETURNING id;",
                    (key, cmd_type, str(package_id)))
        cid = cur.fetchone()[0]; conn.commit(); cur.close(); conn.close()
        return jsonify({'id': str(cid), 'type': cmd_type, 'status': 'Pending'}), 202
    except Exception as e:
        return jsonify({'message': str(e)}), 500


@app.route('/api/devices/<device_id>/installed-apps/<app_id>/uninstall', methods=['POST'])
def queue_uninstall_command(device_id, app_id):
    key = _resolve_device_key(device_id) or device_id
    try:
        conn = get_db_connection(); cur = conn.cursor()
        cur.execute('SELECT name, version, is_store_app FROM installed_applications WHERE id::text=%s;', (str(app_id),))
        app = cur.fetchone()
        if not app:
            cur.close(); conn.close()
            return jsonify({'message': 'Application not found'}), 404
        cur.execute("INSERT INTO device_commands (device_id, type, target_app_name, target_app_version, target_is_store_app, status) "
                    "VALUES (%s,'Uninstall',%s,%s,%s,'Pending') RETURNING id;", (key, app[0], app[1], bool(app[2])))
        cid = cur.fetchone()[0]; conn.commit(); cur.close(); conn.close()
        return jsonify({'id': str(cid), 'type': 'Uninstall', 'status': 'Pending'}), 202
    except Exception as e:
        return jsonify({'message': str(e)}), 500


def normalize_domain(raw):
    """Reduce user input (a full URL, host with port, www. prefix, path, etc.)
    to a bare registrable hostname suitable for a hosts-file entry.
    e.g. 'https://www.YouTube.com/watch?v=1' -> 'youtube.com'. Returns '' if
    nothing host-like remains."""
    import re
    d = (raw or '').strip().lower()
    if not d:
        return ''
    d = re.sub(r'^[a-z][a-z0-9+.\-]*://', '', d)   # strip scheme
    d = d.split('/')[0].split('?')[0].split('#')[0]  # drop path/query/fragment
    if '@' in d:
        d = d.split('@')[-1]                         # drop userinfo
    d = d.split(':')[0]                              # drop port
    if d.startswith('www.'):
        d = d[4:]                                    # drop leading www.
    d = d.strip('.')
    # Reject anything that isn't a plausible hostname (must have a dot, valid chars).
    if '.' not in d or not re.match(r'^[a-z0-9.\-]+$', d):
        return ''
    return d


@app.route('/api/devices/<device_id>/blocked-websites', methods=['GET'])
def get_device_blocked_websites(device_id):
    key = _resolve_device_key(device_id) or device_id
    try:
        conn = get_db_connection(); cur = conn.cursor()
        cur.execute('SELECT id, domain FROM blocked_websites WHERE device_id=%s ORDER BY domain;', (key,))
        rows = cur.fetchall(); cur.close(); conn.close()
        return jsonify([{'id': str(r[0]), 'domain': r[1]} for r in rows]), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/<device_id>/blocked-websites', methods=['POST'])
def add_device_blocked_website(device_id):
    key = _resolve_device_key(device_id) or device_id
    data = request.json or {}
    domain = normalize_domain(data.get('domain'))
    if not domain:
        return jsonify({'message': 'Enter a valid website domain (e.g. youtube.com).'}), 400
    try:
        conn = get_db_connection(); cur = conn.cursor()
        cur.execute('INSERT INTO blocked_websites (device_id, domain) VALUES (%s,%s) '
                    'ON CONFLICT (device_id, domain) DO NOTHING RETURNING id;', (key, domain))
        row = cur.fetchone()
        if row is None:
            cur.execute('SELECT id FROM blocked_websites WHERE device_id=%s AND domain=%s;', (key, domain))
            row = cur.fetchone()
        conn.commit(); cur.close(); conn.close()
        return jsonify({'id': str(row[0]), 'domain': domain}), 201
    except Exception as e:
        return jsonify({'message': str(e)}), 500


@app.route('/api/devices/<device_id>/blocked-websites/<block_id>', methods=['DELETE'])
def remove_device_blocked_website(device_id, block_id):
    try:
        conn = get_db_connection(); cur = conn.cursor()
        cur.execute('DELETE FROM blocked_websites WHERE id::text=%s;', (str(block_id),))
        conn.commit(); cur.close(); conn.close()
        return jsonify({'success': True}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/<device_id>/usb-blocking', methods=['PUT'])
def update_device_usb_blocking(device_id):
    data = request.json or {}
    enabled = bool(data.get('enabled', False))
    duration = data.get('durationMinutes')
    try:
        conn = get_db_connection(); cur = conn.cursor()
        if enabled and duration:
            cur.execute('UPDATE devices SET "UsbBlockingEnabled"=%s, '
                        '"UsbBlockingUntil"=CURRENT_TIMESTAMP + make_interval(mins => %s) '
                        'WHERE "Id"::text=%s OR "DeviceId"=%s;', (enabled, int(duration), str(device_id), str(device_id)))
        else:
            cur.execute('UPDATE devices SET "UsbBlockingEnabled"=%s, "UsbBlockingUntil"=NULL '
                        'WHERE "Id"::text=%s OR "DeviceId"=%s;', (enabled, str(device_id), str(device_id)))
        conn.commit(); cur.close(); conn.close()
        return jsonify({'success': True, 'usbBlockingEnabled': enabled}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/<device_id>/login-policy', methods=['PUT'])
def update_device_login_policy(device_id):
    data = request.json or {}
    enabled = bool(data.get('enabled', False))
    try:
        conn = get_db_connection(); cur = conn.cursor()
        cur.execute('UPDATE devices SET "RequireLoginEachStartup"=%s WHERE "Id"::text=%s OR "DeviceId"=%s;',
                    (enabled, str(device_id), str(device_id)))
        conn.commit(); cur.close(); conn.close()
        return jsonify({'success': True, 'requireLoginEachStartup': enabled}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/<device_id>/store-gating', methods=['PUT'])
def update_device_store_gating(device_id):
    data = request.json or {}
    enabled = bool(data.get('enabled', False))
    try:
        conn = get_db_connection(); cur = conn.cursor()
        cur.execute('UPDATE devices SET "StoreGatingEnabled"=%s WHERE "Id"::text=%s OR "DeviceId"=%s;',
                    (enabled, str(device_id), str(device_id)))
        conn.commit(); cur.close(); conn.close()
        return jsonify({'success': True, 'storeGatingEnabled': enabled}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ── APP USERS API ENDPOINTS (NEON DB) ──
@app.route('/api/app-users', methods=['GET'])
@app.route('/api/users', methods=['GET'])
def get_app_users():
    try:
        import psycopg2.extras
        import json as _json
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        _ensure_app_users_columns(cur)
        cur.execute("""
            SELECT u.*, d."DeviceName", d."Model", d."IPAddress",
                   m."Username" AS "ManagerName"
            FROM app_users u
            LEFT JOIN devices d ON u."DeviceId" = d."DeviceId"
            LEFT JOIN app_users m ON m."Id" = u."manager_user_id"
            ORDER BY u."Id" ASC;
        """)
        rows = cur.fetchall()
        cur.close()
        conn.close()

        users = []
        for r in rows:
            rules_raw = r.get('rules')
            if isinstance(rules_raw, str):
                try:
                    rules_val = _json.loads(rules_raw)
                except Exception:
                    rules_val = []
            elif isinstance(rules_raw, list):
                rules_val = rules_raw
            else:
                rules_val = []

            users.append({
                'id': r['Id'],
                'email': r['Email'],
                'employeeCode': r['EmployeeCode'],
                'username': r['Username'],
                'createdDate': r['CreatedDate'].isoformat() if r['CreatedDate'] else None,
                'deviceId': r['DeviceId'],
                'deviceName': r['DeviceName'],
                'deviceModel': r['Model'],
                'deviceIp': r['IPAddress'],
                'userType': r.get('user_type') or 'Device User',
                'role': r.get('role') or 'Super Admin',
                'rules': rules_val,
                'managerUserId': r.get('manager_user_id'),
                'managerName': r.get('ManagerName'),
                'screenshotIntervalMinutes': r.get('screenshot_interval_minutes'),
            })
        return jsonify(users), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

def _tenant_user_limit(cur):
    """Maximum dashboard users allowed for the current tenant. This is the
    tenant's max_users, set by the super admin (software owner). Resolved from
    the logged-in tenant admin, falling back to the single tenant on the
    deployment. Returns None if no tenant/limit is configured."""
    payload = verify_token(
        request.headers.get('Authorization') or request.headers.get('X-Auth-Token') or '')
    email = (payload or {}).get('email')
    if email:
        cur.execute("SELECT max_users FROM tenants "
                    "WHERE LOWER(admin_mail) = LOWER(%s) OR LOWER(tenant_mail) = LOWER(%s) LIMIT 1;",
                    (email, email))
        row = cur.fetchone()
        if row and row[0] is not None:
            return int(row[0])
    cur.execute("SELECT max_users FROM tenants ORDER BY id LIMIT 1;")
    row = cur.fetchone()
    return int(row[0]) if row and row[0] is not None else None


@app.route('/api/user-limit', methods=['GET'])
def get_user_limit():
    """Dashboard-user quota for the current tenant: {limit, count}."""
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        limit = _tenant_user_limit(cur)
        cur.execute('SELECT COUNT(*) FROM app_users;')
        count = cur.fetchone()[0]
        cur.close()
        conn.close()
        return jsonify({'limit': limit, 'count': count}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


def _current_tenant_id(cur):
    """Resolve the acting tenant's id from the logged-in admin, falling back to
    the single tenant on the deployment."""
    payload = verify_token(
        request.headers.get('Authorization') or request.headers.get('X-Auth-Token') or '')
    email = (payload or {}).get('email')
    if email:
        cur.execute("SELECT id FROM tenants "
                    "WHERE LOWER(admin_mail) = LOWER(%s) OR LOWER(tenant_mail) = LOWER(%s) LIMIT 1;",
                    (email, email))
        row = cur.fetchone()
        if row:
            return row[0]
    cur.execute("SELECT id FROM tenants ORDER BY id LIMIT 1;")
    row = cur.fetchone()
    return row[0] if row else None


@app.route('/api/tenant/settings', methods=['GET'])
def get_tenant_settings():
    """Tenant-admin settings: the inactivity auto-lock and manager-alert times.
    Mail delivery is configured server-side (SMTP_* env), not here."""
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        tid = _current_tenant_id(cur)
        lock_min, alert_min = _tenant_inactivity(cur, tid)
        cur.close()
        conn.close()
        return jsonify({'inactivityLockMinutes': lock_min,
                        'inactivityAlertMinutes': alert_min}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/tenant/settings', methods=['PUT'])
def update_tenant_settings():
    """Tenant admin sets the inactivity auto-lock time and the manager-alert
    delay (minutes)."""
    try:
        data = request.json or {}
        conn = get_db_connection()
        cur = conn.cursor()
        tid = _current_tenant_id(cur)
        if tid is None:
            cur.close(); conn.close()
            return jsonify({'error': 'No tenant configured'}), 400
        lock_min = max(1, min(240, int(data.get('inactivityLockMinutes', 5) or 5)))
        alert_min = max(1, min(1440, int(data.get('inactivityAlertMinutes', 10) or 10)))
        cur.execute('UPDATE tenants SET inactivity_lock_minutes=%s, '
                    'inactivity_alert_minutes=%s, updated_at=CURRENT_TIMESTAMP WHERE id=%s;',
                    (lock_min, alert_min, tid))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'success': True, 'inactivityLockMinutes': lock_min,
                        'inactivityAlertMinutes': alert_min}), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/api/app-users', methods=['POST'])
@app.route('/api/users', methods=['POST'])
def create_app_user():
    try:
        data = request.json or {}
        email = data.get('email', '').strip()
        emp_code = data.get('employeeCode', '').strip()
        username = data.get('username', '').strip()
        password = data.get('password', '').strip()
        device_id = data.get('deviceId', '').strip()
        user_type = (data.get('userType') or data.get('type') or 'Device User').strip() or 'Device User'
        manager_user_id = data.get('managerUserId') or None
        role = (data.get('role') or 'Super Admin').strip()
        rules = data.get('rules') or []
        import json as _json
        rules_json = _json.dumps(rules) if isinstance(rules, (list, dict)) else '[]'

        if not email or not username:
            return jsonify({'error': 'Email and username are required'}), 400

        conn = get_db_connection()
        cur = conn.cursor()
        _ensure_app_users_columns(cur)

        # Enforce the tenant's dashboard-user cap (set by the super admin).
        limit = _tenant_user_limit(cur)
        if limit is not None:
            cur.execute('SELECT COUNT(*) FROM app_users;')
            if cur.fetchone()[0] >= limit:
                cur.close()
                conn.close()
                return jsonify({
                    'error': f'Dashboard user limit reached. Your plan allows up to {limit} '
                             f'user{"s" if limit != 1 else ""}. Contact the software owner to increase it.',
                    'code': 'USER_LIMIT_REACHED', 'limit': limit
                }), 403

        cur.execute("""
            INSERT INTO app_users ("Email", "EmployeeCode", "Username", "PasswordHash", "DeviceId", "user_type", "manager_user_id", "role", "rules")
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING "Id", "CreatedDate";
        """, (email, emp_code, username, password, device_id or None, user_type, manager_user_id, role, rules_json))
        new_row = cur.fetchone()
        conn.commit()
        cur.close()
        conn.close()

        return jsonify({
            'id': new_row[0],
            'email': email,
            'employeeCode': emp_code,
            'username': username,
            'createdDate': new_row[1].isoformat() if new_row[1] else None,
            'deviceId': device_id,
            'userType': user_type,
            'role': role,
            'rules': rules,
            'managerUserId': manager_user_id
        }), 201
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/app-users/<int:user_id>', methods=['PUT'])
@app.route('/api/users/<int:user_id>', methods=['PUT'])
def update_app_user(user_id):
    try:
        data = request.json or {}
        email = data.get('email', '').strip()
        emp_code = data.get('employeeCode', '').strip()
        username = data.get('username', '').strip()
        password = data.get('password', '').strip()
        user_type = (data.get('userType') or data.get('type') or 'Device User').strip() or 'Device User'
        manager_user_id = data.get('managerUserId') or None
        role = (data.get('role') or 'Super Admin').strip()
        rules = data.get('rules') or []
        import json as _json
        rules_json = _json.dumps(rules) if isinstance(rules, (list, dict)) else '[]'

        conn = get_db_connection()
        cur = conn.cursor()
        _ensure_app_users_columns(cur)
        if password:
            cur.execute("""
                UPDATE app_users
                SET "Email" = %s, "EmployeeCode" = %s, "Username" = %s, "PasswordHash" = %s,
                    "user_type" = %s, "manager_user_id" = %s, "role" = %s, "rules" = %s
                WHERE "Id" = %s;
            """, (email, emp_code, username, password, user_type, manager_user_id, role, rules_json, user_id))
        else:
            cur.execute("""
                UPDATE app_users
                SET "Email" = %s, "EmployeeCode" = %s, "Username" = %s,
                    "user_type" = %s, "manager_user_id" = %s, "role" = %s, "rules" = %s
                WHERE "Id" = %s;
            """, (email, emp_code, username, user_type, manager_user_id, role, rules_json, user_id))
        conn.commit()
        cur.close()
        conn.close()

        return jsonify({'id': user_id, 'email': email, 'employeeCode': emp_code,
                        'username': username, 'userType': user_type,
                        'role': role, 'rules': rules,
                        'managerUserId': manager_user_id}), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/app-users/<int:user_id>', methods=['DELETE'])
@app.route('/api/users/<int:user_id>', methods=['DELETE'])
def delete_app_user(user_id):
    """Delete a dashboard/device user. Any device this user activated (or is
    linked to) is removed along with it, so an orphaned endpoint doesn't linger
    in the console."""
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        # Collect the devices connected to this user: the one linked on the user
        # row, plus any device this user activated.
        cur.execute('SELECT "DeviceId" FROM app_users WHERE "Id" = %s;', (user_id,))
        row = cur.fetchone()
        device_ids = set()
        if row and row[0]:
            device_ids.add(row[0])
        cur.execute('SELECT "DeviceId" FROM devices WHERE "ActivatedByUserId" = %s;', (str(user_id),))
        for d in cur.fetchall():
            if d[0]:
                device_ids.add(d[0])

        removed_devices = 0
        for did in device_ids:
            removed_devices += _purge_device(cur, did)

        cur.execute('DELETE FROM app_users WHERE "Id" = %s;', (user_id,))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'success': True, 'id': user_id, 'removedDevices': removed_devices}), 200
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

# ── LICENSE KEY & PRODUCT DOWNLOAD API ENDPOINTS ──
@app.route('/api/verify-license-download', methods=['POST'])
def verify_license_download():
    try:
        data = request.get_json() or {}
        license_key = data.get('licenseKey', '').strip()

        if not license_key:
            return jsonify({'success': False, 'error': 'License key is required'}), 400

        # Check against database tenants
        tenant_match = None
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute("""
                SELECT id, tenant_name, product_name, status, expiry_date 
                FROM tenants 
                WHERE LOWER(license_key) = LOWER(%s);
            """, (license_key,))
            tenant_match = cur.fetchone()
            cur.close()
            conn.close()
        except Exception as db_err:
            print(f"License DB query error (falling back to key check): {db_err}")

        # Standard accepted demo keys for quick validation/testing
        valid_demo_keys = ['LANCE-EMS-2026-KEY', 'LANCE-DEMO-9988', 'DEMO-LICENSE-KEY', 'LANCE-2026-PRO', 'LANCE-ENTERPRISE-KEY']
        is_key_valid = bool(tenant_match) or (license_key.upper() in valid_demo_keys) or (license_key.upper().startswith('LANCE-') and len(license_key) >= 10)

        if is_key_valid:
            tenant_info = {
                'tenantName': tenant_match[1] if tenant_match else 'Nexus Global Systems',
                'productName': tenant_match[2] if tenant_match else 'Endpoint Management System',
                'status': tenant_match[3] if tenant_match else 'Active',
                'expiryDate': tenant_match[4] if tenant_match else '2026-12-31',
                'downloadUrl': '/api/download-file',
                'fileName': 'The_Lance_EMS_Setup_v2.4.zip'
            }
            return jsonify({
                'success': True,
                'message': 'License key verified successfully!',
                'tenant': tenant_info
            }), 200
        else:
            return jsonify({
                'success': False,
                'error': 'Invalid or expired license key. Please check your key and try again.'
            }), 400
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'error': f'Server error: {str(e)}'}), 500

_installer_meta_cache = {'checked_at': 0.0, 'key': None, 'name': None, 'version': None, 'sha256': None, 'size_bytes': None}


def _installer_disk_path(key):
    import tempfile
    safe = hashlib.sha256((key or 'default').encode('utf-8')).hexdigest()[:16]
    return os.path.join(tempfile.gettempdir(), f"thelance_installer_{safe}.exe")


def _cleanup_old_installer_files(keep_path=None):
    import glob, tempfile
    pattern = os.path.join(tempfile.gettempdir(), 'thelance_installer_*.exe')
    for p in glob.glob(pattern):
        if keep_path and os.path.abspath(p) == os.path.abspath(keep_path):
            continue
        try:
            os.remove(p)
        except Exception:
            pass


def get_latest_installer_metadata(cur):
    """Lightweight metadata lookup for heartbeat auto-update checks.
    Never loads the 53 MB installer binary into Python memory."""
    global _installer_meta_cache
    now = time.time()
    if now - _installer_meta_cache.get('checked_at', 0.0) < 15:
        if _installer_meta_cache.get('version'):
            return {
                'version': _installer_meta_cache['version'],
                'downloadUrl': '/api/installers/latest/download',
                'sha256': _installer_meta_cache.get('sha256'),
            }
        return {}

    try:
        cur.execute("SELECT to_regclass('public.app_installers');")
        if cur.fetchone()[0] is None:
            _installer_meta_cache = {'checked_at': now, 'key': None, 'name': None, 'version': None, 'sha256': None, 'size_bytes': None}
            return {}
        cur.execute('ALTER TABLE app_installers ADD COLUMN IF NOT EXISTS sha256 varchar(64);')
        cur.execute('SELECT id, file_name, version, size_bytes, uploaded_at, sha256 '
                    'FROM app_installers ORDER BY uploaded_at DESC LIMIT 1;')
        meta = cur.fetchone()
        if not meta or not meta[2]:
            _installer_meta_cache = {'checked_at': now, 'key': None, 'name': None, 'version': None, 'sha256': None, 'size_bytes': None}
            return {}

        digest = meta[5]
        if not digest:
            # Compute SHA-256 server-side inside PostgreSQL (transfers 64 bytes instead of 53 MB)
            cur.execute('SELECT encode(sha256(content), \'hex\') FROM app_installers WHERE id=%s;', (meta[0],))
            srow = cur.fetchone()
            digest = srow[0] if srow else None
            if digest:
                cur.execute('UPDATE app_installers SET sha256=%s WHERE id=%s;', (digest, meta[0]))

        key = f"{meta[3]}|{meta[4]}"
        _installer_meta_cache = {
            'checked_at': now,
            'key': key,
            'name': meta[1] or 'TheLanceEMSSetup.exe',
            'version': meta[2],
            'sha256': digest,
            'size_bytes': meta[3],
        }
        return {
            'version': meta[2],
            'downloadUrl': '/api/installers/latest/download',
            'sha256': digest,
        }
    except Exception as e:
        print(f"Installer metadata lookup failed: {e}")
    return {}


@app.route('/api/installers/latest/download', methods=['GET'])
def download_latest_installer_for_agent():
    """Agent auto-update endpoint: streams the latest installer .exe from disk."""
    from flask import send_file
    name, exe_path = get_installer_path()
    if not exe_path:
        return jsonify({'error': 'No installer available'}), 404
    return send_file(exe_path, as_attachment=True, download_name=name or 'TheLanceEMSSetup.exe')


def get_installer_path():
    """Returns (filename, file_path) for the agent installer without caching 53 MB
    blobs permanently in Python RAM. Uses Neon DB (app_installers) materialized to
    /tmp disk, falling back to local dev build output."""
    import gc
    global _installer_meta_cache
    # 1) Database (production) materialized to /tmp.
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT to_regclass('public.app_installers');")
        if cur.fetchone()[0] is not None:
            cur.execute('SELECT id, file_name, size_bytes, uploaded_at, version '
                        'FROM app_installers ORDER BY uploaded_at DESC LIMIT 1;')
            meta = cur.fetchone()
            if meta:
                inst_id, name, size_bytes, uploaded_at, version = meta
                name = name or 'TheLanceEMSSetup.exe'
                key = f"{size_bytes}|{uploaded_at}"
                disk_path = _installer_disk_path(key)
                if os.path.isfile(disk_path) and os.path.getsize(disk_path) == size_bytes:
                    cur.close(); conn.close()
                    return (name, disk_path)

                # Stream out in 4 MB chunks via PostgreSQL substring() so Python RAM stays tiny
                import threading
                _cleanup_old_installer_files(keep_path=disk_path)
                tmp_write = f"{disk_path}.{threading.get_ident()}.tmp"
                CHUNK_SIZE = 4 * 1024 * 1024
                offset = 1  # PostgreSQL substring(bytea from ... for ...) is 1-based
                with open(tmp_write, 'wb') as fp:
                    while True:
                        cur.execute('SELECT substring(content from %s for %s) FROM app_installers WHERE id=%s;',
                                    (offset, CHUNK_SIZE, inst_id))
                        row = cur.fetchone()
                        if not row or not row[0]:
                            break
                        chunk_bytes = bytes(row[0])
                        if not chunk_bytes:
                            break
                        fp.write(chunk_bytes)
                        offset += len(chunk_bytes)
                        del row, chunk_bytes
                cur.close(); conn.close()
                if os.path.isfile(tmp_write) and os.path.getsize(tmp_write) > 0:
                    os.replace(tmp_write, disk_path)
                    gc.collect()
                    return (name, disk_path)
                try:
                    os.remove(tmp_write)
                except Exception:
                    pass
                return (None, None)
        cur.close(); conn.close()
    except Exception as e:
        print(f"Installer DB lookup failed: {e}")

    # 2) Local filesystem (dev convenience).
    import glob
    here = os.path.dirname(__file__)
    candidates = glob.glob(os.path.join(here, 'artifacts', '*.exe'))
    build_output = os.path.abspath(os.path.join(here, '..', 'EMS', 'installer', 'output'))
    candidates += glob.glob(os.path.join(build_output, 'TheLanceEMSSetup-*.exe'))
    candidates += glob.glob(os.path.join(build_output, 'EMSAgentSetup-*.exe'))
    candidates = [c for c in candidates if os.path.isfile(c)]
    if candidates:
        path = max(candidates, key=os.path.getmtime)
        return ('TheLanceEMSSetup.exe', path)
    return (None, None)


@app.route('/api/download-file', methods=['GET'])
def download_product_file():
    """
    Streams a zip of the latest agent installer bundled with the tenant's
    license key (license.key), so the client can install on many devices from
    one download.

    License resolution:
      * ?licenseKey=... explicitly (validated against tenants), or
      * the logged-in tenant admin's session token -> tenant by admin/tenant
        e-mail (so the dashboard Download button needs no key input).
    """
    try:
        import re
        import tempfile
        import zipfile
        from flask import Response, stream_with_context

        license_key = (request.args.get('licenseKey') or '').strip()
        tenant_name = None

        if license_key:
            # Explicit key: validate it (accept LANCE- demo keys for testing).
            try:
                conn = get_db_connection()
                cur = conn.cursor()
                cur.execute("SELECT tenant_name FROM tenants WHERE LOWER(license_key) = LOWER(%s);", (license_key,))
                row = cur.fetchone()
                cur.close()
                conn.close()
                if row:
                    tenant_name = row[0]
            except Exception as db_err:
                print(f"Download license check error: {db_err}")

            demo_ok = license_key.upper().startswith('LANCE-') and len(license_key) >= 10
            if not tenant_name and not demo_ok:
                return jsonify({'error': 'Invalid or unknown license key.'}), 403
        else:
            # No key supplied: resolve the tenant from the logged-in admin.
            payload = verify_token(
                request.headers.get('Authorization') or request.headers.get('X-Auth-Token') or '')
            email = (payload or {}).get('email')
            if not email:
                return jsonify({'error': 'Sign in to download the installer.'}), 401

            try:
                conn = get_db_connection()
                cur = conn.cursor()
                cur.execute(
                    "SELECT tenant_name, license_key FROM tenants "
                    "WHERE LOWER(admin_mail) = LOWER(%s) OR LOWER(tenant_mail) = LOWER(%s) LIMIT 1;",
                    (email, email))
                row = cur.fetchone()
                cur.close()
                conn.close()
                if row:
                    tenant_name, license_key = row[0], (row[1] or '')
            except Exception as db_err:
                print(f"Download tenant resolve error: {db_err}")

            if not license_key:
                return jsonify({
                    'error': 'No license is linked to your account. Contact your administrator.'
                }), 403

        installer_name, installer_path = get_installer_path()
        if not installer_path:
            return jsonify({
                'error': 'The installer is not available yet. Please contact your administrator.'
            }), 503

        readme = (
            "The Lance Endpoint - Installation\n"
            "=================================\n\n"
            "1. Keep TheLanceEMSSetup.exe and license.key together in this folder.\n"
            "2. Run TheLanceEMSSetup.exe as Administrator on each device.\n"
            "3. The installer applies your license key automatically.\n"
            "4. When the activation window opens, sign in with your employee\n"
            "   code and password.\n\n"
            f"Tenant: {tenant_name or 'N/A'}\n"
            f"License key: {license_key}\n"
        )

        # Build the ZIP in a temp file on disk so we never hold 53+ MB in RAM
        zip_fd, zip_path = tempfile.mkstemp(prefix='thelance_bundle_', suffix='.zip')
        os.close(zip_fd)
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_STORED) as zf:
            zf.write(installer_path, 'TheLanceEMSSetup.exe')
            zf.writestr('license.key', license_key + '\n', compress_type=zipfile.ZIP_DEFLATED)
            zf.writestr('README.txt', readme, compress_type=zipfile.ZIP_DEFLATED)

        zip_size = os.path.getsize(zip_path)
        slug = re.sub(r'[^A-Za-z0-9]+', '-', (tenant_name or 'TheLance')).strip('-') or 'TheLance'

        def generate():
            try:
                with open(zip_path, 'rb') as fp:
                    while True:
                        chunk = fp.read(256 * 1024)
                        if not chunk:
                            break
                        yield chunk
            finally:
                try:
                    os.remove(zip_path)
                except Exception:
                    pass

        return Response(
            stream_with_context(generate()),
            mimetype='application/zip',
            headers={
                'Content-Disposition': f'attachment; filename="{slug}-TheLanceEndpoint.zip"',
                'Content-Length': str(zip_size),
            },
        )
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

# ── SCREENSHOT API ENDPOINTS ──────────────────────────────────────────────────

@app.route('/api/devices/screenshot', methods=['POST'])
def upload_screenshot():
    """Agent uploads a periodic screenshot (medium quality JPEG, base64-encoded).
    Auth: X-Device-Token (device auth passthrough) + X-Device-Id header.
    Body JSON: { imageB64: str, width: int, height: int, fileSize: int }
    """
    import datetime
    device_id = (request.headers.get('X-Device-Id') or '').strip()
    if not device_id:
        return jsonify({'error': 'Missing X-Device-Id header'}), 400
    data = request.get_json() or {}
    image_b64 = data.get('imageB64', '')
    if not image_b64:
        return jsonify({'error': 'Missing imageB64'}), 400
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        _ensure_screenshot_tables(cur)
        _cleanup_old_screenshots(cur)
        cur.execute("""
            INSERT INTO device_screenshots (device_id, image_b64, file_size, img_width, img_height)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id, captured_at;
        """, (device_id, image_b64,
              data.get('fileSize'), data.get('width'), data.get('height')))
        row = cur.fetchone()
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'success': True, 'id': str(row[0]),
                        'capturedAt': row[1].isoformat()}), 200
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/screenshot-config', methods=['GET'])
def get_screenshot_config():
    """Agent polls its screenshot interval.
    Auth: X-Device-Token + X-Device-Id.
    Returns: { intervalMinutes: int|null }  (null = disabled)
    """
    device_id = (request.headers.get('X-Device-Id') or '').strip()
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        _ensure_screenshot_tables(cur)
        _ensure_app_users_columns(cur)
        if not _is_tenant_module_enabled(cur, 'Screenshots', default=True):
            cur.close()
            conn.close()
            return jsonify({'intervalMinutes': None}), 200
        cur.execute("""
            SELECT COALESCE(d.screenshot_interval_minutes, u.screenshot_interval_minutes)
            FROM devices d
            LEFT JOIN app_users u ON u."DeviceId" = d."DeviceId" OR u."Id"::text = d."ActivatedByUserId"
            WHERE d."DeviceId" = %s
            LIMIT 1;
        """, (device_id,))
        row = cur.fetchone()
        if not row:
            cur.execute("""
                SELECT screenshot_interval_minutes
                FROM app_users
                WHERE "DeviceId" = %s
                LIMIT 1;
            """, (device_id,))
            row = cur.fetchone()
        cur.close()
        conn.close()
        interval = row[0] if row else None
        return jsonify({'intervalMinutes': interval}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/<device_id>/screenshot-config', methods=['PUT'])
def update_device_screenshot_config(device_id):
    """Admin: set or disable the screenshot interval (minutes) for a device and sync its linked user."""
    data = request.get_json() or {}
    interval = data.get('intervalMinutes')
    if interval is not None:
        try:
            interval = int(interval)
            if interval < 1 or interval > 1440:
                return jsonify({'error': 'intervalMinutes must be 1–1440'}), 400
        except (ValueError, TypeError):
            return jsonify({'error': 'intervalMinutes must be an integer'}), 400
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        _ensure_screenshot_tables(cur)
        _ensure_app_users_columns(cur)
        cur.execute("""
            UPDATE devices
            SET screenshot_interval_minutes = %s
            WHERE "Id"::text = %s OR "DeviceId" = %s
            RETURNING "DeviceId", "ActivatedByUserId";
        """, (interval, str(device_id), str(device_id)))
        updated_devices = cur.fetchall()
        for dev_key, activated_uid in updated_devices:
            if dev_key and activated_uid:
                cur.execute('UPDATE app_users SET screenshot_interval_minutes = %s WHERE "DeviceId" = %s OR "Id"::text = %s;',
                            (interval, dev_key, str(activated_uid)))
            elif dev_key:
                cur.execute('UPDATE app_users SET screenshot_interval_minutes = %s WHERE "DeviceId" = %s;',
                            (interval, dev_key))
            elif activated_uid:
                cur.execute('UPDATE app_users SET screenshot_interval_minutes = %s WHERE "Id"::text = %s;',
                            (interval, str(activated_uid)))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'success': True, 'screenshotIntervalMinutes': interval}), 200
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/<device_id>/screenshots', methods=['GET'])
def get_device_screenshots(device_id):
    """Admin: list screenshots for a device (paginated, metadata only — no image data)."""
    import psycopg2.extras
    key = _resolve_device_key(device_id) or device_id
    try:
        page  = max(1, int(request.args.get('page', 1)))
        limit = min(500, max(1, int(request.args.get('limit', 200))))
        offset = (page - 1) * limit
        conn = get_db_connection()
        cur  = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        _ensure_screenshot_tables(cur)
        _cleanup_old_screenshots(cur)
        conn.commit()
        cur.execute("""
            SELECT id, device_id, captured_at, file_size, img_width, img_height
            FROM device_screenshots
            WHERE device_id = %s
            ORDER BY captured_at DESC
            LIMIT %s OFFSET %s;
        """, (key, limit, offset))
        rows = cur.fetchall()
        cur.execute("SELECT COUNT(*) FROM device_screenshots WHERE device_id = %s;", (key,))
        total = cur.fetchone()['count']
        cur.close()
        conn.close()
        return jsonify({
            'total': total,
            'page': page,
            'limit': limit,
            'screenshots': [{
                'id': str(r['id']),
                'deviceId': r['device_id'],
                'capturedAt': r['captured_at'].isoformat(),
                'fileSize': r['file_size'],
                'width': r['img_width'],
                'height': r['img_height'],
            } for r in rows]
        }), 200
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/api/devices/screenshots/<int:screenshot_id>/image', methods=['GET'])
def get_screenshot_image(screenshot_id):
    """Admin: fetch a single screenshot's base64 image data."""
    try:
        conn = get_db_connection()
        cur  = conn.cursor()
        cur.execute("SELECT image_b64, img_width, img_height, captured_at FROM device_screenshots WHERE id = %s;",
                    (screenshot_id,))
        row = cur.fetchone()
        cur.close()
        conn.close()
        if not row:
            return jsonify({'error': 'Not found'}), 404
        return jsonify({
            'id': screenshot_id,
            'imageB64': row[0],
            'width': row[1],
            'height': row[2],
            'capturedAt': row[3].isoformat()
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/users/<int:user_id>/screenshot-interval', methods=['PUT'])
def set_screenshot_interval(user_id):
    """Admin: set or disable the screenshot interval (minutes) for a user.
    Body JSON: { intervalMinutes: int|null }  (null disables screenshots)
    """
    data = request.get_json() or {}
    interval = data.get('intervalMinutes')
    if interval is not None:
        try:
            interval = int(interval)
            if interval < 1 or interval > 1440:
                return jsonify({'error': 'intervalMinutes must be 1–1440'}), 400
        except (ValueError, TypeError):
            return jsonify({'error': 'intervalMinutes must be an integer'}), 400
    try:
        conn = get_db_connection()
        cur  = conn.cursor()
        _ensure_screenshot_tables(cur)
        _ensure_app_users_columns(cur)
        cur.execute("""
            UPDATE app_users
            SET screenshot_interval_minutes = %s
            WHERE "Id" = %s
            RETURNING "DeviceId";
        """, (interval, user_id))
        u_row = cur.fetchone()
        linked_dev_id = u_row[0] if u_row else None
        if linked_dev_id:
            cur.execute('UPDATE devices SET screenshot_interval_minutes = %s WHERE "DeviceId" = %s OR "ActivatedByUserId" = %s;',
                        (interval, linked_dev_id, str(user_id)))
        else:
            cur.execute('UPDATE devices SET screenshot_interval_minutes = %s WHERE "ActivatedByUserId" = %s;',
                        (interval, str(user_id)))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'success': True, 'userId': user_id,
                        'intervalMinutes': interval}), 200
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({'error': str(e)}), 500


# Serve React Frontend SPA / Fallback Route
@app.route('/', defaults={'path': ''})
@app.route('/<path:path>')

def serve_frontend(path):
    if path != "" and app.static_folder and os.path.exists(os.path.join(app.static_folder, path)):
        return send_from_directory(app.static_folder, path)
    if app.static_folder and os.path.exists(os.path.join(app.static_folder, 'index.html')):
        return send_from_directory(app.static_folder, 'index.html')
    return jsonify({
        "status": "online",
        "message": "The Lance API Server is running smoothly",
        "health": "/api/health",
        "products": "/api/products"
    }), 200

def _start_status_monitor():
    import threading
    def _loop():
        time.sleep(15)
        while True:
            sweep_stale_device_statuses(force=True)
            time.sleep(60)
    t = threading.Thread(target=_loop, daemon=True, name='device-status-monitor')
    t.start()

_start_status_monitor()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=True)

