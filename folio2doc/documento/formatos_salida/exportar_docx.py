"""Genera documentos editables en formato DOCX para Microsoft Word."""

from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Mm, Pt, RGBColor

from folio2doc.documento.reconstruccion import medidas_bloque

# La tabla de medidas guarda la alineación como texto; aquí se pasa al valor de Word.
ALINEACIONES = {
    "left": WD_ALIGN_PARAGRAPH.LEFT,
    "right": WD_ALIGN_PARAGRAPH.RIGHT,
    "center": WD_ALIGN_PARAGRAPH.CENTER
}


def exportar_docx(documento: dict, ruta_salida: str | Path) -> Path:
    """Guarda el documento reconstruido en DOCX y devuelve su ruta."""

    pagina = documento["pagina"]
    estilo = documento["estilo"]
    word = Document()

    # Se configura el tamaño de papel, la orientación y los márgenes.
    seccion = word.sections[0]
    seccion.orientation = WD_ORIENT.PORTRAIT

    if pagina["orientacion"] == "horizontal":
        seccion.orientation = WD_ORIENT.LANDSCAPE

    seccion.page_width = Mm(pagina["ancho_mm"])
    seccion.page_height = Mm(pagina["alto_mm"])

    margen = Mm(estilo["margen_mm"])
    seccion.top_margin = margen
    seccion.bottom_margin = margen
    seccion.left_margin = margen
    seccion.right_margin = margen

    # Se añade el texto corregido manteniendo el orden de los bloques.
    for bloque in documento["bloques"]:
        tipo = bloque["tipo"]
        separacion = bloque.get("separacion_antes", False)
        medidas = medidas_bloque(tipo, separacion, estilo)

        # Se utilizan encabezados de Word para los títulos y subtítulos.
        if tipo == "titulo":
            parrafo = word.add_heading(level=1)

        elif tipo == "subtitulo":
            parrafo = word.add_heading(level=2)

        else:
            parrafo = word.add_paragraph()

        # Se configura la posición y separación del párrafo.
        parrafo.alignment = ALINEACIONES[medidas["alineacion"]]
        formato = parrafo.paragraph_format
        formato.space_before = Pt(medidas["arriba"])
        formato.space_after = Pt(medidas["abajo"])
        formato.left_indent = Pt(medidas["sangria"])
        formato.right_indent = Pt(0)
        formato.first_line_indent = Pt(0)
        formato.line_spacing = medidas["interlineado"]

        # Se añade el texto respetando sus saltos de línea y marcadores.
        fragmento = parrafo.add_run(bloque["texto"])
        fragmento.font.name = estilo["fuente"]
        fragmento.font.size = Pt(medidas["tamano"])
        fragmento.font.bold = medidas["negrita"]
        fragmento.font.italic = False
        fragmento.font.color.rgb = RGBColor(0, 0, 0)
        fragmento.font.underline = medidas["subrayado"]

    # Se crea la carpeta de destino y se guarda el documento editable.
    ruta = Path(ruta_salida)
    ruta.parent.mkdir(parents=True, exist_ok=True)

    word.save(str(ruta))

    return ruta
