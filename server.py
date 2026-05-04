"""
LapkiVet — Flask + SQLite backend
Запуск: python3 server.py
Сайт:    http://localhost:5000
Админка: http://localhost:5000/admin
Пароль:  admin123
"""

import sqlite3, os, re, time
from collections import defaultdict, deque
from flask import Flask, request, jsonify, send_from_directory, g

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH  = os.path.join(BASE_DIR, 'db', 'lapkivet.db')
# Prefer ./public when present, otherwise serve files from project root.
DEFAULT_PUB_DIR = os.path.join(BASE_DIR, 'public')
PUB_DIR = DEFAULT_PUB_DIR if os.path.isdir(DEFAULT_PUB_DIR) else BASE_DIR

app = Flask(__name__, static_folder=PUB_DIR, static_url_path='')

ADMIN_TOKEN = 'lapkivet_admin_2024'
REQUEST_WINDOW_SECONDS = 15
REQUEST_LIMIT_PER_WINDOW = 5
APPOINTMENT_DUP_WINDOW_SECONDS = 30
IP_HITS = defaultdict(deque)

# ── DB connection ─────────────────────────────────────────────────────────────

def get_db():
    db = getattr(g, '_db', None)
    if db is None:
        db = g._db = sqlite3.connect(DB_PATH)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
    return db

@app.teardown_appcontext
def close_db(_): 
    db = getattr(g, '_db', None)
    if db: db.close()

# ── Init DB ───────────────────────────────────────────────────────────────────

def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    c = con.cursor()

    c.executescript("""
    CREATE TABLE IF NOT EXISTS services (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        name       TEXT NOT NULL,
        price_from INTEGER NOT NULL DEFAULT 0,
        category   TEXT NOT NULL DEFAULT '',
        icon       TEXT NOT NULL DEFAULT '🩺',
        active     INTEGER NOT NULL DEFAULT 1,
        created_at TEXT    NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS promotions (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        title       TEXT NOT NULL,
        tag         TEXT NOT NULL DEFAULT '',
        discount    TEXT NOT NULL DEFAULT '',
        description TEXT NOT NULL DEFAULT '',
        active      INTEGER NOT NULL DEFAULT 1,
        created_at  TEXT    NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS appointments (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        name       TEXT NOT NULL,
        phone      TEXT NOT NULL,
        service    TEXT NOT NULL,
        date       TEXT NOT NULL,
        agree      INTEGER NOT NULL DEFAULT 0,
        status     TEXT    NOT NULL DEFAULT 'new',
        created_at TEXT    NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS gallery (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        url        TEXT NOT NULL,
        alt        TEXT NOT NULL DEFAULT '',
        sort_order INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS contacts (
        id    INTEGER PRIMARY KEY AUTOINCREMENT,
        key   TEXT UNIQUE NOT NULL,
        value TEXT NOT NULL DEFAULT ''
    );
    """)

    if c.execute("SELECT COUNT(*) FROM services").fetchone()[0] == 0:
        c.executemany("INSERT INTO services (name,price_from,category,icon) VALUES (?,?,?,?)", [
            ('Паспорт. Чипирование.',            1000, 'Документы',   '🪪'),
            ('Вакцинация',                        1500, 'Профилактика','💉'),
            ('Консультации специалистов',          1680, 'Приём',       '🩺'),
            ('УЗИ-диагностика. МРТ. Рентген.',     1400, 'Диагностика', '🔬'),
            ('Анализы',                             500, 'Лаборатория', '🧪'),
            ('Хирургия. Кастрация/стерилизация.',  5000, 'Хирургия',   '✂️'),
        ])

    if c.execute("SELECT COUNT(*) FROM promotions").fetchone()[0] == 0:
        c.executemany("INSERT INTO promotions (title,tag,discount,description) VALUES (?,?,?,?)", [
            ('Первый приём 1 680 руб. вместо 2 400 руб.',
             '«Знакомство с клиникой»','−30%','Скидка для новых клиентов'),
            ('Скидка на все услуги клиники',
             '«для пенсионеров»','−15%','При предъявлении пенсионного удостоверения'),
            ('УЗИ сердца в подарок перед операцией под наркозом',
             '«подготовка к наркозу»','−2 200 руб.','При записи на операцию под наркозом'),
        ])

    if c.execute("SELECT COUNT(*) FROM gallery").fetchone()[0] == 0:
        c.executemany("INSERT INTO gallery (url,alt,sort_order) VALUES (?,?,?)", [
            ('https://images.unsplash.com/photo-1548199973-03cce0bbc87b?w=800&q=80','Собака',0),
            ('https://images.unsplash.com/photo-1574158622682-e40e69881006?w=800&q=80','Кот',1),
            ('https://images.unsplash.com/photo-1587300003388-59208cc962cb?w=800&q=80','Ретривер',2),
            ('https://images.unsplash.com/photo-1601758228041-f3b2795255f1?w=800&q=80','Котёнок',3),
        ])

    if c.execute("SELECT COUNT(*) FROM contacts").fetchone()[0] == 0:
        c.executemany("INSERT INTO contacts (key,value) VALUES (?,?)", [
            ('phone',   '+7 (988) 988-88-88'),
            ('email',   'info@lapkivet.ru'),
            ('address', 'г. Санкт-Петербург, пр. Науки 17к2'),
            ('metro',   'м. Академическая'),
            ('hours',   'Круглосуточно'),
            ('whatsapp','https://wa.me/79889888888'),
            ('telegram','https://t.me/lapkivet'),
        ])

    con.commit()
    con.close()

# ── Helpers ───────────────────────────────────────────────────────────────────

def rows(q, *a): return [dict(r) for r in get_db().execute(q, a).fetchall()]
def ok(data=None, **kw): 
    r = {'ok': True}
    if data is not None: r['data'] = data
    r.update(kw)
    return jsonify(r)
def fail(msg, code=400): return jsonify({'ok': False, 'error': msg}), code
def auth(): return request.headers.get('X-Admin-Token','') == ADMIN_TOKEN

def client_ip():
    xfwd = request.headers.get('X-Forwarded-For', '')
    if xfwd:
        return xfwd.split(',')[0].strip()
    return request.remote_addr or 'unknown'

def check_rate_limit(ip):
    now = time.time()
    dq = IP_HITS[ip]
    while dq and now - dq[0] > REQUEST_WINDOW_SECONDS:
        dq.popleft()
    if len(dq) >= REQUEST_LIMIT_PER_WINDOW:
        return False
    dq.append(now)
    return True

def normalize_phone(phone):
    return re.sub(r'\D+', '', phone or '')

def is_duplicate_booking(db, name, phone, service, date):
    rr = db.execute(
        """
        SELECT 1
        FROM appointments
        WHERE name = ?
          AND phone = ?
          AND service = ?
          AND date = ?
          AND created_at >= datetime('now', ?)
        LIMIT 1
        """,
        (name, phone, service, date, f'-{APPOINTMENT_DUP_WINDOW_SECONDS} seconds')
    ).fetchone()
    return rr is not None

# ── Public API ────────────────────────────────────────────────────────────────

@app.route('/api/services')
def pub_services():
    return ok(rows("SELECT * FROM services WHERE active=1 ORDER BY id"))

@app.route('/api/promotions')
def pub_promos():
    return ok(rows("SELECT * FROM promotions WHERE active=1 ORDER BY id"))

@app.route('/api/gallery')
def pub_gallery():
    return ok(rows("SELECT * FROM gallery ORDER BY sort_order,id"))

@app.route('/api/contacts')
def pub_contacts():
    db = get_db()
    rr = db.execute("SELECT key,value FROM contacts").fetchall()
    return ok({r['key']: r['value'] for r in rr})

@app.route('/api/appointments', methods=['POST'])
def pub_book():
    d = request.get_json(silent=True) or {}
    name    = (d.get('name')    or '').strip()
    phone   = (d.get('phone')   or '').strip()
    service = (d.get('service') or '').strip()
    date    = (d.get('date')    or '').strip()
    agree   = 1 if d.get('agree') else 0
    if not all([name, phone, service, date]): return fail('Заполните все поля')
    if not agree: return fail('Необходимо согласие на обработку данных')
    if len(normalize_phone(phone)) < 10: return fail('Введите корректный номер телефона')

    ip = client_ip()
    if not check_rate_limit(ip):
        return fail('Слишком много запросов. Повторите через 15 секунд', 429)

    db = get_db()
    if is_duplicate_booking(db, name, phone, service, date):
        return fail('Похожая заявка уже отправлена. Подождите немного', 429)

    db.execute("INSERT INTO appointments (name,phone,service,date,agree) VALUES (?,?,?,?,?)",
               (name, phone, service, date, agree))
    db.commit()
    return ok(msg='Заявка принята!')

# ── Admin login ───────────────────────────────────────────────────────────────

@app.route('/api/admin/login', methods=['POST'])
def admin_login():
    d = request.get_json(silent=True) or {}
    if d.get('password') == 'admin123':
        return ok(token=ADMIN_TOKEN)
    return fail('Неверный пароль', 401)

# ── Admin: appointments ───────────────────────────────────────────────────────

@app.route('/api/admin/appointments')
def adm_appts():
    if not auth(): return fail('Unauthorized', 401)
    return ok(rows("SELECT * FROM appointments ORDER BY created_at DESC"))

@app.route('/api/admin/appointments/<int:i>', methods=['PATCH'])
def adm_appt_upd(i):
    if not auth(): return fail('Unauthorized', 401)
    d = request.get_json(silent=True) or {}
    db = get_db()
    db.execute("UPDATE appointments SET status=? WHERE id=?", (d.get('status','new'), i))
    db.commit(); return ok()

@app.route('/api/admin/appointments/<int:i>', methods=['DELETE'])
def adm_appt_del(i):
    if not auth(): return fail('Unauthorized', 401)
    db = get_db()
    db.execute("DELETE FROM appointments WHERE id=?", (i,))
    db.commit(); return ok()

# ── Admin: services ───────────────────────────────────────────────────────────

@app.route('/api/admin/services')
def adm_services():
    if not auth(): return fail('Unauthorized', 401)
    return ok(rows("SELECT * FROM services ORDER BY id"))

@app.route('/api/admin/services', methods=['POST'])
def adm_svc_add():
    if not auth(): return fail('Unauthorized', 401)
    d = request.get_json(silent=True) or {}
    db = get_db()
    db.execute("INSERT INTO services (name,price_from,category,icon) VALUES (?,?,?,?)",
               (d.get('name',''), d.get('price_from',0), d.get('category',''), d.get('icon','🩺')))
    db.commit(); return ok()

@app.route('/api/admin/services/<int:i>', methods=['PATCH'])
def adm_svc_upd(i):
    if not auth(): return fail('Unauthorized', 401)
    d = request.get_json(silent=True) or {}
    db = get_db()
    db.execute("UPDATE services SET name=?,price_from=?,category=?,icon=?,active=? WHERE id=?",
               (d.get('name',''), d.get('price_from',0), d.get('category',''),
                d.get('icon','🩺'), d.get('active',1), i))
    db.commit(); return ok()

@app.route('/api/admin/services/<int:i>', methods=['DELETE'])
def adm_svc_del(i):
    if not auth(): return fail('Unauthorized', 401)
    db = get_db()
    db.execute("DELETE FROM services WHERE id=?", (i,))
    db.commit(); return ok()

# ── Admin: promotions ─────────────────────────────────────────────────────────

@app.route('/api/admin/promotions')
def adm_promos():
    if not auth(): return fail('Unauthorized', 401)
    return ok(rows("SELECT * FROM promotions ORDER BY id"))

@app.route('/api/admin/promotions', methods=['POST'])
def adm_promo_add():
    if not auth(): return fail('Unauthorized', 401)
    d = request.get_json(silent=True) or {}
    db = get_db()
    db.execute("INSERT INTO promotions (title,tag,discount,description) VALUES (?,?,?,?)",
               (d.get('title',''), d.get('tag',''), d.get('discount',''), d.get('description','')))
    db.commit(); return ok()

@app.route('/api/admin/promotions/<int:i>', methods=['PATCH'])
def adm_promo_upd(i):
    if not auth(): return fail('Unauthorized', 401)
    d = request.get_json(silent=True) or {}
    db = get_db()
    db.execute("UPDATE promotions SET title=?,tag=?,discount=?,description=?,active=? WHERE id=?",
               (d.get('title',''), d.get('tag',''), d.get('discount',''),
                d.get('description',''), d.get('active',1), i))
    db.commit(); return ok()

@app.route('/api/admin/promotions/<int:i>', methods=['DELETE'])
def adm_promo_del(i):
    if not auth(): return fail('Unauthorized', 401)
    db = get_db()
    db.execute("DELETE FROM promotions WHERE id=?", (i,))
    db.commit(); return ok()

# ── Admin: gallery ────────────────────────────────────────────────────────────

@app.route('/api/admin/gallery')
def adm_gallery():
    if not auth(): return fail('Unauthorized', 401)
    return ok(rows("SELECT * FROM gallery ORDER BY sort_order,id"))

@app.route('/api/admin/gallery', methods=['POST'])
def adm_gal_add():
    if not auth(): return fail('Unauthorized', 401)
    d = request.get_json(silent=True) or {}
    db = get_db()
    db.execute("INSERT INTO gallery (url,alt,sort_order) VALUES (?,?,?)",
               (d.get('url',''), d.get('alt',''), d.get('sort_order',0)))
    db.commit(); return ok()

@app.route('/api/admin/gallery/<int:i>', methods=['DELETE'])
def adm_gal_del(i):
    if not auth(): return fail('Unauthorized', 401)
    db = get_db()
    db.execute("DELETE FROM gallery WHERE id=?", (i,))
    db.commit(); return ok()

# ── Admin: contacts ───────────────────────────────────────────────────────────

@app.route('/api/admin/contacts', methods=['GET'])
def adm_contacts_get():
    if not auth(): return fail('Unauthorized', 401)
    return ok(rows("SELECT key,value FROM contacts"))

@app.route('/api/admin/contacts', methods=['POST'])
def adm_contacts_set():
    if not auth(): return fail('Unauthorized', 401)
    d = request.get_json(silent=True) or {}
    db = get_db()
    for k, v in d.items():
        db.execute("INSERT INTO contacts (key,value) VALUES (?,?) "
                   "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, v))
    db.commit(); return ok()

# ── Admin: stats ──────────────────────────────────────────────────────────────

@app.route('/api/admin/stats')
def adm_stats():
    if not auth(): return fail('Unauthorized', 401)
    db = get_db()
    return ok(dict(
        total    = db.execute("SELECT COUNT(*) FROM appointments").fetchone()[0],
        new      = db.execute("SELECT COUNT(*) FROM appointments WHERE status='new'").fetchone()[0],
        done     = db.execute("SELECT COUNT(*) FROM appointments WHERE status='done'").fetchone()[0],
        services = db.execute("SELECT COUNT(*) FROM services WHERE active=1").fetchone()[0],
        promos   = db.execute("SELECT COUNT(*) FROM promotions WHERE active=1").fetchone()[0],
    ))

# ── Pages ─────────────────────────────────────────────────────────────────────

@app.route('/')
def page_index(): return send_from_directory(PUB_DIR, 'index.html')

@app.route('/admin')
def page_admin(): return send_from_directory(PUB_DIR, 'admin.html')

# ── Run ───────────────────────────────────────────────────────────────────────

if __name__ == '__main__':
    init_db()
    print("\n" + "="*52)
    print("  🐾  LapkiVet сервер запущен!")
    print("  Сайт:    http://localhost:5000")
    print("  Админка: http://localhost:5000/admin")
    print("  Пароль:  admin123")
    print("="*52 + "\n")
    app.run(debug=True, port=5000)
