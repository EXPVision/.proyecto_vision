# Folio2Doc

[![DeepWiki](https://img.shields.io/badge/DeepWiki-Documentación-2563eb?style=flat)](https://deepwiki.com/EXPVision/.proyecto_vision)

Proyecto de Visión por Computador orientado a la digitalización de documentos manuscritos a partir de fotografías.

El sistema combina técnicas de procesamiento de imágenes, detección de líneas, reconocimiento de escritura manuscrita mediante un modelo multimodal y reconstrucción de documentos digitales.

## Funcionalidades

- Detección automática del contorno del folio.
- Corrección manual de las esquinas.
- Rectificación y preprocesamiento de la imagen.
- Detección de líneas de texto.
- Transcripción mediante Qwen2.5-VL-3B-Instruct.
- Análisis de la estructura del documento.
- Revisión y edición de las transcripciones.
- Configuración de fuente, tamaño de letra, papel y numeración de páginas.
- Exportación a HTML, DOCX, ODT y PDF.

## Arquitectura

El proyecto se divide en cuatro módulos principales:

```text
folio2doc/
├── main.py
├── preprocesamiento/
├── reconocimiento/
├── documento/
│   └── formatos_salida/
└── interfaz/
```

El punto de entrada `main.py` inicia la aplicación FastAPI. La interfaz coordina las distintas etapas utilizando las funciones públicas de cada módulo.

## Flujo de procesamiento

```mermaid
flowchart TD
    A[Fotografía] --> B[Preprocesamiento]
    B --> C{Contorno correcto}
    C -->|No| D[Corrección manual]
    D --> B
    C -->|Sí| E[Detección de líneas]
    E --> F[Reconocimiento con Qwen]
    F --> G[Reconstrucción del documento]
    G --> H[Revisión y edición]
    H --> I[Exportación]
    I --> J[HTML / DOCX / ODT / PDF]
```

## Tecnologías

- Python
- OpenCV
- NumPy
- Pillow
- PyTorch
- Transformers
- Qwen2.5-VL
- FastAPI y Uvicorn
- HTML, CSS y JavaScript
- python-docx, odfpy y ReportLab

## Instalación

Requisitos previos:

- Conda instalado y disponible en la terminal.
- Python 3.11, configurado automáticamente en el entorno por el instalador.
- GPU NVIDIA compatible con CUDA 12.8 y bfloat16.
- Conexión a Internet durante la primera instalación.
- Espacio suficiente en disco para las dependencias y el modelo Qwen.

Desde la raíz del repositorio, ejecutar:

```bash
python instalar.py
```

El instalador crea el entorno Conda `EXPVision`, instala las dependencias y descarga Qwen2.5-VL-3B-Instruct o reutiliza los archivos disponibles en la caché local de Hugging Face.

## Ejecución

Desde la raíz del repositorio:

```bash
conda activate EXPVision
python -m folio2doc.main
```

Abrir http://127.0.0.1:8000 en el navegador.

### Modo de prueba sin Qwen

```bash
python -m folio2doc.main --mock
```
Este modo permite probar el editor mediante la detección de cajas y la transcripción manual.

### Revisión de un reconocimiento existente

```bash
python -m folio2doc.main --json ruta/folio.json --imagen ruta/folio.png
```

La dirección de acceso al documento se muestra en la terminal.

Los dos modos de prueba utilizan el mismo editor y los mismos exportadores que el flujo principal.

## Resultados

Cada documento dispone de una carpeta independiente dentro de `folio2doc/resultados`.

En ella se almacenan las imágenes procesadas, el reconocimiento, las revisiones guardadas y los documentos exportados.

## Limitaciones

El rendimiento del sistema depende de la calidad de la fotografía, la iluminación, la perspectiva, la escritura manuscrita y la precisión del reconocimiento.

La revisión manual permite corregir los errores antes de generar el documento final.

Proyecto desarrollado con fines académicos para la asignatura de Visión por Computador.