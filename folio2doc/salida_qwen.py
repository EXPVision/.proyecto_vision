#salida de QWEN
# ejecutar el codigo añadiendo como aprametro de entrada la imagen que se desee (tiene que estar en el mismo directorio)
#si no, indicar la ruta en la llamada de ejecucion.


import argparse
import json
import torch
import re
from pathlib import Path
from PIL import Image, ImageOps
from transformers import (AutoProcessor, BitsAndBytesConfig,
                          Qwen2_5_VLForConditionalGeneration)

modelo_id = "Qwen/Qwen2.5-VL-3B-Instruct"

#configura el modelo para la coidficacion en 4 bits, mas ligera
config_4bit = BitsAndBytesConfig(
    load_in_4bit=True,
    bnb_4bit_quant_type="nf4",
    bnb_4bit_compute_dtype=torch.bfloat16,  # antes float16
    bnb_4bit_use_double_quant=True,
)

model = Qwen2_5_VLForConditionalGeneration.from_pretrained(
    modelo_id,
    quantization_config=config_4bit,
    dtype=torch.bfloat16,                   # línea nueva
    device_map={"": 0},
)

processor = AutoProcessor.from_pretrained(
    modelo_id,
    size={                                  # quita el FutureWarning
        "shortest_edge": 256 * 28 * 28,
        "longest_edge": 1280 * 28 * 28,
    },
)

#configuracion argumentos
ap = argparse.ArgumentParser()
ap.add_argument("entrada", help="ruta de la imagen a transcribir")
a = ap.parse_args()

imagen = ImageOps.exif_transpose(Image.open(a.entrada)).convert("RGB")
nombre = Path(a.entrada).stem  # coge el nombre de la imagen sin la extension para el json
prompt = (
    "Transcribe literalmente el texto en español. "
    "Conserva ortografía, tildes y puntuación. No corrijas ni completes. "
    "Marca lo ilegible como [ilegible]. " 
    "Devuelve la bbox_2d de cada linea de texto con su correspondiente transcripción en formato json. "
)

messages = [{"role": "user", "content": [
    {"type": "image", "image": imagen},
    {"type": "text", "text": prompt},
]}]

inputs = processor.apply_chat_template(
    messages, tokenize=True, add_generation_prompt=True,
    return_dict=True, return_tensors="pt",
).to(model.device)

with torch.inference_mode():
    salida = model.generate(**inputs, max_new_tokens=10000, do_sample=False)

nuevos = salida[:, inputs["input_ids"].shape[1]:]
#print(processor.batch_decode(nuevos, skip_special_tokens=True)[0].strip())

texto = processor.batch_decode(nuevos, skip_special_tokens=True)[0].strip()

# Qwen suele envolver la respuesta en ```json ... ```, así que quitamos esas marcas
limpio = texto.removeprefix("```json").removesuffix("```").strip()

try:
    #comprueba que sea formato json y si no lo intenta reparar
    try:
        datos = json.loads(limpio)
    except json.JSONDecodeError:
        patron = r'"bbox_2d":\s*\[([^\]]+)\],\s*"(?:transcription|text_content)":\s*"(.*)"\s*\}'
        datos = [
            {
                "bbox_2d": [int(n) for n in caja.split(",")],
                # une las cadenas partidas y recupera las comillas ya escapadas
                "transcription": t.replace('", "', ' ').replace('\\"', '"'),
            }
            for caja, t in re.findall(patron, limpio)
        ]
        # si falta alguna línea, se considera un fallo
        if not datos or len(datos) != limpio.count('"bbox_2d"'):
            raise
        print("Aviso: el JSON venía mal formado y se ha reparado")
    
    #el modelo transforma las imagenes que recibe para hacer el analisis, y las bbox que devuelve estan con respecto a esa imagen reescalada.
    # reescala las cajas al tamaño de la imagen original
    _, h, w = inputs["image_grid_thw"][0].tolist()
    patch = processor.image_processor.patch_size  # 14
    escala_x = imagen.width / (w * patch)
    escala_y = imagen.height / (h * patch)

    for linea in datos:
        x1, y1, x2, y2 = linea["bbox_2d"]
        linea["bbox_2d"] = [round(x1 * escala_x), round(y1 * escala_y),
                            round(x2 * escala_x), round(y2 * escala_y)]

    with open(f"{nombre}.json", "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)
    print(f"Guardado en {nombre}.json")

except json.JSONDecodeError as e: #en caso de que no se haya reparado bien tampoco, se devuelve en txt
    with open(f"{nombre}_crudo.txt", "w", encoding="utf-8") as f:
        f.write(texto)
    print(f"JSON no válido ({e}). Salida guardada en {nombre}_crudo.txt")

print(f"Pico de VRAM (PyTorch): {torch.cuda.max_memory_allocated() / 1024**3:.1f} GiB")


