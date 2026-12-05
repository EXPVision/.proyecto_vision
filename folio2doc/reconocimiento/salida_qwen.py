# OpenCV localiza las líneas de texto y Qwen transcribe cada recorte.
# Uso: python -m folio2doc.reconocimiento.salida_qwen imagen.png
# Requiere OpenCV (pip install opencv-python)
# También se importa desde la interfaz (folio2doc/interfaz): por eso el script va dentro de main().

import argparse
import json
import os
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

try:
    import torch
    from transformers import (AutoProcessor, BitsAndBytesConfig,
                              Qwen2_5_VLForConditionalGeneration)
except ImportError:  # permite usar detectar_lineas sin Qwen instalado (modo --mock de la interfaz)
    torch = None


def detectar_lineas(imagen):
    """Recibe una imagen PIL y devuelve una caja [x1, y1, x2, y2] por línea (sin redes neuronales)."""
    gris = cv2.cvtColor(np.array(imagen), cv2.COLOR_RGB2GRAY)
    alto, ancho = gris.shape

    # 1. localiza la hoja: la región clara más grande
    suave = cv2.GaussianBlur(gris, (5, 5), 0)
    _, claro = cv2.threshold(suave, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    # separa la hoja de lo que tiene color (p. ej. el canto amarillo del cuaderno)
    saturacion = cv2.cvtColor(np.array(imagen), cv2.COLOR_RGB2HSV)[..., 1]
    claro[saturacion > 60] = 0
    claro = cv2.morphologyEx(claro, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
    contornos, _ = cv2.findContours(claro, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    hoja = np.zeros_like(gris)
    cv2.drawContours(hoja, [max(contornos, key=cv2.contourArea)], -1, 255, cv2.FILLED)
    k = max(3, ancho // 18) | 1
    hoja = cv2.erode(hoja, np.ones((k, k), np.uint8))  # quita los bordes de la hoja

    # 2. separa la tinta (umbral adaptativo, tolera sombras)
    bloque = max(15, ancho // 25) | 1
    tinta = cv2.adaptiveThreshold(suave, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                  cv2.THRESH_BINARY_INV, bloque, 15)
    tinta = cv2.bitwise_and(tinta, hoja)

    # 3. elimina el ruido y las manchas o rayas demasiado grandes
    n, etiquetas, info, _ = cv2.connectedComponentsWithStats(tinta)
    limpia = np.zeros_like(tinta)
    for i in range(1, n):
        _, _, w, h, area = info[i]
        if area >= ancho * alto * 1e-5 and h < alto * 0.08 and w < ancho * 0.3:
            limpia[etiquetas == i] = 255

    # 4. une letras y palabras en horizontal
    nucleo = cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, ancho // 25), 1))
    unida = cv2.dilate(limpia, nucleo)
    n, _, info, _ = cv2.connectedComponentsWithStats(unida)
    margen_x = nucleo.shape[1] // 2
    trozos = [[x + margen_x, y, x + w - margen_x, y + h] for x, y, w, h, _ in info[1:]]

    # 5. junta los trozos que están a la misma altura (se comparan los centros)
    altura = np.median([c[3] - c[1] for c in trozos]) if trozos else 0
    trozos.sort(key=lambda c: c[1] + c[3])
    grupos = []
    for c in trozos:
        centro = (c[1] + c[3]) / 2
        if grupos and centro - np.mean([(t[1] + t[3]) / 2 for t in grupos[-1]]) < 0.8 * altura:
            grupos[-1].append(c)
        else:
            grupos.append([c])

    cajas = [[int(min(t[0] for t in g)), int(min(t[1] for t in g)),
              int(max(t[2] for t in g)), int(max(t[3] for t in g))] for g in grupos]

    # descarta guiones sueltos y motas
    return [c for c in cajas if c[2] - c[0] > ancho * 0.08 and c[3] - c[1] > alto * 0.01]


def transcribir(recorte, model, processor):
    """Transcribe el recorte de una sola línea."""
    prompt = (
        "Transcribe literalmente la línea de texto en español de la imagen. "
        "Conserva ortografía, tildes y puntuación. No corrijas ni completes. "
        "Marca lo ilegible como [ilegible]. "
        "Responde únicamente con la transcripción."
    )
    messages = [{"role": "user", "content": [
        {"type": "image", "image": recorte},
        {"type": "text", "text": prompt},
    ]}]
    inputs = processor.apply_chat_template(
        messages, tokenize=True, add_generation_prompt=True,
        return_dict=True, return_tensors="pt",
    ).to(model.device)

    with torch.inference_mode():
        salida = model.generate(**inputs, max_new_tokens=200, do_sample=False)

    nuevos = salida[:, inputs["input_ids"].shape[1]:]
    return processor.batch_decode(nuevos, skip_special_tokens=True)[0].strip()


def dibujar_cajas(imagen, datos):
    """Devuelve una copia de la imagen con las bbox_2d dibujadas."""
    resultado = imagen.copy()
    dibujo = ImageDraw.Draw(resultado)
    grosor = max(2, max(resultado.size) // 600)
    fuente = ImageFont.load_default(size=max(14, max(resultado.size) // 80))

    for i, linea in enumerate(datos, start=1):
        x1, y1, x2, y2 = linea["bbox_2d"]
        dibujo.rectangle([x1, y1, x2, y2], outline="red", width=grosor)
        posicion = (x1 + 2 * grosor, y1 + 2 * grosor)
        dibujo.rectangle(dibujo.textbbox(posicion, str(i), font=fuente), fill="white")
        dibujo.text(posicion, str(i), fill="blue", font=fuente)

    return resultado


def cargar_modelo(modelo_id="Qwen/Qwen2.5-VL-3B-Instruct", dtype="auto"):
    """Carga Qwen en 4 bits. dtype="auto" usa bfloat16 en GPUs nuevas (3050) y float16 en la T4 de Colab."""
    if dtype == "auto":
        dtype = "bf16" if torch.cuda.get_device_capability(0)[0] >= 8 else "fp16"
    precision = torch.bfloat16 if dtype == "bf16" else torch.float16

    config_4bit = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=precision,
        bnb_4bit_use_double_quant=True,
    )
    model = Qwen2_5_VLForConditionalGeneration.from_pretrained(
        modelo_id,
        quantization_config=config_4bit,
        dtype=precision,
        device_map={"": 0},
    )
    processor = AutoProcessor.from_pretrained(
        modelo_id,
        size={"shortest_edge": 256 * 28 * 28, "longest_edge": 1280 * 28 * 28},
    )
    return model, processor


def ampliar_caja(caja, imagen, margen=6):
    """Añade un margen a la caja para no cortar rabitos y tildes."""
    x1, y1, x2, y2 = caja
    return [max(0, x1 - margen), max(0, y1 - margen),
            min(imagen.width, x2 + margen), min(imagen.height, y2 + margen)]


def main():
    # Qwen tiene que estar ya descargado
    os.environ.setdefault("HF_HUB_OFFLINE", "1")

    ap = argparse.ArgumentParser()
    ap.add_argument("entrada", help="ruta de la imagen a transcribir")
    a = ap.parse_args()
    nombre = Path(a.entrada).stem

    imagen = ImageOps.exif_transpose(Image.open(a.entrada)).convert("RGB")

    # 1. detección de líneas
    cajas = detectar_lineas(imagen)
    print(f"{len(cajas)} líneas detectadas")

    # 2. carga de Qwen en 4 bits (una sola vez)
    model, processor = cargar_modelo()

    # 3. transcripción línea a línea
    datos = []
    for caja in cajas:
        caja = ampliar_caja(caja, imagen)
        texto = transcribir(imagen.crop(caja), model, processor)
        datos.append({"bbox_2d": caja, "transcription": texto})
        print(texto)

    # 4. guardado
    with open(f"{nombre}.json", "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)
    dibujar_cajas(imagen, datos).save(f"{nombre}_cajas.png")
    print(f"Guardado en {nombre}.json y {nombre}_cajas.png")
    print(f"Pico de VRAM (PyTorch): {torch.cuda.max_memory_allocated() / 1024**3:.1f} GiB")


if __name__ == "__main__":
    main()
