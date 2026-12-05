# DOCUSING — flujo de preparación y firma de documentos

## Flujo de envío implementado

1. **Adjuntar contrato:** carga de PDF mediante selector o arrastrar y soltar.
2. **Datos del sobre:** título, empresa, categoría, descripción y vigencia.
3. **Destinatarios:** añadir varios firmantes con nombre y correo electrónico.
4. **Orden de firma:** secuencia editable con controles para subir/bajar destinatarios. El primer firmante recibe primero el enlace; los siguientes reciben el suyo al completarse la firma anterior.
5. **Mensaje:** asunto y mensaje personalizado para el correo de solicitud.
6. **Editor de campos PDF:** vista de página, selector de firmante, navegación por páginas y paleta de campos.
7. **Arrastrar y colocar:** Firma, Iniciales, Fecha, Nombre, Correo electrónico y Empresa. En celular se puede tocar el campo y después tocar el documento.
8. **Validación antes de enviar:** se exige al menos un campo Firma por cada firmante.
9. **Envío y seguimiento:** se genera el enlace del primer firmante, se muestra para copiar si no hay proveedor de correo configurado y se conserva la ruta de firmas y auditoría.

## Módulos existentes

Acuerdos/documentos, creación y envío, detalle, firma por enlace, firma presencial, editor de campos PDF, plantillas, auditoría, configuración, papelera, carpetas, empresas, flujos guardados, envío masivo CSV, PowerForms y reportes.

## Credenciales de demostración

- Usuario: `admin`
- Contraseña: `admin123`

En modo demostración, el arranque sincroniza la contraseña configurada con el usuario administrador existente. No uses esta contraseña en producción ni dejes el modo demo habilitado públicamente.

## Correo electrónico

La aplicación usa SMTP si se configuran `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` y `SMTP_FROM`. Sin esas credenciales, el sistema no puede enviar correos: muestra un enlace de firma para copiar manualmente. Los enlaces posteriores de la secuencia también se pueden regenerar desde la acción de recordatorio del documento.

Render puede restringir conexiones SMTP salientes; para producción se recomienda integrar un proveedor de correo mediante API HTTPS y probar entregabilidad.

## Actualizar GitHub

Reemplaza los archivos del proyecto con los de este paquete. Mantén el nombre del servicio Render y el repositorio existentes. Después ejecuta:

```powershell
git add .
git commit -m "Implementar flujo de sobres y editor de campos Docusing"
git push origin main
```

En Render, sincroniza el Blueprint y espera a que el deploy finalice.

## Variables y compatibilidad

El código utiliza variables `DOCUSING_*` y mantiene lectura de variables antiguas `AORIX_*` como compatibilidad temporal para el servicio que ya existe. La identidad visual y textos visibles son DOCUSING, verde y blanco.

## Límites de Render Free

La ruta `/tmp` es efímera. SQLite, PDF y firmas pueden perderse al reiniciar o desplegar. Esta versión es para demostración con datos ficticios; no cargues contratos reales, DNI ni datos personales de trabajadores. Para producción se requiere PostgreSQL, almacenamiento de objetos persistente, respaldos, correo por API, controles de acceso reforzados y revisión legal/técnica de la firma electrónica.
