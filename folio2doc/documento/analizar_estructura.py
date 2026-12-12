"""Analiza la organización del texto reconocido en la fotografía."""

import cv2 as cv
import numpy as np
import re                                   # Expresiones regulares
from statistics import median

from folio2doc.documento.formato_listas import tiene_marcador_lista

# Medidas para comparar cada línea con el alto normal de las líneas del folio.
SEPARACION_MINIMA_BLOQUES = 0.7 
ALTO_MINIMO_TITULO = 1.3
MAX_PALABRAS_TITULO = 12

# Medidas para reconocer un subrayado dentro de la caja de una línea.
LONGITUD_MINIMA_SUBRAYADO = 0.65
GROSOR_MAXIMO_SUBRAYADO = 0.35

def obtener_posicion(linea: dict) -> tuple:
    """Obtiene la posición de una caja para ordenar los renglones."""

    caja = linea["bbox_px"]

    x1 = caja[0]
    y1 = caja[1]

    posicion = (y1, x1)

    return posicion


def es_posible_titulo(texto: str, primero: bool, separacion_antes: bool, separacion_despues: bool,
                        altura_linea: float, altura_tipica: float) -> bool:
    """Identifica posibles títulos utilizando características del renglón."""

    # Por defecto, no es un título.
    posible_titulo = False

    # split(): separa el texto en palabras.
    palabras = texto.split()

    if len(palabras) <= MAX_PALABRAS_TITULO:

        # Se comprueba si la caja es más alta que las habituales.
        tamano_destacado = False

        if altura_linea >= altura_tipica * ALTO_MINIMO_TITULO:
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


def tiene_subrayado(imagen, caja: list) -> bool:
    """Busca un posible subrayado en la parte inferior de una caja."""

    subrayado = False

    if imagen is not None:
        x1, y1, x2, y2 = caja

        ancho_caja = x2 - x1
        alto_caja = y2 - y1

        # Se examina la mitad inferior y un margen bajo el texto.
        inicio_y = int(y1 + alto_caja / 2)
        fin_y = int(y2 + alto_caja / 6)

        if fin_y > imagen.height:
            fin_y = imagen.height

        # Se comprueba que la región tenga dimensiones válidas.
        if inicio_y < fin_y and ancho_caja > 0:

            # crop(): recorta una región de la fotografía.
            recorte = imagen.crop((int(x1), inicio_y, int(x2), fin_y))

            # asarray(): convierte la imagen en una matriz de píxeles.
            recorte_rgb = recorte.convert("RGB")
            pixeles = np.asarray(recorte_rgb)

            # Se convierte el recorte a escala de grises.
            gris = cv.cvtColor(pixeles, cv.COLOR_RGB2GRAY)

            # Se binariza la imagen para distinguir la tinta del fondo.
            _, tinta = cv.threshold(gris, 0, 255, cv.THRESH_BINARY_INV + cv.THRESH_OTSU)

            # Se localizan los grupos de píxeles conectados.
            resultado = cv.connectedComponentsWithStats(tinta)

            cantidad = resultado[0]     # Número total de componentes
            regiones = resultado[2]     # Stats (matriz) de cada componente

            for indice in range(1, cantidad):
                ancho_trazo = regiones[indice, cv.CC_STAT_WIDTH]
                alto_trazo = regiones[indice, cv.CC_STAT_HEIGHT]

                trazo_largo = False
                trazo_fino = False

                if ancho_trazo >= ancho_caja * LONGITUD_MINIMA_SUBRAYADO:
                    trazo_largo = True

                if alto_trazo <= alto_caja * GROSOR_MAXIMO_SUBRAYADO:
                    trazo_fino = True

                if trazo_largo and trazo_fino:
                    subrayado = True

    return subrayado


def calcular_altura_tipica(lineas:list) -> float:
    """Devuelve el alto que suelen tener las cajas del folio."""

    alturas = []

    for linea in lineas:
        caja = linea["bbox_px"]
        alturas.append(caja[3] - caja[1])

    # median(): valor central de las alturas, para que una caja muy grande no la distorsione.
    altura_tipica = median(alturas)

    return altura_tipica


def calcular_extremos_horizontales(lineas: list) -> tuple:
    """Devuelve dónde empieza el contenido por la izquierda y cuánto mide de ancho."""

    x_minimo = lineas[0]["bbox_px"][0]
    x_maximo = lineas[0]["bbox_px"][2]

    for linea in lineas:
        caja = linea["bbox_px"]

        if caja[0] < x_minimo:
            x_minimo = caja[0]

        if caja[2] > x_maximo:
            x_maximo = caja[2]

    ancho_contenido = x_maximo - x_minimo

    return x_minimo, ancho_contenido


def calcular_separaciones(lineas: list, indice: int, umbral: float) -> tuple:
    """Indica si hay un hueco grande con la línea anterior y con la siguiente."""

    caja = lineas[indice]["bbox_px"]

    separacion_antes = False
    separacion_despues = False

    if indice > 0:
        y_anterior = lineas[indice - 1]["bbox_px"][3]

        if caja[1] - y_anterior > umbral:
            separacion_antes = True

    if indice + 1 < len(lineas):
        y_siguiente = lineas[indice + 1]["bbox_px"][1]

        if y_siguiente - caja[3] > umbral:
            separacion_despues = True

    return separacion_antes, separacion_despues


def calcular_sangria(caja: list, x_minimo: int, ancho_contenido: int) -> float:
    """Calcula cuánto se separa la caja del borde izquierdo en porcentaje del ancho del contenido."""

    sangria = 0

    if ancho_contenido > 0:
        desplazamiento = caja[0] - x_minimo
        sangria = desplazamiento / ancho_contenido * 100    # Mantener la proporción incluso en tamaños de hojas diferentes

    return sangria


def separar_fecha(texto: str) -> tuple:
    """Separa una fecha escrita al final de un título, como 11/11/26."""

    fecha = ""
    coincidencia = re.search(r"\b\d{1,2}/\d{1,2}/\d{2,4}$", texto)  # Se indica el número de dígitos típicos en una fecha.

    if coincidencia is not None:
        texto_sin_fecha = texto[:coincidencia.start()].strip()      # Separa el texto de la fecha (por si están en la misma caja).

        # Si el título era solo la fecha, se deja tal cual.
        if texto_sin_fecha:
            fecha = coincidencia.group(0)   # La coincidencia encontrada es la fecha.
            texto = texto_sin_fecha

    return texto, fecha


def clasificar_fragmento(texto: str, primero: bool, separado_antes: bool, separado_despues: bool,
                        es_unico: bool, caja: list, altura_tipica: float, imagen) -> str:
    """Decide si un fragmento es texto, lista, fecha, título o subtítulo."""

    tipo = "texto"
    altura_linea = caja[3] - caja[1]

    if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{2,4}", texto):
        tipo = "fecha"

    elif tiene_marcador_lista(texto):
        tipo = "lista"

    elif "[ilegible]" not in texto.lower():

        if es_posible_titulo(texto, primero, separado_antes, separado_despues, altura_linea, altura_tipica):
            tipo = "titulo"

        # El subrayado permite identificar un subtítulo.
        if es_unico and tiene_subrayado(imagen, caja):
            if not (primero and tipo == "titulo"):
                tipo = "subtitulo"

    return tipo


def crear_bloques_fragmento(tipo: str, texto: str, linea: dict, indice_fragmento: int,
                            separado_antes: bool, sangria: float) -> list:
    """Crea el bloque de un fragmento, y otro aparte si el título lleva fecha."""

    bloques = []
    fecha = ""

    if tipo == "titulo":
        texto, fecha = separar_fecha(texto)

    # La fecha va como bloque independiente y se queda con la separación anterior.
    if fecha:
        bloques.append({
            "tipo": "fecha",
            "texto": fecha,
            "lineas_ids": [linea["id"]],
            "fragmento_id": indice_fragmento + 1,
            "separacion_antes": separado_antes,     # El SEPARACION_EXTRA se aplica a la fecha (si no se encuentra al inicio del texto)
            "requiere_revision": True
        })

        separado_antes = False

    # La sangría se guarda como información, no se aplica directamente al exportar.
    bloques.append({
        "tipo": tipo,
        "texto": texto,
        "lineas_ids": [linea["id"]],
        "fragmento_id": indice_fragmento + 1,
        "separacion_antes": separado_antes,
        "requiere_revision": True,
        "bbox_px": linea["bbox_px"],
        "sangria_pct": round(sangria, 2)
    })

    return bloques


def crear_bloques_linea(linea: dict, es_primera: bool, separacion_antes: bool, separacion_despues: bool,
                        altura_tipica: float, sangria: float, imagen) -> list:
    """Convierte una línea reconocida en uno o varios bloques."""

    bloques = []
    caja = linea["bbox_px"]

    # splitlines(): divide el texto cuando una misma caja trae varios renglones.
    fragmentos = linea["texto_actual"].splitlines()

    for indice_fragmento, fragmento in enumerate(fragmentos):
        texto = fragmento.strip()

        if texto:
            # Solo el primer fragmento hereda la separación anterior y solo el último la posterior.
            separado_antes = False

            if indice_fragmento == 0:
                separado_antes = separacion_antes

            separado_despues = False

            if indice_fragmento == len(fragmentos) - 1:
                separado_despues = separacion_despues

            primero = False     # Primera línea del documento

            if es_primera and indice_fragmento == 0:
                primero = True

            tipo = clasificar_fragmento(
                texto,
                primero,
                separado_antes,
                separado_despues,
                len(fragmentos) == 1,   # Ahora contiene un único fragmento
                caja,
                altura_tipica,
                imagen
            )

            bloques.extend(crear_bloques_fragmento(
                tipo,
                texto,
                linea,
                indice_fragmento,
                separado_antes,
                sangria
            ))  # Crear registro a todos los fragmentos juntándolos en un bloque

    return bloques


def analizar_estructura(lineas: list, imagen=None) -> list:
    """Ordena los renglones y propone una estructura revisable."""

    bloques = []

    if lineas:

        # sorted(): ordena las líneas sin modificar la lista original.
        # key: indica qué función obtiene los valores de ordenación, espera una función.
        lineas = sorted(lineas, key=obtener_posicion)

        # Se calculan las referencias
        altura_tipica = calcular_altura_tipica(lineas)                      # Altura normal de una línea de texto (píxeles).
        umbral = altura_tipica * SEPARACION_MINIMA_BLOQUES                  # Separación entre bloques.
        x_minimo, ancho_contenido = calcular_extremos_horizontales(lineas)  # x_minimo: coordenada x más a la izquierda de todas las cajas.
                                                                            # ancho_contenido: el ancho total del área de texto.

        # Las fechas independientes y las líneas ilegibles no condicionan la posición del título.
        primera_linea = True

        for indice_linea, linea in enumerate(lineas):
            separacion_antes, separacion_despues = calcular_separaciones(lineas, indice_linea, umbral)
            sangria = calcular_sangria(linea["bbox_px"], x_minimo, ancho_contenido)

            bloques.extend(crear_bloques_linea(
                linea,
                primera_linea,
                separacion_antes,
                separacion_despues,
                altura_tipica,
                sangria,    # Ayuda a identificar listas
                imagen
            ))

            texto = linea["texto_actual"].strip()

            if texto and texto != "[ilegible]" and not re.fullmatch(r"\d{1,2}/\d{1,2}/\d{2,4}", texto):
                primera_linea = False

    return bloques
