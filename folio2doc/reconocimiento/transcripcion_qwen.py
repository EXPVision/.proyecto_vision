import os
os.environ["HF_HUB_OFFLINE"] = "1"   # Qwen tiene que estar ya descargado

import torch
from transformers import (AutoProcessor, BitsAndBytesConfig,
                          Qwen2_5_VLForConditionalGeneration)

from folio2doc.reconocimiento.detectar_lineas import detectar_lineas, ampliar_caja

# Qwen tiene que estar ya descargado

MODELO_ID = "Qwen/Qwen2.5-VL-3B-Instruct"

def cargar_modelo (modelo_id = MODELO_ID ):
    """Carga Qwen2.5-VL en 4 bits y devuelve (model, processor)."""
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
    return model, processor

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



def reconocer_folio(imagen, model, processor):
    # recopila las líneas detectadas en cajas para su posterior recorte y transcripción una a una
    torch.cuda.reset_peak_memory_stats()   # mide solo el pico de este folio
    cajas = detectar_lineas(imagen)

    datos_json = []
    for caja in cajas:
        caja = ampliar_caja(caja, imagen)
        texto = transcribir(imagen.crop(caja), model, processor)
        datos_json.append({"bbox_2d": caja, "transcription": texto})

    vram_gib = torch.cuda.max_memory_allocated() / 1024**3
    return datos_json, vram_gib


