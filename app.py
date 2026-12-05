# -*- coding: utf-8 -*-
"""DOCUSING - gestor de documentos y firmas electrónicas.

MVP de referencia inspirado en flujos de firma electrónica. Requiere despliegue
seguro (HTTPS, base de datos/almacenamiento gestionados y proveedor de identidad)
antes de usarlo con documentos reales de trabajadores.
"""
import os, re, io, json, uuid, hmac, hashlib, secrets, sqlite3, smtplib, mimetypes
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from functools import wraps
from pathlib import Path
from html import escape as html_escape

from flask import Flask, request, redirect, url_for, session, flash, send_file, abort, render_template_string
from werkzeug.utils import secure_filename
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.middleware.proxy_fix import ProxyFix
import fitz  # PyMuPDF

APP_DIR = Path(__file__).resolve().parent

def env_value(primary, legacy=None, default=None):
    value = os.environ.get(primary)
    if value is None and legacy:
        value = os.environ.get(legacy)
    return value if value is not None else default

DEMO_MODE = env_value('DOCUSING_DEMO_MODE', 'AORIX_DEMO_MODE', '0') == '1'
DATA_DIR = Path(env_value('DOCUSING_DATA_DIR', 'AORIX_SIGN_DATA', '/tmp/Docusing_Demo_Data' if os.environ.get('RENDER') else APP_DIR / 'Docusing_Data')).resolve()
UPLOAD_DIR = DATA_DIR / 'documentos'
SIGNED_DIR = DATA_DIR / 'firmados'
TEMPLATE_DIR = DATA_DIR / 'plantillas'
for folder in (DATA_DIR, UPLOAD_DIR, SIGNED_DIR, TEMPLATE_DIR): folder.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / 'gestion_documental_rrhh.db'
MAX_MB = int(os.environ.get('MAX_UPLOAD_MB', '25'))
ALLOWED = {'.pdf'}
APP_SECRET = env_value('DOCUSING_SECRET_KEY', 'AORIX_SECRET_KEY') or os.environ.get('SECRET_KEY') or secrets.token_hex(32)
ADMIN_USER = env_value('DOCUSING_ADMIN_USER', 'AORIX_ADMIN_USER', 'admin')
ADMIN_PASSWORD = env_value('DOCUSING_ADMIN_PASSWORD', 'AORIX_ADMIN_PASSWORD') or ('admin123' if DEMO_MODE else secrets.token_urlsafe(18))
PUBLIC_BASE_URL = (env_value('DOCUSING_PUBLIC_URL', 'AORIX_PUBLIC_URL', '') or '').rstrip('/')

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
app.secret_key = APP_SECRET
app.config['MAX_CONTENT_LENGTH'] = MAX_MB * 1024 * 1024
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = (env_value('DOCUSING_HTTPS', 'AORIX_HTTPS', '0') == '1' or bool(os.environ.get('RENDER')))


def public_base_url():
    """Use configured URL, or infer HTTPS host from Render's proxied request."""
    return PUBLIC_BASE_URL or request.url_root.rstrip('/')

CSS = r'''
:root{--green-950:#123b29;--green-900:#174b34;--green-800:#1d6040;--green-700:#26754b;--green-600:#328658;--green-100:#e6f2e9;--green-50:#f3f8f4;--ink:#20342a;--muted:#718078;--line:#dce7df;--surface:#fff;--canvas:#f5f8f5;--red:#b83c35;--amber:#9a6a12;--shadow:0 8px 24px rgba(24,67,44,.07);--radius:14px}
*{box-sizing:border-box}html{min-height:100%;background:var(--canvas)}body{margin:0;background:var(--canvas);color:var(--ink);font:15px/1.5 Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",Arial,sans-serif}a{color:var(--green-700);text-decoration:none}a:hover{color:var(--green-950)}
.topbar{height:76px;background:#fff;border-bottom:1px solid var(--line);display:flex;align-items:center;justify-content:space-between;padding:0 28px;gap:18px;position:sticky;top:0;z-index:30}.brand{display:flex;align-items:center;gap:12px;color:var(--green-950);font-size:20px;font-weight:850;letter-spacing:.3px;line-height:1.1}.brand:hover{color:var(--green-950)}.brand small{display:block;font-size:10px;letter-spacing:1.35px;color:#738178;font-weight:750;margin-top:6px}.brand-mark{width:42px;height:42px;border-radius:12px;background:var(--green-800);display:grid;place-items:center;color:#fff;box-shadow:0 4px 12px #1d60402a}.brand-mark svg{width:25px;height:25px}.header-actions{display:flex;align-items:center;gap:14px;color:#607067;font-size:13px}.header-actions a{font-weight:750;color:var(--green-800)}.header-actions .logout{color:var(--green-800)}
.app-layout{display:flex;min-height:calc(100vh - 76px)}.sidebar{width:252px;flex:0 0 252px;background:#fff;border-right:1px solid var(--line);padding:22px 14px;display:flex;flex-direction:column;gap:5px}.sidebar-label{font-size:10px;letter-spacing:1.4px;font-weight:850;color:#98a59d;padding:7px 12px 10px}.sidebar a{display:flex;align-items:center;gap:12px;padding:11px 12px;border-radius:10px;color:#526158;font-weight:650;font-size:13px;transition:.15s ease}.sidebar a:hover{background:var(--green-50);color:var(--green-800)}.sidebar a.active{background:var(--green-100);color:var(--green-900);font-weight:800}.sidebar a svg{width:18px;height:18px;stroke:currentColor;fill:none;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;flex:none}.sidebar-sep{height:1px;background:var(--line);margin:10px 8px}.sidebar-foot{margin-top:auto;padding:12px;color:#91a097;font-size:11px}.workspace{min-width:0;flex:1;padding:28px clamp(16px,3vw,42px) 50px}main{max-width:1480px;margin:0 auto;padding:0}.public-main{max-width:100%;padding:0 18px}
.welcome{font-size:26px;line-height:1.2;font-weight:820;letter-spacing:-.5px;margin:4px 0 20px;color:var(--green-950)}.cards{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px;margin:18px 0 22px}.card,.panel{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:19px;box-shadow:var(--shadow)}.card{color:#65736a;font-size:13px;font-weight:700}.metric{font-size:32px;font-weight:850;line-height:1.1;margin-top:9px;color:var(--green-900)}.panel{margin:18px 0}.panel h2{margin:0 0 16px;font-size:18px;color:var(--green-950);letter-spacing:-.2px}.muted{color:var(--muted)}.toolbar,.actions{display:flex;gap:9px;flex-wrap:wrap;align-items:center}.toolbar{margin-bottom:16px}
input,select,textarea{width:100%;padding:12px 13px;border:1px solid #ccd9d0;border-radius:9px;font:inherit;color:var(--ink);background:#fff;margin:6px 0 14px;min-height:44px;outline:none;transition:border .15s,box-shadow .15s}input:focus,select:focus,textarea:focus{border-color:var(--green-600);box-shadow:0 0 0 3px #3286581c}input[type=file]{padding:9px;background:#fbfdfb}input[type=checkbox],input[type=radio]{width:auto;min-height:0;margin-right:7px}label{display:block;font-weight:750;font-size:12px;color:#405248;letter-spacing:.1px}textarea{min-height:100px;resize:vertical}.grid2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}.btn{border:1px solid var(--line);border-radius:9px;background:#fff;color:var(--green-900);padding:10px 15px;text-decoration:none;font-weight:750;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:42px;font:inherit;font-size:13px}.btn:hover{background:var(--green-50);color:var(--green-950);border-color:#b9d0c0}.btn.primary,.btn.green{background:var(--green-800);border-color:var(--green-800);color:#fff}.btn.primary:hover,.btn.green:hover{background:var(--green-950);color:#fff}.btn.red{background:#fff6f5;border-color:#f1d5d2;color:var(--red)}
table{width:100%;border-collapse:separate;border-spacing:0;background:white;border:1px solid var(--line);border-radius:11px;overflow:hidden}th,td{text-align:left;padding:13px 12px;border-bottom:1px solid #eaf0eb;font-size:13px;vertical-align:middle}th{background:#f4f8f4;color:#516158;font-size:11px;text-transform:uppercase;letter-spacing:.55px;font-weight:850}tr:last-child td{border-bottom:0}tbody tr:hover{background:#fbfdfb}.pill{display:inline-flex;align-items:center;border-radius:30px;padding:5px 10px;background:#edf2ee;color:#526158;font-size:10px;font-weight:850;letter-spacing:.25px}.pill.done{background:#e3f3e8;color:#17633c}.pill.pending{background:#fff4dc;color:#8a620d}.pill.rejected{background:#fdebea;color:#a3312c}
.flash{padding:13px 15px;border-radius:10px;background:#e8f5eb;color:#1b6840;border:1px solid #cfe7d5;margin:12px 0}.error{background:#fff0ef;color:#a52f29;border-color:#f1d2cf}.footer{padding:26px;text-align:center;color:#89968e;font-size:11px}.signbox{max-width:850px;margin:28px auto;padding:26px;background:white;border:1px solid var(--line);border-radius:18px;box-shadow:var(--shadow)}.signature{border:2px dashed #9bb9a4;border-radius:10px;width:100%;height:180px;touch-action:none;background:#fff}.small{font-size:12px}.danger{color:#a12d27}.notice{background:#fff9e9;border:1px solid #f1e2b8;border-left:4px solid #d5a32e;padding:13px 15px;border-radius:8px;margin:14px 0}.notice.small{font-size:12px}
.demo-banner{background:#fff5d9;color:#71520d;border-bottom:1px solid #f0dfac;padding:10px 22px;font-weight:750;font-size:12px;text-align:center}.login-screen{min-height:calc(100vh - 76px);display:flex;align-items:center;justify-content:center;padding:30px 18px 54px;background:radial-gradient(circle at 50% 0%,#e6f2e9 0,#f5f8f5 48%,#f5f8f5 100%)}.login-card{width:min(100%,440px);background:#fff;border:1px solid var(--line);border-radius:22px;overflow:hidden;box-shadow:0 18px 55px rgba(18,59,41,.13)}.login-head{background:var(--green-800);color:#fff;padding:30px 28px 27px;text-align:center}.login-logo{width:76px;height:76px;border-radius:50%;margin:0 auto 15px;background:#fff;color:var(--green-800);display:grid;place-items:center;border:5px solid #c2d96c;box-shadow:0 5px 15px #123b2930}.login-logo svg{width:38px;height:38px}.login-head .eyebrow{font-size:10px;letter-spacing:1.7px;font-weight:850;color:#dcefe2}.login-head h1{font-size:20px;margin:8px 0 5px;letter-spacing:.2px}.login-head p{margin:0;color:#e2f0e6;font-size:12px}.login-content{padding:27px 30px 25px}.login-content h2{font-size:22px;margin:0 0 4px;color:var(--green-950)}.login-content>p{font-size:13px;color:var(--muted);margin:0 0 22px}.login-content .btn{width:100%;margin-top:3px;min-height:48px;font-size:14px}.login-help{text-align:center;color:#849188;font-size:11px;margin-top:17px}.login-input{position:relative}.login-input svg{position:absolute;left:13px;top:18px;width:17px;height:17px;stroke:#829188;fill:none;stroke-width:1.8}.login-input input{padding-left:40px;min-height:48px}.login-demo{font-size:11px;color:#64736a;background:#f4f8f4;border:1px solid var(--line);border-radius:9px;padding:10px 12px;margin-top:15px}
@media(max-width:1000px){.sidebar{width:220px;flex-basis:220px}.cards{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:760px){.topbar{height:66px;padding:0 15px}.brand{font-size:17px}.brand-mark{width:38px;height:38px}.header-actions{font-size:11px}.app-layout{display:block}.sidebar{width:100%;height:auto;flex-direction:row;align-items:center;overflow-x:auto;white-space:nowrap;padding:9px 10px;border-right:0;border-bottom:1px solid var(--line);position:sticky;top:66px;z-index:20;scrollbar-width:thin}.sidebar-label,.sidebar-sep,.sidebar-foot{display:none}.sidebar a{flex:0 0 auto;padding:9px 11px;font-size:12px}.sidebar a svg{width:16px;height:16px}.workspace{padding:20px 13px 35px}.welcome{font-size:22px}.cards{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.card,.panel{padding:15px;border-radius:12px}.metric{font-size:27px}.grid2{grid-template-columns:1fr;gap:0}table{display:block;overflow-x:auto;white-space:nowrap}th,td{padding:11px 10px}.signbox{margin:14px auto;padding:18px}.login-screen{min-height:calc(100dvh - 66px);padding:18px 12px 30px;align-items:center}.login-card{border-radius:18px}.login-head{padding:25px 20px 22px}.login-content{padding:23px 20px}.login-content h2{font-size:21px}.demo-banner{font-size:11px;padding:9px 12px}}
@media(max-width:390px){.brand small{font-size:8px}.header-actions{gap:5px}.cards{grid-template-columns:1fr 1fr}.login-head h1{font-size:18px}.login-content{padding:20px 16px}}

.wizard-steps{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0 20px}.wizard-step{padding:9px 13px;border-radius:30px;background:#edf3ee;color:#486353;font-weight:700;font-size:13px}.wizard-step.active{background:#247346;color:#fff}
.recipient-list{display:grid;gap:10px}.recipient{display:grid;grid-template-columns:42px 1.1fr 1.4fr auto;gap:10px;align-items:center;border:1px solid var(--line);padding:12px;border-radius:10px;background:#fbfdfb}.recipient input{margin:0}.order-badge{width:34px;height:34px;border-radius:50%;display:grid;place-items:center;background:#e6f2e9;color:#174b34;font-weight:800}
.dropzone{border:2px dashed #a9cbb4;background:#f7fbf8;border-radius:13px;padding:26px;text-align:center}.dropzone.drag{background:#e8f5ec;border-color:#247346}
.field-editor{display:grid;grid-template-columns:250px minmax(0,1fr);gap:16px;align-items:start}.field-palette{position:sticky;top:90px}.field-tool{display:block;width:100%;text-align:left;margin:7px 0;background:#f7fbf8;border:1px solid var(--line);border-radius:8px;padding:11px;cursor:grab;font-weight:700;color:#174b34}
.pdf-stage{overflow:auto;background:#edf1ee;border:1px solid var(--line);border-radius:12px;padding:16px;text-align:center}.pdf-canvas-wrap{position:relative;display:inline-block;max-width:100%;line-height:0;background:#fff;box-shadow:0 3px 12px #0002}.pdf-canvas-wrap img{display:block;width:100%;max-width:900px;height:auto}.placed-field{position:absolute;min-width:90px;min-height:30px;background:#d9f1e2e8;border:2px solid #28784a;color:#174d31;border-radius:5px;font-size:11px;font-weight:800;display:flex;align-items:center;justify-content:center;line-height:1.1;padding:3px;cursor:pointer}.placed-field button{position:absolute;right:-8px;top:-9px;border:0;border-radius:50%;background:#b93838;color:#fff;width:19px;height:19px;font-size:12px;line-height:18px;padding:0;cursor:pointer}
.editor-toolbar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:12px}.editor-toolbar select{max-width:260px;margin:0}.mobile-hint{display:none}
@media(max-width:850px){.recipient{grid-template-columns:36px 1fr}.recipient .recipient-email,.recipient .recipient-actions{grid-column:2}.field-editor{grid-template-columns:1fr}.field-palette{position:static}.field-tools{display:grid;grid-template-columns:repeat(2,1fr);gap:6px}.field-tool{margin:0}.mobile-hint{display:block}}


'''

BASE = r'''<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"><meta name="theme-color" content="#1d6040"><title>{{ title }} | DOCUSING</title><style>{{ css }}</style></head><body>
<header class="topbar"><a class="brand" href="{{ url_for('dashboard') if nav else url_for('login') }}"><span class="brand-mark"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 3.5h7l4 4V20a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4.5a1 1 0 0 1 1-1Z" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M14 3.5v4h4M9 13l2 2 4-4" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg></span><span>DOCUSING<small>GESTIÓN DOCUMENTAL RR. HH.</small></span></a><div class="header-actions">{{ header_right|safe }}</div></header>
{% if demo_mode %}<div class="demo-banner">MODO DEMOSTRACIÓN GRATUITA: utiliza únicamente datos ficticios. El almacenamiento gratuito puede perder archivos y registros al reiniciar o desplegar.</div>{% endif %}
{% if nav %}<div class="app-layout"><aside class="sidebar"><div class="sidebar-label">GESTIÓN DOCUMENTAL</div>
<a class="{{ 'active' if request.endpoint=='dashboard' else '' }}" href="{{ url_for('dashboard') }}"><svg viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></svg>Acuerdos</a>
<a class="{{ 'active' if request.endpoint=='new_envelope' else '' }}" href="{{ url_for('new_envelope') }}"><svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg>Crear / enviar</a>
<a class="{{ 'active' if request.endpoint=='templates_page' else '' }}" href="{{ url_for('templates_page') }}"><svg viewBox="0 0 24 24"><path d="M7 3h8l4 4v14H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Z"/><path d="M15 3v5h4M8 13h8M8 17h8"/></svg>Plantillas</a>
<a class="{{ 'active' if request.endpoint=='bulk_page' else '' }}" href="{{ url_for('bulk_page') }}"><svg viewBox="0 0 24 24"><path d="M4 5h16M4 10h16M4 15h10M4 20h10"/><path d="m17 17 2 2 3-4"/></svg>Envío masivo</a>
<a class="{{ 'active' if request.endpoint=='powerforms_page' else '' }}" href="{{ url_for('powerforms_page') }}"><svg viewBox="0 0 24 24"><rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h5M8 16h8"/></svg>PowerForms</a>
<div class="sidebar-sep"></div><div class="sidebar-label">ORGANIZACIÓN</div>
<a class="{{ 'active' if request.endpoint=='folders_page' else '' }}" href="{{ url_for('folders_page') }}"><svg viewBox="0 0 24 24"><path d="M3 6a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/></svg>Carpetas</a>
<a class="{{ 'active' if request.endpoint=='organizations_page' else '' }}" href="{{ url_for('organizations_page') }}"><svg viewBox="0 0 24 24"><circle cx="9" cy="8" r="3"/><path d="M3 20a6 6 0 0 1 12 0M16 5a3 3 0 0 1 0 6M17 14a5 5 0 0 1 4 5"/></svg>Empresas</a>
<a class="{{ 'active' if request.endpoint=='workflows_page' else '' }}" href="{{ url_for('workflows_page') }}"><svg viewBox="0 0 24 24"><circle cx="5" cy="5" r="2"/><circle cx="19" cy="19" r="2"/><path d="M7 5h5a3 3 0 0 1 3 3v8a3 3 0 0 0 3 3"/></svg>Flujos de firma</a>
<div class="sidebar-sep"></div><div class="sidebar-label">CONTROL Y REPORTES</div>
<a class="{{ 'active' if request.endpoint=='perspectives_page' else '' }}" href="{{ url_for('perspectives_page') }}"><svg viewBox="0 0 24 24"><path d="M4 19V5M4 19h17"/><path d="m7 15 4-4 3 2 5-7"/></svg>Perspectivas</a>
<a class="{{ 'active' if request.endpoint=='audit_page' else '' }}" href="{{ url_for('audit_page') }}"><svg viewBox="0 0 24 24"><path d="M5 4h14v16H5zM8 8h8M8 12h8M8 16h5"/></svg>Auditoría</a>
<a class="{{ 'active' if request.endpoint=='deleted_page' else '' }}" href="{{ url_for('deleted_page') }}"><svg viewBox="0 0 24 24"><path d="M4 7h16M9 7V4h6v3M7 7l1 14h8l1-14M10 11v6M14 11v6"/></svg>Papelera</a>
<a class="{{ 'active' if request.endpoint=='settings_page' else '' }}" href="{{ url_for('settings_page') }}"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="m19 13 2 1-2 4-2-1-2 1v2H9v-2l-2-1-2 1-2-4 2-1v-2l-2-1 2-4 2 1 2-1V4h6v2l2 1 2-1 2 4-2 1Z"/></svg>Configuración</a>
<div class="sidebar-foot">DOCUSING · Gestión de firmas</div></aside><div class="workspace"><main>{% with messages=get_flashed_messages(with_categories=true) %}{% for cat,msg in messages %}<div class="flash {{ 'error' if cat=='error' else '' }}">{{ msg }}</div>{% endfor %}{% endwith %}{{ body|safe }}</main></div></div>
{% else %}<main class="public-main">{% with messages=get_flashed_messages(with_categories=true) %}{% for cat,msg in messages %}<div class="flash {{ 'error' if cat=='error' else '' }}">{{ msg }}</div>{% endfor %}{% endwith %}{{ body|safe }}</main>{% endif %}
<div class="footer">DOCUSING · Gestión documental y firma electrónica · Protege tus credenciales y documentos</div></body></html>
'''

def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys=ON')
    return con

def init_db():
    with db() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE, password_hash TEXT, role TEXT DEFAULT 'admin', active INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS envelopes(id TEXT PRIMARY KEY, title TEXT NOT NULL, company TEXT, description TEXT, original_file TEXT NOT NULL, signed_file TEXT, status TEXT NOT NULL, created_at TEXT NOT NULL, created_by TEXT, expires_at TEXT, completed_at TEXT, signing_mode TEXT NOT NULL DEFAULT 'AMBAS', folder_id TEXT, category TEXT DEFAULT 'Otros', email_subject TEXT, email_message TEXT, deleted_at TEXT, batch_id TEXT);
        CREATE TABLE IF NOT EXISTS signers(id INTEGER PRIMARY KEY AUTOINCREMENT, envelope_id TEXT NOT NULL REFERENCES envelopes(id) ON DELETE CASCADE, name TEXT NOT NULL, email TEXT NOT NULL, position INTEGER NOT NULL, token_hash TEXT NOT NULL UNIQUE, status TEXT NOT NULL DEFAULT 'PENDIENTE', signed_at TEXT, ip TEXT, user_agent TEXT, signature_file TEXT, UNIQUE(envelope_id,position));
        CREATE TABLE IF NOT EXISTS templates(id TEXT PRIMARY KEY, name TEXT NOT NULL, file_name TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS folders(id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS organizations(id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, tax_id TEXT, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS workflows(id TEXT PRIMARY KEY, name TEXT NOT NULL, signer_spec TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS powerforms(id TEXT PRIMARY KEY, name TEXT NOT NULL, template_id TEXT NOT NULL, token TEXT NOT NULL UNIQUE, company TEXT, active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS bulk_batches(id TEXT PRIMARY KEY, name TEXT NOT NULL, total INTEGER NOT NULL, created_at TEXT NOT NULL, created_by TEXT);
        CREATE TABLE IF NOT EXISTS signature_fields(id INTEGER PRIMARY KEY AUTOINCREMENT, envelope_id TEXT NOT NULL, signer_id INTEGER NOT NULL, page_num INTEGER NOT NULL, x REAL NOT NULL, y REAL NOT NULL, w REAL NOT NULL DEFAULT 0.28, h REAL NOT NULL DEFAULT 0.07, field_type TEXT NOT NULL DEFAULT 'FIRMA', required INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, envelope_id TEXT, event TEXT NOT NULL, actor TEXT, detail TEXT, ip TEXT, user_agent TEXT, created_at TEXT NOT NULL);
        ''')
        cols = [r['name'] for r in c.execute('PRAGMA table_info(envelopes)').fetchall()]
        migrations = {'signing_mode': "TEXT NOT NULL DEFAULT 'AMBAS'", 'folder_id': "TEXT",
                      'category': "TEXT DEFAULT 'Otros'", 'email_subject': "TEXT", 'email_message': "TEXT",
                      'deleted_at': "TEXT", 'batch_id': "TEXT"}
        for col, definition in migrations.items():
            if col not in cols:
                c.execute(f"ALTER TABLE envelopes ADD COLUMN {col} {definition}")
        existing_admin = c.execute('SELECT 1 FROM users WHERE username=?',(ADMIN_USER,)).fetchone()
        if not existing_admin:
            c.execute('INSERT INTO users(username,password_hash,role,active) VALUES(?,?,?,1)',
                      (ADMIN_USER,generate_password_hash(ADMIN_PASSWORD),'admin'))
        elif DEMO_MODE:
            # En la demo gratuita, Render Environment es la fuente de verdad:
            # sincroniza la contraseña configurada en Render con el usuario admin
            # existente para evitar que una contraseña antigua en SQLite bloquee el acceso.
            c.execute('UPDATE users SET password_hash=?, role=?, active=1 WHERE username=?',
                      (generate_password_hash(ADMIN_PASSWORD),'admin',ADMIN_USER))

def now(): return datetime.now(timezone.utc).isoformat(timespec='seconds')
def audit(envelope_id,event,actor='',detail=''):
    with db() as c: c.execute('INSERT INTO audit(envelope_id,event,actor,detail,ip,user_agent,created_at) VALUES(?,?,?,?,?,?,?)',(envelope_id,event,actor,detail,request.remote_addr if request else '',request.user_agent.string if request else '',now()))
def logged(): return bool(session.get('user'))
def login_required(fn):
    @wraps(fn)
    def wrapper(*a,**kw):
        if not logged(): return redirect(url_for('login',next=request.path))
        return fn(*a,**kw)
    return wrapper

def shell(title,body,nav=True):
    right = (f"Conectado: {session.get('user')} · <a class='logout' href='{url_for('logout')}'>Cerrar sesión</a>" if logged() else '')
    return render_template_string(BASE,title=title,body=body,nav=nav,header_right=right, demo_mode=DEMO_MODE, css=CSS)

def save_upload(fileobj,folder):
    if not fileobj or not fileobj.filename: raise ValueError('Selecciona un archivo PDF.')
    name=secure_filename(fileobj.filename)
    if Path(name).suffix.lower() not in ALLOWED: raise ValueError('Solo se permiten documentos PDF.')
    ident=uuid.uuid4().hex
    dest=folder/f'{ident}.pdf'
    fileobj.save(dest)
    try:
        doc=fitz.open(dest)
        if not doc.page_count: raise ValueError('El PDF no tiene páginas.')
        doc.close()
    except Exception:
        dest.unlink(missing_ok=True); raise ValueError('El archivo no es un PDF válido o está protegido.')
    return dest

def send_sign_email(to_email,name,title,link,position,subject=None,custom_message=None):
    host=os.environ.get('SMTP_HOST'); user=os.environ.get('SMTP_USER'); password=os.environ.get('SMTP_PASSWORD')
    if not (host and user and password): return False,'SMTP no configurado; el enlace se muestra en pantalla y queda en auditoría.'
    port=int(os.environ.get('SMTP_PORT','587')); sender=os.environ.get('SMTP_FROM',user)
    msg=EmailMessage(); msg['Subject']=subject or f'Firma requerida: {title}'; msg['From']=sender; msg['To']=to_email
    msg.set_content(f'''Hola {name},\n\n{custom_message or 'Se requiere tu firma en el documento: '+title+'.'}\n\nOrden de firma: {position}.\n\nAbre este enlace para revisar y firmar:\n{link}\n\nSi no reconoces esta solicitud, no firmes y comunícate con el remitente.''')
    try:
        with smtplib.SMTP(host,port,timeout=25) as s:
            s.starttls(); s.login(user,password); s.send_message(msg)
        return True,'Correo enviado.'
    except Exception as e: return False,f'No se pudo enviar correo: {e}'

def get_signer_by_token(token):
    digest=hashlib.sha256(token.encode()).hexdigest()
    with db() as c:
        return c.execute('''SELECT s.*,e.title,e.company,e.description,e.original_file,e.signed_file,e.status envelope_status,e.id envelope_id,e.expires_at,e.signing_mode,e.email_subject,e.email_message FROM signers s JOIN envelopes e ON e.id=s.envelope_id WHERE s.token_hash=?''',(digest,)).fetchone()

def next_pending(envelope_id):
    with db() as c: return c.execute("SELECT * FROM signers WHERE envelope_id=? AND status='PENDIENTE' ORDER BY position LIMIT 1",(envelope_id,)).fetchone()

def add_signature_to_pdf(source,destination,signature_path,name,email,signed_at,placements=None,company=''):
    doc=fitz.open(source)
    if placements:
        for placement in placements:
            page=doc[max(0,min(int(placement['page_num']),doc.page_count-1))]
            x=float(placement['x'])*page.rect.width; y=float(placement['y'])*page.rect.height
            w=float(placement['w'])*page.rect.width; h=float(placement['h'])*page.rect.height
            rect=fitz.Rect(x,y,x+w,y+h)
            if placement['field_type'] in ('FIRMA','INICIALES'):
                page.insert_image(rect,filename=str(signature_path),keep_proportion=True,overlay=True)
            elif placement['field_type']=='FECHA':
                page.insert_textbox(rect,signed_at[:10],fontsize=9,color=(0.1,0.15,0.2))
            elif placement['field_type']=='NOMBRE':
                page.insert_textbox(rect,name,fontsize=9,color=(0.1,0.15,0.2))
            elif placement['field_type']=='CORREO':
                page.insert_textbox(rect,email,fontsize=8,color=(0.1,0.15,0.2))
            elif placement['field_type']=='EMPRESA':
                page.insert_textbox(rect,company or '',fontsize=8,color=(0.1,0.15,0.2))
            page.draw_rect(rect,color=(0.1,0.45,0.3),width=0.5,overlay=True)
    else:
        page=doc[-1]; rect=fitz.Rect(45,page.rect.height-145,min(page.rect.width-45,300),page.rect.height-65)
        page.insert_image(rect,filename=str(signature_path),keep_proportion=True,overlay=True)
        page.draw_line((rect.x0,rect.y1+4),(rect.x1,rect.y1+4),color=(0.15,0.2,0.27),width=0.7)
        page.insert_text((rect.x0,rect.y1+17),f'Firmado electrónicamente por: {name} ({email})',fontsize=7)
        page.insert_text((rect.x0,rect.y1+28),f'Fecha UTC: {signed_at}',fontsize=6)
    doc.set_metadata({**(doc.metadata or {}),'producer':'DOCUSING','subject':'Documento con evidencias de firma electrónica'})
    doc.save(destination,garbage=4,deflate=True); doc.close()

@app.route('/health')
def health():
    return {'status':'ok','application':'DOCUSING'}, 200

@app.route('/')
def index(): return redirect(url_for('dashboard') if logged() else url_for('login'))

@app.route('/login',methods=['GET','POST'])
def login():
    if request.method=='POST':
        username=request.form.get('username','').strip(); password=request.form.get('password','')
        with db() as c: user=c.execute('SELECT * FROM users WHERE username=? AND active=1',(username,)).fetchone()
        if user and check_password_hash(user['password_hash'],password):
            session.clear(); session['user']=user['username']; session['role']=user['role']; return redirect(url_for('dashboard'))
        flash('Usuario o contraseña incorrectos.','error')
    body='''<section class="login-screen"><div class="login-card"><div class="login-head"><div class="login-logo"><svg viewBox="0 0 24 24"><path d="M7 3.5h7l4 4V20a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4.5a1 1 0 0 1 1-1Z" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="M14 3.5v4h4M9 13l2 2 4-4" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg></div><div class="eyebrow">ACCESO SEGURO</div><h1>DOCUSING</h1><p>GESTIÓN DOCUMENTAL RR. HH.</p></div><div class="login-content"><h2>Bienvenido</h2><p>Ingresa para administrar documentos y solicitudes de firma.</p><form method="post" autocomplete="on"><label for="username">Usuario</label><div class="login-input"><svg viewBox="0 0 24 24"><circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/></svg><input id="username" name="username" value="admin" autocomplete="username" required autofocus></div><label for="password">Contraseña</label><div class="login-input"><svg viewBox="0 0 24 24"><rect x="4" y="10" width="16" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/></svg><input id="password" name="password" type="password" autocomplete="current-password" placeholder="Ingresa tu contraseña" required></div><button class="btn primary" type="submit">Ingresar al sistema</button></form><div class="login-demo">Acceso inicial de demostración: <b>admin</b> / <b>admin123</b>. Cambia estas credenciales antes de usar el sistema con información real.</div><div class="login-help">Acceso administrativo · Compatible con celular, tablet y computadora</div></div></div></section>'''
    return shell('Acceso',body,False)

@app.route('/logout')
def logout(): session.clear(); return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    status=request.args.get('status','').upper(); q=request.args.get('q','').strip()
    sql="SELECT e.*,f.name folder_name FROM envelopes e LEFT JOIN folders f ON f.id=e.folder_id WHERE e.deleted_at IS NULL"
    args=[]
    if status:
        mapping={'BORRADORES':"e.status='BORRADOR'",'EN_CURSO':"e.status IN ('PENDIENTE','EN_PROCESO')",
                 'COMPLETADO':"e.status='COMPLETADO'",'RECHAZADO':"e.status='RECHAZADO'"}
        if status in mapping: sql+=' AND '+mapping[status]
    if q:
        sql+=" AND (e.title LIKE ? OR e.company LIKE ? OR EXISTS(SELECT 1 FROM signers s WHERE s.envelope_id=e.id AND (s.name LIKE ? OR s.email LIKE ?)))"
        args += [f'%{q}%']*4
    sql+=" ORDER BY e.created_at DESC LIMIT 300"
    with db() as c:
        rows=c.execute(sql,args).fetchall()
        counts={k:c.execute("SELECT COUNT(*) n FROM envelopes WHERE deleted_at IS NULL AND status IN ("+v+")").fetchone()['n']
                for k,v in {'all':"'PENDIENTE','EN_PROCESO','COMPLETADO','RECHAZADO','BORRADOR','ANULADO'",
                             'progress':"'PENDIENTE','EN_PROCESO'",'done':"'COMPLETADO'"}.items()}
        deleted=c.execute("SELECT COUNT(*) n FROM envelopes WHERE deleted_at IS NOT NULL").fetchone()['n']
    body=f"""<div class="welcome">Todos los acuerdos</div><div class="cards">
    <div class="card">Todos<div class="metric">{counts['all']}</div></div>
    <div class="card">En curso<div class="metric">{counts['progress']}</div></div>
    <div class="card">Completados<div class="metric">{counts['done']}</div></div>
    <div class="card">Eliminados<div class="metric">{deleted}</div></div></div>
    <div class="panel"><form method="get" class="grid2"><div><label>Buscar acuerdos o destinatarios</label><input name="q" value="{html_escape(q)}" placeholder="Nombre, DNI en descripción, correo..."></div>
    <div><label>Estado</label><select name="status"><option value="">Todos</option><option value="BORRADORES" {'selected' if status=='BORRADORES' else ''}>Borradores</option><option value="EN_CURSO" {'selected' if status=='EN_CURSO' else ''}>En curso</option><option value="COMPLETADO" {'selected' if status=='COMPLETADO' else ''}>Completados</option><option value="RECHAZADO" {'selected' if status=='RECHAZADO' else ''}>Rechazados</option></select></div>
    <button class="btn primary">Filtrar</button><a class="btn" href="/dashboard">Limpiar</a></form></div>
    <div class="panel"><div class="toolbar"><a class="btn primary" href="/envelope/new">+ Enviar acuerdo</a><a class="btn" href="/bulk">Envío masivo</a><a class="btn" href="/deleted">Eliminados</a></div>
    <table><tr><th>Nombre</th><th>Destinatarios</th><th>Estado</th><th>Último cambio</th><th>Acción</th></tr>"""
    for r in rows:
        with db() as c: names=c.execute('SELECT name FROM signers WHERE envelope_id=? ORDER BY position',(r['id'],)).fetchall()
        recipients=', '.join(x['name'] for x in names)
        cls='done' if r['status']=='COMPLETADO' else ('rejected' if r['status'] in ('RECHAZADO','ANULADO') else 'pending')
        body+=f"<tr><td><b>{html_escape(r['title'])}</b><div class='muted small'>{html_escape(r['company'] or '')}</div></td><td>{html_escape(recipients)}</td><td><span class='pill {cls}'>{html_escape(r['status'])}</span></td><td>{r['created_at'][:16].replace('T',' ')}</td><td><a href='{url_for('envelope_detail',eid=r['id'])}'>Abrir</a></td></tr>"
    body+='</table></div>'
    return shell('Acuerdos',body)

@app.route('/envelope/new',methods=['GET','POST'])
@login_required
def new_envelope():
    if request.method=='POST':
        try:
            title=request.form.get('title','').strip(); company=request.form.get('company','').strip(); description=request.form.get('description','').strip()
            signing_mode=request.form.get('signing_mode','REMOTA').upper(); category=request.form.get('category','Otros')
            subject=request.form.get('email_subject','').strip() or None; custom_message=request.form.get('email_message','').strip() or None
            expires_days=int(request.form.get('expires_days','14'))
            if not title: raise ValueError('Ingresa el nombre del documento.')
            if signing_mode not in ('REMOTA','PRESENCIAL','AMBAS'): raise ValueError('Modalidad de firma no válida.')
            raw=[x.strip() for x in request.form.get('signers','').splitlines() if x.strip()]
            signers=[]
            for line in raw:
                parts=[p.strip() for p in line.split('|')]
                if len(parts)!=2 or not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',parts[1]): raise ValueError('Revisa los destinatarios: usa Nombre | correo@empresa.com.')
                if any(x[1].lower()==parts[1].lower() for x in signers): raise ValueError(f'Correo repetido: {parts[1]}')
                signers.append((parts[0],parts[1]))
            if not signers: raise ValueError('Agrega al menos un destinatario que deba firmar.')
            if len(signers)>20: raise ValueError('Máximo 20 firmantes por documento.')
            if expires_days < 1 or expires_days > 90: raise ValueError('La vigencia debe estar entre 1 y 90 días.')
            file=save_upload(request.files.get('pdf'),UPLOAD_DIR)
            eid=uuid.uuid4().hex; created=now(); expires=(datetime.now(timezone.utc)+timedelta(days=expires_days)).isoformat(timespec='seconds')
            with db() as c:
                c.execute('''INSERT INTO envelopes(id,title,company,description,original_file,status,created_at,created_by,expires_at,completed_at,signing_mode,category,email_subject,email_message)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(eid,title,company,description,file.name,'BORRADOR',created,session['user'],expires,None,signing_mode,category,subject,custom_message))
                for pos,(name,email) in enumerate(signers,1):
                    token=secrets.token_urlsafe(36); digest=hashlib.sha256(token.encode()).hexdigest()
                    c.execute('INSERT INTO signers(envelope_id,name,email,position,token_hash,status) VALUES(?,?,?,?,?,?)',(eid,name,email,pos,digest,'PENDIENTE'))
            audit(eid,'BORRADOR_CREADO',session['user'],f'{title}; firmantes={len(signers)}; orden secuencial')
            flash('Documento cargado y destinatarios registrados. Ahora coloca los campos de firma en el contrato.')
            return redirect(url_for('signature_fields_page',eid=eid))
        except Exception as e: flash(str(e),'error')
    body=r'''<div class="welcome">Preparar sobre de firma</div>
    <div class="wizard-steps"><span class="wizard-step active">1 · Documento y destinatarios</span><span class="wizard-step">2 · Campos de firma</span><span class="wizard-step">3 · Revisar y enviar</span></div>
    <form method="post" enctype="multipart/form-data" id="envelopeForm">
      <div class="panel">
        <h2>1. Añadir documento</h2>
        <div class="dropzone" id="pdfDrop"><div style="font-size:34px;color:#247346">⇧</div><b>Arrastra aquí el contrato PDF</b><p class="muted small">o selecciona el archivo desde tu computadora o celular</p><input type="file" name="pdf" id="pdfInput" accept="application/pdf,.pdf" required><div id="fileName" class="muted small">Ningún documento seleccionado</div></div>
        <div class="grid2"><div><label>Nombre del sobre / documento</label><input name="title" placeholder="Contrato de trabajo - Juan Pérez" required></div><div><label>Empresa</label><input name="company" placeholder="Razón social"></div></div>
        <div class="grid2"><div><label>Categoría</label><select name="category"><option>Contratos de trabajo</option><option>Renovaciones</option><option>Adendas</option><option>Boletas</option><option>Liquidaciones</option><option>Declaraciones juradas</option><option>Otros</option></select></div><div><label>Vigencia del enlace (días)</label><input type="number" name="expires_days" value="14" min="1" max="90"></div></div>
        <label>Descripción / referencia</label><textarea name="description" placeholder="Área, puesto, periodo, observaciones..."></textarea>
      </div>
      <div class="panel">
        <h2>2. Añadir destinatarios</h2>
        <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" checked disabled style="width:auto;margin:0"> Configurar orden de firma (secuencial)</label>
        <p class="muted small">Cada persona recibirá el enlace cuando llegue su turno. Cambia el orden con las flechas.</p>
        <div id="recipientList" class="recipient-list">
          <div class="recipient">
            <span class="order-badge">1</span>
            <input class="recipient-name" placeholder="Nombre completo" required>
            <input class="recipient-email" type="email" placeholder="correo@empresa.com" required>
            <div class="recipient-actions actions"><button type="button" class="btn" onclick="moveRecipient(this,-1)">↑</button><button type="button" class="btn" onclick="moveRecipient(this,1)">↓</button><button type="button" class="btn red" onclick="removeRecipient(this)">×</button></div>
          </div>
        </div>
        <button type="button" class="btn" onclick="addRecipient()">＋ Añadir destinatario</button>
        <input type="hidden" name="signers" id="signersData">
      </div>
      <div class="panel">
        <h2>3. Personalizar mensaje</h2>
        <label>Modalidad</label><select name="signing_mode"><option value="REMOTA">Firma remota por correo</option><option value="AMBAS">Remota y presencial</option><option value="PRESENCIAL">Firma presencial en RR. HH.</option></select>
        <label>Asunto del correo</label><input name="email_subject" placeholder="Firma requerida: contrato de trabajo">
        <label>Mensaje para los firmantes</label><textarea name="email_message" placeholder="Hola, por favor revisa y firma el documento. Gracias."></textarea>
      </div>
      <div class="actions"><button class="btn primary" type="submit">Continuar: colocar campos de firma →</button></div>
    </form>
    <script>
    const list=document.getElementById('recipientList');
    function renumber(){[...list.children].forEach((r,i)=>r.querySelector('.order-badge').textContent=i+1)}
    function addRecipient(){const d=document.createElement('div');d.className='recipient';d.innerHTML='<span class="order-badge"></span><input class="recipient-name" placeholder="Nombre completo" required><input class="recipient-email" type="email" placeholder="correo@empresa.com" required><div class="recipient-actions actions"><button type="button" class="btn" onclick="moveRecipient(this,-1)">↑</button><button type="button" class="btn" onclick="moveRecipient(this,1)">↓</button><button type="button" class="btn red" onclick="removeRecipient(this)">×</button></div>';list.appendChild(d);renumber()}
    function removeRecipient(b){if(list.children.length===1){alert('Debe existir al menos un firmante.');return}b.closest('.recipient').remove();renumber()}
    function moveRecipient(b,dir){const r=b.closest('.recipient'),idx=[...list.children].indexOf(r),to=idx+dir;if(to<0||to>=list.children.length)return;if(dir<0)list.insertBefore(r,list.children[to]);else list.insertBefore(list.children[to],r);renumber()}
    document.getElementById('envelopeForm').addEventListener('submit',e=>{const rows=[...list.children];if(rows.some(r=>!r.querySelector('.recipient-name').value.trim()||!r.querySelector('.recipient-email').value.trim())){e.preventDefault();alert('Completa nombre y correo de cada firmante.');return}const lines=rows.map(r=>r.querySelector('.recipient-name').value.trim()+' | '+r.querySelector('.recipient-email').value.trim());document.getElementById('signersData').value=lines.join('\n')});
    const inp=document.getElementById('pdfInput'),dz=document.getElementById('pdfDrop');inp.addEventListener('change',()=>document.getElementById('fileName').textContent=inp.files[0]?.name||'Ningún documento seleccionado');
    dz.addEventListener('dragover',e=>{e.preventDefault();dz.classList.add('drag')});dz.addEventListener('dragleave',()=>dz.classList.remove('drag'));dz.addEventListener('drop',e=>{e.preventDefault();dz.classList.remove('drag');if(e.dataTransfer.files.length){inp.files=e.dataTransfer.files;document.getElementById('fileName').textContent=inp.files[0].name}});
    </script>'''
    return shell('Preparar sobre',body)


@app.route('/envelope/<eid>')
@login_required
def envelope_detail(eid):
    with db() as c:
        e=c.execute('SELECT * FROM envelopes WHERE id=?',(eid,)).fetchone()
        if not e: abort(404)
        signers=c.execute('SELECT * FROM signers WHERE envelope_id=? ORDER BY position',(eid,)).fetchall()
        events=c.execute('SELECT * FROM audit WHERE envelope_id=? ORDER BY id DESC',(eid,)).fetchall()
    body=f'''<div class="welcome">Detalle del documento</div><div class="panel"><h2>{e['title']}</h2><p><b>Empresa:</b> {e['company'] or '-'} &nbsp; <b>Estado:</b> {e['status']}</p><p><b>Descripción:</b> {e['description'] or '-'}</p><p><b>Creado:</b> {e['created_at']} &nbsp; <b>Vence:</b> {e['expires_at']}</p>'''
    if e['signed_file']:
        body+=f"<a class='btn green' href='{url_for('download_signed',eid=eid)}'>Descargar PDF firmado</a> "
    body+=f"<a class='btn' href='{url_for('download_original',eid=eid)}'>Descargar original</a></div>"
    body+=f"<a class='btn' href='{url_for('signature_fields_page',eid=eid)}'>{'Continuar preparando sobre' if e['status']=='BORRADOR' else 'Ver campos de firma'}</a>"
    if e['status']=='BORRADOR':
        body+=f"<div class='panel'><h2>Documento en preparación</h2><p>El documento todavía no se ha enviado. Completa los campos de firma y confirma el envío.</p><a class='btn primary' href='{url_for('signature_fields_page',eid=eid)}'>Continuar configuración →</a></div>"
    body+=f"<div class='panel'><h2>Acciones del acuerdo</h2><div class='actions'>"
    for action,label in [('remind','Reenviar enlace / recordar'),('copy','Crear copia'),('void','Anular'),('delete','Eliminar')]:
        body+=f"<form method='post' action='{url_for('envelope_action',eid=eid,action=action)}' onsubmit=\"return confirm('¿Confirmas esta acción?')\"><button class='btn'>{label}</button></form>"
    body+="</div></div>" 
    if e['status'] in ('PENDIENTE','EN_PROCESO') and e['signing_mode'] in ('PRESENCIAL','AMBAS'):
        body+=f"<div class='panel'><h2>Firma presencial en RR. HH.</h2><p>El trabajador puede revisar y firmar desde esta computadora, con asistencia del responsable de RR. HH.</p><a class='btn green' href='{url_for('sign_in_person',eid=eid)}'>Iniciar firma presencial</a></div>"
    last_link=session.get('last_sign_link')
    if last_link and last_link.get('envelope_id')==eid:
        body+=f"<div class='panel'><h2>Enlace de firma</h2><p class='small muted'>Destinatario: {html_escape(last_link.get('email',''))}. Compártelo únicamente con esa persona.</p><input readonly value='{last_link['url']}' onclick='this.select()'><button class='btn' type='button' onclick=\"navigator.clipboard.writeText(this.previousElementSibling.value);this.textContent='Copiado'\">Copiar enlace</button> <a class='btn primary' href='{last_link['url']}' target='_blank'>Abrir enlace</a></div>"
    body+="<div class='panel'><h2>Ruta de firmas</h2><table><tr><th>Orden</th><th>Firmante</th><th>Correo</th><th>Estado</th><th>Fecha</th></tr>"
    for s in signers:
        body+=f"<tr><td>{s['position']}</td><td>{s['name']}</td><td>{s['email']}</td><td>{s['status']}</td><td>{s['signed_at'] or '-'}</td></tr>"
    body+='</table></div><div class="panel"><h2>Historial de auditoría</h2><table><tr><th>Fecha</th><th>Evento</th><th>Usuario</th><th>Detalle</th><th>IP</th></tr>'
    for a in events: body+=f"<tr><td>{a['created_at']}</td><td>{a['event']}</td><td>{a['actor'] or '-'}</td><td>{a['detail'] or '-'}</td><td>{a['ip'] or '-'}</td></tr>"
    body+='</table></div>'
    return shell('Detalle',body)


@app.route('/envelope/<eid>/presencial', methods=['GET'])
@login_required
def sign_in_person(eid):
    """Inicia una firma presencial desde la estación autenticada de RR. HH."""
    with db() as c:
        env = c.execute('SELECT * FROM envelopes WHERE id=?', (eid,)).fetchone()
        if not env: abort(404)
        if env['signing_mode'] not in ('PRESENCIAL','AMBAS'): abort(403)
    signer = next_pending(eid)
    if not signer:
        flash('No hay firmantes pendientes para este documento.', 'error')
        return redirect(url_for('envelope_detail', eid=eid))
    token = secrets.token_urlsafe(36)
    digest = hashlib.sha256(token.encode()).hexdigest()
    with db() as c:
        c.execute('UPDATE signers SET token_hash=? WHERE id=?', (digest, signer['id']))
    audit(eid, 'FIRMA_PRESENCIAL_INICIADA', session['user'],
          f"Estación RR. HH.; firmante {signer['name']} ({signer['email']})")
    return redirect(url_for('sign_document', token=token))

@app.route('/sign/<token>',methods=['GET','POST'])
def sign_document(token):
    s=get_signer_by_token(token)
    if not s: abort(404)
    if s['signing_mode'] == 'PRESENCIAL' and not logged(): abort(403)
    if s['status']!='PENDIENTE': return shell('Solicitud no disponible',f"<div class='signbox'><h2>Esta solicitud ya fue procesada</h2><p>Estado: {s['status']}</p></div>",False)
    if s['expires_at'] and datetime.fromisoformat(s['expires_at'])<datetime.now(timezone.utc):
        audit(s['envelope_id'],'ENLACE_VENCIDO',s['email'],'Intento de acceso a enlace vencido')
        return shell('Enlace vencido',"<div class='signbox'><h2>El enlace ha vencido</h2><p>Solicita al remitente una nueva solicitud.</p></div>",False)
    pending=next_pending(s['envelope_id'])
    if not pending or pending['id']!=s['id']:
        return shell('En espera',"<div class='signbox'><h2>Aún no es tu turno</h2><p>El documento se firma en orden. Recibirás el enlace cuando el firmante anterior complete su firma.</p></div>",False)
    if request.method=='POST':
        data=request.form.get('signature','')
        if not data.startswith('data:image/png;base64,'): flash('Debes dibujar tu firma.','error')
        else:
            import base64
            try:
                raw=base64.b64decode(data.split(',',1)[1],validate=True)
                if len(raw)>1_500_000: raise ValueError('Firma demasiado grande.')
                sigpath=DATA_DIR/f'sig_{uuid.uuid4().hex}.png'; sigpath.write_bytes(raw)
                # valida que sea imagen PNG real
                from PIL import Image
                im=Image.open(sigpath); im.verify()
                signed_at=now()
                source=SIGNED_DIR/f'{s["envelope_id"]}_step_{s["position"]-1}_signed.pdf'
                if s['position']==1: source=UPLOAD_DIR/s['original_file']
                out=SIGNED_DIR/f'{s["envelope_id"]}_step_{s["position"]}_signed.pdf'
                with db() as c:
                    placement=c.execute("SELECT * FROM signature_fields WHERE envelope_id=? AND signer_id=? ORDER BY id",(s['envelope_id'],s['id'])).fetchall()
                add_signature_to_pdf(source,out,sigpath,s['name'],s['email'],signed_at,placement,s['company'] or '')
                with db() as c:
                    c.execute("UPDATE signers SET status='FIRMADO',signed_at=?,ip=?,user_agent=?,signature_file=? WHERE id=?",(signed_at,request.remote_addr,request.user_agent.string,sigpath.name,s['id']))
                audit(s['envelope_id'],'FIRMA_REGISTRADA',s['email'],f"Firmante {s['position']}: {s['name']}")
                nxt=next_pending(s['envelope_id'])
                if nxt:
                    with db() as c: c.execute("UPDATE envelopes SET status='EN_PROCESO' WHERE id=?",(s['envelope_id'],))
                    # token del siguiente firmante se almacena como hash; no se puede recuperar.
                    # Por eso se crea un nuevo token para el siguiente paso y se actualiza su hash.
                    next_token=secrets.token_urlsafe(36); next_hash=hashlib.sha256(next_token.encode()).hexdigest()
                    with db() as c: c.execute('UPDATE signers SET token_hash=? WHERE id=?',(next_hash,nxt['id']))
                    link=public_base_url()+url_for('sign_document',token=next_token)
                    ok,msg=(send_sign_email(nxt['email'],nxt['name'],s['title'],link,nxt['position'],s['email_subject'],s['email_message']) if s['signing_mode'] in ('REMOTA','AMBAS') else (False,'Siguiente firma presencial: ingresar desde el panel de RR. HH.'))
                    audit(s['envelope_id'],'SIGUIENTE_FIRMANTE_NOTIFICADO',s['email'],msg)
                else:
                    final=SIGNED_DIR/f'{s["envelope_id"]}_COMPLETADO.pdf'
                    out.replace(final)
                    with db() as c: c.execute("UPDATE envelopes SET status='COMPLETADO',signed_file=?,completed_at=? WHERE id=?",(final.name,now(),s['envelope_id']))
                    audit(s['envelope_id'],'DOCUMENTO_COMPLETADO',s['email'],'Todos los firmantes completaron la firma.')
                sigpath.unlink(missing_ok=True)
                return shell('Firma registrada',f"<div class='signbox'><h2>Firma registrada correctamente</h2><p>Gracias, {s['name']}. Tu acción quedó registrada en el historial de auditoría.</p><p>Estado del documento: {'COMPLETADO' if not nxt else 'EN PROCESO'}</p></div>",False)
            except Exception as ex:
                flash(f'No se pudo registrar la firma: {ex}','error')
    body=f'''<div class="signbox"><h1>Revisión y firma del documento</h1><p><b>Documento:</b> {s['title']}</p><p><b>Empresa:</b> {s['company'] or '-'}</p><p><b>Firmante:</b> {s['name']} · {s['email']}</p><p class="muted">Lee el documento completo antes de firmar. La firma se incorporará en los campos que RR. HH. haya asignado a tu nombre.</p><div class="notice">Al pulsar “Firmar documento”, declaras que revisaste el contenido y que estás realizando esta acción voluntariamente. La firma dibujada es una firma electrónica simple; no equivale por sí sola a una firma digital basada en certificado.</div><p><a class="btn" target="_blank" href="{url_for('signer_preview',token=token)}">Abrir documento para revisar</a></p><form method="post" id="signForm"><label>Firma aquí</label><canvas id="pad" class="signature" width="900" height="180"></canvas><input type="hidden" name="signature" id="signature"><div class="actions"><button type="button" class="btn" onclick="clearPad()">Limpiar firma</button><button class="btn green" type="submit">Firmar documento</button></div></form></div>
<script>const c=document.getElementById('pad'),ctx=c.getContext('2d');ctx.lineWidth=2.5;ctx.lineCap='round';let down=false;function pos(e){{const r=c.getBoundingClientRect(),p=e.touches?e.touches[0]:e;return [(p.clientX-r.left)*c.width/r.width,(p.clientY-r.top)*c.height/r.height]}}function start(e){{down=true;const [x,y]=pos(e);ctx.beginPath();ctx.moveTo(x,y);e.preventDefault()}}function move(e){{if(!down)return;const [x,y]=pos(e);ctx.lineTo(x,y);ctx.stroke();e.preventDefault()}}function stop(){{down=false}}c.addEventListener('mousedown',start);c.addEventListener('mousemove',move);window.addEventListener('mouseup',stop);c.addEventListener('touchstart',start,{{passive:false}});c.addEventListener('touchmove',move,{{passive:false}});c.addEventListener('touchend',stop);function clearPad(){{ctx.clearRect(0,0,c.width,c.height)}}document.getElementById('signForm').addEventListener('submit',e=>{{const d=c.toDataURL('image/png');if(!ctx.getImageData(0,0,c.width,c.height).data.some((v,i)=>i%4===3&&v>0)){{e.preventDefault();alert('Dibuja tu firma antes de continuar.');return}}document.getElementById('signature').value=d;}});</script>'''
    return shell('Firmar documento',body,False)

@app.route('/sign/<token>/preview')
def signer_preview(token):
    s=get_signer_by_token(token)
    if not s: abort(404)
    path=UPLOAD_DIR/s['original_file']
    if not path.exists(): abort(404)
    return send_file(path,as_attachment=False,download_name='documento_para_revision.pdf',mimetype='application/pdf')

@app.route('/download/<eid>/original')
@login_required
def download_original(eid):
    with db() as c: e=c.execute('SELECT * FROM envelopes WHERE id=?',(eid,)).fetchone()
    if not e: abort(404)
    p=UPLOAD_DIR/e['original_file']
    if not p.exists(): abort(404)
    return send_file(p,as_attachment=True,download_name=secure_filename(e['title'])+'_original.pdf')

@app.route('/download/<eid>/signed')
@login_required
def download_signed(eid):
    with db() as c: e=c.execute('SELECT * FROM envelopes WHERE id=?',(eid,)).fetchone()
    if not e or not e['signed_file']: abort(404)
    p=SIGNED_DIR/e['signed_file']
    if not p.exists(): abort(404)
    return send_file(p,as_attachment=True,download_name=secure_filename(e['title'])+'_firmado.pdf')

@app.route('/templates',methods=['GET','POST'])
@login_required
def templates_page():
    if request.method=='POST':
        try:
            name=request.form.get('name','').strip()
            if not name: raise ValueError('Escribe un nombre para la plantilla.')
            f=save_upload(request.files.get('pdf'),TEMPLATE_DIR); tid=uuid.uuid4().hex
            with db() as c: c.execute('INSERT INTO templates VALUES(?,?,?,?)',(tid,name,f.name,now()))
            flash('Plantilla PDF guardada correctamente.')
        except Exception as e: flash(str(e),'error')
        return redirect(url_for('templates_page'))
    with db() as c: rows=c.execute('SELECT * FROM templates ORDER BY created_at DESC').fetchall()
    body='''<div class="welcome">Plantillas de documentos</div><div class="panel"><h2>Registrar plantilla PDF</h2><form method="post" enctype="multipart/form-data"><label>Nombre de plantilla</label><input name="name" required placeholder="Contrato sujeto a modalidad"><label>Archivo PDF base</label><input type="file" name="pdf" accept="application/pdf" required><button class="btn primary">Guardar plantilla</button></form></div><div class="panel"><h2>Plantillas disponibles</h2><table><tr><th>Nombre</th><th>Fecha</th></tr>'''
    for r in rows: body+=f"<tr><td>{r['name']}</td><td>{r['created_at']}</td></tr>"
    body+='</table><p class="muted small">En esta versión las plantillas se almacenan como PDF base; la sustitución automática de campos y los campos de firma posicionables se incorporan en una siguiente fase.</p></div>'
    return shell('Plantillas',body)

@app.route('/audit')
@login_required
def audit_page():
    with db() as c: rows=c.execute('SELECT * FROM audit ORDER BY id DESC LIMIT 500').fetchall()
    body='<div class="welcome">Registro de auditoría</div><div class="panel"><table><tr><th>Fecha</th><th>Documento</th><th>Evento</th><th>Actor</th><th>Detalle</th><th>IP</th></tr>'
    for r in rows: body+=f"<tr><td>{r['created_at']}</td><td>{(r['envelope_id'] or '')[:10]}</td><td>{r['event']}</td><td>{r['actor'] or '-'}</td><td>{r['detail'] or '-'}</td><td>{r['ip'] or '-'}</td></tr>"
    body+='</table></div>'
    return shell('Auditoría',body)

@app.route('/settings',methods=['GET','POST'])
@login_required
def settings_page():
    if request.method=='POST':
        old=request.form.get('old_password',''); new=request.form.get('new_password','')
        if len(new)<12: flash('La nueva contraseña debe tener al menos 12 caracteres.','error')
        else:
            with db() as c:
                u=c.execute('SELECT * FROM users WHERE username=?',(session['user'],)).fetchone()
                if u and check_password_hash(u['password_hash'],old):
                    c.execute('UPDATE users SET password_hash=? WHERE username=?',(generate_password_hash(new),session['user']))
                    flash('Contraseña actualizada.')
                else: flash('La contraseña actual no coincide.','error')
    smtp='Configurado' if all(os.environ.get(x) for x in ('SMTP_HOST','SMTP_USER','SMTP_PASSWORD')) else 'No configurado'
    body=f'''<div class="welcome">Configuración</div><div class="panel"><h2>Cambiar contraseña de administrador</h2><form method="post"><label>Contraseña actual</label><input type="password" name="old_password" required><label>Nueva contraseña (mínimo 12 caracteres)</label><input type="password" name="new_password" required><button class="btn primary">Actualizar contraseña</button></form></div><div class="panel"><h2>Correo saliente</h2><p>Estado SMTP: <b>{smtp}</b></p><p class="muted">Configura SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD y SMTP_FROM como variables de entorno. Nunca guardes contraseñas de correo directamente en el código.</p><h2>Datos del sistema</h2><p>Carpeta de datos: {DATA_DIR}</p><p>Tamaño máximo PDF: {MAX_MB} MB</p></div>'''
    return shell('Configuración',body)


@app.route('/envelope/<eid>/fields',methods=['GET'])
@login_required
def signature_fields_page(eid):
    with db() as c:
        env=c.execute('SELECT * FROM envelopes WHERE id=?',(eid,)).fetchone()
        signers=c.execute('SELECT * FROM signers WHERE envelope_id=? ORDER BY position',(eid,)).fetchall()
        fields=c.execute('SELECT f.*,s.name signer_name FROM signature_fields f JOIN signers s ON s.id=f.signer_id WHERE f.envelope_id=? ORDER BY f.id',(eid,)).fetchall()
    if not env: abort(404)
    if env['status'] != 'BORRADOR':
        flash('El documento ya fue enviado; no se pueden cambiar sus campos.','error')
        return redirect(url_for('envelope_detail',eid=eid))
    with fitz.open(UPLOAD_DIR/env['original_file']) as pdf: pages=pdf.page_count
    signer_options=''.join(f"<option value='{sg['id']}'>{sg['position']}. {html_escape(sg['name'])} · {html_escape(sg['email'])}</option>" for sg in signers)
    field_rows=''
    for f in fields:
        field_rows+=f"<tr><td>{html_escape(f['signer_name'])}</td><td>{f['field_type']}</td><td>{f['page_num']+1}</td><td><form method='post' action='{url_for('delete_signature_field',eid=eid,fid=f['id'])}'><button class='btn red' onclick=\"return confirm('¿Eliminar este campo?')\">Eliminar</button></form></td></tr>"
    body=f"""<div class="welcome">Añadir campos al documento</div>
    <div class="wizard-steps"><span class="wizard-step">1 · Documento y destinatarios</span><span class="wizard-step active">2 · Campos de firma</span><span class="wizard-step">3 · Revisar y enviar</span></div>
    <div class="panel"><h2>{html_escape(env['title'])}</h2><p class="muted">Arrastra un campo desde la columna izquierda hasta el lugar exacto del contrato. En celular, toca primero el campo y luego toca la página.</p>
      <div class="editor-toolbar"><label>Firmante</label><select id="signerSelect">{signer_options}</select><label>Página</label><select id="pageSelect">"""
    for pnum in range(pages): body+=f"<option value='{pnum}'>Página {pnum+1} de {pages}</option>"
    body+=f"""</select><span class="muted small">{pages} páginas PDF</span></div>
      <div class="field-editor">
        <aside class="field-palette panel">
          <h2>Campos estándar</h2>
          <div class="field-tools">
            <button type="button" class="field-tool" draggable="true" data-type="FIRMA">✍ Firma</button>
            <button type="button" class="field-tool" draggable="true" data-type="INICIALES">Ａ Iniciales</button>
            <button type="button" class="field-tool" draggable="true" data-type="FECHA">▦ Fecha de firma</button>
            <button type="button" class="field-tool" draggable="true" data-type="NOMBRE">♙ Nombre</button>
            <button type="button" class="field-tool" draggable="true" data-type="CORREO">✉ Correo electrónico</button>
            <button type="button" class="field-tool" draggable="true" data-type="EMPRESA">▣ Empresa</button>
          </div>
          <p class="muted small">Selecciona el firmante antes de colocar los campos. Cada campo queda asignado a esa persona.</p>
          <div id="activeField" class="notice small">Campo seleccionado: Firma</div>
        </aside>
        <section class="pdf-stage">
          <div class="pdf-canvas-wrap" id="pdfWrap">
            <img id="pdfPage" src="{url_for('pdf_page_image',eid=eid,page_num=0)}" alt="Vista previa del contrato PDF">
            <div id="fieldOverlay"></div>
          </div>
          <p class="mobile-hint muted small">En móvil: selecciona un tipo de campo y toca el documento para colocarlo.</p>
          <p class="muted small">Las ubicaciones se guardan en coordenadas relativas a cada página.</p>
        </section>
      </div>
    </div>
    <div class="panel"><h2>Campos colocados</h2><div style="overflow-x:auto"><table><tr><th>Firmante</th><th>Campo</th><th>Página</th><th>Acción</th></tr>{field_rows or '<tr><td colspan="4" class="muted">Todavía no has colocado campos.</td></tr>'}</table></div></div>
    <div class="panel"><h2>3. Revisar y enviar</h2>
      <p>Coloca al menos un campo de firma para cada destinatario. Se enviará primero al firmante 1; el siguiente recibirá su enlace cuando firme la persona anterior.</p>
      <form method="post" action="{url_for('send_envelope',eid=eid)}" onsubmit="return confirm('¿Confirmas que el documento está listo y deseas enviar la solicitud al primer firmante?')">
        <button class="btn primary" type="submit">✓ Confirmar y enviar a firmar</button>
        <a class="btn" href="{url_for('envelope_detail',eid=eid)}">Guardar y salir</a>
      </form>
    </div>
    <script>
    const eid={json.dumps(eid)}, img=document.getElementById('pdfPage'), wrap=document.getElementById('pdfWrap'), overlay=document.getElementById('fieldOverlay');
    let activeType='FIRMA', currentPage=0;
    const existing={json.dumps([{'id':int(f['id']),'signer_id':int(f['signer_id']),'page_num':int(f['page_num']),'x':float(f['x']),'y':float(f['y']),'w':float(f['w']),'h':float(f['h']),'field_type':f['field_type'],'name':f['signer_name']} for f in fields])};
    function fieldLabel(t){{return {{FIRMA:'Firma',INICIALES:'Iniciales',FECHA:'Fecha',NOMBRE:'Nombre',CORREO:'Correo',EMPRESA:'Empresa'}}[t]||t}}
    function selectField(t){{activeType=t;document.getElementById('activeField').textContent='Campo seleccionado: '+fieldLabel(t)}}
    document.querySelectorAll('.field-tool').forEach(b=>{{b.addEventListener('dragstart',e=>{{e.dataTransfer.setData('text/plain',b.dataset.type);activeType=b.dataset.type}});b.addEventListener('click',()=>selectField(b.dataset.type))}});
    document.getElementById('pageSelect').addEventListener('change',e=>{{currentPage=Number(e.target.value);img.src='/envelope/'+eid+'/page/'+currentPage+'.png';renderFields()}});
    function renderFields(){{overlay.innerHTML='';overlay.style.position='absolute';overlay.style.inset='0';existing.filter(f=>f.page_num===currentPage).forEach(f=>{{const el=document.createElement('div');el.className='placed-field';el.style.left=(f.x*100)+'%';el.style.top=(f.y*100)+'%';el.style.width=(f.w*100)+'%';el.style.height=Math.max(4,f.h*100)+'%';el.textContent=fieldLabel(f.field_type)+' · '+f.name.split(' ')[0];const del=document.createElement('button');del.type='button';del.textContent='×';del.title='Eliminar campo';del.onclick=()=>{{if(confirm('¿Eliminar campo?'))fetch('/envelope/'+eid+'/fields/'+f.id+'/delete',{{method:'POST'}}).then(()=>location.reload())}};el.appendChild(del);overlay.appendChild(el)}})}}
    async function addField(type,x,y){{const signer=Number(document.getElementById('signerSelect').value);const r=await fetch('/envelope/'+eid+'/fields/add',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{signer_id:signer,page_num:currentPage,x,y,field_type:type}})}});const data=await r.json();if(!r.ok){{alert(data.error||'No se pudo guardar el campo');return}}existing.push(data.field);renderFields()}}
    function placeAt(clientX,clientY,type){{const r=img.getBoundingClientRect();const x=Math.max(0,Math.min(.95,(clientX-r.left)/r.width-.02)),y=Math.max(0,Math.min(.95,(clientY-r.top)/r.height-.025));addField(type||activeType,x,y)}}
    wrap.addEventListener('dragover',e=>e.preventDefault());wrap.addEventListener('drop',e=>{{e.preventDefault();placeAt(e.clientX,e.clientY,e.dataTransfer.getData('text/plain')||activeType)}});
    wrap.addEventListener('click',e=>{{if(e.target.closest('.placed-field'))return;placeAt(e.clientX,e.clientY,activeType)}});
    renderFields();
    </script>"""
    return shell('Añadir campos',body)


@app.route('/envelope/<eid>/fields/add',methods=['POST'])
@login_required
def add_signature_field(eid):
    try:
        data=request.get_json(force=True); signer_id=int(data.get('signer_id')); page_num=int(data.get('page_num'))
        x=float(data.get('x')); y=float(data.get('y')); field_type=data.get('field_type','FIRMA')
        if field_type not in ('FIRMA','INICIALES','FECHA','NOMBRE','CORREO','EMPRESA'): raise ValueError('Tipo de campo no válido.')
        with db() as c:
            env=c.execute('SELECT * FROM envelopes WHERE id=?',(eid,)).fetchone()
            sg=c.execute('SELECT * FROM signers WHERE id=? AND envelope_id=?',(signer_id,eid)).fetchone()
        if not env or not sg: raise ValueError('Documento o firmante no válido.')
        if env['status']!='BORRADOR': raise ValueError('El sobre ya fue enviado; no se puede editar.')
        with fitz.open(UPLOAD_DIR/env['original_file']) as pdf:
            if page_num<0 or page_num>=pdf.page_count: raise ValueError('Página no válida.')
        if not (0<=x<=.95 and 0<=y<=.95): raise ValueError('Ubicación fuera de página.')
        w,h=(.27,.065) if field_type=='FIRMA' else ((.15,.06) if field_type=='INICIALES' else ((.28,.05) if field_type in ('CORREO','EMPRESA') else (.20,.05)))
        with db() as c:
            cur=c.execute('INSERT INTO signature_fields(envelope_id,signer_id,page_num,x,y,w,h,field_type,required) VALUES(?,?,?,?,?,?,?,?,1)',(eid,signer_id,page_num,x,y,w,h,field_type))
            fid=cur.lastrowid
        audit(eid,'CAMPO_COLOCADO',session['user'],f'{field_type}; firmante={sg["name"]}; página={page_num+1}')
        return {'field':{'id':fid,'signer_id':signer_id,'page_num':page_num,'x':x,'y':y,'w':w,'h':h,'field_type':field_type,'name':sg['name']}},200
    except Exception as ex:
        return {'error':str(ex)},400


@app.route('/envelope/<eid>/fields/<int:fid>/delete',methods=['POST'])
@login_required
def delete_signature_field(eid,fid):
    with db() as c:
        field=c.execute('SELECT * FROM signature_fields WHERE id=? AND envelope_id=?',(fid,eid)).fetchone()
        if not field: abort(404)
        env=c.execute('SELECT status FROM envelopes WHERE id=?',(eid,)).fetchone()
        if not env or env['status']!='BORRADOR': abort(403)
        c.execute('DELETE FROM signature_fields WHERE id=?',(fid,))
    audit(eid,'CAMPO_ELIMINADO',session['user'],f'Campo {fid}')
    return {'ok':True}


@app.route('/envelope/<eid>/send',methods=['POST'])
@login_required
def send_envelope(eid):
    with db() as c:
        env=c.execute('SELECT * FROM envelopes WHERE id=?',(eid,)).fetchone()
        signers=c.execute('SELECT * FROM signers WHERE envelope_id=? ORDER BY position',(eid,)).fetchall()
        counts=c.execute('SELECT signer_id,COUNT(*) n FROM signature_fields WHERE envelope_id=? AND field_type="FIRMA" GROUP BY signer_id',(eid,)).fetchall()
    if not env or not signers: abort(404)
    if env['status']!='BORRADOR':
        flash('Este documento ya fue enviado o procesado.','error')
        return redirect(url_for('envelope_detail',eid=eid))
    have={int(x['signer_id']) for x in counts}
    missing=[x['name'] for x in signers if int(x['id']) not in have]
    if missing:
        flash('Falta colocar al menos un campo Firma para: '+', '.join(missing),'error')
        return redirect(url_for('signature_fields_page',eid=eid))
    token=secrets.token_urlsafe(36); digest=hashlib.sha256(token.encode()).hexdigest()
    with db() as c:
        c.execute('UPDATE signers SET token_hash=? WHERE id=?',(digest,signers[0]['id']))
        c.execute("UPDATE envelopes SET status='PENDIENTE' WHERE id=?",(eid,))
    link=public_base_url()+url_for('sign_document',token=token)
    session['last_sign_link']={'envelope_id':eid,'url':link,'email':signers[0]['email']}
    ok,msg=(send_sign_email(signers[0]['email'],signers[0]['name'],env['title'],link,1,env['email_subject'],env['email_message']) if env['signing_mode'] in ('REMOTA','AMBAS') else (False,'Modalidad presencial: no se envió correo automáticamente.'))
    audit(eid,'SOBRE_ENVIADO',session['user'],msg)
    flash('Sobre enviado al primer firmante. '+msg, 'error' if not ok else '')
    return redirect(url_for('envelope_detail',eid=eid))


@app.route('/envelope/<eid>/page/<int:page_num>.png')
@login_required
def pdf_page_image(eid,page_num):
    with db() as c: env=c.execute('SELECT original_file FROM envelopes WHERE id=?',(eid,)).fetchone()
    if not env: abort(404)
    with fitz.open(UPLOAD_DIR/env['original_file']) as pdf:
        if page_num<0 or page_num>=pdf.page_count: abort(404)
        pix=pdf[page_num].get_pixmap(matrix=fitz.Matrix(1.3,1.3),alpha=False)
        data=pix.tobytes('png')
    return send_file(io.BytesIO(data),mimetype='image/png')


@app.route('/deleted')
@login_required
def deleted_page():
    with db() as c:
        rows=c.execute('SELECT * FROM envelopes WHERE deleted_at IS NOT NULL ORDER BY deleted_at DESC').fetchall()
    body='<div class="welcome">Acuerdos eliminados</div><div class="panel"><table><tr><th>Documento</th><th>Estado</th><th>Eliminado</th><th>Acción</th></tr>'
    for r in rows:
        body+=f"<tr><td>{html_escape(r['title'])}</td><td>{r['status']}</td><td>{r['deleted_at']}</td><td><form method='post' action='{url_for('restore_envelope',eid=r['id'])}'><button class='btn'>Restaurar</button></form></td></tr>"
    body+='</table></div>'
    return shell('Eliminados',body)

@app.route('/envelope/<eid>/action/<action>',methods=['POST'])
@login_required
def envelope_action(eid,action):
    with db() as c: env=c.execute('SELECT * FROM envelopes WHERE id=?',(eid,)).fetchone()
    if not env: abort(404)
    if action=='delete':
        with db() as c: c.execute('UPDATE envelopes SET deleted_at=? WHERE id=?',(now(),eid))
        audit(eid,'ACUERDO_ELIMINADO',session['user'],'Eliminación lógica')
    elif action=='void':
        with db() as c: c.execute("UPDATE envelopes SET status='ANULADO' WHERE id=?",(eid,))
        audit(eid,'ACUERDO_ANULADO',session['user'],'Solicitud anulada')
    elif action=='remind':
        nxt=next_pending(eid)
        if not nxt: flash('No hay firmantes pendientes.','error')
        else:
            token=secrets.token_urlsafe(36); digest=hashlib.sha256(token.encode()).hexdigest()
            with db() as c: c.execute('UPDATE signers SET token_hash=? WHERE id=?',(digest,nxt['id']))
            link=public_base_url()+url_for('sign_document',token=token)
            session['last_sign_link']={'envelope_id':eid,'url':link,'email':nxt['email']}
            ok,msg=send_sign_email(nxt['email'],nxt['name'],env['title'],link,nxt['position'],env['email_subject'],env['email_message'])
            audit(eid,'RECORDATORIO_ENVIADO',session['user'],msg); flash(msg,'error' if not ok else '')
    elif action=='copy':
        with db() as c: signers=c.execute('SELECT name,email FROM signers WHERE envelope_id=? ORDER BY position',(eid,)).fetchall()
        eid2=uuid.uuid4().hex; created=now(); expires=(datetime.now(timezone.utc)+timedelta(days=14)).isoformat(timespec='seconds')
        first=None
        with db() as c:
            c.execute('''INSERT INTO envelopes(id,title,company,description,original_file,status,created_at,created_by,expires_at,signing_mode,category,email_subject,email_message)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',(eid2,env['title']+' (copia)',env['company'],env['description'],env['original_file'],'PENDIENTE',created,session['user'],expires,env['signing_mode'],env['category'],env['email_subject'],env['email_message']))
            for pos,x in enumerate(signers,1):
                token=secrets.token_urlsafe(36); digest=hashlib.sha256(token.encode()).hexdigest()
                c.execute('INSERT INTO signers(envelope_id,name,email,position,token_hash,status) VALUES(?,?,?,?,?,?)',(eid2,x['name'],x['email'],pos,digest,'PENDIENTE'))
                if pos==1: first=token
        link=public_base_url()+url_for('sign_document',token=first)
        ok,msg=send_sign_email(signers[0]['email'],signers[0]['name'],env['title']+' (copia)',link,1,env['email_subject'],env['email_message'])
        audit(eid2,'ACUERDO_COPIADO',session['user'],msg)
        return redirect(url_for('envelope_detail',eid=eid2))
    else: abort(400)
    return redirect(url_for('envelope_detail',eid=eid))

@app.route('/envelope/<eid>/restore',methods=['POST'])
@login_required
def restore_envelope(eid):
    with db() as c: c.execute('UPDATE envelopes SET deleted_at=NULL WHERE id=?',(eid,))
    audit(eid,'ACUERDO_RESTAURADO',session['user'],'Restaurado')
    return redirect(url_for('deleted_page'))

@app.route('/folders',methods=['GET','POST'])
@login_required
def folders_page():
    if request.method=='POST':
        name=request.form.get('name','').strip()
        if name:
            try:
                with db() as c: c.execute('INSERT INTO folders(id,name,created_at) VALUES(?,?,?)',(uuid.uuid4().hex,name,now()))
                flash('Carpeta creada.')
            except sqlite3.IntegrityError: flash('Ya existe una carpeta con ese nombre.','error')
        return redirect(url_for('folders_page'))
    with db() as c: rows=c.execute('SELECT f.*,COUNT(e.id) total FROM folders f LEFT JOIN envelopes e ON e.folder_id=f.id AND e.deleted_at IS NULL GROUP BY f.id ORDER BY f.name').fetchall()
    body='<div class="welcome">Carpetas</div><div class="panel"><form method="post"><label>Nueva carpeta</label><input name="name" required placeholder="Contratos 2026"><button class="btn primary">Crear carpeta</button></form></div><div class="panel"><table><tr><th>Carpeta</th><th>Acuerdos</th></tr>'
    for r in rows: body+=f"<tr><td>{html_escape(r['name'])}</td><td>{r['total']}</td></tr>"
    body+='</table></div>'
    return shell('Carpetas',body)

@app.route('/organizations',methods=['GET','POST'])
@login_required
def organizations_page():
    if request.method=='POST':
        name=request.form.get('name','').strip(); tax=request.form.get('tax_id','').strip()
        if name:
            try:
                with db() as c: c.execute('INSERT INTO organizations(id,name,tax_id,created_at) VALUES(?,?,?,?)',(uuid.uuid4().hex,name,tax,now()))
                flash('Organización registrada.')
            except sqlite3.IntegrityError: flash('La organización ya existe.','error')
        return redirect(url_for('organizations_page'))
    with db() as c: rows=c.execute('SELECT * FROM organizations ORDER BY name').fetchall()
    body='<div class="welcome">Organizaciones / empresas</div><div class="panel"><form method="post" class="grid2"><div><label>Razón social</label><input name="name" required></div><div><label>RUC</label><input name="tax_id" maxlength="11"></div><button class="btn primary">Registrar organización</button></form></div><div class="panel"><table><tr><th>Empresa</th><th>RUC</th><th>Creación</th></tr>'
    for r in rows: body+=f"<tr><td>{html_escape(r['name'])}</td><td>{html_escape(r['tax_id'] or '-')}</td><td>{r['created_at']}</td></tr>"
    body+='</table></div>'
    return shell('Organizaciones',body)

@app.route('/workflows',methods=['GET','POST'])
@login_required
def workflows_page():
    if request.method=='POST':
        name=request.form.get('name','').strip(); spec=request.form.get('signer_spec','').strip()
        if not name or not spec: flash('Completa nombre y secuencia de firmantes.','error')
        else:
            with db() as c: c.execute('INSERT INTO workflows(id,name,signer_spec,created_at) VALUES(?,?,?,?)',(uuid.uuid4().hex,name,spec,now()))
            flash('Flujo guardado.')
        return redirect(url_for('workflows_page'))
    with db() as c: rows=c.execute('SELECT * FROM workflows ORDER BY created_at DESC').fetchall()
    body='<div class="welcome">Flujos de trabajo</div><div class="panel"><form method="post"><label>Nombre del flujo</label><input name="name" required><label>Secuencia (Nombre | correo por línea)</label><textarea name="signer_spec" required></textarea><button class="btn primary">Guardar flujo</button></form></div><div class="panel"><table><tr><th>Flujo</th><th>Secuencia</th><th>Fecha</th></tr>'
    for r in rows: body+=f"<tr><td>{html_escape(r['name'])}</td><td><pre>{html_escape(r['signer_spec'])}</pre></td><td>{r['created_at']}</td></tr>"
    body+='</table><p class="muted small">Las secuencias se guardan como plantillas de flujo. La aplicación automática de flujos a sobres se deja para una fase posterior.</p></div>'
    return shell('Flujos de trabajo',body)

@app.route('/bulk',methods=['GET','POST'])
@login_required
def bulk_page():
    if request.method=='POST':
        batch_id=uuid.uuid4().hex
        try:
            title=request.form.get('title','').strip(); company=request.form.get('company','').strip()
            pdf=save_upload(request.files.get('pdf'),UPLOAD_DIR); csvfile=request.files.get('csv')
            if not csvfile or not csvfile.filename.lower().endswith('.csv'): raise ValueError('Adjunta CSV con columnas nombre,email.')
            import csv, io as _io
            rows=list(csv.DictReader(_io.StringIO(csvfile.stream.read().decode('utf-8-sig'))))
            if not rows: raise ValueError('CSV sin destinatarios.')
            valid=[]
            for row in rows:
                name=(row.get('nombre') or row.get('name') or '').strip()
                email=(row.get('email') or row.get('correo') or '').strip()
                if name and re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',email): valid.append((name,email))
            if not valid: raise ValueError('No hay destinatarios válidos. Usa columnas nombre,email.')
            if len(valid)>500: raise ValueError('Máximo 500 destinatarios por lote.')
            with db() as c: c.execute('INSERT INTO bulk_batches(id,name,total,created_at,created_by) VALUES(?,?,?,?,?)',(batch_id,title,len(valid),now(),session['user']))
            for name,email in valid:
                eid=uuid.uuid4().hex; created=now(); expires=(datetime.now(timezone.utc)+timedelta(days=14)).isoformat(timespec='seconds')
                token=secrets.token_urlsafe(36); digest=hashlib.sha256(token.encode()).hexdigest()
                with db() as c:
                    c.execute('''INSERT INTO envelopes(id,title,company,description,original_file,status,created_at,created_by,expires_at,signing_mode,category,batch_id)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',(eid,title+' - '+name,company,'Envío masivo',pdf.name,'PENDIENTE',created,session['user'],expires,'REMOTA','Otros',batch_id))
                    c.execute('INSERT INTO signers(envelope_id,name,email,position,token_hash,status) VALUES(?,?,?,?,?,?)',(eid,name,email,1,digest,'PENDIENTE'))
                link=public_base_url()+url_for('sign_document',token=token)
                ok,msg=send_sign_email(email,name,title,link,1)
                audit(eid,'ENVIO_MASIVO',session['user'],msg)
            flash(f'Lote procesado: {len(valid)} acuerdos individuales creados. Revisa la configuración SMTP.')
        except Exception as ex: flash(str(ex),'error')
        return redirect(url_for('bulk_page'))
    with db() as c: batches=c.execute('SELECT * FROM bulk_batches ORDER BY created_at DESC LIMIT 50').fetchall()
    body='<div class="welcome">Envío masivo</div><div class="panel"><h2>Un documento individual por trabajador</h2><p>Sube un PDF y un CSV con columnas <b>nombre,email</b>. Cada destinatario recibirá un enlace privado distinto.</p><form method="post" enctype="multipart/form-data"><label>Nombre del documento</label><input name="title" required><label>Empresa</label><input name="company"><label>PDF</label><input type="file" name="pdf" accept="application/pdf" required><label>Destinatarios CSV</label><input type="file" name="csv" accept=".csv" required><button class="btn primary">Procesar lote</button></form><p class="notice small">Prueba primero con dos correos internos. El envío requiere SMTP configurado.</p></div><div class="panel"><h2>Lotes recientes</h2><table><tr><th>Lote</th><th>Total</th><th>Fecha</th></tr>'
    for b in batches: body+=f"<tr><td>{html_escape(b['name'])}</td><td>{b['total']}</td><td>{b['created_at']}</td></tr>"
    body+='</table></div>'
    return shell('Envío masivo',body)

@app.route('/powerforms',methods=['GET','POST'])
@login_required
def powerforms_page():
    if request.method=='POST':
        name=request.form.get('name','').strip(); company=request.form.get('company','').strip(); template_id=request.form.get('template_id','')
        with db() as c: template=c.execute('SELECT * FROM templates WHERE id=?',(template_id,)).fetchone()
        if not name or not template: flash('Selecciona nombre y plantilla.','error')
        else:
            token=secrets.token_urlsafe(28)
            with db() as c: c.execute('INSERT INTO powerforms(id,name,template_id,token,company,active,created_at) VALUES(?,?,?,?,?,1,?)',(uuid.uuid4().hex,name,template_id,token,company,now()))
            flash('Formulario público creado.')
        return redirect(url_for('powerforms_page'))
    with db() as c:
        forms=c.execute('SELECT p.*,t.name template_name FROM powerforms p JOIN templates t ON t.id=p.template_id ORDER BY p.created_at DESC').fetchall()
        templates=c.execute('SELECT * FROM templates ORDER BY name').fetchall()
    body='<div class="welcome">PowerForms</div><div class="panel"><h2>Formulario público desde plantilla</h2><form method="post"><label>Nombre del formulario</label><input name="name" required><label>Empresa</label><input name="company"><label>Plantilla PDF</label><select name="template_id" required>'
    for t in templates: body+=f"<option value='{t['id']}'>{html_escape(t['name'])}</option>"
    body+='</select><button class="btn primary">Crear enlace público</button></form></div><div class="panel"><table><tr><th>Formulario</th><th>Plantilla</th><th>Enlace público</th></tr>'
    for f in forms: body+=f"<tr><td>{html_escape(f['name'])}</td><td>{html_escape(f['template_name'])}</td><td><a target='_blank' href='{public_base_url()}/p/{f['token']}'>Abrir formulario</a></td></tr>"
    body+='</table><p class="muted small">Formulario público de inicio de solicitud; no incorpora verificación fuerte de identidad.</p></div>'
    return shell('PowerForms',body)

@app.route('/p/<token>',methods=['GET','POST'])
def public_powerform(token):
    with db() as c:
        p=c.execute('SELECT p.*,t.file_name,t.name template_name FROM powerforms p JOIN templates t ON t.id=p.template_id WHERE p.token=? AND p.active=1',(token,)).fetchone()
    if not p: abort(404)
    if request.method=='POST':
        name=request.form.get('name','').strip(); email=request.form.get('email','').strip()
        if not name or not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',email): flash('Ingresa nombre y correo válido.','error')
        else:
            eid=uuid.uuid4().hex; created=now(); expires=(datetime.now(timezone.utc)+timedelta(days=14)).isoformat(timespec='seconds')
            token2=secrets.token_urlsafe(36); digest=hashlib.sha256(token2.encode()).hexdigest()
            with db() as c:
                c.execute('''INSERT INTO envelopes(id,title,company,description,original_file,status,created_at,created_by,expires_at,signing_mode,category)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)''',(eid,p['template_name'],p['company'],'Iniciado desde PowerForm',p['file_name'],'PENDIENTE',created,'PowerForm',expires,'REMOTA','Otros'))
                c.execute('INSERT INTO signers(envelope_id,name,email,position,token_hash,status) VALUES(?,?,?,?,?,?)',(eid,name,email,1,digest,'PENDIENTE'))
            link=public_base_url()+url_for('sign_document',token=token2)
            ok,msg=send_sign_email(email,name,p['template_name'],link,1)
            audit(eid,'POWERFORM_INICIADO','PowerForm',msg)
            return shell('Solicitud creada',f"<div class='signbox'><h2>Solicitud registrada</h2><p>Se envió una invitación al correo indicado.</p></div>",False)
    body=f"<div class='signbox'><h1>{html_escape(p['name'])}</h1><p>Completa tus datos para recibir una solicitud de firma.</p><form method='post'><label>Nombre completo</label><input name='name' required><label>Correo electrónico</label><input type='email' name='email' required><button class='btn primary'>Continuar</button></form></div>"
    return shell('Formulario',body,False)

@app.route('/perspectives')
@login_required
def perspectives_page():
    with db() as c:
        rows=c.execute("SELECT status,COUNT(*) n FROM envelopes WHERE deleted_at IS NULL GROUP BY status").fetchall()
        total=c.execute("SELECT COUNT(*) n FROM envelopes WHERE deleted_at IS NULL").fetchone()['n']
        monthly=c.execute("SELECT substr(created_at,1,7) mes,COUNT(*) n FROM envelopes WHERE deleted_at IS NULL GROUP BY substr(created_at,1,7) ORDER BY mes DESC LIMIT 12").fetchall()
        cat=c.execute("SELECT COALESCE(category,'Otros') category,COUNT(*) n FROM envelopes WHERE deleted_at IS NULL GROUP BY category").fetchall()
    body=f"<div class='welcome'>Perspectivas e informes</div><div class='cards'><div class='card'>Acuerdos registrados<div class='metric'>{total}</div></div>"
    for r in rows: body+=f"<div class='card'>{html_escape(r['status'])}<div class='metric'>{r['n']}</div></div>"
    body+="</div><div class='panel'><h2>Acuerdos por estado</h2><table><tr><th>Estado</th><th>Cantidad</th></tr>"
    for r in rows: body+=f"<tr><td>{html_escape(r['status'])}</td><td>{r['n']}</td></tr>"
    body+="</table><h2>Actividad mensual</h2><table><tr><th>Mes</th><th>Acuerdos</th></tr>"
    for r in monthly: body+=f"<tr><td>{r['mes']}</td><td>{r['n']}</td></tr>"
    body+="</table><h2>Acuerdos por categoría</h2><table><tr><th>Categoría</th><th>Cantidad</th></tr>"
    for r in cat: body+=f"<tr><td>{html_escape(r['category'])}</td><td>{r['n']}</td></tr>"
    body+="</table><a class='btn' href='/audit'>Ver auditoría</a></div>"
    return shell('Perspectivas',body)



@app.errorhandler(413)
def too_large(e): return shell('Archivo grande',f'<div class="signbox"><h2>El archivo supera el límite de {MAX_MB} MB.</h2></div>',logged()),413

init_db()

if __name__=='__main__':
    init_db()
    print('DOCUSING iniciado. Abra http://127.0.0.1:5000')
    print(f'Usuario inicial: {ADMIN_USER}')
    if not env_value('DOCUSING_ADMIN_PASSWORD', 'AORIX_ADMIN_PASSWORD'):
        print(f'Contraseña inicial generada (guárdela ahora): {ADMIN_PASSWORD}')
    print('Cambie la contraseña desde Administración antes de usar documentos reales.')
    # Para producción, ejecutar detrás de un servidor WSGI y HTTPS; no usar debug.
    app.run(host=env_value('DOCUSING_HOST', 'AORIX_HOST', '127.0.0.1'),port=int(env_value('DOCUSING_PORT', 'AORIX_PORT', '5000')),debug=False)
