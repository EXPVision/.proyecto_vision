# Interfaz de Folio2Doc

Interfaz web para ver el proceso entero sobre una foto:

1. **OpenCV** detecta las líneas (`reconocimiento/salida_qwen.py → detectar_lineas`): aparecen como cajas discontinuas.
2. **Qwen2.5-VL** transcribe cada recorte, una línea tras otra; la caja que se está leyendo parpadea.
3. El texto se coloca en una **hoja digital** con la proporción de la foto, y se puede **editar** línea a línea.
4. Se exporta con `documento/` (reconstrucción + `generar_doc`): **.odt** (LibreOffice), **.html** (A4), **.txt** y **.json**.

El JSON de cada imagen se guarda además en `folio2doc/resultados/` (igual formato que el de `salida_qwen.py`).

## Ejecutar en local (desde la raíz del repo)

```bash
pip install -r requirements.txt
python -m folio2doc.interfaz.app          # Qwen en la GPU → http://localhost:8000
python -m folio2doc.interfaz.app --mock   # sin GPU: OpenCV real, texto inventado
```

Con `--mock` basta con `pip install opencv-python-headless pillow numpy fastapi uvicorn python-multipart odfpy` (sin torch).

Opciones: `--dtype auto|bf16|fp16` (auto: bf16 en la 3050, fp16 en la T4), `--port`, `--host 0.0.0.0` (abrirla desde el móvil en la misma red), `--resultados carpeta` (`""` para no guardar).

## Ejecutar en Google Colab (GPU T4)

1. En [colab.research.google.com](https://colab.research.google.com): *Archivo → Abrir cuaderno → GitHub* y pega la URL del repo, o *Subir* `colab/folio2doc_colab.ipynb`.
2. *Entorno de ejecución → Cambiar tipo → GPU T4*.
3. Ejecuta las celdas en orden. El código se clona del repo (variable `RAMA`); la celda 5 da el enlace a la interfaz.

## Archivos

| Archivo | Qué hace |
|---|---|
| `app.py` | Servidor FastAPI: página + API. |
| `motor.py` | Carga Qwen una vez y va emitiendo eventos: `cajas` → `linea` (una por caja) → `fin`. |
| `static/index.html` | La interfaz (HTML/CSS/JS en un solo archivo). |
| `../documento/formatos_salida/exportar_odt.py` | Exportador ODT, registrado en `generar_doc.py`. |

## API

| Ruta | Descripción |
|---|---|
| `GET /api/estado` | Modelo cargado, si es simulado y formatos de exportación. |
| `POST /api/transcribir` | `multipart` con campo `imagen`. Devuelve NDJSON: `inicio` → `cajas` → `linea`… → `fin` (o `error`). |
| `POST /api/exportar/{html\|odt\|txt}` | Body `{"nombre", "ancho", "alto", "lineas": [{"bbox_2d", "transcription"}]}`. |
