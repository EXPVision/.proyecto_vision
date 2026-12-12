"""Prepara la información reconocida para construir documentos editables."""

import json
import math
from pathlib import Path
from PIL.Image import Image

from folio2doc.documento.analizar_estructura import analizar_estructura

# Tamaños de papel en milímetros (ancho, alto).
TAMANOS_FOLIO = {
    "A3": (297, 420),
    "A4": (210, 297),
    "A5": (148, 210),
    "Carta": (215.9, 279.4)
}

# Estilo predeterminado para todos los formatos de salida.
ESTILO_PREDETERMINADO = {
    "fuente": "Times New Roman",
    "tamano_pt": 12,
    "interlineado": 1.15,
    "margen_mm": 20,
    "numerar_paginas": True
}

# Tamaño de letra del número de página (va abajo y centrado en cualquier formato).
TAMANO_NUMERO_PAGINA = 10

# Formato de cada tipo de bloque, en proporción al tamaño de letra base (1 = igual que el texto normal).
#   tamano: tamaño de letra del bloque.
#   arriba / abajo: espacio antes y después, medido con la letra del propio bloque.
#   sangria: margen izquierdo, medido con la letra base.
#   interlineado: None significa usar el interlineado general del documento.
FORMATO_BLOQUES = {
    "titulo": {"tamano": 1.25, "arriba": 0, "abajo": 1.2, "sangria": 0,
               "negrita": True, "subrayado": False, "alineacion": "left", "interlineado": 1.25},
    "subtitulo": {"tamano": 1.1, "arriba": 1.1, "abajo": 0.5, "sangria": 0,
                  "negrita": True, "subrayado": True, "alineacion": "left", "interlineado": None},
    "fecha": {"tamano": 0.9, "arriba": 0, "abajo": 0.3, "sangria": 0,
              "negrita": False, "subrayado": False, "alineacion": "right", "interlineado": None},
    "texto": {"tamano": 1, "arriba": 0, "abajo": 0, "sangria": 0,
              "negrita": False, "subrayado": False, "alineacion": "left", "interlineado": None},
    "lista": {"tamano": 1, "arriba": 0, "abajo": 0, "sangria": 1,
              "negrita": False, "subrayado": False, "alineacion": "left", "interlineado": None}
}

# Espacio extra antes de un texto o una lista cuando se separó a mano en la revisión.
SEPARACION_EXTRA = 0.8
TIPOS_CON_SEPARACION = ("texto", "lista")


def debe_numerar_paginas(estilo: dict) -> bool:
    """Indica si el documento lleva número de página (las revisiones antiguas no traen este dato)."""

    return estilo.get("numerar_paginas", ESTILO_PREDETERMINADO["numerar_paginas"])


def medidas_bloque(tipo: str, separacion: bool, estilo: dict) -> dict:
    """Calcula en puntos las medidas de un bloque para que DOCX y ODT las apliquen igual."""

    formato = FORMATO_BLOQUES.get(tipo, FORMATO_BLOQUES["texto"])
    base = estilo["tamano_pt"]
    tamano = base * formato["tamano"]

    arriba = tamano * formato["arriba"]

    if separacion and tipo in TIPOS_CON_SEPARACION:
        arriba = base * SEPARACION_EXTRA

    interlineado = formato["interlineado"]

    if interlineado is None:
        interlineado = estilo["interlineado"]

    medidas = {
        "tamano": tamano,
        "arriba": arriba,
        "abajo": tamano * formato["abajo"],
        "sangria": base * formato["sangria"],
        "negrita": formato["negrita"],
        "subrayado": formato["subrayado"],
        "alineacion": formato["alineacion"],
        "interlineado": interlineado
    }

    return medidas


# Función común para validar las cajas.
def validar_caja(caja: list[int | float], ancho: int, alto: int) -> list[int]:
    """Comprueba que una caja cabe en la imagen y la devuelve en píxeles enteros."""

    if not isinstance(caja, list) or len(caja) != 4:
        raise ValueError("La caja debe tener cuatro coordenadas.")

    coordenadas = []

    for valor in caja:
        # Se usa type() y no isinstance() para rechazar True y False, que Python trata como los números 1 y 0.
        if type(valor) not in (int, float) or not math.isfinite(valor):
            raise ValueError("Las coordenadas deben ser números finitos.")

        # El editor del navegador puede enviar decimales, y un píxel es un entero.
        coordenadas.append(round(valor))

    x1, y1, x2, y2 = coordenadas

    if not (0 <= x1 < x2 <= ancho and 0 <= y1 < y2 <= alto):
        raise ValueError(f"La caja queda fuera de la imagen o está invertida: {caja}")

    return coordenadas


def cargar_lineas(ruta_json: str | Path, ancho: int, alto: int) -> list[dict]:
    """Lee el JSON y comprueba que las transcripciones y coordenadas sean válidas."""

    if ancho <= 0 or alto <= 0:
        raise ValueError("Las dimensiones deben ser positivas.")

    datos = json.loads(Path(ruta_json).read_text(encoding="utf-8"))

    if not isinstance(datos, list) or not datos:
        raise ValueError("Se esperaba una lista no vacía de líneas.")

    lineas = []

    for i, dato in enumerate(datos, 1):
        if not isinstance(dato, dict):
            raise ValueError(f"Línea {i}: se esperaba un objeto.")

        texto = dato.get("transcription", dato.get("text_content"))

        # validar_caja no sabe en qué línea está, así que se le añade el número al error.
        try:
            caja = validar_caja(dato.get("bbox_2d"), ancho, alto)
        except ValueError as error:
            raise ValueError(f"Línea {i}: {error}") from error

        if not isinstance(texto, str):
            raise ValueError(f"Línea {i}: falta la transcripción.")

        x1, y1, x2, y2 = caja

        # Las coordenadas relativas permiten conservar la posición sin depender de la resolución.
        lineas.append({
            "id": i,
            "texto": texto,
            "bbox_px": caja,
            "bbox_relativa": [x1 / ancho, y1 / alto, x2 / ancho, y2 / alto],
            "confidence": dato.get("confidence")
        })

    return lineas


def construir_documento(ruta_json: str | Path, ancho: int, alto: int,
                        tamano: str = "A4", orientacion: str = "vertical",
                        imagen: Image | None = None) -> dict:
    """Prepara las líneas reconocidas y la configuración común del documento."""

    if tamano not in TAMANOS_FOLIO:
        raise ValueError(f"Tamaño de folio no admitido: {tamano}")

    if orientacion not in ("vertical", "horizontal"):
        raise ValueError(f"Orientación no válida: {orientacion}")

    # Se cargan las líneas utilizando la validación anterior.
    lineas_entrada = cargar_lineas(ruta_json, ancho, alto)

    ancho_mm, alto_mm = TAMANOS_FOLIO[tamano]

    if orientacion == "horizontal":
        ancho_mm, alto_mm = alto_mm, ancho_mm

    lineas = []

    for linea in lineas_entrada:
        # Se conserva el texto original para compararlo con futuras correcciones.
        lineas.append({
            "id": linea["id"],
            "texto_original": linea["texto"],
            "texto_actual": linea["texto"],
            "bbox_px": linea["bbox_px"],
            "bbox_relativa": linea["bbox_relativa"],
            "confidence": linea["confidence"],
            "revisada": False
        })

    # Se propone la estructura del documento sin modificar las líneas originales.
    bloques = analizar_estructura(lineas, imagen)

    documento = {
        "pagina": {
            "ancho_px": ancho,
            "alto_px": alto,
            "tamano": tamano,
            "orientacion": orientacion,
            "ancho_mm": ancho_mm,
            "alto_mm": alto_mm
        },
        "estilo": ESTILO_PREDETERMINADO.copy(),
        "lineas": lineas,
        "bloques": bloques
    }

    return documento

