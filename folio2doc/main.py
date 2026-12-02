# Compilar: python -m folio2doc.main \  imagenes_prueba/folio15.json \  --imagen imagenes_prueba/folio15_preprocesada.png \  --salida folio2doc/resultados/folio15.html
# Compilar: explorer.exe "$(wslpath -w "$(realpath folio2doc/resultados/folio[n].html)")"
"""Punto de entrada de Folio2Doc: conecta la reconstrucción y la exportación."""

import argparse
from pathlib import Path
from PIL import Image, ImageOps

from folio2doc.documento.reconstruccion import construir_documento, TAMANOS_FOLIO
from folio2doc.documento.generar_doc import generar_documento


def main():
    """Coordina el procesamiento, la reconstrucción y la exportación del documento."""

    parser = argparse.ArgumentParser(description="Convierte imágenes de documentos manuscritos en archivos digitales editables.")

    # Opciones de entrada y formato del documento.
    parser.add_argument("entrada", type=Path, help="Ruta del JSON.")
    parser.add_argument("--imagen", type=Path, required=True, help="Imagen correspondiente al JSON.")
    parser.add_argument("--tamano", choices=TAMANOS_FOLIO.keys(), default="A4")
    parser.add_argument("--orientacion", choices=("vertical", "horizontal"), default="vertical")
    parser.add_argument("--formato", default="html")
    parser.add_argument("--salida", type=Path, default=None)

    args = parser.parse_args()

    try:
        # Se obtienen las dimensiones de la fotografía.
        with Image.open(args.imagen) as imagen:
            ancho, alto = ImageOps.exif_transpose(imagen).size

        # Se prepara el documento para su exportación.
        documento = construir_documento(
            ruta_json=args.entrada,
            ancho=ancho,
            alto=alto,
            tamano=args.tamano,
            orientacion=args.orientacion
        )

        salida = generar_documento(documento, formato=args.formato, ruta_salida=args.salida)

    except (OSError, ValueError) as error:
        parser.exit(1, f"Error: {error}\n")

    # Se muestra el resultado del procesamiento.
    print("Documento generado correctamente.")
    print("Archivo:", salida.resolve())
    print("Tamaño:", documento["pagina"]["tamano"])
    print("Líneas:", len(documento["lineas"]))


if __name__ == "__main__":
    main()
