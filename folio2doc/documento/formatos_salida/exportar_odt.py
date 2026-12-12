"""Genera documentos editables en formato ODT para LibreOffice Writer."""

from pathlib import Path

from odf.opendocument import OpenDocumentText
from odf.style import (Footer, FooterStyle, HeaderFooterProperties, MasterPage, PageLayout,
                       PageLayoutProperties, ParagraphProperties, Style, TextProperties)
from odf.text import H, P, PageNumber
from odf.teletype import addTextToElement

from folio2doc.documento.reconstruccion import FORMATO_BLOQUES, TAMANO_NUMERO_PAGINA, debe_numerar_paginas, medidas_bloque


def exportar_odt(documento: dict, ruta_salida: str | Path) -> Path:
    """Guarda el documento reconstruido en ODT y devuelve su ruta."""

    pagina = documento["pagina"]
    estilo = documento["estilo"]
    odt = OpenDocumentText()

    # Se configura el tamaño de papel, la orientación y los márgenes.
    orientacion = "portrait"

    if pagina["orientacion"] == "horizontal":
        orientacion = "landscape"

    margen = f'{estilo["margen_mm"]}mm'
    disposicion = PageLayout(name="ConfiguracionPagina")

    disposicion.addElement(PageLayoutProperties(
        pagewidth=f'{pagina["ancho_mm"]}mm',
        pageheight=f'{pagina["alto_mm"]}mm',
        printorientation=orientacion,
        margintop=margen, marginbottom=margen,
        marginleft=margen, marginright=margen
    ))

    maestra = MasterPage(name="Standard", pagelayoutname=disposicion)

    # El número de página va en el pie, centrado.
    if debe_numerar_paginas(estilo):
        espacio_pie = FooterStyle()
        espacio_pie.addElement(HeaderFooterProperties(minheight="5mm", margintop="3mm"))
        disposicion.addElement(espacio_pie)

        estilo_numero = Style(name="NumeroPagina", family="paragraph")
        estilo_numero.addElement(TextProperties(
            fontfamily=estilo["fuente"], fontsize=f"{TAMANO_NUMERO_PAGINA}pt"
        ))
        estilo_numero.addElement(ParagraphProperties(textalign="center"))
        odt.automaticstyles.addElement(estilo_numero)

        pie = Footer()
        numero = P(stylename=estilo_numero)
        numero.addElement(PageNumber(selectpage="current"))
        pie.addElement(numero)
        maestra.addElement(pie)

    odt.automaticstyles.addElement(disposicion)
    odt.masterstyles.addElement(maestra)

    estilos = {}

    # Se crea un estilo de párrafo para cada tipo, con y sin separación.
    for tipo in FORMATO_BLOQUES:
        for separacion in (False, True):
            medidas = medidas_bloque(tipo, separacion, estilo)

            nombre = tipo

            if separacion:
                nombre += "_separacion"

            nuevo = Style(name=nombre, family="paragraph")

            # ODT escribe la negrita y el subrayado con palabras, no con True o False.
            peso = "normal"

            if medidas["negrita"]:
                peso = "bold"

            subrayado = "none"

            if medidas["subrayado"]:
                subrayado = "solid"

            nuevo.addElement(TextProperties(
                fontfamily=estilo["fuente"],
                fontsize=f"{medidas['tamano']:g}pt",
                fontweight=peso,
                textunderlinestyle=subrayado
            ))

            nuevo.addElement(ParagraphProperties(
                textalign=medidas["alineacion"],
                margintop=f"{medidas['arriba']:g}pt",
                marginbottom=f"{medidas['abajo']:g}pt",
                marginleft=f"{medidas['sangria']:g}pt",
                lineheight=f"{round(medidas['interlineado'] * 100)}%"
            ))

            odt.automaticstyles.addElement(nuevo)
            estilos[tipo, separacion] = nuevo

    # Se añade el texto corregido al documento, en el orden de los bloques.
    for bloque in documento["bloques"]:
        tipo = bloque["tipo"]
        separacion = bloque.get("separacion_antes", False)
        estilo_bloque = estilos.get((tipo, separacion), estilos["texto", False])

        # H(): encabezado editable de Writer.
        # P(): párrafo editable.
        if tipo == "titulo":
            parrafo = H(outlinelevel=1, stylename=estilo_bloque)

        elif tipo == "subtitulo":
            parrafo = H(outlinelevel=2, stylename=estilo_bloque)

        else:
            parrafo = P(stylename=estilo_bloque)

        # Se conservan los saltos de línea, espacios y caracteres especiales.
        # Los marcadores de lista llegan preparados desde la vista previa.
        addTextToElement(parrafo, bloque["texto"])
        odt.text.addElement(parrafo)

    # Se crea la carpeta de destino y se guarda el documento editable.
    ruta = Path(ruta_salida)
    ruta.parent.mkdir(parents=True, exist_ok=True)

    odt.save(str(ruta), addsuffix=False)

    return ruta
