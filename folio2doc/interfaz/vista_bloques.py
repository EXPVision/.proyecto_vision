"""Validación y guardado de los bloques corregidos del documento."""

import math
import json
from copy import deepcopy

from folio2doc.interfaz.vista_listas import ESTILOS_LISTA, detectar_marcador_lista

TIPOS_BLOQUE = ("titulo", "subtitulo", "texto", "lista", "fecha")

def asignar_identificadores(documento: dict) -> None:
    """Da a cada bloque un identificador estable, incluso en revisiones antiguas."""

    for indice, bloque in enumerate(documento["bloques"]):
        if not bloque.get("id_bloque"):
            bloque["id_bloque"] = f"original_{indice}"


def validar_caja(caja: list, ancho: int, alto: int) -> list:
    """Comprueba que una caja nueva cabe en la imagen original."""

    if not isinstance(caja, list) or len(caja) != 4:
        raise ValueError("La caja debe tener cuatro coordenadas.")

    coordenadas = []

    for valor in caja:
        if type(valor) not in (int, float):
            raise ValueError("Las coordenadas deben ser numéricas.")

        if not math.isfinite(valor):
            raise ValueError("Las coordenadas no pueden ser infinitas.")

        if not float(valor).is_integer():
            raise ValueError("Las coordenadas deben ser píxeles enteros.")

        coordenadas.append(int(valor))

    x1, y1, x2, y2 = coordenadas

    if not (0 <= x1 < x2 <= ancho and 0 <= y1 < y2 <= alto):
        raise ValueError("La caja queda fuera de los límites de la fotografía.")

    return coordenadas



def actualizar_bloques(servidor, nuevos):
    """Guarda las ediciones y acepta nuevas cajas sin perder las originales."""

    if not isinstance(nuevos, list):
        raise ValueError("Los bloques enviados deben formar una lista.")

    if len(nuevos) > 2000:
        raise ValueError("Demasiados bloques en el documento.")

    with servidor.bloqueo:
        documento = deepcopy(servidor.documento)
        existentes = {}

        for bloque in documento["bloques"]:
            existentes[bloque["id_bloque"]] = bloque

        identificadores = set()
        bloques_actualizados = []
        ancho = documento["pagina"]["ancho_px"]
        alto = documento["pagina"]["alto_px"]

        for indice, nuevo in enumerate(nuevos):
            if not isinstance(nuevo, dict):
                raise ValueError(f"Bloque {indice + 1}: datos no válidos.")

            identificador = nuevo.get("id_bloque")
            texto = nuevo.get("texto")
            tipo = nuevo.get("tipo")
            eliminado = nuevo.get("eliminado", False)
            marcador_lista = nuevo.get("marcador_lista")

            if not isinstance(identificador, str) or len(identificador) > 100:
                raise ValueError(f"Bloque {indice + 1}: identificador no válido.")

            if identificador in identificadores:
                raise ValueError("Hay dos bloques con el mismo identificador.")

            identificadores.add(identificador)

            if not isinstance(eliminado, bool):
                raise ValueError(f"Bloque {indice + 1}: eliminación no válida.")

            if not isinstance(texto, str):
                raise ValueError(f"Bloque {indice + 1}: el texto no es válido.")

            if len(texto) > 20000:
                raise ValueError(f"Bloque {indice + 1}: texto demasiado largo.")

            if tipo not in TIPOS_BLOQUE:
                raise ValueError(f"Bloque {indice + 1}: tipo desconocido.")

            if marcador_lista is None:
                marcador_lista = detectar_marcador_lista(texto)

            if marcador_lista not in ESTILOS_LISTA:
                raise ValueError(f"Bloque {indice + 1}: marcador de lista desconocido.")

            if identificador in existentes:
                bloque = deepcopy(existentes[identificador])
                cambio_texto = bloque["texto"] != texto
                cambio_tipo = bloque["tipo"] != tipo
                cambio_eliminacion = bloque.get("eliminado", False) != eliminado
                estilo_anterior = bloque.get("marcador_lista")

                if estilo_anterior is None:
                    estilo_anterior = detectar_marcador_lista(bloque["texto"])

                cambio_marcador = estilo_anterior != marcador_lista

                if cambio_texto or cambio_tipo or cambio_eliminacion or cambio_marcador:
                    bloque["revisada"] = True

                # Las cajas de Qwen siguen siendo inmutables.
                if bloque.get("creado_manualmente", False):
                    caja = validar_caja(nuevo.get("bbox_px"), ancho, alto)

                    if caja != bloque["bbox_px"]:
                        bloque["revisada"] = True

                    bloque["bbox_px"] = caja

            else:
                # Solo se pueden crear bloques identificados como manuales.
                if not identificador.startswith("nuevo_") or not nuevo.get("creado_manualmente"):
                    raise ValueError("No se reconoce una de las cajas añadidas.")

                caja = validar_caja(nuevo.get("bbox_px"), ancho, alto)
                bloque = {
                    "id_bloque": identificador,
                    "creado_manualmente": True,
                    "tipo": tipo,
                    "texto": texto,
                    "lineas_ids": [],
                    "fragmento_id": 1,
                    "bbox_px": caja,
                    "separacion_antes": False,
                    "requiere_revision": False,
                    "revisada": True
                }

            bloque["texto"] = texto
            bloque["tipo"] = tipo
            bloque["eliminado"] = eliminado
            bloque["marcador_lista"] = marcador_lista
            bloques_actualizados.append(bloque)

        # Los originales no desaparecen del historial: se eliminan mediante su marca.
        for identificador in existentes:
            if identificador not in identificadores:
                raise ValueError("Falta un bloque original. Utiliza Eliminar en el editor.")

        documento["bloques"] = bloques_actualizados
        ruta = servidor.ruta_revision
        ruta.parent.mkdir(parents=True, exist_ok=True)
        temporal = ruta.with_name(ruta.name + ".tmp")
        temporal.write_text(json.dumps(documento, ensure_ascii=False, indent=2), encoding="utf-8")
        temporal.replace(ruta)
        servidor.documento = documento
        servidor.archivo_exportado = None

