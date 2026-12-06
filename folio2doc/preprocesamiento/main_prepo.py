import argparse
from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import Image

from prepocesamiento import prepocesamiento, dibujar_marco

EXTENSIONES_VALIDAS = {'.jpg', '.jpeg', '.png', '.bmp', '.tif', '.tiff', '.webp'}
DETECTAR_FOLIO = True  # Si es True también guarda la imagen con el marco verde de detección de folio, si es False sólo guarda la imagen prepocesada.

parser = argparse.ArgumentParser(description='Programa para preprocesar fotos de folios manuscritos para Qwen2.5-VL')
parser.add_argument('--entrada', '-i', type=str, default='/home/lenovo/vision/Imagenes_entrada',
                    help='Carpeta con las imágenes de entrada')
parser.add_argument('--salida', '-o', type=str, default='/home/lenovo/vision/Imagenes_salida',
                    help='Carpeta donde se guardan las imágenes preprocesadas')
args = parser.parse_args()

carpeta_entrada = Path(args.entrada)
carpeta_salida = Path(args.salida)

# Comprobar que la carpeta de entrada existe
if not carpeta_entrada.is_dir():
    print(f'Error: no existe la carpeta de entrada: {carpeta_entrada}')
    quit()

carpeta_salida.mkdir(parents=True, exist_ok=True)

archivos = sorted(a for a in carpeta_entrada.iterdir()
                  if a.is_file() and a.suffix.lower() in EXTENSIONES_VALIDAS)
print(f'Se han encontrado {len(archivos)} imágenes en {carpeta_entrada}')

errores = 0
for i, ruta in enumerate(archivos, 1):
    print(f'[{i}/{len(archivos)}] {ruta.name}')

    # Importar la imagen
    img = cv.imread(str(ruta))

    # Comprobar que la imagen se ha podido cargar
    if img is None:
        print('    Error al cargar la imagen')
        errores += 1
        continue

    # OpenCV trabaja en BGR y prepocesamiento() espera una imagen PIL en RGB
    foto = Image.fromarray(cv.cvtColor(img, cv.COLOR_BGR2RGB))

    # Preprocesar: perspectiva, recorte al folio y tamaño para Qwen
    resultado, esquinas = prepocesamiento(foto)

    # Si hay foto.jpg y foto.png, se distinguen por la extensión
    nombre = ruta.stem
    if sum(a.stem == ruta.stem for a in archivos) > 1:
        nombre += '_' + ruta.suffix[1:].lower()

    # Guardar imagen final (de RGB a BGR para guardarla con OpenCV)
    cv.imwrite(str(carpeta_salida / f'{nombre}_preprocesada.png'),
               cv.cvtColor(np.array(resultado), cv.COLOR_RGB2BGR))
    print(f'    Guardada: {nombre}_preprocesada.png ({resultado.width}x{resultado.height})')

    # Imagen original con el marco verde del folio detectado
    if DETECTAR_FOLIO:
        if esquinas is None:
            print('    No se ha detectado el folio: la imagen de detección no lleva marco')
        marco = dibujar_marco(foto, esquinas)
        cv.imwrite(str(carpeta_salida / f'{nombre}_deteccion.jpg'),
                   cv.cvtColor(np.array(marco), cv.COLOR_RGB2BGR), [cv.IMWRITE_JPEG_QUALITY, 85])
        print(f'    Guardada: {nombre}_deteccion.jpg')

print(f'\nCorrectas: {len(archivos) - errores} | Errores: {errores}')
print(f'Resultados en: {carpeta_salida}')