# Docusing / Gestión Documental RR. HH. — Render Free DEMO

Esta carpeta es una variante **solo de demostración** del proyecto original para probar el despliegue en Render Free con presupuesto mensual de US$ 0.

## Advertencia crítica

- Render Free no ofrece disco persistente para este servicio.
- Esta aplicación usa SQLite y guarda PDF/firmas en el filesystem local.
- Por ello, la base de datos, usuarios, documentos, plantillas y firmas pueden perderse al reiniciar, suspender o volver a desplegar el servicio.
- **No cargues contratos, DNI, datos personales ni documentos reales de trabajadores. Usa únicamente PDF y datos ficticios.**
- El servicio gratuito puede suspenderse tras inactividad.
- Esta demo no configura envío de correo. Al crear un documento, copia el enlace que aparece en el detalle y compártelo solo contigo para probarlo.
- No es una versión apta para producción ni para custodia de documentos laborales.

## Archivos

- `app.py`: aplicación Flask (adaptada para inferir la URL HTTPS pública si `AORIX_PUBLIC_URL` no está configurada).
- `Gestion_Documental_RRHH_v3.py`: copia del archivo original de aplicación.
- `render.yaml`: Blueprint con `plan: free`, sin disco persistente y con modo demostración.
- `requirements.txt`: dependencias Python.

## Pasos para actualizar tu repositorio GitHub

1. Descarga y descomprime este ZIP en tu computadora.
2. Abre la carpeta extraída.
3. Copia todos sus archivos a la carpeta local que contiene tu repositorio Docusing y acepta reemplazar `app.py`, `render.yaml`, `README.md`, `requirements.txt`, `.env.example`, `.gitignore` y `Gestion_Documental_RRHH_v3.py`.
4. Abre PowerShell dentro de la carpeta local del repositorio y ejecuta:

```powershell
git status
git add app.py Gestion_Documental_RRHH_v3.py render.yaml requirements.txt README.md .env.example .gitignore
git commit -m "Prepare Docusing free demo deployment"
git push origin main
```

Si `git status` indica que no hay cambios, confirma que copiaste los archivos en la carpeta correcta.

## Crear el Blueprint gratuito

1. En Render, pulsa **Cancel** en la ventana que solicita tarjeta.
2. Abre **New + → Blueprint**.
3. En Git Provider, selecciona el repositorio privado `adrielaj2018-oss/Docusing`.
4. Render debe leer el `render.yaml` actualizado desde la rama `main`.
5. Verifica que el servicio se llame `gestion-documental-rrhh-demo` y que el plan sea **Free**.
6. Render solicitará `AORIX_ADMIN_PASSWORD`: define una contraseña única y larga (mínimo 16 caracteres). No la compartas ni la subas a GitHub.
7. Revisa que no aparezca ningún disco persistente ni recursos Starter. Si Render pide tarjeta o muestra un recurso de pago, cancela y envía una captura antes de confirmar.
8. Crea el Blueprint. Espera a que el deploy termine y abre la URL pública.

## Inicio de sesión y prueba

- Usuario inicial: `admin`
- Contraseña: la que ingresaste como `AORIX_ADMIN_PASSWORD`.
- Usa únicamente datos ficticios y un PDF de prueba sin información personal.
- Crea un documento con un firmante de prueba.
- En el detalle del documento, copia el enlace de firma y ábrelo en una ventana privada para probar el flujo.

## Limitaciones que quedan pendientes

Para convertirlo en producción hay que migrar:
1. SQLite a PostgreSQL gestionado.
2. PDF, firmas y plantillas a almacenamiento de objetos persistente (por ejemplo, S3 compatible).
3. Correo SMTP a un proveedor/API compatible con las restricciones del hosting.
4. Añadir copias de seguridad, controles de acceso, protección CSRF, OTP/validación de identidad y pruebas de seguridad.

No se debe usar para contratos reales hasta completar y probar esas migraciones.
