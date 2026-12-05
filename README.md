# GESTIÓN DOCUMENTAL RRHH — v3.0

Aplicación web Python/Flask para administrar acuerdos y solicitudes de firma electrónica desde Recursos Humanos.

## Incluido en esta versión

- Panel de acuerdos con búsqueda y filtros.
- Estados de documentos y papelera lógica con restauración.
- Carga de PDF y flujo de firmas secuenciales.
- Invitación remota por correo mediante enlace privado.
- Firma presencial iniciada desde la sesión de RR. HH.
- Firma dibujada desde computadora o celular.
- Editor de campos por clic sobre la vista previa del PDF: firma, iniciales, fecha y nombre.
- Plantillas PDF.
- Envío masivo: un acuerdo individual por destinatario desde CSV + PDF.
- Organizaciones / empresas.
- Carpetas.
- Flujos de trabajo guardados como secuencias reutilizables.
- PowerForms: formulario público que inicia una solicitud desde una plantilla.
- Perspectivas e informes básicos.
- Auditoría por documento.
- Descarga del PDF final y del original.
- Constancia del proceso en el historial de auditoría de la aplicación.

## Instalación local (Windows)

1. Instala Python 3.11 o superior.
2. Abre PowerShell dentro de esta carpeta.
3. Ejecuta:

```powershell
py -m venv .venv
.venv\Scripts\activate
py -m pip install -r requirements.txt
```

4. Define la contraseña inicial y ejecuta:

```powershell
$env:AORIX_ADMIN_PASSWORD="UnaClaveLargaYUnica!"
$env:AORIX_SECRET_KEY="UnSecretoAleatorioLargo"
$env:AORIX_PUBLIC_URL="http://127.0.0.1:5000"
py app.py
```

5. Abre http://127.0.0.1:5000

Usuario inicial: `admin`. La contraseña es la que definiste en `AORIX_ADMIN_PASSWORD`.

Si no defines la variable local, la aplicación genera una contraseña aleatoria y la imprime al ejecutar `python app.py`.

## Configurar correo

La aplicación envía enlaces mediante SMTP. Configura:
- `SMTP_HOST`
- `SMTP_PORT` (normalmente 587)
- `SMTP_USER`
- `SMTP_PASSWORD`
- `SMTP_FROM`

No escribas contraseñas dentro del código ni las subas a GitHub.

Antes de un envío masivo, prueba con dos cuentas internas. Revisa spam, SPF, DKIM y DMARC del dominio remitente.

## Subir a GitHub

1. Crea un repositorio privado en https://github.com/new
2. Ponle por ejemplo `gestion-documental-rrhh`.
3. No marques la opción de crear README (esta carpeta ya tiene uno).
4. Descomprime el ZIP y abre PowerShell dentro de `GESTION_DOCUMENTAL_RRHH`.
5. Ejecuta:

```powershell
git init
git add .
git commit -m "Primera versión Gestión Documental RRHH"
git branch -M main
git remote add origin https://github.com/TU_USUARIO/gestion-documental-rrhh.git
git push -u origin main
```

Reemplaza `TU_USUARIO` por tu usuario real de GitHub. No subas archivos de trabajadores ni documentos reales.

## Desplegar en Render

Este proyecto incluye `render.yaml` (Blueprint).

1. Crea una cuenta en https://render.com
2. Conecta GitHub con Render.
3. En Render selecciona **New + → Blueprint**.
4. Selecciona el repositorio `gestion-documental-rrhh`.
5. Render leerá `render.yaml` y solicitará las variables marcadas como secretas.
6. Define:
   - `AORIX_ADMIN_PASSWORD`: contraseña inicial robusta.
   - `AORIX_PUBLIC_URL`: la URL HTTPS que Render asigne, por ejemplo `https://gestion-documental-rrhh.onrender.com`.
   - SMTP_HOST, SMTP_USER, SMTP_PASSWORD y SMTP_FROM: credenciales del proveedor de correo.
7. Confirma la creación y espera que termine el despliegue.
8. Abre la URL pública, inicia sesión y realiza pruebas con documentos ficticios.

### Importante sobre almacenamiento y costo

El Blueprint configura un Web Service `starter` y un disco persistente de 5 GB en `/var/data`, porque la aplicación guarda la base SQLite y los PDF en disco. Los servicios gratuitos de Render tienen filesystem efímero y no sirven para conservar documentos de producción sin almacenamiento persistente. El servicio con disco es de pago. El disco persistente está ligado a una sola instancia; esta configuración usa un solo worker para evitar escrituras concurrentes de varios procesos.

## Uso básico

1. Inicia sesión.
2. Crea un acuerdo y carga el PDF.
3. Añade firmantes en orden, con formato `Nombre | correo@dominio.com`.
4. Configura modalidad remota, presencial o ambas.
5. Abre el detalle del acuerdo.
6. Entra a **Configurar campos de firma** y coloca campos sobre la página del documento.
7. Verifica la secuencia y el correo SMTP.
8. El primer firmante recibe el enlace. Cuando firma, se notifica al siguiente.
9. Descarga el PDF final y revisa el historial.

## Alcance, límites y seguridad

Esta es una plataforma propia en evolución; no es una copia funcional idéntica de DocuSign ni incorpora todas sus funciones comerciales.

- La firma manuscrita dibujada se trata como firma electrónica simple.
- No incluye aún firma digital con certificado, validación de identidad documental, OTP/SMS, sellado de tiempo de un prestador de confianza, SSO empresarial ni API pública completa.
- Los flujos de trabajo se pueden registrar, pero su aplicación automática en el asistente de envío está pendiente.
- PowerForms inicia la solicitud a partir de una plantilla; no es todavía un constructor de formularios avanzado.
- La firma presencial es una sesión asistida desde el panel; no es una prueba independiente de identidad.
- El enlace es una credencial de acceso: no lo reenvíes a terceros.
- Antes de usar contratos reales, requiere revisión de seguridad, pruebas de concurrencia, protección CSRF, políticas de retención, copias de seguridad, privacidad y revisión legal peruana.
- La evidencia de IP, agente de usuario y fecha es un registro técnico de la aplicación; no constituye por sí sola un certificado digital ni garantiza admisibilidad jurídica.

## Próximas fases recomendadas

1. Integración con PostgreSQL y almacenamiento de objetos (S3 compatible).
2. OTP por correo/SMS y validación de identidad.
3. Certificado digital y sello de tiempo mediante proveedor autorizado.
4. Roles y permisos granulares (administrador, RR. HH., aprobador, auditor).
5. Aplicación automática de flujos, plantillas con campos dinámicos y formularios avanzados.
6. API REST, webhooks, recordatorios programados y reportes exportables.
7. Pruebas de seguridad y auditoría independiente.
