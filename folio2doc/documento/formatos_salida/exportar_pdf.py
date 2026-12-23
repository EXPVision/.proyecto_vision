"""Genera documentos en formato PDF."""

from functools import partial
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from folio2doc.documento.reconstruccion import TAMANO_NUMERO_PAGINA, debe_numerar_paginas, medidas_bloque

# Fuentes utilizadas en el PDF y sus variantes en negrita.
FUENTES_PDF = {
    "Times New Roman": ("Times-Roman", "Times-Bold"),
    "Arial": ("Helvetica", "Helvetica-Bold"),
    "Courier New": ("Courier", "Courier-Bold")
}

FUENTE_PREDETERMINADA = FUENTES_PDF["Times New Roman"]

ALINEACIONES = {
    "left": TA_LEFT, 
    "right": TA_RIGHT
}

ALTO_LINEA_BASE = 1.15

# Se dibujan los símbolos no incluidos en PDF con ZapfDingbats (fuente de símbolos).
SIMBOLOS_LISTA = ("★", "✓", "→")


def preparar_texto(texto: str) -> str:
    """Convierte el texto del bloque a las marcas que entiende el PDF."""

    # escape(): cambia &, < y > para que no se confundan con marcas del PDF.
    marcado = escape(texto)
    marcado = marcado.replace("\n", "<br/>")

    # Si el bloque empieza con uno de los símbolos de lista, se dibuja con la fuente de símbolos.
    primero = marcado[:1]

    if primero in SIMBOLOS_LISTA:
        marcado = f'<font name="ZapfDingbats">{primero}</font>' + marcado[1:]

    return marcado


def crear_estilo(medidas: dict, estilo: dict) -> ParagraphStyle:
    """Crea el estilo de párrafo del PDF a partir de las medidas comunes del bloque."""

    normal, negrita = FUENTES_PDF.get(estilo["fuente"], FUENTE_PREDETERMINADA)
    fuente = normal

    if medidas["negrita"]:
        fuente = negrita

    estilo_pdf = ParagraphStyle(
        name="bloque",
        fontName=fuente,
        fontSize=medidas["tamano"],
        leading=medidas["tamano"] * medidas["interlineado"] * ALTO_LINEA_BASE,
        alignment=ALINEACIONES[medidas["alineacion"]],
        spaceBefore=medidas["arriba"],
        spaceAfter=medidas["abajo"],
        leftIndent=medidas["sangria"]
    )

    return estilo_pdf


def crear_parrafo(bloque: dict, estilo: dict) -> Paragraph:
    """Convierte un bloque del documento en un párrafo del PDF."""

    separacion = bloque.get("separacion_antes", False)
    medidas = medidas_bloque(bloque["tipo"], separacion, estilo)
    texto = preparar_texto(bloque["texto"])

    if medidas["subrayado"]:
        texto = f"<u>{texto}</u>"

    return Paragraph(texto, crear_estilo(medidas, estilo))


def dibujar_pie(lienzo, documento_pdf, fuente: str, numerar: bool) -> None:
    """Escribe el número de la página abajo y centrado, en el margen inferior."""

    if numerar:
        ancho_pagina = documento_pdf.pagesize[0]
        altura = documento_pdf.bottomMargin / 2     # A mitad del margen inferior

        lienzo.saveState()
        lienzo.setFont(fuente, TAMANO_NUMERO_PAGINA)
        lienzo.drawCentredString(ancho_pagina / 2, altura, str(lienzo.getPageNumber()))
        lienzo.restoreState()


def exportar_pdf(documento: dict, ruta_salida: str | Path) -> Path:
    """Guarda el documento reconstruido en PDF y devuelve su ruta."""

    pagina = documento["pagina"]
    estilo = documento["estilo"]
    margen = estilo["margen_mm"] * mm

    ruta = Path(ruta_salida)
    ruta.parent.mkdir(parents=True, exist_ok=True)

    pdf = SimpleDocTemplate(
        str(ruta),
        pagesize=(pagina["ancho_mm"] * mm, pagina["alto_mm"] * mm),
        leftMargin=margen, rightMargin=margen,
        topMargin=margen, bottomMargin=margen,
        title="Documento reconstruido"
    )

    contenido = []

    for bloque in documento["bloques"]:
        contenido.append(crear_parrafo(bloque, estilo))

    # Un PDF sin ningún contenido no tiene páginas y no se puede abrir: se deja una hoja en blanco.
    if not contenido:
        contenido.append(Spacer(1, 1))

    # El pie se dibuja igual en la primera hoja y en las siguientes.
    fuente_normal = FUENTES_PDF.get(estilo["fuente"], FUENTE_PREDETERMINADA)[0]
    pie = partial(dibujar_pie, fuente=fuente_normal, numerar=debe_numerar_paginas(estilo))

    pdf.build(contenido, onFirstPage=pie, onLaterPages=pie)

    return ruta
