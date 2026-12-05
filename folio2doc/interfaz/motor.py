"""Une el reconocimiento (reconocimiento/salida_qwen.py) con la interfaz.

Mismo proceso que salida_qwen.py, pero:
  - el modelo se carga UNA vez al arrancar el servidor, no en cada imagen
  - va avisando a la interfaz paso a paso: primero las cajas que detecta OpenCV
    y luego cada línea según Qwen la transcribe

MotorFolio(simulado=True) detecta las líneas de verdad con OpenCV pero se inventa
el texto: sirve para probar la interfaz en un PC sin GPU.
"""
from __future__ import annotations

import random
import threading
import time
from typing import Iterator

from folio2doc.reconocimiento.salida_qwen import (ampliar_caja, cargar_modelo,
                                                  detectar_lineas, transcribir)

MODELO_ID = "Qwen/Qwen2.5-VL-3B-Instruct"

FRASES_SIMULADAS = [
    "Tema 3. Cinemática del robot manipulador",
    "La cinemática directa permite obtener la posición",
    "y orientación del extremo a partir de las",
    "coordenadas articulares q1, q2, ..., qn.",
    "Método de Denavit-Hartenberg",
    "se obtienen 4 parámetros por articulación",
    "Ojo: la matriz T = A1·A2·...·An [ilegible]",
]


class MotorFolio:
    def __init__(self, simulado: bool = False, modelo_id: str = MODELO_ID, dtype: str = "auto"):
        self.simulado = simulado
        self._lock = threading.Lock()  # una sola imagen a la vez en la GPU

        if simulado:
            self.nombre = "simulado (--mock): OpenCV real, texto inventado"
            return

        import torch
        if not torch.cuda.is_available():
            raise RuntimeError("No hay GPU con CUDA. Usa --mock para probar la interfaz sin modelo.")
        self.torch = torch
        self.model, self.processor = cargar_modelo(modelo_id, dtype)
        precision = "bf16" if self.model.dtype == torch.bfloat16 else "fp16"
        self.nombre = f"{modelo_id.split('/')[-1]} · {precision} · {torch.cuda.get_device_name(0)}"

    def vram(self) -> float | None:
        if self.simulado:
            return None
        return round(self.torch.cuda.max_memory_allocated() / 1024**3, 2)

    def _leer(self, recorte) -> str:
        if self.simulado:
            time.sleep(0.35)
            return random.choice(FRASES_SIMULADAS)
        return transcribir(recorte, self.model, self.processor)

    def procesar(self, imagen) -> Iterator[dict]:
        """Emite eventos: cajas → linea (una por cada caja) → fin."""
        with self._lock:
            if not self.simulado:
                self.torch.cuda.reset_peak_memory_stats()

            try:
                cajas = detectar_lineas(imagen)
            except ValueError:  # no encuentra la hoja (p. ej. imagen totalmente oscura)
                cajas = []
            cajas = [ampliar_caja(c, imagen) for c in cajas]
            yield {"tipo": "cajas", "cajas": cajas}

            lineas = []
            for i, caja in enumerate(cajas):
                texto = self._leer(imagen.crop(caja))
                lineas.append({"bbox_2d": caja, "transcription": texto})
                yield {"tipo": "linea", "indice": i, **lineas[-1]}

            aviso = None if cajas else "OpenCV no ha detectado ninguna línea de texto en la imagen"
            yield {"tipo": "fin", "lineas": lineas, "aviso": aviso}
