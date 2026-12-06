"""Servidor local para la vista previa y la edición del documento."""

import io
import json
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import urlparse

from folio2doc.documento.generar_doc import EXPORTADORES, generar_documento
from folio2doc.interfaz.vista_bloques import actualizar_bloques
from folio2doc.interfaz.vista_listas import marcar_listas_para_exportar

CARPETA_ESTATICA = Path(__file__).parent / "vista_estatica"

# Sólo se publican estos archivos, no otros documentos del ordenador.
ARCHIVOS_ESTATICOS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/static/estilos.css": ("estilos.css", "text/css; charset=utf-8"),
    "/static/js/estado.js": ("js/estado.js", "text/javascript; charset=utf-8"),
    "/static/js/listas.js": ("js/listas.js", "text/javascript; charset=utf-8"),
    "/static/js/cajas.js": ("js/cajas.js", "text/javascript; charset=utf-8"),
    "/static/js/bloques.js": ("js/bloques.js", "text/javascript; charset=utf-8"),
    "/static/js/app.js": ("js/app.js", "text/javascript; charset=utf-8")
}

class ServidorVistaPrevia(ThreadingHTTPServer):
    """Conserva el documento y sus rutas mientras el editor está abierto."""

    def __init__(self, direccion, manejador, documento, imagen, ruta_revision, ruta_exportacion):
        super().__init__(direccion, manejador)
        self.documento = documento
        self.ruta_revision = ruta_revision
        self.ruta_exportacion = ruta_exportacion
        self.archivo_exportado = None
        self.bloqueo = Lock()

        # Se transforma la fotografía una vez para enviarla al navegador.
        memoria = io.BytesIO()
        imagen.save(memoria, format="JPEG", quality=90)
        self.imagen_bytes = memoria.getvalue()


class ManejadorVistaPrevia(BaseHTTPRequestHandler):
    """Atiende las acciones del navegador mediante peticiones HTTP locales."""

    def responder(self, contenido, tipo, codigo=200, nombre=None):
        """Envía una respuesta con el contenido y tipo solicitados."""

        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(contenido)))
        self.send_header("Cache-Control", "no-store")

        if nombre is not None:
            self.send_header("Content-Disposition", f'attachment; filename="{nombre}"')

        self.end_headers()
        self.wfile.write(contenido)

    def responder_json(self, datos, codigo=200):
        """Convierte un diccionario a JSON y lo envía al navegador."""

        contenido = json.dumps(datos, ensure_ascii=False).encode("utf-8")
        self.responder(contenido, "application/json; charset=utf-8", codigo)

    def do_GET(self):
        """Muestra el editor, la imagen o el documento exportado."""

        ruta = urlparse(self.path).path

        if ruta in ARCHIVOS_ESTATICOS:
            nombre, tipo = ARCHIVOS_ESTATICOS[ruta]
            archivo = CARPETA_ESTATICA / nombre
            self.responder(archivo.read_bytes(), tipo)

        elif ruta == "/datos":
            with self.server.bloqueo:
                datos = deepcopy(self.server.documento)
            datos["formatos"] = list(EXPORTADORES)
            self.responder_json(datos)

        elif ruta == "/imagen":
            self.responder(self.server.imagen_bytes, "image/jpeg")

        elif ruta == "/archivo":
            with self.server.bloqueo:
                archivo = self.server.archivo_exportado

            if archivo is None or not archivo.is_file():
                self.responder_json({"error": "Todavía no hay un archivo exportado."}, 404)
            else:
                contenido = archivo.read_bytes()
                extension = archivo.suffix.lower()
                tipo = "application/octet-stream"
                nombre = archivo.name

                if extension == ".html":
                    tipo = "text/html; charset=utf-8"
                    nombre = None
                elif extension == ".odt":
                    tipo = "application/vnd.oasis.opendocument.text"
                elif extension == ".docx":
                    tipo = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                elif extension == ".pdf":
                    tipo = "application/pdf"

                self.responder(contenido, tipo, nombre=nombre)

        else:
            self.responder_json({"error": "Ruta no encontrada."}, 404)

    def actualizar_bloques(self, nuevos):
        """Aplica y guarda las correcciones recibidas del navegador."""
        actualizar_bloques(self.server, nuevos)

    def do_POST(self):
        """Guarda las correcciones y exporta el documento revisado."""

        ruta = urlparse(self.path).path

        if ruta != "/guardar" and ruta != "/exportar":
            self.responder_json({"error": "Ruta no encontrada."}, 404)
        else:
            try:
                longitud = int(self.headers.get("Content-Length", "0"))

                if longitud < 1 or longitud > 5_000_000:
                    raise ValueError("El tamaño de la petición no es válido.")

                datos = json.loads(self.rfile.read(longitud))
                nuevos = datos.get("bloques")
                self.actualizar_bloques(nuevos)

                if ruta == "/guardar":
                    archivo = self.server.ruta_revision.resolve()
                    self.responder_json({"archivo": str(archivo)})

                else:
                    formato = datos.get("formato", "html")

                    if formato not in EXPORTADORES:
                        raise ValueError("Formato de exportación no disponible.")

                    with self.server.bloqueo:
                        documento = deepcopy(self.server.documento)

                    # Los marcadores de lista se generan para todos los exportadores.
                    # No se modifica el texto guardado en la revisión.
                    documento["bloques"] = marcar_listas_para_exportar(documento["bloques"])

                    ruta_archivo = self.server.ruta_exportacion.with_suffix("." + formato)
                    archivo = generar_documento(documento, formato=formato, ruta_salida=ruta_archivo)

                    with self.server.bloqueo:
                        self.server.archivo_exportado = Path(archivo)

                    self.responder_json({"archivo": str(Path(archivo).resolve())})

            except (ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
                self.responder_json({"error": str(error)}, 400)
            except OSError as error:
                self.responder_json({"error": str(error)}, 500)



