"""Inicio de la vista previa de Folio2Doc.

Ejemplo:
python -m folio2doc.interfaz.vista_previa imagenes_prueba/folio15.json --imagen imagenes_prueba/folio15_preprocesada.png
"""

import argparse
import json
from pathlib import Path

from folio2doc.interfaz.vista_revision import preparar_documento
from folio2doc.interfaz.vista_servidor import ManejadorVistaPrevia, ServidorVistaPrevia

# Se conservan estas funciones por compatibilidad con los scripts de pruebas.
from folio2doc.interfaz.vista_listas import detectar_marcador_lista, marcar_listas_para_exportar

DIRECCION_LOCAL = "127.0.0.1"
PUERTO_PREDETERMINADO = 8765

def main():
    """Abre el editor local y conserva las correcciones entre sesiones."""

    parser = argparse.ArgumentParser(description="Vista previa y editor de Folio2Doc.")
    parser.add_argument("entrada", type=Path, help="JSON de reconocimiento de Qwen.")
    parser.add_argument("--imagen", type=Path, required=True, help="Fotografía correspondiente al JSON.")
    parser.add_argument("--puerto", type=int, default=PUERTO_PREDETERMINADO)
    args = parser.parse_args()

    carpeta = Path("folio2doc/resultados")
    ruta_exportacion = carpeta / (args.entrada.stem + ".html")

    try:
        documento, imagen, ruta_revision = preparar_documento(
            args.entrada,
            args.imagen,
            carpeta
        )
    except (OSError, ValueError, json.JSONDecodeError) as error:
        parser.error(str(error))

    direccion = (DIRECCION_LOCAL, args.puerto)
    servidor = ServidorVistaPrevia(
        direccion,
        ManejadorVistaPrevia,
        documento,
        imagen,
        ruta_revision,
        ruta_exportacion
    )

    print(f"Editor disponible en http://{DIRECCION_LOCAL}:{args.puerto}")
    print("Los cambios se guardan al pulsar 'Guardar correcciones' o 'Exportar'.")
    print("Para cerrar el servidor, pulsa Ctrl+C en esta terminal.")

    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nEditor cerrado.")
    finally:
        servidor.server_close()


if __name__ == "__main__":
    main()
