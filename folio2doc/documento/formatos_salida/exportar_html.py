"""Genera un documento HTML a partir del contenido preparado por reconstruccion.py."""

from html import escape
from pathlib import Path

from folio2doc.documento.formato_listas import ANCHO_MARCADOR_EM, MARCADORES_FIJOS
from folio2doc.documento.reconstruccion import FORMATO_BLOQUES, medidas_bloque


def generar_css_bloques(estilo: dict) -> str:
    """Genera las reglas CSS a partir del formato común del documento."""

    reglas = []     # Cada string es una regla CSS completa

    for tipo in FORMATO_BLOQUES:
        for separacion in (False, True):
            medidas = medidas_bloque(tipo, separacion, estilo)  # Diccionario de medidas: cada tipo por cada separación.

            # Se construye el selector CSS correspondiente al tipo de bloque.
            selector = "." + tipo

            if separacion:
                selector += ".separacion"   # Un elemento puede tener ambas clases a la vez.

            # Se convierten los valores booleanos a propiedades CSS.
            peso = "normal"

            if medidas["negrita"]:
                peso = "bold"

            decoracion = "none"

            if medidas["subrayado"]:
                decoracion = "underline"

            # Se utilizan las mismas medidas. 
            regla = f"""
    {selector} {{
        font-size: {medidas['tamano']:g}pt;
        font-weight: {peso};
        text-decoration: {decoracion};
        text-align: {medidas['alineacion']};
        line-height: {medidas['interlineado']};
        margin: {medidas['arriba']:g}pt 0 {medidas['abajo']:g}pt {medidas['sangria']:g}pt;
    }}
"""         # selector -> identifica qué elementos HTML se aplica la regla CSS.
            # :g -> quita los ceros sobrantes
            # margin -> arriba, derecha, abajo, izquierda
            reglas.append(regla)

    return "\n".join(reglas)


def exportar_html(documento: dict, ruta_salida: str | Path) -> Path:
    """
    Genera un archivo HTML con el texto y el estilo del documento.
    Recibe:
    - documento: contenido y configuración preparados por reconstruccion.py.
    - ruta_salida: lugar donde se guardará el HTML.
    Devuelve la ruta del archivo generado.
    """

    # Se obtienen las medidas de la página y el estilo general.
    pagina = documento["pagina"]
    estilo = documento["estilo"]

    ancho_mm = pagina["ancho_mm"]
    alto_mm = pagina["alto_mm"]

    fuente = escape(estilo["fuente"], quote=True)   # Convierte " en &quot;
    tamano_pt = estilo["tamano_pt"]
    interlineado = estilo["interlineado"]
    margen_mm = estilo["margen_mm"]
    
    elementos = []
    grupo_actual = None
    etiqueta_lista = None

    # Cada bloque se escribe con la etiqueta HTML que le corresponde según su tipo.
    for bloque in documento["bloques"]:
        # escape() evita que el texto reconocido se interprete como código HTML (<, >, %, etc.).
        texto = escape(bloque["texto"])
        tipo = bloque["tipo"]
        grupo = bloque.get("grupo_lista")
        
        if grupo != grupo_actual:
            if etiqueta_lista is not None:
                elementos.append(f"</{etiqueta_lista}>")
            
            etiqueta_lista = None
            grupo_actual = grupo
            
            if grupo is not None:
                marcador = bloque["marcador_lista"]
                etiqueta_lista = "ol" if marcador in ("numero", "letra") else "ul"
                elementos.append(f'<{etiqueta_lista} class="grupo-lista {marcador}">')

        separacion = ""

        if bloque.get("separacion_antes", False):   # Genera el sufijo de clase: "" o " separacion".
            separacion = " separacion"

        if tipo == "titulo":
            elementos.append(f'<h1 class="titulo{separacion}">{texto}</h1>')

        elif tipo == "subtitulo":
            elementos.append(f'<h2 class="subtitulo{separacion}">{texto}</h2>')

        elif tipo == "fecha":
            elementos.append(f'<div class="fecha{separacion}">{texto}</div>')

        elif tipo == "lista":
            elementos.append(f'<li class="lista{separacion}">{texto}</li>')

        else:
            elementos.append(f'<div class="texto{separacion}">{texto}</div>')


    if etiqueta_lista is not None:
        elementos.append(f"</{etiqueta_lista}>")

    # Se unen los bloques para formar el contenido de la página.
    contenido = "\n".join(elementos)

    # Se generan los estilos (reglas) utilizando la configuración común.
    css_bloques = generar_css_bloques(estilo)
    css_marcadores = "\n".join(
        f'.grupo-lista.{nombre} > li::marker {{ content: "{simbolo}\\00a0"; }}'
        for nombre, simbolo in MARCADORES_FIJOS.items()
    )
    sangria = medidas_bloque("lista", False, estilo)["sangria"]

    # Se prepara el HTML y sus estilos visuales.
    # Las llaves dobles {{ }} permiten escribir CSS dentro de una f-string.
    html = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Documento reconstruido</title>

<style>
    /* Tamaño de la hoja al imprimir. */
    @page {{
        size: {ancho_mm}mm {alto_mm}mm;
        margin: 0;
    }}

    /* Se incluyen los márgenes internos en el tamaño de los elementos. */
    * {{
        box-sizing: border-box;
    }}

    /* Fondo gris alrededor de la hoja en el navegador. */
    body {{
        margin: 0;
        padding: 20px;
        background: #e8e8e8;
    }}

    /* Aspecto y dimensiones del documento. */
    .pagina {{
        width: {ancho_mm}mm;
        min-height: {alto_mm}mm;
        margin: auto;
        padding: {margen_mm}mm;
        background: white;
        box-shadow: 0 2px 12px rgba(0, 0, 0, 0.15);
        font-family: "{fuente}", serif;
        font-size: {tamano_pt}pt;
        line-height: {interlineado};
        color: #111;
    }}

    /* El texto se adapta al ancho disponible. */
    .texto, .lista {{
        white-space: pre-wrap;
        overflow-wrap: anywhere;
    }}

     /* Estilos generados a partir de la configuración común. */
    {css_bloques}

    .grupo-lista {{
        margin: 0 0 0 {sangria:g}pt;
        padding-inline-start: {ANCHO_MARCADOR_EM:g}em;
        list-style-position: outside;
    }}
    .grupo-lista > li.lista,
    .grupo-lista > li.lista.separacion {{ margin-inline-start: 0; }}
    .grupo-lista.letra {{ list-style-type: lower-alpha; }}
    .grupo-lista.letra > li::marker {{ content: counter(list-item, lower-alpha) ") "; }}
    {css_marcadores}

    /* Al imprimir, desaparecen el fondo gris y la sombra. */
    @media print {{
        body {{
            padding: 0;
            background: white;
        }}

        .pagina {{
            min-height: 0;
            box-shadow: none;
            margin: 0;
        }}
    }}
</style>
</head>

<body>
    <main class="pagina">
        {contenido}
    </main>
</body>
</html>
"""

    # Se crea la carpeta de destino si todavía no existe.
    ruta = Path(ruta_salida)
    ruta.parent.mkdir(parents=True, exist_ok=True)

    # Se guarda el archivo conservando tildes y caracteres especiales.
    ruta.write_text(html, encoding="utf-8")

    return ruta
