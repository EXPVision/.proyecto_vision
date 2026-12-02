"""Analiza la organización del texto reconocido en la fotografía."""

import re
from statistics import median

# Valores utilizados para identificar elementos del documento.
FACTOR_SEPARACION = 0.7


def identificar_tipo(texto):
    """Identifica posibles títulos, listas y otros fragmentos de texto."""

    # strip(): eliminar los caracteres iniciales y finales.
    texto = texto.strip()

    # Se reconocen las listas que comienzan con viñetas o números.
    if re.match(r"^([-*•]|\d+[.)])\s+", texto):
        return "lista"

    # Se consideran posibles títulos los textos escritos en mayúsculas.
    if texto.isupper() and any(caracter.isalpha() for caracter in texto):
        return "titulo"

    return "texto"



def analizar_estructura(lineas):
    """Clasifica los fragmentos de texto sin unir transcripciones diferentes."""

    if not lineas:
        return []

    # Se ordenan los renglones según su posición en la fotografía.
    lineas = sorted(lineas, key=lambda linea: (linea["bbox_px"][1], linea["bbox_px"][0]))

    # Se calcula una altura habitual para detectar separaciones.
    alturas = [linea["bbox_px"][3] - linea["bbox_px"][1] for linea in lineas]
    altura_tipica = median(alturas)

    bloques = []
    anterior = None

    for linea in lineas:
        # Se separan los fragmentos cuando Qwen incluye saltos de línea.
        fragmentos = linea["texto_actual"].splitlines()

        for indice, fragmento in enumerate(fragmentos):
            texto = fragmento.strip()

            if not texto:
                continue

            tipo = identificar_tipo(texto)

            # La distancia vertical solo se calcula para el primer fragmento de cada caja.
            espacio = linea["bbox_px"][1] - anterior["bbox_px"][3] if anterior else 0
            separacion = indice == 0 and espacio > altura_tipica * FACTOR_SEPARACION

            # Cada fragmento conserva la referencia a su caja original.
            bloques.append({
                "tipo": tipo,
                "texto": texto,
                "lineas_ids": [linea["id"]],
                "fragmento_id": indice + 1,
                "separacion_antes": separacion,
                "requiere_revision": True
            })

        anterior = linea

    return bloques

