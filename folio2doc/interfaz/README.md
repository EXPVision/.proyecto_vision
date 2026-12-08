# Folio2Doc en dos pantallas

Desde la raíz del proyecto y con el entorno de reconocimiento activo, ejecuta:

    python -m folio2doc.interfaz.app

Abre http://127.0.0.1:8000. Se utiliza la GPU CUDA 0. Qwen se carga la primera vez que se pulsa **Reconocer líneas**. En el enlace **Cómo funciona** se puede abrir cada paso del grafo para ver sus entradas y salidas.

1. Arrastra la foto y comprueba el contorno verde. Si el preprocesamiento no detecta las esquinas, avisa y permite confirmar el uso de la foto completa preprocesada. También puedes cargar otra fotografía.
2. Pulsa **Reconocer líneas** y después **Revisar documento**. Se muestran las cajas en la misma imagen utilizada por el detector. El tiempo incluye la primera carga del modelo. El pico corresponde a memoria asignada por PyTorch en la GPU.
3. Edita, añade o elimina bloques. **Guardar correcciones** guarda el trabajo. **Exportar** guarda los cambios visibles y genera el formato seleccionado. La dirección del editor identifica la revisión y permite volver a abrirla mientras el servidor use la misma carpeta de resultados.

Para probar la detección y editar a mano en un equipo sin CUDA, ejecuta:

    python -m folio2doc.interfaz.app --mock

Las cajas se detectan sobre la foto y se presentan vacías. Cada carga utiliza su propia carpeta de trabajo dentro de folio2doc/resultados. La imagen de revisión y sus coordenadas están en píxeles de la hoja rectificada, o de la foto completa preprocesada si no se detectó el folio.

## Integración

La entrada web importa prepocesamiento y dibujar_marco desde folio2doc/preprocesamiento/prepocesamiento.py, tal como está en GitHub. La primera función recibe una imagen PIL RGB y devuelve la imagen preprocesada y las esquinas. La segunda recibe la foto original y las esquinas, y devuelve la imagen con el contorno verde. El main_prepo.py de ejecución por carpetas conserva su uso independiente.

MotorFolio conserva el modelo y el procesador. El detector recibe la hoja rectificada y devuelve cajas [x1, y1, x2, y2]. Qwen recibe cada recorte limpio. El editor recibe el JSON resultante y exactamente la misma imagen. La edición y la exportación reutilizan preparar_documento, actualizar_bloques, marcar_listas_para_exportar y generar_documento del proyecto.

La configuración está pensada para uso local. Una foto con algún borde fuera del encuadre puede requerir una nueva captura. La selección de GPU queda para una siguiente versión.

## Incorporar al repositorio existente

Base comprobada: commit 89cfcd8 de main. Primero actualiza tu copia de GitHub con el trabajo del compañero. El ZIP solo contiene los nueve archivos de interfaz que se deben copiar desde la raíz del repositorio.

Archivos que se sustituyen dentro de folio2doc/interfaz:
- README.md
- app.py
- motor.py
- static/index.html
- vista_estatica/index.html
- vista_estatica/js/app.js

Archivos nuevos:
- static/entrada.css
- static/entrada.js
- static/flujo.html

Si probaste la versión anterior que incluía detectar_folio.py, ese archivo provisional ya no se utiliza. La nueva interfaz importa directamente el prepocesamiento.py de GitHub. Puedes comprobar la lista de cambios con git status --short.
