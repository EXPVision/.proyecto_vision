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
    "margen_mm": 20
}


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

        caja = dato.get("bbox_2d")
        texto = dato.get("transcription", dato.get("text_content"))

        # Se comprueba que la caja contenga cuatro coordenadas.
        if not isinstance(caja, list) or len(caja) != 4:
            raise ValueError(f"Línea {i}: bbox_2d no válida.")

        # Se comprueba que cada coordenada sea numérica y finita.
        for valor in caja:
            if type(valor) not in (int, float) or not math.isfinite(valor):
                raise ValueError(f"Línea {i}: bbox_2d no válida.")

        if not isinstance(texto, str):
            raise ValueError(f"Línea {i}: falta la transcripción.")

        x1, y1, x2, y2 = caja

        # Se comprueba que la caja esté dentro de los límites de la imagen.
        if not (0 <= x1 < x2 <= ancho and 0 <= y1 < y2 <= alto):
            raise ValueError(f"Línea {i}: caja fuera de la imagen o invertida: {caja}")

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

