"""Controlador de los formatos de salida de Folio2Doc."""

from pathlib import Path

from folio2doc.documento.formatos_salida.exportar_html import exportar_html
from folio2doc.documento.formatos_salida.exportar_odt import exportar_odt
from folio2doc.documento.formatos_salida.exportar_docx import exportar_docx

# Se relaciona cada formato con su función exportadora.
EXPORTADORES = {
    "html": exportar_html,
    "odt": exportar_odt,
    "docx": exportar_docx
}


def generar_documento(documento: dict, formato: str = "html", ruta_salida: str | Path | None = None) -> Path:
    """Genera un archivo utilizando el exportador solicitado."""

    # lower(): convierte el texto a minúsculas.
    # lstrip("."): elimina el punto inicial, si existe.
    formato = formato.lower().lstrip(".")

    # Se comprueba que el formato esté disponible.
    if formato not in EXPORTADORES:
        disponibles = ", ".join(sorted(EXPORTADORES))
        raise ValueError(f"Formato '{formato}' no disponible. Formatos disponibles: {disponibles}")

    # Se establece una ruta predeterminada cuando no se proporciona ninguna.
    if ruta_salida is None:
        ruta_salida = Path("folio2doc/resultados") / f"documento.{formato}"
    else:
        ruta_salida = Path(ruta_salida)

    # Se ejecuta la función correspondiente al formato seleccionado.
    ruta_generada = EXPORTADORES[formato](documento, ruta_salida)

    return ruta_generada
