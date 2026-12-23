"""Genera documentos editables en formato ODT para LibreOffice Writer."""

from pathlib import Path

from odf.opendocument import OpenDocumentText
from odf.style import (Footer, FooterStyle, HeaderFooterProperties, ListLevelProperties, MasterPage, PageLayout,
                       PageLayoutProperties, ParagraphProperties, Style, TextProperties)
from odf.text import H, List, ListItem, ListLevelStyleBullet, ListLevelStyleNumber, ListStyle, P, PageNumber
from odf.teletype import addTextToElement

from folio2doc.documento.formato_listas import ANCHO_MARCADOR_EM, MARCADORES_FIJOS
from folio2doc.documento.reconstruccion import FORMATO_BLOQUES, TAMANO_NUMERO_PAGINA, debe_numerar_paginas, medidas_bloque


def crear_estilo_lista(marcador: str, sangria: float, estilo: dict):
    """Define el nivel único de una lista de Writer."""
    lista = ListStyle(name="Lista_" + marcador)
    
    if marcador in ("numero", "letra"):
        formato, sufijo = ("1", ".") if marcador == "numero" else ("a", ")")
    
        nivel = ListLevelStyleNumber(level=1, numformat=formato, numsuffix=sufijo, startvalue=1)
    
    else:
        nivel = ListLevelStyleBullet(level=1, bulletchar=MARCADORES_FIJOS[marcador])
    
    nivel.addElement(ListLevelProperties(
        spacebefore=f"{sangria:g}pt", minlabelwidth=f"{estilo['tamano_pt'] * ANCHO_MARCADOR_EM:g}pt"
    ))
    
    fuente = "Segoe UI Symbol" if marcador in ("estrella", "flecha", "check") else estilo["fuente"]
    
    nivel.addElement(TextProperties(fontfamily=fuente, fontsize=f"{estilo['tamano_pt']:g}pt"))
    lista.addElement(nivel)
    
    return lista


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

    # Se centra el número de página en el pie.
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

            # Se convierten los valores booleanos en propiedades de estilo ODT.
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

            propiedades = ParagraphProperties(
                textalign=medidas["alineacion"],
                margintop=f"{medidas['arriba']:g}pt",
                marginbottom=f"{medidas['abajo']:g}pt",
                lineheight=f"{round(medidas['interlineado'] * 100)}%"
            )

            if tipo != "lista":
                propiedades.setAttribute("marginleft", f"{medidas['sangria']:g}pt")
            
            nuevo.addElement(propiedades)

            odt.automaticstyles.addElement(nuevo)
            estilos[tipo, separacion] = nuevo

    # Se añade el texto corregido al documento, en el orden de los bloques.
    estilos_lista = {}
    grupos = {}

    for bloque in documento["bloques"]:
        tipo = bloque["tipo"]
        separacion = bloque.get("separacion_antes", False)
        estilo_bloque = estilos.get((tipo, separacion), estilos["texto", False])

        # Se utilizan encabezados para los títulos y subtítulos (H()), y párrafos (P()) para el resto.
        if tipo == "titulo":
            parrafo = H(outlinelevel=1, stylename=estilo_bloque)

        elif tipo == "subtitulo":
            parrafo = H(outlinelevel=2, stylename=estilo_bloque)

        else:
            parrafo = P(stylename=estilo_bloque)

        # Se conservan los saltos de línea, espacios y caracteres especiales.
        addTextToElement(parrafo, bloque["texto"])

        if tipo == "lista":
            marcador = bloque["marcador_lista"]
            grupo = bloque["grupo_lista"]
            
            if marcador not in estilos_lista:
                sangria = medidas_bloque("lista", False, estilo)["sangria"]
                estilos_lista[marcador] = crear_estilo_lista(marcador, sangria, estilo)
                odt.automaticstyles.addElement(estilos_lista[marcador])
            
            if grupo not in grupos:
                grupos[grupo] = List(stylename=estilos_lista[marcador], continuenumbering=False)
                odt.text.addElement(grupos[grupo])
            
            elemento = ListItem()
            elemento.addElement(parrafo)
            grupos[grupo].addElement(elemento)
        
        else:
            odt.text.addElement(parrafo)

    # Se crea la carpeta de destino y se guarda el documento editable.
    ruta = Path(ruta_salida)
    ruta.parent.mkdir(parents=True, exist_ok=True)

    odt.save(str(ruta), addsuffix=False)

    return ruta
