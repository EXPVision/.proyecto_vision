# Ejecutar aplicación completa: python -m folio2doc.main, -m es para ejecutar el módulo entero.
# Ejecutar prueba sin Qwen: python -m folio2doc.main --mock
# Ejecutar revisión de un reconocimiento existente: python -m folio2doc.main --json folio15.json --imagen folio15.png
# Ayuda: python -m folio2doc.main --help

"""Punto de entrada general de Folio2Doc."""

import argparse
from pathlib import Path

import uvicorn  # Ejecuta el servidor HTTP

from folio2doc.interfaz.app import app, CARPETA_RESULTADOS, configurar_aplicacion, registrar_revision

# Configuración predeterminada del servidor local.
HOST = "127.0.0.1"
PUERTO = 8000


def main() -> None:
    """Configura la aplicación e inicia el servidor local."""

    parser = argparse.ArgumentParser(description="Convierte documentos manuscritos en archivos digitales editables.")

    # Configuración del servidor y almacenamiento de resultados.
    parser.add_argument("--host", default=HOST)
    parser.add_argument("--port", type=int, default=PUERTO)
    parser.add_argument("--resultados", type=Path, default=CARPETA_RESULTADOS)

    # Argumentos opcionales de desarrollo y pruebas.
    parser.add_argument("--mock", action="store_true", help="Permite probar el editor sin cargar Qwen.")
    parser.add_argument("--json", type=Path, help="Ruta de un reconocimiento existente.")
    parser.add_argument("--imagen", type=Path, help="Imagen correspondiente al reconocimiento.")

    args = parser.parse_args()

    # La revisión directa necesita tanto el JSON como su imagen.
    if (args.json is None) != (args.imagen is None):
        parser.error("--json y --imagen deben proporcionarse juntos.")

    configurar_aplicacion(args.resultados, args.mock)

    # Se permite acceder directamente al editor para realizar pruebas.
    if args.json is not None and args.imagen is not None:
        try:
            documento = registrar_revision(args.json, args.imagen)

            print("Documento preparado para revisar.")
            print(f"http://{args.host}:{args.port}/documentos/{documento.hex}/")

        except (OSError, ValueError) as error:
            parser.error(str(error))

    # Se inicia el servidor que atiende las dos pantallas.
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
