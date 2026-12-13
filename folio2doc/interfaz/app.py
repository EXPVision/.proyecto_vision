"""Conecta las rutas con las funciones del programa."""

import json
import shutil
import time
from pathlib import Path
from threading import RLock
from uuid import UUID, uuid4

import cv2 as cv
import numpy as np
from fastapi import Body, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps

from folio2doc.documento.edicion import actualizar_bloques, actualizar_formato, guardar_json, guardar_revision
from folio2doc.documento.generar_doc import EXPORTADORES, generar_documento
from folio2doc.documento.reconstruccion import cargar_lineas, validar_caja
from folio2doc.documento.revision import abrir_imagen, comprobar_entradas, crear_bloques_vacios, preparar_documento
from folio2doc.preprocesamiento.prepocesamiento import dibujar_marco, prepocesamiento
from folio2doc.reconocimiento.detectar_lineas import ampliar_caja, detectar_lineas

# Directorios de la interfaz y de los resultados.
BASE = Path(__file__).parent
CARPETA_ENTRADA = BASE / "static"
CARPETA_EDITOR = BASE / "vista_estatica"
CARPETA_RESULTADOS = Path("folio2doc/resultados")

# Archivos estáticos necesarios para el editor.
ARCHIVOS_EDITOR = (
    "estilos.css",
    "js/estado.js",
    "js/listas.js",
    "js/cajas.js",
    "js/bloques.js",
    "js/app.js"
)

# Configuración de la aplicación web.
app = FastAPI(title="Folio2Doc")
app.mount("/ui", StaticFiles(directory=CARPETA_ENTRADA), name="entrada")

resultados = CARPETA_RESULTADOS
modo_cajas = False

# El modelo y el procesador se cargan al solicitar el primer reconocimiento.
modelo = None
procesador = None

# Se evita el procesamiento simultáneo y la modificación concurrente de documentos.
bloqueo_modelo = RLock()
bloqueo_revision = RLock()


# Funciones auxiliares para realizar pruebas sin cargar Qwen.
def registrar_revision(ruta_json: Path, ruta_imagen: Path) -> UUID:
    """Registra una transcripción existente para su revisión sin ejecutar Qwen."""

    comprobar_entradas(ruta_json, ruta_imagen)
    imagen = abrir_imagen(ruta_imagen)

    # cargar_lineas comprueba que el JSON y sus cajas son válidos para esta imagen.
    lineas = cargar_lineas(ruta_json, imagen.width, imagen.height)

    documento = uuid4()
    ruta = resultados / documento.hex
    ruta.mkdir(parents=True)

    # Se guardan los archivos con los nombres utilizados por el editor.
    imagen.save(ruta / "revision.png")

    # Se normalizan las líneas al formato utilizado por el reconocimiento.
    transcripciones = []

    for linea in lineas:
        transcripciones.append({
            "bbox_2d": linea["bbox_px"],
            "transcription": linea["texto"],
            "confidence": linea["confidence"]
        })

    guardar_json(transcripciones, ruta / "revision.json")

    # Se registra la información disponible del reconocimiento previo.
    resumen = {
        "modelo": "Reconocimiento previo",
        "lineas": len(lineas),
        "pico": None,
        "segundos": None
    }

    (ruta / "resumen.json").write_text(
        json.dumps(resumen, ensure_ascii=False),
        encoding="utf-8"
    )

    return documento


def generar_lineas_sin_transcripcion(imagen: Image.Image) -> list[dict]:
    """Detecta las líneas y deja el texto vacío para su edición manual."""

    cajas = detectar_lineas(imagen)
    lineas = []

    for caja in cajas:
        caja = ampliar_caja(caja, imagen)

        lineas.append({
            "bbox_2d": caja,
            "transcription": ""
        })

    return lineas


# Funciones auxiliares.
def carpeta(documento: UUID) -> Path:
    ruta = resultados / documento.hex
    if not ruta.is_dir():
        raise HTTPException(404, "El documento no está disponible.")
    return ruta


def cargar_imagen(imagen: UploadFile) -> Image.Image:
    """Carga la fotografía y corrige su orientación y formato."""

    with Image.open(imagen.file) as archivo:
        original = ImageOps.exif_transpose(archivo)

        # El fondo de las fotografías transparentes se rellena de blanco.
        if original.mode in ("RGBA", "LA", "PA") or "transparency" in original.info:
            original = original.convert("RGBA")
            fondo = Image.new("RGBA", original.size, "white")
            original = Image.alpha_composite(fondo, original)

        original = original.convert("RGB")

    return original


def cargar_reconocimiento(ruta: Path) -> dict | None:
    """Comprueba que los resultados del reconocimiento son válidos."""

    datos = None

    try:
        resumen = json.loads((ruta / "resumen.json").read_text(encoding="utf-8"))
        lineas = json.loads((ruta / "revision.json").read_text(encoding="utf-8"))

        if not isinstance(resumen, dict):
            raise ValueError("Resumen no válido.")

        if not isinstance(lineas, list) or not lineas:
            raise ValueError("No hay líneas reconocidas.")

        if resumen.get("lineas") != len(lineas):
            raise ValueError("El número de líneas no coincide.")

        if not all(clave in resumen for clave in ("modelo", "pico", "segundos")):
            raise ValueError("Resumen incompleto.")

        with Image.open(ruta / "revision.png") as imagen:
            imagen.load()
            ancho, alto = imagen.size

        for linea in lineas:
            if not isinstance(linea, dict):
                raise ValueError("Línea no válida.")

            if not isinstance(linea.get("transcription"), str):
                raise ValueError("Transcripción no válida.")

            validar_caja(linea.get("bbox_2d"), ancho, alto)

        datos = resumen

    except (OSError, ValueError, TypeError, OverflowError, Image.DecompressionBombError):
        pass

    return datos


def cargar_revision(ruta: Path) -> tuple[dict, Path]:
    """Carga el documento y obtiene la ruta de su revisión."""

    comprobar_reconocimiento(ruta)

    documento, _, revision = preparar_documento(ruta / "revision.json", ruta / "revision.png", ruta)

    # En la prueba sin Qwen se admite escribir en cada caja detectada.
    if not revision.exists() and not documento["bloques"]:
        documento = crear_bloques_vacios(documento)

    return documento, revision


def exportar_revision(contenido: dict, formato: str, ruta: Path) -> Path:
    """Exporta el documento revisado y registra el archivo generado."""

    if formato not in EXPORTADORES:
        raise ValueError("Formato desconocido.")

    salida = generar_documento(
        contenido,
        formato,
        ruta / ("folio." + formato)
    )

    # Se registra el nombre del archivo para su posterior descarga.
    (ruta / "ultima_salida.txt").write_text(
        salida.name, encoding="utf-8"
    )

    return salida


def comprobar_reconocimiento(ruta: Path) -> dict:
    """Comprueba que el reconocimiento ha finalizado correctamente."""

    datos = cargar_reconocimiento(ruta)

    if datos is None:
        raise HTTPException(409, "El reconocimiento del documento todavía no está disponible.")

    return datos


def comprobar_requisitos_qwen(modelo_id: str) -> str:
    """Devuelve un aviso si el equipo no puede cargar Qwen, o un texto vacío si todo está listo."""

    import torch
    from huggingface_hub import snapshot_download

    aviso = ""

    if not torch.cuda.is_available():
        aviso = "No se ha encontrado una GPU NVIDIA compatible (CUDA). Qwen la necesita para funcionar."

    else:
        try:
            # local_files_only: solo mira si ya está descargado, sin conectarse a internet.
            snapshot_download(modelo_id, local_files_only=True)

        except OSError:
            aviso = f"El modelo {modelo_id} no está descargado en este equipo. Descárgalo con conexión a internet y vuelve a intentarlo."

    return aviso


def mensaje_fallo_qwen(error: Exception) -> str:
    """Convierte un fallo de Qwen en un mensaje que se entienda."""

    mensaje = f"No se ha completado el reconocimiento. {error}"

    if isinstance(error, ImportError):
        mensaje = f"Falta una librería necesaria para ejecutar Qwen. {error}"

    # PyTorch no tiene un error propio para esto: lo avisa dentro del texto del error.
    if "out of memory" in str(error).lower():
        mensaje = "La GPU no tiene memoria suficiente para Qwen. Cierra otros programas que la usen e inténtalo de nuevo."

    return mensaje


def validar_esquinas(esquinas: list, ancho: int, alto: int) -> np.ndarray:
    """Comprueba que las cuatro esquinas forman un cuadrilátero válido."""

    puntos = np.asarray(esquinas, dtype=np.float32)

    if puntos.shape != (4, 2) or not np.isfinite(puntos).all():
        raise ValueError("Se necesitan cuatro esquinas válidas.")

    for x, y in puntos:
        if not (0 <= x < ancho and 0 <= y < alto):
            raise ValueError("Las esquinas deben estar dentro de la fotografía.")

    if not cv.isContourConvex(puntos) or cv.contourArea(puntos) < ancho * alto * 0.01:
        raise ValueError("Las esquinas no forman un contorno válido.")

    return puntos


# Primera pantalla: Rutas de preparación y reconocimiento del folio
@app.get("/")
def inicio() -> FileResponse:
    """Muestra la pantalla de preparación del folio."""

    return FileResponse(CARPETA_ENTRADA / "index.html")


@app.get("/api/equipo")
def equipo() -> dict:
    """Indica el equipo disponible y si Qwen todavía tiene que cargarse."""

    nombre = "Solo cajas · transcripción manual"
    carga_pendiente = False

    if not modo_cajas:
        import torch

        if torch.cuda.is_available():
            nombre = "Qwen2.5-VL-3B-Instruct · " + torch.cuda.get_device_name(0)
        else:
            nombre = "CUDA no está disponible para cargar Qwen."

        # El modelo se carga en el primer reconocimiento y se reutiliza después.
        carga_pendiente = modelo is None

    return {"equipo": nombre, "carga_pendiente": carga_pendiente}


@app.post("/api/preparar")
def preparar(imagen: UploadFile = File(...)) -> dict:
    """Prepara la fotografía y guarda los resultados del preprocesamiento."""

    try:
        original = cargar_imagen(imagen)

    except (OSError, ValueError, Image.DecompressionBombError) as error:
        raise HTTPException(
            400, "El archivo no es una fotografía válida."
        ) from error

    # Se crea una carpeta independiente para cada documento.
    documento = uuid4()
    ruta = resultados / documento.hex

    try:
        ruta.mkdir(parents=True)
        original.save(ruta / "original.png")

        # Se utilizan las dos funciones públicas del preprocesamiento del compañero.
        recta, esquinas = prepocesamiento(original)
        marco = dibujar_marco(original, esquinas)

        marco.save(ruta / "contorno.jpg")
        recta.save(ruta / "revision.png")

    except (ValueError, RuntimeError, cv.error) as error:
        shutil.rmtree(ruta, ignore_errors=True)
        raise HTTPException(422, f"No se ha podido preparar la fotografía. {error}") from error

    except OSError as error:
        shutil.rmtree(ruta, ignore_errors=True)
        raise HTTPException(500, f"No se han podido guardar las imágenes. {error}") from error

    aviso = ""

    if esquinas is None:
        aviso = "No se ha detectado el folio. El preprocesamiento ha conservado la foto completa."

    return {
        "id": documento.hex,
        "detectado": esquinas is not None,
        "aviso": aviso,
        "esquinas": esquinas.tolist() if esquinas is not None else None,
        "ancho_px": original.width,
        "alto_px": original.height
    }


@app.get("/api/{documento}/contorno")
def contorno(documento: UUID):
    ruta = carpeta(documento) / "contorno.jpg"
    if not ruta.exists():
        raise HTTPException(404, "No se ha detectado el folio.")
    return FileResponse(ruta)


@app.get("/api/{documento}/original")
def fotografia_original(documento: UUID) -> FileResponse:
    """Proporciona la fotografía original para ajustar el contorno."""

    ruta = carpeta(documento) / "original.png"

    return FileResponse(ruta)


@app.get("/api/{documento}/rectificada")
def fotografia_rectificada(documento: UUID) -> FileResponse:
    """Proporciona el folio rectificado durante la preparación."""

    ruta = carpeta(documento) / "revision.png"
    if not ruta.is_file():
        raise HTTPException(404, "El folio rectificado no está disponible.")

    return FileResponse(ruta)


@app.post("/api/{documento}/contorno")
def corregir_contorno(documento: UUID, esquinas: list = Body(...)):
    """Repite el preprocesamiento con las esquinas indicadas manualmente."""

    ruta = carpeta(documento)

    with bloqueo_modelo:
        if (ruta / "resumen.json").exists() or (ruta / "revision.json").exists():
            raise HTTPException(409, "El documento ya ha sido reconocido.")

        try:
            original = abrir_imagen(ruta / "original.png")
            puntos = validar_esquinas(esquinas, original.width, original.height)

            recta, puntos = prepocesamiento(original, esquinas=puntos)
            marco = dibujar_marco(original, puntos)

            recta.save(ruta / "revision.png")
            marco.save(ruta / "contorno.jpg")

        except (ValueError, TypeError, RuntimeError, cv.error) as error:
            raise HTTPException(422, f"No se ha podido corregir el contorno. {error}") from error

        except OSError as error:
            raise HTTPException(500, "No se han podido guardar las imágenes.") from error

    return {"esquinas": puntos.tolist()}


@app.post("/api/{documento}/reconocer")
def reconocer(documento: UUID) -> dict:
    """Ejecuta el reconocimiento y guarda los resultados del folio."""

    global modelo, procesador

    ruta = carpeta(documento)
    resumen = ruta / "resumen.json"

    with bloqueo_modelo:

        # Una segunda petición recupera el mismo resultado sin repetir Qwen.
        datos = cargar_reconocimiento(ruta)

        if datos is None:
            imagen = ruta / "revision.png"

            if not imagen.exists():
                raise HTTPException(400, "Primero prepara una fotografía.")

            inicio = time.perf_counter()

            try:
                # Se invalida cualquier reconocimiento incompleto anterior.
                resumen.unlink(missing_ok=True)

                with Image.open(imagen) as recta:
                    ancho, alto = recta.size

                    if modo_cajas:
                        lineas = generar_lineas_sin_transcripcion(recta)
                        pico = None
                        nombre = "Solo cajas · transcripción manual"

                    else:
                        from folio2doc.reconocimiento.transcripcion_qwen import MODELO_ID, cargar_modelo, reconocer_folio

                        # Se carga el modelo una sola vez y se reutiliza.
                        if modelo is None:
                            aviso = comprobar_requisitos_qwen(MODELO_ID)

                            if aviso:
                                raise HTTPException(503, aviso)

                            try:
                                modelo, procesador = cargar_modelo()

                            except OSError as error:
                                raise HTTPException(503, f"No se ha podido cargar el modelo. Puede que la descarga esté incompleta. {error}") from error

                        lineas, pico = reconocer_folio(recta, modelo, procesador)

                        pico = round(pico, 2)
                        nombre = MODELO_ID.split("/")[-1]

                    if not lineas:
                        raise HTTPException(422, "No se han detectado líneas. Prueba otra fotografía.")

                datos = {
                    "modelo": nombre,
                    "lineas": len(lineas),
                    "pico": pico,
                    "segundos": round(time.perf_counter() - inicio, 1)
                }

                # Se comprueban las cajas antes de guardar el reconocimiento.
                for linea in lineas:
                    if not isinstance(linea, dict) or not isinstance(linea.get("transcription"), str):
                        raise ValueError("Se ha obtenido una línea no válida.")

                    validar_caja(linea.get("bbox_2d"), ancho, alto)

                with bloqueo_revision:
                    # Se conserva la revisión anterior antes de guardar un nuevo reconocimiento.
                    revision = ruta / "revision_revisado.json"

                    if revision.exists():
                        copia = ruta / f"revision_anterior_{uuid4().hex}.json"
                        revision.rename(copia)

                    # Se invalida la exportación anterior.
                    (ruta / "ultima_salida.txt").unlink(missing_ok=True)

                    guardar_json(lineas, ruta / "revision.json")
                    guardar_json(datos, resumen)

            except ValueError as error:
                raise HTTPException(422, str(error)) from error

            except (RuntimeError, ImportError) as error:
                raise HTTPException(503, mensaje_fallo_qwen(error)) from error
            except OSError as error:
                raise HTTPException(500, f"No se han podido leer o guardar los datos del reconocimiento. {error}") from error

    return datos


# Segunda pantalla: Rutas de revisión y exportación del documento
@app.get("/documentos/{documento}/")
def revisar(documento: UUID) -> FileResponse:
    """Muestra el editor del documento seleccionado."""

    ruta = carpeta(documento)
    comprobar_reconocimiento(ruta)

    return FileResponse(CARPETA_EDITOR / "index.html")


@app.get("/documentos/{documento}/static/{nombre:path}")
def recurso(documento: UUID, nombre: str) -> FileResponse:
    """Proporciona los archivos estáticos necesarios para el editor."""

    carpeta(documento)

    if nombre not in ARCHIVOS_EDITOR:
        raise HTTPException(404, "Recurso no disponible.")

    return FileResponse(CARPETA_EDITOR / nombre)


@app.get("/documentos/{documento}/imagen")
def imagen_revision(documento: UUID):
    ruta = carpeta(documento)
    comprobar_reconocimiento(ruta)

    return FileResponse(ruta / "revision.png")


def obtener_exportacion(ruta: Path) -> Path | None:
    """Localiza la última exportación si el archivo sigue disponible."""
    registro = ruta / "ultima_salida.txt"
    if not registro.is_file():
        return None

    archivo = ruta / registro.read_text(encoding="utf-8")
    return archivo if archivo.is_file() else None


@app.get("/documentos/{documento}/datos")
def datos(documento: UUID) -> dict:
    """Obtiene los datos necesarios para mostrar el editor."""

    with bloqueo_revision:
        ruta = carpeta(documento)
        contenido, _ = cargar_revision(ruta)

        contenido["reconocimiento"] = json.loads(
            (ruta / "resumen.json").read_text(encoding="utf-8")
        )

        contenido["formatos"] = list(EXPORTADORES)
        contenido["exportacion_disponible"] = obtener_exportacion(ruta) is not None

    return contenido


@app.post("/documentos/{documento}/{accion}", response_model=None)
def editar(documento: UUID, accion: str, peticion: dict) -> dict | JSONResponse:
    """Guarda las correcciones o exporta el documento revisado."""

    if accion not in ("guardar", "exportar"):
        raise HTTPException(404)

    ruta = carpeta(documento)

    with bloqueo_revision:
        contenido, revision = cargar_revision(ruta)

        try:
            formato = peticion.get("formato", "html")

            # Se comprueba el formato antes de guardar las correcciones.
            if accion == "exportar" and formato not in EXPORTADORES:
                raise ValueError("Formato desconocido.")

            contenido = actualizar_bloques(
                contenido, peticion.get("bloques")
            )

            # Se aplican las opciones de formato elegidas en el editor.
            if "configuracion" in peticion:
                actualizar_formato(contenido, peticion["configuracion"])

            guardar_revision(contenido, revision)

            # Las correcciones invalidan la exportación anterior.
            (ruta / "ultima_salida.txt").unlink(missing_ok=True)

            salida = revision

            if accion == "exportar":
                salida = exportar_revision(contenido, formato, ruta)

            respuesta = {"archivo": str(salida.resolve())}

        except (ValueError, KeyError, TypeError) as error:
            respuesta = JSONResponse(
                {"error": str(error)}, status_code=400
            )

    return respuesta


@app.get("/documentos/{documento}/archivo")
def descargar(documento: UUID) -> FileResponse:
    """Descarga el último documento exportado."""

    ruta = carpeta(documento)

    with bloqueo_revision:
        archivo = obtener_exportacion(ruta)
        if archivo is None:
            raise HTTPException(404, "Primero exporta el documento.")

        respuesta = FileResponse(archivo, filename=archivo.name)

    return respuesta


# Función de configuración inicial de la aplicación
def configurar_aplicacion(carpeta_resultados: Path, modo_simulado: bool = False) -> None:
    """Establece la carpeta de resultados y el modo de reconocimiento."""

    global resultados, modo_cajas

    resultados = carpeta_resultados
    modo_cajas = modo_simulado
