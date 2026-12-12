"""Carga del JSON original y recuperación de las revisiones."""

import json
from pathlib import Path
from PIL import Image, ImageOps
from uuid import uuid4

from folio2doc.documento.reconstruccion import construir_documento, ESTILO_PREDETERMINADO
from folio2doc.documento.edicion import asignar_identificadores

def nombre_documento(ruta: Path) -> str:
    """Obtiene el nombre común del JSON o de una imagen preprocesada."""

    nombre = ruta.stem.lower()
    sufijos = (
        "_preprocesada", "_preprocesado", "_procesada", "_procesado",
        "_original", "_corregida", "_corregido", "_limpia", "_limpio",
        "_cajas", "_binaria", "_binarizada"
    )

    for sufijo in sufijos:
        if nombre.endswith(sufijo):
            nombre = nombre[:-len(sufijo)]

    return nombre


def comprobar_entradas(ruta_json: Path, ruta_imagen: Path) -> None:
    """Evita asociar la transcripción de una hoja con otra fotografía."""

    if not ruta_json.is_file():
        raise ValueError(f"No existe el JSON: {ruta_json}")

    if not ruta_imagen.is_file():
        raise ValueError(f"No existe la imagen: {ruta_imagen}")

    nombre_json = nombre_documento(ruta_json)
    nombre_imagen = nombre_documento(ruta_imagen)

    if nombre_json != nombre_imagen:
        raise ValueError(
            "La imagen y el JSON parecen pertenecer a documentos distintos. "
            f"JSON: {ruta_json.name}; imagen: {ruta_imagen.name}. "
            "Para una fotografía nueva necesitas el JSON de reconocimiento correspondiente. "
            "Cambiar solo --imagen no vuelve a ejecutar Qwen."
        )


def abrir_imagen(ruta: Path) -> Image.Image:
    """Abre la imagen corrigiendo su orientación y la convierte a RGB."""

    with Image.open(ruta) as archivo:
        imagen = ImageOps.exif_transpose(archivo).convert("RGB")

    return imagen


def leer_revision(ruta: Path) -> dict | None:
    """Recupera una revisión y conserva una copia si el JSON está dañado."""

    documento = None

    if ruta.exists():
        try:
            contenido = json.loads(ruta.read_text(encoding="utf-8"))

            if not isinstance(contenido, dict):
                raise ValueError("La revisión no es un documento válido.")

            # Se comprueban los componentes principales del documento.
            if not isinstance(contenido.get("pagina"), dict):
                raise ValueError("La revisión no contiene una página válida.")

            if not isinstance(contenido.get("estilo"), dict):
                raise ValueError("La revisión no contiene un estilo válido.")

            if not isinstance(contenido.get("lineas"), list):
                raise ValueError("La revisión no contiene líneas válidas.")

            if not isinstance(contenido.get("bloques"), list):
                raise ValueError("La revisión no contiene bloques válidos.")

            # Se comprueban los datos necesarios de la página.
            claves_pagina = (
                "ancho_px", "alto_px", "ancho_mm", "alto_mm",
                "tamano", "orientacion"
            )

            if not all(clave in contenido["pagina"] for clave in claves_pagina):
                raise ValueError("Los datos de la página están incompletos.")

            # Se comprueban los campos obligatorios del estilo.
            for clave in ESTILO_PREDETERMINADO:
                if clave != "numerar_paginas" and clave not in contenido["estilo"]:
                    raise ValueError("El estilo del documento está incompleto.")

            # Se comprueba la estructura mínima de los bloques editables.
            for bloque in contenido["bloques"]:
                if not isinstance(bloque, dict):
                    raise ValueError("La revisión contiene un bloque no válido.")

                if not all(clave in bloque for clave in ("tipo", "texto")):
                    raise ValueError("La revisión contiene un bloque incompleto.")

            for linea in contenido["lineas"]:
                if not isinstance(linea, dict):
                    raise ValueError("La revisión contiene una línea no válida.")

                if not all(clave in linea for clave in ("id", "bbox_px")):
                    raise ValueError("La revisión contiene una línea incompleta.")

            documento = contenido

        except ValueError:
            copia = ruta.with_name(ruta.stem + "_danado_" + uuid4().hex + ruta.suffix)
            ruta.rename(copia)

            print("Se ha conservado la revisión dañada:", copia.name)

    return documento


def preparar_documento(ruta_json: Path, ruta_imagen: Path, carpeta: Path) -> tuple[dict, Image.Image, Path]:
    """Recupera las correcciones guardadas o crea una revisión nueva a partir del JSON y la imagen."""

    comprobar_entradas(ruta_json, ruta_imagen)

    ruta_revision = carpeta / (ruta_json.stem + "_revisado.json")
    imagen = abrir_imagen(ruta_imagen)
    documento = leer_revision(ruta_revision)

    if documento is not None:
        print("Se han recuperado las correcciones de esta imagen y JSON.")

    else:
        ancho, alto = imagen.size
        documento = construir_documento(ruta_json, ancho, alto, imagen=imagen)

        print("Nueva revisión: se utilizan el JSON y la fotografía indicados.")

    asignar_identificadores(documento)

    return documento, imagen, ruta_revision


def crear_bloques_vacios(documento: dict) -> dict:
    """Crea bloques editables a partir de las líneas detectadas sin transcripción."""

    for linea in documento["lineas"]:
        documento["bloques"].append({
            "id_bloque": f'original_{linea["id"]}',
            "tipo": "texto",
            "texto": "",
            "bbox_px": linea["bbox_px"],
            "lineas_ids": [linea["id"]],
            "fragmento_id": 1,
            "separacion_antes": False,
            "requiere_revision": True
        })

    return documento
