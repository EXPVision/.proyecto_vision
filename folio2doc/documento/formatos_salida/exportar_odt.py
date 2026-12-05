"""Genera un documento ODT (LibreOffice Writer) a partir del contenido preparado por reconstruccion.py."""
from pathlib import Path

from odf.opendocument import OpenDocumentText
from odf.style import (MasterPage, PageLayout, PageLayoutProperties,
                       ParagraphProperties, Style, TextProperties)
from odf.text import P


def exportar_odt(documento, ruta_salida):
    """
    Genera un archivo ODT con el texto y el estilo del documento.
    Recibe:
    - documento: contenido y configuración preparados por reconstruccion.py.
    - ruta_salida: lugar donde se guardará el ODT.
    Devuelve la ruta del archivo generado.
    """

    pagina = documento["pagina"]
    estilo = documento["estilo"]
    odt = OpenDocumentText()

    # Tamaño de la hoja y márgenes, igual que en el HTML.
    margen = f'{estilo["margen_mm"]}mm'
    disposicion = PageLayout(name="Folio")
    disposicion.addElement(PageLayoutProperties(
        pagewidth=f'{pagina["ancho_mm"]}mm',
        pageheight=f'{pagina["alto_mm"]}mm',
        printorientation="landscape" if pagina["orientacion"] == "horizontal" else "portrait",
        margintop=margen, marginbottom=margen, marginleft=margen, marginright=margen,
    ))
    odt.automaticstyles.addElement(disposicion)
    odt.masterstyles.addElement(MasterPage(name="Standard", pagelayoutname=disposicion))

    def crear_estilo(nombre, escala=1.0, negrita=False, sangria="0cm", espacio="0cm"):
        """Crea un estilo de párrafo a partir del estilo general del documento."""
        texto = {"fontfamily": estilo["fuente"], "fontsize": f'{estilo["tamano_pt"] * escala:g}pt'}
        if negrita:
            texto["fontweight"] = "bold"
        nuevo = Style(name=nombre, family="paragraph")
        nuevo.addElement(TextProperties(**texto))
        nuevo.addElement(ParagraphProperties(
            marginleft=sangria, margintop=espacio, marginbottom="0cm",
            lineheight=f'{round(estilo["interlineado"] * 100)}%',
        ))
        odt.automaticstyles.addElement(nuevo)
        return nuevo

    # Un estilo por tipo de bloque, con y sin separación antes (como las clases del HTML).
    estilos = {}
    for tipo, opciones in {"titulo": {"escala": 1.2, "negrita": True},
                           "lista": {"sangria": "0.5cm"},
                           "texto": {}}.items():
        estilos[tipo, False] = crear_estilo(f"{tipo}", **opciones)
        estilos[tipo, True] = crear_estilo(f"{tipo}_separacion", espacio="0.35cm", **opciones)

    for bloque in documento["bloques"]:
        clave = (bloque["tipo"], bloque["separacion_antes"])
        odt.text.addElement(P(stylename=estilos.get(clave, estilos["texto", False]), text=bloque["texto"]))

    # Se crea la carpeta de destino si todavía no existe.
    ruta = Path(ruta_salida)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    odt.save(str(ruta))

    return ruta
