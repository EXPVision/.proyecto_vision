"""Marcadores de lista y texto preparado para los exportadores."""

import re
from copy import deepcopy

ESTILOS_LISTA = ("guion", "punto", "estrella", "numero", "letra", "flecha", "check")
MARCADORES_FIJOS = {
    "guion": "-", "punto": "•", "estrella": "★",
    "flecha": "→", "check": "✓"
}
PATRON_MARCADOR = re.compile(r"^\s*(?:\d+[.)]|[A-Za-z][.)]|->|[-–—*•·★→➜✓✔])\s+")

def detectar_marcador_lista(texto: str) -> str:
    """Deduce un marcador inicial cuando el JSON todavía no indica su estilo."""

    estilo = "guion"

    if re.match(r"^\s*\d+[.)]\s+", texto):
        estilo = "numero"
    elif re.match(r"^\s*[A-Za-z][.)]\s+", texto):
        estilo = "letra"
    elif re.match(r"^\s*[•·]\s+", texto):
        estilo = "punto"
    elif re.match(r"^\s*[★*]\s+", texto):
        estilo = "estrella"
    elif re.match(r"^\s*(?:→|➜|->)\s+", texto):
        estilo = "flecha"
    elif re.match(r"^\s*[✓✔]\s+", texto):
        estilo = "check"

    return estilo


def limpiar_marcador_lista(texto: str) -> str:
    """Retira un marcador antiguo para evitar duplicarlo al exportar."""

    limpio = PATRON_MARCADOR.sub("", texto, count=1)
    return limpio


def marcar_listas_para_exportar(bloques: list) -> list:
    """Construye una copia con los marcadores visibles y sin bloques eliminados."""

    activos = []
    estilo_anterior = ""
    consecutivo = 0

    for bloque in bloques:
        if bloque.get("eliminado", False):
            continue

        copia = deepcopy(bloque)

        if copia["tipo"] == "lista":
            estilo = copia.get("marcador_lista", "guion")

            if estilo not in ESTILOS_LISTA:
                estilo = "guion"

            if estilo != estilo_anterior or copia.get("separacion_antes", False):
                consecutivo = 0

            consecutivo += 1

            if estilo == "numero":
                marcador = str(consecutivo) + "."
            elif estilo == "letra":
                numero = consecutivo
                letras = ""

                while numero > 0:
                    numero -= 1
                    letras = chr(97 + numero % 26) + letras
                    numero = numero // 26

                marcador = letras + ")"
            else:
                marcador = MARCADORES_FIJOS[estilo]

            texto_limpio = limpiar_marcador_lista(copia["texto"])
            copia["texto"] = marcador + " " + texto_limpio
            estilo_anterior = estilo
        else:
            consecutivo = 0
            estilo_anterior = ""

        activos.append(copia)

    return activos


