"""Genera documentos editables en formato DOCX para Microsoft Word."""

from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Mm, Pt, RGBColor

# Proporciones respecto al tamaño de letra general.
FACTOR_TITULO = 1.25
FACTOR_SUBTITULO = 1.08
FACTOR_FECHA = 0.9
FACTOR_SEPARACION = 0.8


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

    # Se definen los tamaños de letra y espacios de cada tipo de bloque.
    base = estilo["tamano_pt"]
    titulo = base * FACTOR_TITULO
    subtitulo = base * FACTOR_SUBTITULO
    fecha = base * FACTOR_FECHA

    izquierda = WD_ALIGN_PARAGRAPH.LEFT
    derecha = WD_ALIGN_PARAGRAPH.RIGHT

    # Tamaño, negrita, alineación, espacio superior, inferior y sangría.
    configuraciones = {
        "titulo": (titulo, True, izquierda, 0, titulo * 1.2, 0),
        "subtitulo": (subtitulo, True, izquierda, subtitulo * 1.1, subtitulo * 0.5, 0),
        "fecha": (fecha, False, derecha, 0, fecha * 0.3, 0),
        "texto": (base, False, izquierda, 0, 0, 0),
        "lista": (base, False, izquierda, 0, 0, base)
    }

    # Se añade el texto corregido manteniendo el orden de los bloques.
    for bloque in documento["bloques"]:
        if bloque.get("eliminado", False):
            continue

        tipo = bloque["tipo"]
        configuracion = configuraciones.get(tipo, configuraciones["texto"])
        tamano, negrita, alineacion, arriba, abajo, sangria = configuracion

        # Se aplica la separación adicional solicitada durante la revisión.
        if bloque.get("separacion_antes", False):
            if tipo in ("texto", "lista"):
                arriba = base * FACTOR_SEPARACION

        # Se utilizan encabezados de Word para los títulos y subtítulos.
        if tipo == "titulo":
            parrafo = word.add_heading(level=1)

        elif tipo == "subtitulo":
            parrafo = word.add_heading(level=2)

        else:
            parrafo = word.add_paragraph()

        # Se configura la posición y separación del párrafo.
        parrafo.alignment = alineacion
        formato = parrafo.paragraph_format
        formato.space_before = Pt(arriba)
        formato.space_after = Pt(abajo)
        formato.left_indent = Pt(sangria)
        formato.right_indent = Pt(0)
        formato.first_line_indent = Pt(0)
        formato.line_spacing = estilo["interlineado"]

        if tipo == "titulo":
            formato.line_spacing = 1.25

        # Se añade el texto respetando sus saltos de línea y marcadores.
        fragmento = parrafo.add_run(bloque["texto"])
        fragmento.font.name = estilo["fuente"]
        fragmento.font.size = Pt(tamano)
        fragmento.font.bold = negrita
        fragmento.font.italic = False
        fragmento.font.color.rgb = RGBColor(0, 0, 0)
        fragmento.font.underline = False

        if tipo == "subtitulo":
            fragmento.font.underline = True

    # Se crea la carpeta de destino y se guarda el documento editable.
    ruta = Path(ruta_salida)
    ruta.parent.mkdir(parents=True, exist_ok=True)

    word.save(str(ruta))

    return ruta
