"""Controlador de los formatos de salida de Folio2Doc."""

from pathlib import Path

from folio2doc.documento.formatos_salida.exportar_html import exportar_html
from folio2doc.documento.formatos_salida.exportar_odt import exportar_odt


# Relaciona cada formato con su función exportadora.
# Añadiremos PDF, DOCX y LaTeX cuando estén implementados.
EXPORTADORES = {
    "html": exportar_html,
    "odt": exportar_odt,
}


def generar_documento(documento, formato="html", ruta_salida=None):
    """Genera un archivo utilizando el exportador solicitado."""

    formato = formato.lower().lstrip(".")

    if formato not in EXPORTADORES:
        disponibles = ", ".join(sorted(EXPORTADORES))
        raise ValueError(
            f"Formato '{formato}' no disponible. "
            f"Formatos disponibles: {disponibles}"
        )

    if ruta_salida is None:
        ruta_salida = (
            Path("folio2doc/resultados") / f"documento.{formato}"
        )
    else:
        ruta_salida = Path(ruta_salida)

    return EXPORTADORES[formato](documento, ruta_salida)
