"""Analiza la organización del texto reconocido en la fotografía."""

import cv2 as cv
import numpy as np

import re
from statistics import median

# Proporciones utilizadas para buscar trazos horizontales.
FACTOR_SEPARACION = 0.7
FACTOR_TITULO = 1.3
MAX_PALABRAS_TITULO = 12

# Proporciones utilizadas para buscar trazos horizontales.
FACTOR_ANCHO_SUBRAYADO = 0.65
FACTOR_ALTO_SUBRAYADO = 0.35


def obtener_posicion(linea: dict) -> tuple:
    """Obtiene la posición de una caja para ordenar los renglones."""

    caja = linea["bbox_px"]

    x1 = caja[0]
    y1 = caja[1]

    posicion = (y1, x1)

    return posicion


def tiene_marcador_lista(texto: str) -> bool:
    """Comprueba si un texto comienza con un posible marcador de lista."""

    es_lista = False

    # split(): divide el texto en partes.
    # maxsplit=1: realiza como máximo una división.
    partes = texto.split(maxsplit=1)

    # Se comprueba que exista un marcador seguido de contenido.
    if len(partes) == 2:
        marcador = partes[0]

        # Estas variables se inicializan antes de utilizarlas.
        es_numero = False
        es_letra = False

        # Se comprueban marcadores como 1., 2), a), b. o Z).
        if len(marcador) >= 2:
            contenido = marcador[:-1]
            ultimo = marcador[-1]

            if contenido.isdigit():
                es_numero = True

            if len(contenido) == 1:
                if contenido.isalpha():
                    es_letra = True

            if es_numero or es_letra:
                if ultimo == "." or ultimo == ")":
                    es_lista = True

        # Se comprueban marcadores formados por símbolos.
        if not es_lista:
            if len(marcador) <= 3:
                solo_simbolos = True

                for caracter in marcador:
                    # isalnum(): comprueba si es letra o número.
                    if caracter.isalnum() or caracter == "_":
                        solo_simbolos = False

                if solo_simbolos:
                    es_lista = True

    return es_lista


def es_posible_titulo(
        texto: str,
        primero: bool,
        separacion_antes: bool,
        separacion_despues: bool,
        altura_linea: float,
        altura_tipica: float
    ) -> bool:
    """Identifica posibles títulos utilizando características del renglón."""

    # Por defecto, no es un título.
    posible_titulo = False

    # split(): separa el texto en palabras.
    palabras = texto.split()

    if len(palabras) <= MAX_PALABRAS_TITULO:

        # Se comprueba si la caja es más alta que las habituales.
        tamano_destacado = False

        if altura_linea >= altura_tipica * FACTOR_TITULO:
            tamano_destacado = True

        # Se comprueba si el renglón destaca por su posición.
        posicion_destacada = False

        if primero or separacion_antes or separacion_despues:
            posicion_destacada = True

        # Se combinan las pistas de posición, tamaño y mayúsculas.
        if posicion_destacada:

            if tamano_destacado:
                posible_titulo = True

            elif texto.isupper():
                posible_titulo = True

    return posible_titulo


def detectar_subrayado(imagen, caja: list) -> bool:
    """Busca un posible subrayado en la parte inferior de una caja."""

    subrayado = False

    if imagen is not None:
        x1, y1, x2, y2 = caja

        ancho = x2 - x1
        alto = y2 - y1

        # Se examina la mitad inferior y un margen bajo el texto.
        inicio_y = int(y1 + alto / 2)
        fin_y = int(y2 + alto / 6)

        if fin_y > imagen.height:
            fin_y = imagen.height

        # Se comprueba que la región tenga dimensiones válidas.
        if inicio_y < fin_y and ancho > 0:

            # crop(): recorta una región de la fotografía.
            recorte = imagen.crop((int(x1), inicio_y, int(x2), fin_y))

            # asarray(): convierte la imagen en una matriz de píxeles.
            recorte_rgb = recorte.convert("RGB")
            pixeles = np.asarray(recorte_rgb)

            # Se convierte el recorte a escala de grises.
            gris = cv.cvtColor(pixeles, cv.COLOR_RGB2GRAY)

            # Otsu separa aproximadamente la tinta del fondo.
            _, tinta = cv.threshold(gris, 0, 255, cv.THRESH_BINARY_INV + cv.THRESH_OTSU)

            # Se localizan los grupos de píxeles conectados.
            resultado = cv.connectedComponentsWithStats(tinta)

            cantidad = resultado[0]
            regiones = resultado[2]

            for indice in range(1, cantidad):
                ancho_trazo = regiones[indice, cv.CC_STAT_WIDTH]
                alto_trazo = regiones[indice, cv.CC_STAT_HEIGHT]

                trazo_largo = False
                trazo_fino = False

                if ancho_trazo >= ancho * FACTOR_ANCHO_SUBRAYADO:
                    trazo_largo = True

                if alto_trazo <= alto * FACTOR_ALTO_SUBRAYADO:
                    trazo_fino = True

                if trazo_largo and trazo_fino:
                    subrayado = True

    return subrayado


def analizar_estructura(lineas: list, imagen=None) -> list:
    """Ordena los renglones y propone una estructura revisable."""

    bloques = []

    if lineas:

        # sorted(): ordena las líneas sin modificar la lista original.
        # key: indica qué función obtiene los valores de ordenación.
        lineas = sorted(lineas, key=obtener_posicion)

        # Se calculan las alturas de todas las cajas.
        alturas = []

        for linea in lineas:
            caja = linea["bbox_px"]

            y1 = caja[1]
            y2 = caja[3]

            altura = y2 - y1
            alturas.append(altura)

        # median(): obtiene la mediana de las alturas.
        altura_tipica = median(alturas)
        umbral = altura_tipica * FACTOR_SEPARACION

        # Se buscan los extremos horizontales del contenido.
        x_minimo = lineas[0]["bbox_px"][0]
        x_maximo = lineas[0]["bbox_px"][2]

        for linea in lineas:
            caja = linea["bbox_px"]

            if caja[0] < x_minimo:
                x_minimo = caja[0]

            if caja[2] > x_maximo:
                x_maximo = caja[2]

        ancho_contenido = x_maximo - x_minimo

        # enumerate(): recorre las líneas y proporciona su índice.
        for indice_linea, linea in enumerate(lineas):
            caja = linea["bbox_px"]

            separacion_antes = False
            separacion_despues = False

            # Se calcula la separación con el renglón anterior.
            if indice_linea > 0:
                anterior = lineas[indice_linea - 1]

                y_actual = caja[1]
                y_anterior = anterior["bbox_px"][3]

                distancia = y_actual - y_anterior

                if distancia > umbral:
                    separacion_antes = True

            # Se calcula la separación con el renglón siguiente.
            if indice_linea + 1 < len(lineas):
                siguiente = lineas[indice_linea + 1]

                y_siguiente = siguiente["bbox_px"][1]
                y_actual = caja[3]

                distancia = y_siguiente - y_actual

                if distancia > umbral:
                    separacion_despues = True

            # splitlines(): divide el texto cuando contiene saltos de línea.
            fragmentos = linea["texto_actual"].splitlines()

            for indice_fragmento, fragmento in enumerate(fragmentos):

                # strip(): elimina espacios y saltos de línea de los extremos.
                texto = fragmento.strip()

                if texto:

                    # Solo el primer fragmento hereda la separación anterior.
                    espacio_antes = False

                    if indice_fragmento == 0:
                        espacio_antes = separacion_antes

                    # Solo el último fragmento hereda la separación posterior.
                    espacio_despues = False

                    ultimo_fragmento = len(fragmentos) - 1

                    if indice_fragmento == ultimo_fragmento:
                        espacio_despues = separacion_despues

                    # Se identifica si es el primer fragmento del documento.
                    primero = False

                    if indice_linea == 0:
                        if indice_fragmento == 0:
                            primero = True

                    # Por defecto, el contenido se considera texto normal.
                    tipo = "texto"

                    # Se comprueba si parece un elemento de lista.
                    es_lista = tiene_marcador_lista(texto)

                    if es_lista:
                        tipo = "lista"

                    else:
                        altura_linea = caja[3] - caja[1]

                        posible_titulo = es_posible_titulo(
                            texto,
                            primero,
                            espacio_antes,
                            espacio_despues,
                            altura_linea,
                            altura_tipica
                        )

                        if posible_titulo:
                            tipo = "titulo"

                        # Se busca un posible subrayado en la fotografía.
                        # Solo se analiza si la caja contiene un fragmento.
                        if len(fragmentos) == 1:
                            if not primero:
                                subrayado = detectar_subrayado(imagen, caja)

                                if subrayado:
                                    tipo = "subtitulo"

                    # Se calcula la sangría y se conserva como información.
                    # No se aplicará directamente a cada renglón del HTML.
                    sangria = 0

                    if ancho_contenido > 0:
                        desplazamiento = caja[0] - x_minimo
                        sangria = desplazamiento / ancho_contenido * 100

                    # Se busca una fecha al final de un posible título.
                    fecha = ""

                    if tipo == "titulo":
                        coincidencia = re.search(r"\b\d{1,2}/\d{1,2}/\d{2,4}$", texto)

                        if coincidencia is not None:
                            texto_sin_fecha = texto[:coincidencia.start()]
                            texto_sin_fecha = texto_sin_fecha.strip()

                            if texto_sin_fecha:
                                fecha = coincidencia.group(0)
                                texto = texto_sin_fecha

                    # Si hay fecha, se guarda como bloque independiente.
                    if fecha:
                        bloque_fecha = {
                            "tipo": "fecha",
                            "texto": fecha,
                            "lineas_ids": [linea["id"]],
                            "fragmento_id": indice_fragmento + 1,
                            "separacion_antes": espacio_antes,
                            "requiere_revision": True
                        }

                        bloques.append(bloque_fecha)

                        # Se evita duplicar el espacio antes del título.
                        espacio_antes = False

                    # Se conserva el contenido y su referencia original.
                    bloque = {
                        "tipo": tipo,
                        "texto": texto,
                        "lineas_ids": [linea["id"]],
                        "fragmento_id": indice_fragmento + 1,
                        "separacion_antes": espacio_antes,
                        "requiere_revision": True,
                        "bbox_px": caja,
                        "sangria_pct": round(sangria, 2)
                    }

                    bloques.append(bloque)

    return bloques
