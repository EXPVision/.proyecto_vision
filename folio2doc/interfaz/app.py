"""Interfaz web de Folio2Doc: subir foto → ver líneas detectadas y transcritas → exportar.

Ejecutar desde la raíz del repo:
    python -m folio2doc.interfaz.app            # Qwen en la GPU → http://localhost:8000
    python -m folio2doc.interfaz.app --mock     # sin GPU (OpenCV real, texto inventado)
En Google Colab: colab/folio2doc_colab.ipynb
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import tempfile
import time
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel

from folio2doc.documento.generar_doc import EXPORTADORES, generar_documento
from folio2doc.documento.reconstruccion import construir_documento

BASE = Path(__file__).parent
app = FastAPI(title="Folio2Doc")
motor = None                      # se asigna en main()
carpeta_resultados: Path | None = None

TIPOS_MIME = {
    "html": "text/html; charset=utf-8",
    "odt": "application/vnd.oasis.opendocument.text",
    "txt": "text/plain; charset=utf-8",
}


class Linea(BaseModel):
    bbox_2d: list[int]
    transcription: str


class PeticionExportar(BaseModel):
    nombre: str = "folio"
    ancho: int
    alto: int
    tamano: str = "A4"
    lineas: list[Linea]


def _ndjson(evento: dict) -> bytes:
    return (json.dumps(evento, ensure_ascii=False) + "\n").encode("utf-8")


@app.get("/")
def inicio():
    return FileResponse(BASE / "static" / "index.html")


@app.get("/api/estado")
def estado():
    return {"modelo": motor.nombre, "simulado": motor.simulado,
            "formatos": sorted(EXPORTADORES) + ["txt"]}


@app.post("/api/transcribir")
async def transcribir(imagen: UploadFile = File(...)):
    datos = await imagen.read()
    try:
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(datos))).convert("RGB")
    except (UnidentifiedImageError, OSError):
        raise HTTPException(400, "El archivo no es una imagen válida")
    nombre = Path(imagen.filename or "folio").stem

    # se manda la imagen ya girada según el EXIF: así las cajas cuadran con lo que se ve
    vista = io.BytesIO()
    img.save(vista, "JPEG", quality=85)
    vista_b64 = base64.b64encode(vista.getvalue()).decode()

    def eventos():
        t0 = time.perf_counter()
        yield _ndjson({"tipo": "inicio", "nombre": nombre, "ancho": img.width, "alto": img.height,
                       "imagen": f"data:image/jpeg;base64,{vista_b64}"})
        try:
            for ev in motor.procesar(img):
                if ev["tipo"] == "fin":
                    ev["segundos"] = round(time.perf_counter() - t0, 1)
                    ev["vram_gib"] = motor.vram()
                    if carpeta_resultados and ev["lineas"]:
                        ruta = carpeta_resultados / f"{nombre}.json"
                        ruta.write_text(json.dumps(ev["lineas"], ensure_ascii=False, indent=2),
                                        encoding="utf-8")
                        ev["guardado"] = str(ruta)
                yield _ndjson(ev)
        except Exception as e:  # p. ej. CUDA out of memory
            yield _ndjson({"tipo": "error", "mensaje": f"{type(e).__name__}: {e}"})

    return StreamingResponse(eventos(), media_type="application/x-ndjson")


@app.post("/api/exportar/{formato}")
def exportar(formato: str, peticion: PeticionExportar):
    """Reconstruye el documento con folio2doc/documento y lo exporta (html, odt, txt)."""
    if formato not in EXPORTADORES and formato != "txt":
        raise HTTPException(404, f"Formato no disponible: {formato}")

    lineas = [l.model_dump() for l in peticion.lineas]
    orientacion = "horizontal" if peticion.ancho > peticion.alto else "vertical"

    with tempfile.TemporaryDirectory() as tmp:
        ruta_json = Path(tmp) / "lineas.json"
        ruta_json.write_text(json.dumps(lineas, ensure_ascii=False), encoding="utf-8")
        try:
            documento = construir_documento(ruta_json, peticion.ancho, peticion.alto,
                                            peticion.tamano, orientacion)
        except ValueError as e:
            raise HTTPException(400, str(e))

        if formato == "txt":
            partes = []
            for bloque in documento["bloques"]:
                if bloque["separacion_antes"] and partes:
                    partes.append("")
                partes.append(bloque["texto"])
            contenido = ("\n".join(partes) + "\n").encode("utf-8")
        else:
            ruta = generar_documento(documento, formato, Path(tmp) / f"documento.{formato}")
            contenido = ruta.read_bytes()

    return Response(contenido, media_type=TIPOS_MIME.get(formato, "application/octet-stream"),
                    headers={"Content-Disposition": f'attachment; filename="{peticion.nombre}.{formato}"'})


def main():
    global motor, carpeta_resultados
    ap = argparse.ArgumentParser(description="Interfaz web de Folio2Doc")
    ap.add_argument("--mock", action="store_true", help="sin GPU: OpenCV real, texto inventado")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--dtype", choices=["auto", "bf16", "fp16"], default="auto",
                    help="auto: bf16 en GPUs nuevas (3050), fp16 en la T4 de Colab")
    ap.add_argument("--resultados", default="folio2doc/resultados",
                    help="carpeta donde guardar el JSON de cada imagen ('' para no guardar)")
    a = ap.parse_args()

    if a.resultados:
        carpeta_resultados = Path(a.resultados)
        carpeta_resultados.mkdir(parents=True, exist_ok=True)

    from folio2doc.interfaz.motor import MotorFolio
    if not a.mock:
        print("Cargando Qwen2.5-VL en la GPU (la primera vez descarga el modelo)…")
    motor = MotorFolio(simulado=a.mock, dtype=a.dtype)

    import uvicorn
    print(f"\n  Folio2Doc listo →  http://{'localhost' if a.host == '127.0.0.1' else a.host}:{a.port}\n")
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
