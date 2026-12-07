import cv2
import numpy as np
from PIL import ImageDraw, ImageFont


def detectar_lineas(imagen):
    """Recibe una imagen y devuelve una caja [x1, y1, x2, y2] por línea (sin redes neuronales)."""
    gris = cv2.cvtColor(np.array(imagen), cv2.COLOR_RGB2GRAY)
    alto, ancho = gris.shape

    # 1. separa la tinta (umbral adaptativo, tolera sombras)
    suave = cv2.GaussianBlur(gris, (5, 5), 0)
    bloque = max(15, ancho // 25) | 1
    # el último número (C) es la sensibilidad: más bajo = más tinta; antes era 15
    tinta = cv2.adaptiveThreshold(suave, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                  cv2.THRESH_BINARY_INV, bloque, 10)
    #cv2.imwrite("suave.png", suave)
    #cv2.imwrite("tinta.png", tinta)

    # 2. elimina el ruido y las manchas o rayas demasiado grandes o demasiado finas
    # descarta de la imagen los margenes muy pegados para evitar que el borde del folio se detecte como linea
    margen = 0.003  # fracción del ancho y del alto
    mx, my = int(ancho * margen), int(alto * margen)
    n, etiquetas, info, _ = cv2.connectedComponentsWithStats(tinta)
    limpia = np.zeros_like(tinta)
    for i in range(1, n):
        x, y, w, h, area = info[i]
        toca_borde = (x < mx or y < my or x + w > ancho - mx or y + h > alto - my)
        if (area >= ancho * alto * 1e-5 and h < alto * 0.08 and w < ancho * 0.3
                and min(w, h) >= 3 and not toca_borde):
            limpia[etiquetas == i] = 255

    #cv2.imwrite("limpia.png", limpia)
    # 3. une letras y palabras en horizontal
    nucleo = cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, ancho // 25), 1))
    unida = cv2.dilate(limpia, nucleo)
    #cv2.imwrite("unida.png", unida)
    n, etiq_unida, _, _ = cv2.connectedComponentsWithStats(unida)
    # la caja de cada trozo se calcula con su tinta real, no con la mancha dilatada:
    # junto al borde de la imagen la dilatación no puede crecer y recortaba las primeras letras
    trozos = []
    for i in range(1, n):
        ys, xs = np.nonzero((etiq_unida == i) & (limpia > 0))
        trozos.append([int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1])

    # 4. junta los trozos que están a la misma altura (se comparan los centros)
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

    # 5. une los fragmentos: una caja casi contenida en otra es parte de esa misma línea
    # (p. ej. la parte alta de las letras altas, que queda como una caja aparte)
    def solape(a, b):
        w = min(a[2], b[2]) - max(a[0], b[0])
        h = min(a[3], b[3]) - max(a[1], b[1])
        if w <= 0 or h <= 0:
            return 0.0
        area_menor = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
        return w * h / area_menor

    unido = True
    while unido:
        unido = False
        for i in range(len(cajas)):
            for j in range(i + 1, len(cajas)):
                if solape(cajas[i], cajas[j]) >= 0.7:  # 70 % de la caja menor dentro de la otra
                    a, b = cajas[i], cajas[j]
                    cajas[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                    del cajas[j]
                    unido = True
                    break
            if unido:
                break
    cajas.sort(key=lambda c: c[1] + c[3])

    # descarta guiones sueltos y motas
    return [c for c in cajas if c[2] - c[0] > ancho * 0.04 and c[3] - c[1] > alto * 0.01]


def dibujar_cajas(imagen, cajas):
    """Devuelve una copia de la imagen con las cajas [x1, y1, x2, y2] dibujadas."""
    resultado = imagen.copy()  # no modifica la imagen original
    dibujo = ImageDraw.Draw(resultado)

    # el grosor y el tamaño de los números se adaptan al tamaño de la imagen
    grosor = max(2, max(resultado.size) // 600)
    tam = max(14, max(resultado.size) // 80)
    try:
        fuente = ImageFont.load_default(size=tam)  # Pillow >= 10.1
    except TypeError:
        fuente = ImageFont.load_default()

    for i, (x1, y1, x2, y2) in enumerate(cajas, start=1):
        dibujo.rectangle([x1, y1, x2, y2], outline="red", width=grosor)

        # número de línea, para localizarla en la lista
        posicion = (x1 + 2 * grosor, y1 + 2 * grosor)
        dibujo.rectangle(dibujo.textbbox(posicion, str(i), font=fuente), fill="white")
        dibujo.text(posicion, str(i), fill="blue", font=fuente)

    return resultado


def ampliar_caja(caja, imagen, margen=6):
    x1, y1, x2, y2 = caja
    return [max(0, x1 - margen), max(0, y1 - margen),
            min(imagen.width, x2 + margen), min(imagen.height, y2 + margen)]










