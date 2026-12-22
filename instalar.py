"""Instala Folio2Doc en un entorno Conda independiente."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


RAIZ = Path(__file__).resolve().parent
ENTORNO = "EXPVision"
INDICE_CUDA = "https://download.pytorch.org/whl/cu128"
MODELO_ID = "Qwen/Qwen2.5-VL-3B-Instruct"


def ejecutar(comando: list[str]) -> None:
    subprocess.run(comando, cwd=RAIZ, check=True)


def ejecutar_python(conda: str, *argumentos: str) -> None:
    ejecutar([conda, "run", "--no-capture-output", "-n", ENTORNO,
              "python", *argumentos])


def preparar_entorno(conda: str) -> bool:
    info = subprocess.run([conda, "env", "list", "--json"], cwd=RAIZ,
                          check=True, capture_output=True, text=True)
    entornos = json.loads(info.stdout)["envs"]
    existe = any(Path(ruta).name == ENTORNO for ruta in entornos)

    reutilizar = True
    if existe:
        respuesta = input(
            f"El entorno {ENTORNO} ya existe. ¿Reutilizarlo? [s/N]: "
        ).strip().lower()
        reutilizar = respuesta in ("s", "si", "sí")
    else:
        print(f"Se crea el entorno {ENTORNO} con Python 3.11.", flush=True)
        ejecutar([conda, "create", "-n", ENTORNO, "python=3.11", "pip", "-y"])

    return reutilizar


def instalar_dependencias(conda: str) -> None:
    ejecutar_python(conda, "-c", """
import sys
if sys.version_info[:2] != (3, 11):
    raise SystemExit("El entorno debe utilizar Python 3.11.")
""")

    requisitos = RAIZ / "requirements.txt"
    versiones = {}
    for linea in requisitos.read_text(encoding="utf-8").splitlines():
        requisito = linea.split("#", 1)[0].strip()
        nombre, separador, version = requisito.partition("==")
        if nombre.strip() in ("torch", "torchvision") and separador and version.strip():
            versiones[nombre.strip()] = requisito

    if not {"torch", "torchvision"} <= versiones.keys():
        raise ValueError("requirements.txt debe fijar las versiones de torch y torchvision.")

    print("Se instala PyTorch con CUDA 12.8.", flush=True)
    ejecutar_python(conda, "-m", "pip", "install",
                    versiones["torch"], versiones["torchvision"],
                    "--index-url", INDICE_CUDA)

    # El sufijo CUDA de los requisitos conserva la variante instalada.
    print("Se instalan las dependencias de Folio2Doc.", flush=True)
    ejecutar_python(conda, "-m", "pip", "install", "-r", str(requisitos))


def verificar_dependencias(conda: str) -> None:
    print("Se comprueban las dependencias y la GPU.", flush=True)
    ejecutar_python(conda, "-m", "pip", "check")
    ejecutar_python(conda, "-c", """
import accelerate
import bitsandbytes
import torch
import torchvision

import folio2doc.interfaz.app
import folio2doc.reconocimiento.transcripcion_qwen

if torch.version.cuda != "12.8":
    raise SystemExit("No se ha instalado PyTorch con CUDA 12.8.")
if not torch.cuda.is_available():
    raise SystemExit("CUDA no está disponible. Comprueba el controlador NVIDIA.")
if not torch.cuda.is_bf16_supported(including_emulation=False):
    raise SystemExit("La GPU no admite el cálculo en bfloat16.")

print(f"PyTorch: {torch.__version__}")
print(f"torchvision: {torchvision.__version__}")
print(f"CUDA: {torch.version.cuda}")
print(f"GPU: {torch.cuda.get_device_name(0)}")
print("Importaciones y bfloat16 comprobados.")
""")


def descargar_modelo(conda: str) -> None:
    print(f"Se descarga o recupera de la caché el modelo {MODELO_ID}.", flush=True)
    ejecutar_python(conda, "-c", """
import os
from pathlib import Path
import sys

# El modo online se activa solo en este proceso.
os.environ["HF_HUB_OFFLINE"] = "0"
os.environ["TRANSFORMERS_OFFLINE"] = "0"
from huggingface_hub import HfApi, snapshot_download
from transformers import AutoProcessor

modelo = sys.argv[1]
descarga = Path(snapshot_download(repo_id=modelo, local_files_only=False))
revision = descarga.name
carpeta = Path(snapshot_download(repo_id=modelo, revision=revision,
                                 local_files_only=True))

# Se verifica el inventario de la revisión descargada.
archivos = HfApi().list_repo_files(repo_id=modelo, revision=revision)
faltantes = [nombre for nombre in archivos if not (carpeta / nombre).is_file()]
if faltantes:
    raise SystemExit("Faltan archivos del modelo: " + ", ".join(faltantes))

AutoProcessor.from_pretrained(carpeta, local_files_only=True)
print(f"Modelo disponible en la caché local: {carpeta}")
""", MODELO_ID)


def main() -> int:
    resultado = 1
    try:
        conda = os.environ.get("CONDA_EXE") or shutil.which("conda")
        if not conda:
            raise OSError("No se encuentra Conda. Abre una terminal con Conda disponible.")

        ejecutar([conda, "--version"])
        if preparar_entorno(conda):
            instalar_dependencias(conda)
            verificar_dependencias(conda)
            descargar_modelo(conda)
            print("\nInstalación completada. Desde la raíz del repositorio:")
            print(f"  conda activate {ENTORNO}")
            print("  python -m folio2doc.main")
            print("  Abre http://127.0.0.1:8000 en el navegador.")
            resultado = 0
        else:
            print("Instalación cancelada. El entorno existente se conserva.")
    except subprocess.CalledProcessError as error:
        print(f"No se pudo completar la instalación (código {error.returncode}).",
              file=sys.stderr)
    except (OSError, ValueError, KeyError) as error:
        print(f"No se pudo completar la instalación. {error}", file=sys.stderr)
    except (KeyboardInterrupt, EOFError):
        print("\nInstalación interrumpida.", file=sys.stderr)

    return resultado


if __name__ == "__main__":
    sys.exit(main())
