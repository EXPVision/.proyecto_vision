"""Genera documentos editables en formato DOCX para Microsoft Word."""

from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Mm, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from folio2doc.documento.formato_listas import ANCHO_MARCADOR_EM, MARCADORES_FIJOS
from folio2doc.documento.reconstruccion import TAMANO_NUMERO_PAGINA, debe_numerar_paginas, medidas_bloque

# Correspondencia entre las alineaciones del documento y las de Word.
ALINEACIONES = {
    "left": WD_ALIGN_PARAGRAPH.LEFT,
    "right": WD_ALIGN_PARAGRAPH.RIGHT,
    "center": WD_ALIGN_PARAGRAPH.CENTER
}


def anadir_campo(parrafo, tipo: str, texto: str = "") -> None:
    """Añade una marca o instrucción XML de un campo de Word."""

    fragmento = parrafo.add_run()

    if tipo == "codigo":
        codigo = OxmlElement("w:instrText")
        codigo.set(qn("xml:space"), "preserve")
        codigo.text = texto
        fragmento._r.append(codigo)

    else:
        marca = OxmlElement("w:fldChar")
        marca.set(qn("w:fldCharType"), tipo)
        fragmento._r.append(marca)


def anadir_numero_pagina(seccion, estilo: dict) -> None:
    """Inserta el número de página centrado en el pie de página."""

    parrafo = seccion.footer.paragraphs[0]
    parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
    seccion.footer_distance = Mm(estilo["margen_mm"] / 2)       # A mitad del margen inferior

    # Un campo se escribe como: inicio, código PAGE, separador, valor de ejemplo y final.
    anadir_campo(parrafo, "begin")
    anadir_campo(parrafo, "codigo", "PAGE")
    anadir_campo(parrafo, "separate")

    parrafo.add_run("1")
    anadir_campo(parrafo, "end")

    # Mismo tipo de letra que el documento, con el tamaño del número de página.
    for fragmento in parrafo.runs:
        fragmento.font.name = estilo["fuente"]
        fragmento.font.size = Pt(TAMANO_NUMERO_PAGINA)


def crear_nivel_lista(numeracion, marcador: str, sangria: float, estilo: dict) -> int:
    """Define el marcador y la sangría de un nivel de Word."""
    identificador = max((int(n.get(qn("w:abstractNumId")))
                         for n in numeracion.findall(qn("w:abstractNum"))), default=-1) + 1
    formato, texto = {
        "numero": ("decimal", "%1."),
        "letra": ("lowerLetter", "%1)")
    }.get(marcador, ("bullet", MARCADORES_FIJOS.get(marcador)))
    
    definicion = OxmlElement("w:abstractNum")
    definicion.set(qn("w:abstractNumId"), str(identificador))
    
    nivel = OxmlElement("w:lvl")
    nivel.set(qn("w:ilvl"), "0")

    for etiqueta, valor in (("start", "1"), ("numFmt", formato), ("suff", "tab"),
                            ("lvlText", texto), ("lvlJc", "left")):
        nodo = OxmlElement("w:" + etiqueta)
        nodo.set(qn("w:val"), valor)
        nivel.append(nodo)

    ancho = Pt(estilo["tamano_pt"] * ANCHO_MARCADOR_EM).twips
    izquierda = Pt(sangria).twips + ancho
    propiedades = OxmlElement("w:pPr")
    
    tabs = OxmlElement("w:tabs")
    tab = OxmlElement("w:tab")
    tab.set(qn("w:val"), "num")
    tab.set(qn("w:pos"), str(izquierda))
    tabs.append(tab)
    
    propiedades.append(tabs)
    
    indentacion = OxmlElement("w:ind")
    indentacion.set(qn("w:left"), str(izquierda))
    indentacion.set(qn("w:hanging"), str(ancho))
    
    propiedades.append(indentacion)
    nivel.append(propiedades)

    propiedades_texto = OxmlElement("w:rPr")
    
    fuentes = OxmlElement("w:rFonts")
    fuente = "Segoe UI Symbol" if marcador in ("estrella", "flecha", "check") else estilo["fuente"]
    
    for atributo in ("ascii", "hAnsi", "eastAsia", "cs"):
        fuentes.set(qn("w:" + atributo), fuente)
    
    propiedades_texto.append(fuentes)
    nivel.append(propiedades_texto)
    definicion.append(nivel)
    numeracion.insert_element_before(definicion, "w:num", "w:numIdMacAtCleanup")
    
    return identificador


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

    # Se añade la numeración de páginas.
    if debe_numerar_paginas(estilo):
        anadir_numero_pagina(seccion, estilo)

    numeracion = word.part.numbering_part.element
    niveles = {}
    grupos = {}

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

        if tipo == "lista":
            marcador = bloque["marcador_lista"]
            grupo = bloque["grupo_lista"]

            if marcador not in niveles:
                niveles[marcador] = crear_nivel_lista(numeracion, marcador, medidas["sangria"], estilo)
            
            if grupo not in grupos:
                numero = numeracion.add_num(niveles[marcador])
                numero.add_lvlOverride(0).add_startOverride(1)
                grupos[grupo] = numero.numId
            
            propiedades_lista = parrafo._p.get_or_add_pPr().get_or_add_numPr()
            propiedades_lista.get_or_add_ilvl().val = 0
            propiedades_lista.get_or_add_numId().val = grupos[grupo]
            
            formato.left_indent = None
            formato.first_line_indent = None

        # Se conservan los saltos de línea del texto.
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
