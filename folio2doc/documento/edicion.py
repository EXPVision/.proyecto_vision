"""Validación, actualización y guardado de los bloques del documento."""

import json
from copy import deepcopy
from pathlib import Path

from folio2doc.documento.reconstruccion import TAMANOS_FOLIO, validar_caja
from folio2doc.documento.formato_listas import ESTILOS_LISTA, detectar_marcador_lista

# Tipos de bloques admitidos por el editor.
TIPOS_BLOQUE = ("titulo", "subtitulo", "texto", "lista", "fecha")

# Límites de los datos recibidos desde el editor.
MAX_BLOQUES = 2000
MAX_IDENTIFICADOR = 100
MAX_TEXTO = 20000

# Opciones de formato disponibles durante la edición.
FUENTES_DISPONIBLES = ("Times New Roman", "Arial", "Courier New")
TAMANOS_LETRA = (10, 11, 12, 14, 16)


def asignar_identificadores(documento: dict) -> None:
    """Da a cada bloque un identificador estable, incluso en revisiones antiguas."""

    for indice, bloque in enumerate(documento["bloques"]):
        if not bloque.get("id_bloque"):
            bloque["id_bloque"] = f"original_{indice}"


def validar_bloque(nuevo: dict, indice: int) -> dict:
    """Comprueba las propiedades del bloque recibido desde el editor."""

    if not isinstance(nuevo, dict):
        raise ValueError(f"Bloque {indice + 1}: datos no válidos.")

    identificador = nuevo.get("id_bloque")
    texto = nuevo.get("texto")
    tipo = nuevo.get("tipo")
    eliminado = nuevo.get("eliminado", False)
    marcador_lista = nuevo.get("marcador_lista")
    separacion = nuevo.get("separacion_antes", False)

    if not isinstance(identificador, str) or len(identificador) > MAX_IDENTIFICADOR:
        raise ValueError(f"Bloque {indice + 1}: identificador no válido.")

    if not isinstance(eliminado, bool):
        raise ValueError(f"Bloque {indice + 1}: eliminación no válida.")

    if not isinstance(texto, str):
        raise ValueError(f"Bloque {indice + 1}: el texto no es válido.")

    if len(texto) > MAX_TEXTO:
        raise ValueError(f"Bloque {indice + 1}: texto demasiado largo.")

    if tipo not in TIPOS_BLOQUE:
        raise ValueError(f"Bloque {indice + 1}: tipo desconocido.")

    if marcador_lista is None:
        marcador_lista = detectar_marcador_lista(texto)

    if marcador_lista not in ESTILOS_LISTA:
        raise ValueError(f"Bloque {indice + 1}: marcador de lista desconocido.")

    if not isinstance(separacion, bool):
        raise ValueError(f"Bloque {indice + 1}: separación no válida.")

    # Se conservan las propiedades adicionales necesarias para las cajas manuales.
    bloque = nuevo.copy()
    bloque["eliminado"] = eliminado
    bloque["marcador_lista"] = marcador_lista
    bloque["separacion_antes"] = separacion

    return bloque


def modificar_bloque(bloque: dict, nuevo: dict, ancho: int, alto: int) -> dict:
    """Aplica las correcciones a un bloque existente y comprueba si ha sido revisado."""

    estilo_anterior = bloque.get("marcador_lista")

    if estilo_anterior is None:
        estilo_anterior = detectar_marcador_lista(bloque["texto"])

    cambio_texto = bloque["texto"] != nuevo["texto"]
    cambio_tipo = bloque["tipo"] != nuevo["tipo"]
    cambio_eliminacion = bloque.get("eliminado", False) != nuevo["eliminado"]
    cambio_marcador = estilo_anterior != nuevo["marcador_lista"]
    cambio_separacion = bloque.get("separacion_antes", False) != nuevo["separacion_antes"]

    if cambio_texto or cambio_tipo or cambio_eliminacion or cambio_marcador or cambio_separacion:
        bloque["revisada"] = True

    # Las cajas de Qwen siguen siendo inmutables.
    if bloque.get("creado_manualmente", False):
        caja = validar_caja(nuevo.get("bbox_px"), ancho, alto)

        if caja != bloque["bbox_px"]:
            bloque["revisada"] = True

        bloque["bbox_px"] = caja

    bloque["texto"] = nuevo["texto"]
    bloque["tipo"] = nuevo["tipo"]
    bloque["eliminado"] = nuevo["eliminado"]
    bloque["marcador_lista"] = nuevo["marcador_lista"]
    bloque["separacion_antes"] = nuevo["separacion_antes"]

    return bloque


def crear_bloque(nuevo: dict, ancho: int, alto: int) -> dict:
    """Crea un bloque añadido manualmente desde el editor."""

    identificador = nuevo["id_bloque"]

    # Solo se pueden crear bloques identificados como manuales.
    if not identificador.startswith("nuevo_") or not nuevo.get("creado_manualmente"):
        raise ValueError("No se reconoce una de las cajas añadidas.")

    caja = validar_caja(nuevo.get("bbox_px"), ancho, alto)

    bloque = {
        "id_bloque": identificador,
        "creado_manualmente": True,
        "tipo": nuevo["tipo"],
        "texto": nuevo["texto"],
        "lineas_ids": [],
        "fragmento_id": 1,
        "bbox_px": caja,
        "separacion_antes": nuevo["separacion_antes"],
        "requiere_revision": False,
        "revisada": True,
        "eliminado": nuevo["eliminado"],
        "marcador_lista": nuevo["marcador_lista"]
    }

    return bloque


def actualizar_bloques(documento: dict, nuevos: list) -> dict:
    """Actualiza los bloques del documento sin perder las cajas originales."""

    if not isinstance(nuevos, list):
        raise ValueError("Los bloques enviados deben formar una lista.")

    if len(nuevos) > MAX_BLOQUES:
        raise ValueError("Demasiados bloques en el documento.")

    # Se utiliza una copia para no modificar el documento recibido.
    documento = deepcopy(documento)

    existentes = {}

    for bloque in documento["bloques"]:
        existentes[bloque["id_bloque"]] = bloque

    identificadores = set()
    bloques_actualizados = []

    ancho = documento["pagina"]["ancho_px"]
    alto = documento["pagina"]["alto_px"]

    for indice, nuevo in enumerate(nuevos):
        nuevo = validar_bloque(nuevo, indice)
        identificador = nuevo["id_bloque"]

        if identificador in identificadores:
            raise ValueError("Hay dos bloques con el mismo identificador.")

        identificadores.add(identificador)

        # Se modifica un bloque existente o se crea uno nuevo.
        if identificador in existentes:
            bloque = modificar_bloque(
                existentes[identificador], nuevo, ancho, alto
            )
        else:
            bloque = crear_bloque(nuevo, ancho, alto)

        bloques_actualizados.append(bloque)

    # Los originales no desaparecen del historial: se eliminan mediante su marca.
    for identificador in existentes:
        if identificador not in identificadores:
            raise ValueError("Falta un bloque original. Utiliza Eliminar en el editor.")

    documento["bloques"] = bloques_actualizados

    return documento


def guardar_json(datos: dict | list, ruta: Path) -> None:
    """Guarda los datos en formato JSON."""

    ruta.parent.mkdir(parents=True, exist_ok=True)

    # El archivo temporal protege el archivo anterior en caso de que se produzca un error durante la escritura.
    temporal = ruta.with_name(ruta.name + ".tmp")

    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    temporal.replace(ruta)


def actualizar_formato(documento: dict, formato: dict) -> None:
    """Actualiza la fuente, el tamaño de letra y las dimensiones del folio."""

    fuente = formato["fuente"]
    tamano_pt = formato["tamano_pt"]
    tamano_folio = formato["tamano_folio"]
    numerar_paginas = formato.get("numerar_paginas", documento["estilo"].get("numerar_paginas", True))

    if not isinstance(numerar_paginas, bool):
        raise ValueError("La opción de numeración no es válida.")

    if fuente not in FUENTES_DISPONIBLES:
        raise ValueError("Fuente no disponible.")

    if tamano_pt not in TAMANOS_LETRA:
        raise ValueError("Tamaño de letra no disponible.")

    if tamano_folio not in TAMANOS_FOLIO:
        raise ValueError("Tamaño de folio no disponible.")

    ancho, alto = TAMANOS_FOLIO[tamano_folio]

    if documento["pagina"]["orientacion"] == "horizontal":
        ancho, alto = alto, ancho

    documento["estilo"]["fuente"] = fuente
    documento["estilo"]["tamano_pt"] = tamano_pt
    documento["pagina"]["tamano"] = tamano_folio
    documento["pagina"]["ancho_mm"] = ancho
    documento["pagina"]["alto_mm"] = alto
    documento["estilo"]["numerar_paginas"] = numerar_paginas


def guardar_revision(documento: dict, ruta: Path) -> None:
    """Guarda el documento corregido en formato JSON."""

    guardar_json(documento, ruta)
