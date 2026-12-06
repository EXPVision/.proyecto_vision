""" Genera un documento HTML a partir del contenido preparado por reconstruccion.py."""

from html import escape
from pathlib import Path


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

    fuente = escape(estilo["fuente"], quote=True)
    tamano_pt = estilo["tamano_pt"]
    interlineado = estilo["interlineado"]
    margen_mm = estilo["margen_mm"]

    # Se representa cada bloque según su tipo y se conservan las separaciones.
    # escape() evita que el texto reconocido se interprete como código HTML.
    elementos = []

    
    # Se representa cada bloque según su tipo.
    for bloque in documento["bloques"]:
        texto = escape(bloque["texto"])
        tipo = bloque["tipo"]

        separacion = ""

        if bloque["separacion_antes"]:
            separacion = " separacion"

        if tipo == "titulo":
            elementos.append(f'<h1 class="titulo{separacion}">{texto}</h1>')

        elif tipo == "subtitulo":
            elementos.append(f'<h2 class="subtitulo{separacion}">{texto}</h2>')

        elif tipo == "fecha":
            elementos.append(f'<div class="fecha">{texto}</div>')

        elif tipo == "lista":
            elementos.append(f'<div class="lista{separacion}">{texto}</div>')

        else:
            elementos.append(f'<div class="texto{separacion}">{texto}</div>')


    # Se unen los bloques para formar el contenido de la página.
    contenido = "\n".join(elementos)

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


    /* Título principal: destacado y separado del contenido. */
    .titulo {{
        font-size: 1.25em;
        font-weight: bold;
        line-height: 1.25;
        margin: 0 0 1.2em;
    }}

    /* Subtítulos: espacio arriba y debajo. */
    .subtitulo {{
        font-size: 1.08em;
        font-weight: bold;
        text-decoration: underline;
        margin: 1.1em 0 0.5em;
    }}

    /* Fecha independiente, alineada a la derecha. */
    .fecha {{
        font-size: 0.9em;
        font-weight: normal;
        text-align: right;
        margin: 0 0 0.3em;
    }}

    /* Separaciones adicionales entre textos o listas. */
    .texto.separacion,
    .lista.separacion {{
        margin-top: 0.8em;
    }}

    /* Sangría uniforme para listas. */
    .lista {{
        margin-left: 1em;
    }}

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
