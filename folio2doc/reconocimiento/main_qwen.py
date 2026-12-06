#MAIN CON TODAS LAS FUNCIONES

import argparse
import json
import os
from pathlib import Path

# Qwen tiene que estar ya descargado
os.environ["HF_HUB_OFFLINE"] = "1"

import cv2
import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFont, ImageOps
from transformers import (AutoProcessor, BitsAndBytesConfig,
                          Qwen2_5_VLForConditionalGeneration)

from detectar_lineas import (detectar_lineas, dibujar_cajas)
from transcripcion_qwen import (transcribir)



ap = argparse.ArgumentParser()
ap.add_argument("entrada", help="ruta de la imagen a transcribir")
a = ap.parse_args()
nombre = Path(a.entrada).stem

imagen = ImageOps.exif_transpose(Image.open(a.entrada)).convert("RGB")

# 1. detección de líneas
cajas = detectar_lineas(imagen)
dibujar_cajas(imagen, cajas).save(f"{nombre}_cajas.png")



# 2. carga de Qwen en 4 bits (una sola vez)
modelo_id = "Qwen/Qwen2.5-VL-3B-Instruct"
config_4bit = BitsAndBytesConfig(
    load_in_4bit=True,
    bnb_4bit_quant_type="nf4",
    bnb_4bit_compute_dtype=torch.bfloat16,
    bnb_4bit_use_double_quant=True,
)
model = Qwen2_5_VLForConditionalGeneration.from_pretrained(
    modelo_id,
    quantization_config=config_4bit,
    dtype=torch.bfloat16,
    device_map={"": 0},
)
processor = AutoProcessor.from_pretrained(
    modelo_id,
    size={"shortest_edge": 256 * 28 * 28, "longest_edge": 1280 * 28 * 28},
)

# 3. transcripción línea a línea

#datos = []

# 3. transcripción línea a línea
datos_json = []
for x1, y1, x2, y2 in cajas:
    margen = 6  # evita cortar rabitos y tildes
    caja = [max(0, x1 - margen), max(0, y1 - margen),
            min(imagen.width, x2 + margen), min(imagen.height, y2 + margen)]
    texto = transcribir(imagen.crop(caja), model, processor)
    datos_json.append({"bbox_2d": caja, "transcription": texto})
    

# 4. guardado
with open(f"{nombre}.json", "w", encoding="utf-8") as f:
    json.dump(datos_json, f, ensure_ascii=False, indent=2)

print(f"Guardado en {nombre}.json y {nombre}_cajas.png")
print(f"Pico de VRAM (PyTorch): {torch.cuda.max_memory_allocated() / 1024**3:.1f} GiB")


