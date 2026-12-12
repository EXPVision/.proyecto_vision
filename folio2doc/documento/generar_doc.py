"""Controlador de los formatos de salida de Folio2Doc."""

from pathlib import Path

from folio2doc.documento.formato_listas import marcar_listas_para_exportar

from folio2doc.documento.formatos_salida.exportar_html import exportar_html
from folio2doc.documento.formatos_salida.exportar_odt import exportar_odt
from folio2doc.documento.formatos_salida.exportar_docx import exportar_docx
from folio2doc.documento.formatos_salida.exportar_pdf import exportar_pdf

# Se relaciona cada formato con su función exportadora.
EXPORTADORES = {
    "html": exportar_html,
    "odt": exportar_odt,
    "docx": exportar_docx,
    "pdf": exportar_pdf
}

# Ruta destino predeterminada
CARPETA_RESULTADOS = Path("folio2doc/resultados")
NOMBRE_PREDETERMINADO = "documento"


def quitar_bloques_eliminados(bloques: list) -> list:
    """Devuelve solo los bloques que no se eliminaron durante la revisión."""

    activos = []

    for bloque in bloques:
        if not bloque.get("eliminado", False):  # Se añade a la lista los bloques que NO están eliminados
            activos.append(bloque)

    return activos


def preparar_para_exportar(documento: dict) -> dict:
    """Devuelve una copia del documento lista para los exportadores, sin tocar el original."""

    bloques_activos = quitar_bloques_eliminados(documento["bloques"])

    # dict(): copia el diccionario para cambiar sus bloques sin modificar el original.
    preparado = dict(documento)
    preparado["bloques"] = marcar_listas_para_exportar(bloques_activos)

    return preparado


def generar_documento(documento: dict, formato: str = "html", ruta_salida: str | Path | None = None) -> Path:
    """Genera un archivo utilizando el exportador solicitado."""

    # lower(): convierte el texto a minúsculas.
    # lstrip("."): elimina el punto inicial, si existe.
    formato = formato.lower().lstrip(".")   # Entrada normalizada

    # Se comprueba que el formato esté disponible.
    if formato not in EXPORTADORES:
        disponibles = ", ".join(sorted(EXPORTADORES))
        raise ValueError(f"Formato '{formato}' no disponible. Formatos disponibles: {disponibles}")

    # Se establece una ruta predeterminada cuando no se proporciona ninguna.
    if ruta_salida is None:
        ruta_salida = CARPETA_RESULTADOS / f"{NOMBRE_PREDETERMINADO}.{formato}"
    else:
        ruta_salida = Path(ruta_salida)

    # Todos los formatos reciben los mismos bloques: sin eliminados y con marcadores de lista.
    documento_preparado = preparar_para_exportar(documento)

    # Se ejecuta la función correspondiente al formato seleccionado.
    ruta_generada = EXPORTADORES[formato](documento_preparado, ruta_salida)

    return ruta_generada
