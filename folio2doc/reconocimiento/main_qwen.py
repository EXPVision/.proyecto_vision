#MAIN CON TODAS LAS FUNCIONES PARA PROBAR ESTE SEGMENTO SOLO

import argparse
import json
from pathlib import Path

from PIL import Image, ImageOps

from folio2doc.reconocimiento.detectar_lineas import dibujar_cajas
from folio2doc.reconocimiento.transcripcion_qwen import cargar_modelo, reconocer_folio


ap = argparse.ArgumentParser()
ap.add_argument("entrada", help="ruta de la imagen a transcribir")
a = ap.parse_args()
nombre = Path(a.entrada).stem

imagen = ImageOps.exif_transpose(Image.open(a.entrada)).convert("RGB")

# 1. carga de Qwen en 4 bits (una sola vez)
model, processor = cargar_modelo()

# 2. detección de líneas y transcripción línea a línea
datos_json, vram = reconocer_folio(imagen, model, processor)

# 3. guardado
with open(f"{nombre}.json", "w", encoding="utf-8") as f:
    json.dump(datos_json, f, ensure_ascii=False, indent=2)

cajas = [d["bbox_2d"] for d in datos_json]
dibujar_cajas(imagen, cajas).save(f"{nombre}_cajas.png")

print(f"Guardado en {nombre}.json y {nombre}_cajas.png")
print(f"Pico de VRAM (PyTorch): {vram:.1f} GiB")