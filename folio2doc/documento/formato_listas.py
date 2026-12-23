"""Marcadores de lista y texto preparado para los exportadores."""

import re
from copy import deepcopy

ESTILOS_LISTA = ("guion", 
                 "punto", 
                 "estrella", 
                 "numero", 
                 "letra", 
                 "flecha", 
                 "check")
ANCHO_MARCADOR_EM = 1.8
MARCADORES_FIJOS = {
    "guion": "-", 
    "punto": "•", 
    "estrella": "★",
    "flecha": "→", 
    "check": "✓"
}
# Cada grupo tiene el mismo nombre que su estilo de lista.
PATRON_MARCADOR = re.compile(
    r"^\s*(?:"
    r"(?P<numero>\d+[.)])|"
    r"(?P<letra>[A-Za-z][.)])|"
    r"(?P<guion>[-–—])|"
    r"(?P<punto>[•·])|"
    r"(?P<estrella>[★*])|"
    r"(?P<flecha>->|[→➜])|"
    r"(?P<check>[✓✔])"
    r")\s+"
)


def tiene_marcador_lista(texto: str) -> bool:
    """Comprueba si hay un marcador reconocido seguido de contenido."""

    # match(): busca una coincidencia al INICIO del texto.
    # strip(): quita espacios sobrantes al inicio o al final.
    coincidencia = PATRON_MARCADOR.match(texto.strip())

    return coincidencia is not None


def detectar_marcador_lista(texto: str) -> str:
    """Identifica el estilo del marcador de lista."""

    estilo = "guion"
    coincidencia = PATRON_MARCADOR.match(texto.strip())

    if coincidencia is not None:
        # lastgroup: obtiene el nombre del grupo que ha coincidido.
        estilo = coincidencia.lastgroup

    return estilo


def limpiar_marcador_lista(texto: str) -> str:
    """Retira un marcador antiguo para evitar duplicarlo al exportar."""

    limpio = PATRON_MARCADOR.sub("", texto, count=1)
    return limpio


def preparar_listas(bloques: list, marcadores_texto: bool = False) -> list:
    """Prepara los grupos y retira los prefijos de la transcripción."""

    marcados = []
    estilo_anterior = ""
    consecutivo = 0
    grupo = 0

    for bloque in bloques:
        copia = deepcopy(bloque)    # Se copia para no afectar al bloque original.

        if copia["tipo"] == "lista":
            estilo = copia.get("marcador_lista")

            # Si todavía no se ha seleccionado un estilo, se detecta a partir del texto reconocido.
            if estilo is None:
                estilo = detectar_marcador_lista(copia["texto"])

            if estilo not in ESTILOS_LISTA:
                estilo = "guion"

            # Se reinicia el contador al cambiar el estilo o comenzar otra lista.
            if estilo != estilo_anterior or copia.get("separacion_antes", False):
                consecutivo = 0
                grupo += 1

            consecutivo += 1    # Se incrementa el contador de la lista.

            if estilo == "numero":
                marcador = str(consecutivo) + "."
            
            elif estilo == "letra":
                numero = consecutivo    # Convierte 1 en 'a', 2 en 'b' y así sucesivamente.
                letras = ""

                while numero > 0:
                    numero -= 1
                    letras = chr(97 + numero % 26) + letras
                    numero = numero // 26

                marcador = letras + ")"
            
            else:
                marcador = MARCADORES_FIJOS[estilo]

            texto_limpio = limpiar_marcador_lista(copia["texto"])
            copia["texto"] = marcador + " " + texto_limpio if marcadores_texto else texto_limpio
            copia["marcador_lista"] = estilo
            copia["grupo_lista"] = grupo
            estilo_anterior = estilo
        
        else:
            consecutivo = 0
            estilo_anterior = ""

        marcados.append(copia)

    return marcados
