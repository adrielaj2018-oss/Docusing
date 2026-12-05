# -*- coding: utf-8 -*-
"""GESTIÓN DOCUMENTAL RRHH - gestor de documentos y firmas electrónicas.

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
DATA_DIR = Path(os.environ.get('AORIX_SIGN_DATA', '/var/data/Gestion_Documental_RRHH' if os.environ.get('RENDER') else APP_DIR / 'Gestion_Documental_RRHH_Data')).resolve()
UPLOAD_DIR = DATA_DIR / 'documentos'
SIGNED_DIR = DATA_DIR / 'firmados'
TEMPLATE_DIR = DATA_DIR / 'plantillas'
for folder in (DATA_DIR, UPLOAD_DIR, SIGNED_DIR, TEMPLATE_DIR): folder.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / 'gestion_documental_rrhh.db'
MAX_MB = int(os.environ.get('MAX_UPLOAD_MB', '25'))
ALLOWED = {'.pdf'}
APP_SECRET = os.environ.get('AORIX_SECRET_KEY') or os.environ.get('SECRET_KEY') or secrets.token_hex(32)
ADMIN_USER = os.environ.get('AORIX_ADMIN_USER', 'admin')
ADMIN_PASSWORD = os.environ.get('AORIX_ADMIN_PASSWORD') or secrets.token_urlsafe(14)
PUBLIC_BASE_URL = os.environ.get('AORIX_PUBLIC_URL', '').rstrip('/')

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
app.secret_key = APP_SECRET
app.config['MAX_CONTENT_LENGTH'] = MAX_MB * 1024 * 1024
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = (os.environ.get('AORIX_HTTPS', '0') == '1' or bool(os.environ.get('RENDER')))


def public_base_url():
    """Use configured URL, or infer HTTPS host from Render's proxied request."""
    return PUBLIC_BASE_URL or request.url_root.rstrip('/')

CSS = '''
:root{--navy:#0b2744;--blue:#123c62;--pale:#eaf1f8;--green:#198754;--red:#c0392b;--ink:#172b3f;--muted:#64748b}
*{box-sizing:border-box}body{margin:0;background:#f4f7fb;color:var(--ink);font:15px Arial,sans-serif}
header{background:var(--navy);color:white;padding:22px 3.5%;display:flex;justify-content:space-between;align-items:center;gap:20px}
.brand{font-size:25px;font-weight:800;letter-spacing:.3px}.brand small{display:block;font-size:12px;color:#a8d9c0;margin-top:6px;font-weight:600}
.subnav{background:#edf2f7;padding:10px 3.5%;display:flex;gap:8px;flex-wrap:wrap}.subnav a{font-size:13px}nav{background:#dce8f4;padding:12px 3.5%;display:flex;gap:8px;flex-wrap:wrap}nav a,.btn{border:0;border-radius:6px;background:white;color:#12324f;padding:10px 15px;text-decoration:none;font-weight:700;cursor:pointer;display:inline-block}nav a:hover,.btn:hover{background:#d9e8f6}
main{max-width:1500px;margin:24px auto;padding:0 22px}.welcome{font-size:24px;font-weight:700;margin:8px 0 20px}.cards{display:grid;grid-template-columns:repeat(4,minmax(150px,1fr));gap:15px;margin:18px 0}.card,.panel{background:white;border:1px solid #e2e8f0;border-radius:12px;padding:18px;box-shadow:0 2px 8px #0b27440b}.metric{font-size:30px;font-weight:800;margin-top:8px}.muted{color:var(--muted)}.panel{margin:18px 0}.panel h2{margin:0 0 16px;font-size:19px}
input,select,textarea{width:100%;padding:11px;border:1px solid #cbd5e1;border-radius:6px;font:inherit;margin:5px 0 12px}label{font-weight:700;font-size:13px}textarea{min-height:90px}.grid2{display:grid;grid-template-columns:1fr 1fr;gap:15px}.btn.primary{background:var(--navy);color:white}.btn.green{background:var(--green);color:white}.btn.red{background:#fff0ef;color:var(--red)}table{width:100%;border-collapse:collapse;background:white}th,td{text-align:left;padding:12px 10px;border-bottom:1px solid #e5eaf0;font-size:13px}th{background:#f0f5fa;color:#30465b}.pill{border-radius:30px;padding:5px 9px;background:#e8eef5;font-size:11px;font-weight:800}.pill.done{background:#e4f5eb;color:#167345}.pill.pending{background:#fff3d9;color:#936300}.pill.rejected{background:#fde8e7;color:#ae3028}.flash{padding:12px 15px;border-radius:7px;background:#e6f4eb;margin:12px 0}.error{background:#fde8e7}.footer{padding:20px;text-align:center;color:#718096;font-size:12px}
.signbox{max-width:850px;margin:30px auto;padding:24px;background:white;border-radius:12px}.signature{border:2px dashed #9aabba;border-radius:8px;width:100%;height:180px;touch-action:none;background:#fff}.actions{display:flex;gap:8px;flex-wrap:wrap}.small{font-size:12px}.danger{color:#a12d27}.notice{background:#fff8e6;border-left:4px solid #e1a72b;padding:12px;margin:14px 0}
@media(max-width:800px){.cards{grid-template-columns:1fr 1fr}.grid2{grid-template-columns:1fr}header{align-items:flex-start;flex-direction:column}main{padding:0 12px}table{display:block;overflow-x:auto}}
'''

BASE = '''<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{{ title }} | GESTIÓN DOCUMENTAL RRHH</title><style>''' + CSS + '''</style></head><body>
<header><div class="brand">GESTIÓN DOCUMENTAL RRHH <small>GESTIÓN DE DOCUMENTOS Y FIRMAS</small></div><div>{{ header_right|safe }}</div></header>
{% if nav %}<nav><a href="{{ url_for('dashboard') }}">Panel principal</a><a href="{{ url_for('new_envelope') }}">Enviar a firmar</a><a href="{{ url_for('templates_page') }}">Plantillas</a><a href="{{ url_for('audit_page') }}">Auditoría</a><a href="{{ url_for('folders_page') }}">Carpetas</a><a href="{{ url_for('organizations_page') }}">Organizaciones</a><a href="{{ url_for('workflows_page') }}">Flujos</a><a href="{{ url_for('bulk_page') }}">Envío masivo</a><a href="{{ url_for('powerforms_page') }}">PowerForms</a><a href="{{ url_for('perspectives_page') }}">Perspectivas</a><a href="{{ url_for('settings_page') }}">Administración</a></nav>{% endif %}
{% if demo_mode %}<div style="background:#fff3cd;color:#664d03;padding:12px 3.5%;font-weight:700">MODO DEMOSTRACIÓN GRATUITA: no cargues contratos ni datos reales. Los archivos y registros pueden perderse al reiniciar o desplegar.</div>{% endif %}
<main>{% with messages=get_flashed_messages(with_categories=true) %}{% for cat,msg in messages %}<div class="flash {{ 'error' if cat=='error' else '' }}">{{ msg }}</div>{% endfor %}{% endwith %}{{ body|safe }}</main><div class="footer">GESTIÓN DOCUMENTAL RRHH · Prototipo de gestión de firma electrónica · Proteja sus credenciales y documentos</div></body></html>'''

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
        elif os.environ.get('AORIX_DEMO_MODE','0') == '1' and os.environ.get('AORIX_ADMIN_PASSWORD'):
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
    right = (f"Conectado: {session.get('user')} · <a style='color:white' href='{url_for('logout')}'>Cerrar sesión</a>" if logged() else '')
    return render_template_string(BASE,title=title,body=body,nav=nav,header_right=right, demo_mode=os.environ.get('AORIX_DEMO_MODE','0') == '1')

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

def add_signature_to_pdf(source,destination,signature_path,name,email,signed_at,placements=None):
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
            page.draw_rect(rect,color=(0.1,0.45,0.3),width=0.5,overlay=True)
    else:
        page=doc[-1]; rect=fitz.Rect(45,page.rect.height-145,min(page.rect.width-45,300),page.rect.height-65)
        page.insert_image(rect,filename=str(signature_path),keep_proportion=True,overlay=True)
        page.draw_line((rect.x0,rect.y1+4),(rect.x1,rect.y1+4),color=(0.15,0.2,0.27),width=0.7)
        page.insert_text((rect.x0,rect.y1+17),f'Firmado electrónicamente por: {name} ({email})',fontsize=7)
        page.insert_text((rect.x0,rect.y1+28),f'Fecha UTC: {signed_at}',fontsize=6)
    doc.set_metadata({**(doc.metadata or {}),'producer':'GESTIÓN DOCUMENTAL RRHH','subject':'Documento con evidencias de firma electrónica'})
    doc.save(destination,garbage=4,deflate=True); doc.close()

@app.route('/health')
def health():
    return {'status':'ok','application':'GESTIÓN DOCUMENTAL RRHH'}, 200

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
    body='''<div class="signbox"><h1>Acceso de administración</h1><p class="muted">Ingrese para gestionar documentos y solicitudes de firma.</p><form method="post"><label>Usuario</label><input name="username" required autofocus><label>Contraseña</label><input name="password" type="password" required><button class="btn primary">Ingresar</button></form><div class="notice small">Primera ejecución: usuario admin y contraseña definida en AORIX_ADMIN_PASSWORD. Cambie la contraseña antes de utilizar el sistema.</div></div>'''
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
            title=request.form.get('title','').strip(); company=request.form.get('company','').strip(); description=request.form.get('description','').strip(); signing_mode=request.form.get('signing_mode','AMBAS').upper()
            category=request.form.get('category','Otros'); subject=request.form.get('email_subject','').strip() or None
            custom_message=request.form.get('email_message','').strip() or None; expires_days=int(request.form.get('expires_days','14'))
            if not title: raise ValueError('Ingresa el nombre del documento.')
            if signing_mode not in ('REMOTA','PRESENCIAL','AMBAS'): raise ValueError('Modalidad de firma no válida.')
            raw=[x.strip() for x in request.form.get('signers','').splitlines() if x.strip()]
            signers=[]
            for line in raw:
                parts=[p.strip() for p in line.split('|')]
                if len(parts)!=2 or not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',parts[1]): raise ValueError('Cada firmante debe ir en una línea con formato Nombre | correo@empresa.com')
                signers.append((parts[0],parts[1]))
            if not signers: raise ValueError('Agrega al menos un firmante.')
            if len(signers)>20: raise ValueError('Máximo 20 firmantes por documento.')
            if expires_days < 1 or expires_days > 90: raise ValueError('La vigencia debe estar entre 1 y 90 días.')
            file=save_upload(request.files.get('pdf'),UPLOAD_DIR)
            eid=uuid.uuid4().hex; created=now(); expires=(datetime.now(timezone.utc)+timedelta(days=expires_days)).isoformat(timespec='seconds')
            with db() as c:
                c.execute('''INSERT INTO envelopes(id,title,company,description,original_file,signed_file,status,created_at,created_by,expires_at,completed_at,signing_mode,category,email_subject,email_message)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(eid,title,company,description,file.name,None,'PENDIENTE',created,session['user'],expires,None,signing_mode,category,subject,custom_message))
                for pos,(name,email) in enumerate(signers,1):
                    token=secrets.token_urlsafe(36); digest=hashlib.sha256(token.encode()).hexdigest()
                    c.execute('INSERT INTO signers(envelope_id,name,email,position,token_hash,status) VALUES(?,?,?,?,?,?)',(eid,name,email,pos,digest,'PENDIENTE'))
                    if pos==1: first_token=token
            audit(eid,'DOCUMENTO_CREADO',session['user'],f'{title}; firmantes={len(signers)}')
            link=public_base_url()+url_for('sign_document',token=first_token)
            session['last_sign_link']={'envelope_id':eid,'url':link}
            sent,msg=(send_sign_email(signers[0][1],signers[0][0],title,link,1,subject,custom_message) if signing_mode in ('REMOTA','AMBAS') else (False,'Modalidad presencial: firma desde la estación de RR. HH.'))
            audit(eid,'SOLICITUD_INICIAL_ENVIADA',session['user'],msg)
            flash('Documento creado. '+msg)
            return redirect(url_for('envelope_detail',eid=eid))
        except Exception as e: flash(str(e),'error')
    body='''<div class="welcome">Enviar documento a firmar</div><div class="panel"><form method="post" enctype="multipart/form-data"><div class="grid2"><div><label>Nombre del documento</label><input name="title" placeholder="Contrato de trabajo - Juan Pérez" required></div><div><label>Empresa</label><input name="company" placeholder="Nombre de la empresa"></div></div><label>Modalidad de firma</label><select name="signing_mode"><option value="AMBAS">Ambas: presencial y remota</option><option value="REMOTA">Remota: enlace al correo</option><option value="PRESENCIAL">Presencial: estación de RR. HH.</option></select><div class="grid2"><div><label>Categoría</label><select name="category"><option>Contratos de trabajo</option><option>Renovaciones</option><option>Adendas</option><option>Boletas</option><option>Liquidaciones</option><option>Declaraciones juradas</option><option>Otros</option></select></div><div><label>Vigencia del enlace (días)</label><input type="number" name="expires_days" value="14" min="1" max="90"></div></div><label>Descripción / referencia</label><textarea name="description" placeholder="Área, tipo de contrato, periodo, observaciones..."></textarea><div class="grid2"><div><label>Asunto del correo</label><input name="email_subject" placeholder="Firma requerida: contrato laboral"></div><div><label>Mensaje personalizado</label><input name="email_message" placeholder="Por favor revisa y firma tu documento"></div></div><label>Documento PDF</label><input type="file" name="pdf" accept="application/pdf" required><label>Firmantes (uno por línea, respetando el orden)</label><textarea name="signers" required placeholder="Juan Pérez | juan@correo.com&#10;Gerente RRHH | rrhh@empresa.com"></textarea><p class="muted small">El sistema solicita las firmas secuencialmente. El siguiente firmante recibe su enlace cuando firma el anterior.</p><button class="btn primary">Crear solicitud y enviar</button></form></div>'''
    return shell('Nuevo documento',body)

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
    body+=f"<a class='btn' href='{url_for('signature_fields_page',eid=eid)}'>Configurar campos de firma</a>"
    body+=f"<div class='panel'><h2>Acciones del acuerdo</h2><div class='actions'>"
    for action,label in [('remind','Reenviar enlace / recordar'),('copy','Crear copia'),('void','Anular'),('delete','Eliminar')]:
        body+=f"<form method='post' action='{url_for('envelope_action',eid=eid,action=action)}' onsubmit=\"return confirm('¿Confirmas esta acción?')\"><button class='btn'>{label}</button></form>"
    body+="</div></div>" 
    if e['status'] in ('PENDIENTE','EN_PROCESO') and e['signing_mode'] in ('PRESENCIAL','AMBAS'):
        body+=f"<div class='panel'><h2>Firma presencial en RR. HH.</h2><p>El trabajador puede revisar y firmar desde esta computadora, con asistencia del responsable de RR. HH.</p><a class='btn green' href='{url_for('sign_in_person',eid=eid)}'>Iniciar firma presencial</a></div>"
    last_link=session.get('last_sign_link')
    if last_link and last_link.get('envelope_id')==eid:
        body+=f"<div class='panel'><h2>Enlace de firma del primer firmante</h2><p class='small muted'>Compártelo únicamente con el destinatario indicado. El enlace es de un solo uso lógico y vence según la solicitud.</p><input readonly value='{last_link['url']}' onclick='this.select()'><a class='btn primary' href='{last_link['url']}' target='_blank'>Abrir enlace</a></div>"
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
                add_signature_to_pdf(source,out,sigpath,s['name'],s['email'],signed_at,placement)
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
    body=f'''<div class="signbox"><h1>Revisión y firma del documento</h1><p><b>Documento:</b> {s['title']}</p><p><b>Empresa:</b> {s['company'] or '-'}</p><p><b>Firmante:</b> {s['name']} · {s['email']}</p><p class="muted">Lee el documento completo antes de firmar. La firma se incorporará en la última página del PDF.</p><div class="notice">Al pulsar “Firmar documento”, declaras que revisaste el contenido y que estás realizando esta acción voluntariamente. La firma dibujada es una firma electrónica simple; no equivale por sí sola a una firma digital basada en certificado.</div><p><a class="btn" target="_blank" href="{url_for('signer_preview',token=token)}">Abrir documento para revisar</a></p><form method="post" id="signForm"><label>Firma aquí</label><canvas id="pad" class="signature" width="900" height="180"></canvas><input type="hidden" name="signature" id="signature"><div class="actions"><button type="button" class="btn" onclick="clearPad()">Limpiar firma</button><button class="btn green" type="submit">Firmar documento</button></div></form></div>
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


@app.route('/envelope/<eid>/fields',methods=['GET','POST'])
@login_required
def signature_fields_page(eid):
    with db() as c:
        env=c.execute('SELECT * FROM envelopes WHERE id=?',(eid,)).fetchone()
        signers=c.execute('SELECT * FROM signers WHERE envelope_id=? ORDER BY position',(eid,)).fetchall()
        fields=c.execute('SELECT f.*,s.name signer_name FROM signature_fields f JOIN signers s ON s.id=f.signer_id WHERE f.envelope_id=? ORDER BY f.id',(eid,)).fetchall()
    if not env: abort(404)
    if request.method=='POST':
        try:
            signer_id=int(request.form.get('signer_id')); page_num=int(request.form.get('page_num'))
            x=float(request.form.get('x')); y=float(request.form.get('y'))
            field_type=request.form.get('field_type','FIRMA')
            if field_type not in ('FIRMA','INICIALES','FECHA','NOMBRE'): raise ValueError('Tipo de campo no válido.')
            if not any(int(z['id'])==signer_id for z in signers): raise ValueError('Firmante no válido.')
            with fitz.open(UPLOAD_DIR/env['original_file']) as pdf:
                if page_num<0 or page_num>=pdf.page_count: raise ValueError('Página no válida.')
            if not (0<=x<=0.95 and 0<=y<=0.95): raise ValueError('Ubicación fuera de página.')
            with db() as c:
                c.execute('INSERT INTO signature_fields(envelope_id,signer_id,page_num,x,y,w,h,field_type,required) VALUES(?,?,?,?,?,?,?,?,1)',
                          (eid,signer_id,page_num,x,y,0.28 if field_type=='FIRMA' else 0.18,0.07,field_type))
            audit(eid,'CAMPO_FIRMA_CONFIGURADO',session['user'],f'{field_type}; página {page_num+1}')
            flash('Campo colocado.')
        except Exception as ex: flash(str(ex),'error')
        return redirect(url_for('signature_fields_page',eid=eid))
    with fitz.open(UPLOAD_DIR/env['original_file']) as pdf: pages=pdf.page_count
    body=f"<div class='welcome'>Campos de firma del acuerdo</div><div class='panel'><p><b>{html_escape(env['title'])}</b></p><p>Selecciona firmante y tipo de campo. Haz clic sobre la página para indicar dónde se incorporará.</p>"
    body+="<form method='post' id='fieldForm'><label>Firmante</label><select name='signer_id' required>"
    for sg in signers: body+=f"<option value='{sg['id']}'>{html_escape(sg['name'])} · {html_escape(sg['email'])}</option>"
    body+="</select><label>Tipo de campo</label><select name='field_type'><option value='FIRMA'>Firma</option><option value='INICIALES'>Iniciales</option><option value='FECHA'>Fecha</option><option value='NOMBRE'>Nombre</option></select>"
    body+="<label>Página</label><select name='page_num' id='pageNum'>"
    for pnum in range(pages): body+=f"<option value='{pnum}'>Página {pnum+1}</option>"
    body+="</select><input type='hidden' name='x' id='fieldX' value='0.1'><input type='hidden' name='y' id='fieldY' value='0.8'><p id='coords' class='muted'>Haz clic en la página para seleccionar ubicación.</p><button class='btn primary'>Guardar campo</button></form></div>"
    body+=f"<div class='panel'><h2>Vista previa PDF</h2><img id='pdfPage' src='{url_for('pdf_page_image',eid=eid,page_num=0)}' style='width:100%;max-width:900px;border:1px solid #cbd5e1;cursor:crosshair' onclick='placeField(event)'></div>"
    body+="<div class='panel'><h2>Campos configurados</h2><table><tr><th>Firmante</th><th>Tipo</th><th>Página</th><th>Ubicación</th></tr>"
    for f in fields: body+=f"<tr><td>{html_escape(f['signer_name'])}</td><td>{f['field_type']}</td><td>{f['page_num']+1}</td><td>{f['x']:.2f}, {f['y']:.2f}</td></tr>"
    body+="</table></div>"
    body+=f"<script>const pg=document.getElementById('pdfPage'),sel=document.getElementById('pageNum');sel.addEventListener('change',()=>{{pg.src='{url_for('pdf_page_image',eid=eid,page_num=999)}'.replace('999',sel.value)}});function placeField(e){{const r=pg.getBoundingClientRect(),x=(e.clientX-r.left)/r.width,y=(e.clientY-r.top)/r.height;document.getElementById('fieldX').value=x;document.getElementById('fieldY').value=y;document.getElementById('coords').textContent='Ubicación: X '+x.toFixed(3)+' · Y '+y.toFixed(3);}}</script>"
    return shell('Campos de firma',body)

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
    print('GESTIÓN DOCUMENTAL RRHH iniciado. Abra http://127.0.0.1:5000')
    print(f'Usuario inicial: {ADMIN_USER}')
    if not os.environ.get('AORIX_ADMIN_PASSWORD'):
        print(f'Contraseña inicial generada (guárdela ahora): {ADMIN_PASSWORD}')
    print('Cambie la contraseña desde Administración antes de usar documentos reales.')
    # Para producción, ejecutar detrás de un servidor WSGI y HTTPS; no usar debug.
    app.run(host=os.environ.get('AORIX_HOST','127.0.0.1'),port=int(os.environ.get('AORIX_PORT','5000')),debug=False)
