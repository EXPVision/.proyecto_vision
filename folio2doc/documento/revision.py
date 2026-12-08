"""Carga del JSON original, identificación de la fotografía y revisiones."""

import hashlib
import json
from pathlib import Path
from PIL import Image, ImageOps
from uuid import uuid4

from folio2doc.documento.reconstruccion import construir_documento
from folio2doc.documento.edicion import asignar_identificadores

def nombre_documento(ruta: Path) -> str:
    """Obtiene el nombre común del JSON o de una imagen preprocesada."""

    nombre = ruta.stem.lower()
    sufijos = (
        "_preprocesada", "_preprocesado", "_procesada", "_procesado",
        "_original", "_corregida", "_corregido", "_limpia", "_limpio",
        "_cajas", "_binaria", "_binarizada"
    )

    for sufijo in sufijos:
        if nombre.endswith(sufijo):
            nombre = nombre[:-len(sufijo)]

    return nombre


def comprobar_entradas(ruta_json: Path, ruta_imagen: Path) -> None:
    """Evita asociar la transcripción de una hoja con otra fotografía."""

    if not ruta_json.is_file():
        raise ValueError(f"No existe el JSON: {ruta_json}")

    if not ruta_imagen.is_file():
        raise ValueError(f"No existe la imagen: {ruta_imagen}")

    nombre_json = nombre_documento(ruta_json)
    nombre_imagen = nombre_documento(ruta_imagen)

    if nombre_json != nombre_imagen:
        raise ValueError(
            "La imagen y el JSON parecen pertenecer a documentos distintos. "
            f"JSON: {ruta_json.name}; imagen: {ruta_imagen.name}. "
            "Para una fotografía nueva necesitas el JSON de reconocimiento correspondiente. "
            "Cambiar solo --imagen no vuelve a ejecutar Qwen."
        )


def huella_archivo(ruta: Path) -> str:
    """Calcula una huella SHA-256 para reconocer cambios de contenido."""

    calculo = hashlib.sha256()

    # Se lee por fragmentos para no cargar archivos grandes en memoria.
    with ruta.open("rb") as archivo:
        fragmento = archivo.read(1024 * 1024)

        while fragmento:
            calculo.update(fragmento)
            fragmento = archivo.read(1024 * 1024)

    return calculo.hexdigest()


def identificar_origen(ruta_json: Path, ruta_imagen: Path) -> dict:
    """Identifica los dos archivos concretos utilizados en la revisión."""

    origen = {
        "archivo_json": ruta_json.name,
        "archivo_imagen": ruta_imagen.name,
        "ruta_json": str(ruta_json.resolve()),
        "ruta_imagen": str(ruta_imagen.resolve()),
        "huella_json": huella_archivo(ruta_json),
        "huella_imagen": huella_archivo(ruta_imagen)
    }

    return origen

def leer_revision(ruta: Path) -> dict | None:
    """Recupera una revisión y conserva una copia si el JSON está dañado."""

    documento = None

    if ruta.exists():
        try:
            contenido = json.loads(ruta.read_text(encoding="utf-8"))

            if not isinstance(contenido, dict):
                raise ValueError("La revisión no es un documento válido.")

            if not isinstance(contenido.get("bloques"), list):
                raise ValueError("La revisión no contiene bloques válidos.")

            if not isinstance(contenido.get("pagina"), dict):
                raise ValueError("La revisión no contiene una página válida.")

            for bloque in contenido["bloques"]:
                if not isinstance(bloque, dict):
                    raise ValueError("La revisión contiene un bloque no válido.")

            if not contenido["pagina"]:
                raise ValueError("La revisión no contiene los datos de la página.")

            documento = contenido

        except ValueError:
            copia = ruta.with_name(ruta.stem + "_danado_" + uuid4().hex + ruta.suffix)
            ruta.rename(copia)

            print("Se ha conservado la revisión dañada:", copia.name)

    return documento


def elegir_revision(carpeta: Path, ruta_json: Path, origen: dict) -> Path:
    """Separa las revisiones de documentos o imágenes diferentes."""

    ruta_revision = carpeta / (ruta_json.stem + "_revisado.json")
    revision_anterior = leer_revision(ruta_revision)

    if revision_anterior is not None:
        if revision_anterior.get("_origen") != origen:
            # Nunca se sobrescribe una revisión antigua o sin identidad.
            identificador = hashlib.sha256()
            identificador.update(origen["huella_json"].encode("ascii"))
            identificador.update(origen["huella_imagen"].encode("ascii"))
            identificador.update(origen["ruta_json"].encode("utf-8"))
            identificador.update(origen["ruta_imagen"].encode("utf-8"))
            resumen = identificador.hexdigest()[:12]
            nombre = ruta_json.stem + "_" + resumen + "_revisado.json"
            ruta_revision = carpeta / nombre

    return ruta_revision


def preparar_documento(ruta_json: Path, ruta_imagen: Path, carpeta: Path) -> tuple[dict, Image.Image, Path]:
    """Carga solo revisiones de la pareja JSON-imagen seleccionada."""

    comprobar_entradas(ruta_json, ruta_imagen)
    origen = identificar_origen(ruta_json, ruta_imagen)
    ruta_revision = elegir_revision(carpeta, ruta_json, origen)

    with Image.open(ruta_imagen) as archivo:
        imagen = ImageOps.exif_transpose(archivo).convert("RGB")

    documento = leer_revision(ruta_revision)

    if documento is not None:
        if documento.get("_origen") != origen:
            raise ValueError("La revisión guardada corresponde a otra entrada.")

        print("Se han recuperado las correcciones de esta imagen y JSON.")

    else:
        ancho, alto = imagen.size
        documento = construir_documento(ruta_json, ancho, alto, imagen=imagen)
        documento["_origen"] = origen

        print("Nueva revisión: se utilizan el JSON y la fotografía indicados.")

    asignar_identificadores(documento)

    return documento, imagen, ruta_revision


def crear_bloques_vacios(documento: dict) -> dict:
    """Crea bloques editables a partir de las líneas detectadas sin transcripción."""

    for linea in documento["lineas"]:
        documento["bloques"].append({
            "id_bloque": f'original_{linea["id"]}',
            "tipo": "texto",
            "texto": "",
            "bbox_px": linea["bbox_px"],
            "lineas_ids": [linea["id"]],
            "fragmento_id": 1,
            "separacion_antes": False,
            "requiere_revision": True
        })

    return documento
