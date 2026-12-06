"""Genera documentos editables en formato ODT para LibreOffice Writer."""

from pathlib import Path

from odf.opendocument import OpenDocumentText
from odf.style import MasterPage, PageLayout, PageLayoutProperties, ParagraphProperties, Style, TextProperties
from odf.text import H, P
from odf.teletype import addTextToElement

# Proporciones respecto al tamaño de letra general, igual que en el HTML.
FACTOR_TITULO = 1.25
FACTOR_SUBTITULO = 1.08
FACTOR_FECHA = 0.9
FACTOR_SEPARACION = 0.8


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

    odt.automaticstyles.addElement(disposicion)
    odt.masterstyles.addElement(MasterPage(name="Standard", pagelayoutname=disposicion))

    # Se definen los tamaños y espacios de cada tipo de bloque, en puntos.
    base = estilo["tamano_pt"]
    titulo = base * FACTOR_TITULO
    subtitulo = base * FACTOR_SUBTITULO
    fecha = base * FACTOR_FECHA

    # Cada configuración contiene el tamaño, la negrita, la alineación,
    # el espacio superior, el espacio inferior y la sangría izquierda.
    configuraciones = {
        "titulo": (titulo, "bold", "left", 0, titulo * 1.2, 0),
        "subtitulo": (subtitulo, "bold", "left", subtitulo * 1.1, subtitulo * 0.5, 0),
        "fecha": (fecha, "normal", "right", 0, fecha * 0.3, 0),
        "texto": (base, "normal", "left", 0, 0, 0),
        "lista": (base, "normal", "left", 0, 0, base)
    }

    estilos = {}

    # Se crea un estilo de párrafo para cada tipo, con y sin separación.
    for tipo, configuracion in configuraciones.items():
        tamano, peso, alineacion, arriba, abajo, sangria = configuracion

        for separacion in (False, True):
            espacio = arriba
            nombre = tipo

            if separacion:
                nombre += "_separacion"

                if tipo in ("texto", "lista"):
                    espacio = base * FACTOR_SEPARACION

            nuevo = Style(name=nombre, family="paragraph")

            # Se subrayan los subtítulos para diferenciarlos del resto del texto.
            subrayado = "none"

            if tipo == "subtitulo":
                subrayado = "solid"

            nuevo.addElement(TextProperties(
                fontfamily=estilo["fuente"],
                fontsize=f"{tamano:g}pt",
                fontweight=peso,
                textunderlinestyle=subrayado
            ))

            interlineado = estilo["interlineado"]

            if tipo == "titulo":
                interlineado = 1.25

            nuevo.addElement(ParagraphProperties(
                textalign=alineacion,
                margintop=f"{espacio:g}pt",
                marginbottom=f"{abajo:g}pt",
                marginleft=f"{sangria:g}pt",
                lineheight=f"{round(interlineado * 100)}%"
            ))

            odt.automaticstyles.addElement(nuevo)
            estilos[tipo, separacion] = nuevo

    # Se añade el texto corregido al documento, en el orden de los bloques.
    for bloque in documento["bloques"]:

        # Se omiten los bloques eliminados durante la revisión.
        if bloque.get("eliminado", False):
            continue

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
