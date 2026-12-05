# DOCUSING — versión clásica verde y blanco

## Diseño
- Identidad DOCUSING; interfaz verde y blanco sin el tema azul anterior.
- Inicio de sesión adaptable primero a celular y luego a escritorio.
- Navegación con iconos SVG clásicos; lateral en escritorio y desplazable en celular.
- Formularios, tablas, botones y tarjetas adaptables.

## Módulos presentes en el código
Acuerdos/documentos, creación y envío, detalle, firma por enlace, firma presencial, editor de campos PDF, plantillas PDF, auditoría, configuración, papelera, carpetas, empresas, flujos guardados, envío masivo CSV, PowerForms y perspectivas.

## Credenciales de demostración
Usuario: `admin`
Contraseña: `admin123`
El modo demo sincroniza esta contraseña con el administrador SQLite en cada arranque. No la uses en producción ni expongas este acceso públicamente.

## Actualizar GitHub
Reemplaza en la raíz del repositorio `app.py`, `Gestion_Documental_RRHH_v3.py`, `render.yaml`, `requirements.txt`, `README.md`, `.env.example` y `.gitignore`. Después ejecuta:

```powershell
git add .
git commit -m "Redesign Docusing green white mobile first"
git push origin main
```

En Render, sincroniza el Blueprint y verifica que siga en plan Free. El YAML no crea disco persistente ni recursos Starter.

## Compatibilidad de variables
El código utiliza primero variables `DOCUSING_*`. Durante la transición reconoce las antiguas variables `AORIX_*` como fallback para que el servicio ya existente pueda arrancar con su configuración actual. El YAML nuevo utiliza solo `DOCUSING_*`.

## Límites de Render Free
La carpeta `/tmp` es efímera: SQLite, PDF y firmas pueden perderse al reiniciar o desplegar. SMTP no está configurado. Esta versión es solo demostración con datos ficticios; no cargues DNI, contratos ni documentos reales. Para producción se requiere PostgreSQL, almacenamiento persistente de objetos, proveedor de correo por API, respaldos y revisión de seguridad.
