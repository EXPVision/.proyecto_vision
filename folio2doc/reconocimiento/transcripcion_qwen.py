import torch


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



