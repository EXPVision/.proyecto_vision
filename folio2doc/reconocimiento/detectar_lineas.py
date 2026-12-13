import cv2
import numpy as np
from PIL import ImageDraw, ImageFont

# funciones auxiliares para la segmentacion de lineas

def suavizar(valores, sigma):
    """Suaviza una lista de números con una campana gaussiana.
    Auxiliar en todo el proceso.
    """
    nucleo = cv2.getGaussianKernel(int(sigma * 6) | 1, sigma).ravel()
    return np.convolve(valores, nucleo, mode="same")


def estimar_paso(limpia):
    """
    Distancia vertical promedio entre renglones para saber como de altas son para cada imagen.
    devuelve none si no encuentra un patron con sentido.
    """
   #parte de la imagen binaria con la tinta segmentada a 255
    alto = limpia.shape[0]
    #calcula el numero de pixeles con tinta por fila de la imagen y se pasa por un suavizado para eliminar los picos en una misma fila
    perfil = suavizar(limpia.sum(axis=1) / 255.0, 3)
    #se le resta la media para poder usar de referencia cuando "sube o baja" el desplazamiento con el que se va a comparar (si no siempre saldria una comparacion alta)
    perfil = perfil - perfil.mean()
    #compara el perfil consigo mismo desplazandolo k lineas. como el resultado es simetrico, de queda solo con el de bajada.
    autocorrelacion = np.correlate(perfil, perfil, mode="full")[len(perfil) - 1:]
    if autocorrelacion[0] <= 0:
        return None #se descarta seguir busando distancia entre lineas por que parece no prosperar el proceso
    autocorrelacion = autocorrelacion / autocorrelacion[0]

    # acotar la lista de autocorrelacion para descartar desplazamientos muy pequeños o muy grandes par aser paso entre renglones
    minimo = int(alto * 0.028) #2.8% alto de la imagen
    maximo = int(alto * 0.25) #25% alto de la imagen
    tramo = autocorrelacion[minimo:maximo]
    if len(tramo) < 3: #se necesitan al menos 3 valores para detectar un pico
        return None #se descarta seguir busando distancia entre lineas por que parece no prosperar el proceso

    # calcula el umbral para considerar un valor un pico a partir del pico mas alto (esto permite descartar rizados que no llegan a ser pico)
    umbral = 0.6 * tramo.max()
    if tramo.max() < 0.08: # comprobar que el pico mas alto es una diferencia suficiente para considerar que la imagen tiene picos (si no, normalmente corresponde a folio en blanco)
        return None     #se descarta seguir busando distancia entre lineas por que parece no prosperar el proceso
    #recorre de izquierda a derecha la lista de distancias por paso, comparando con el vecino anterior y siguiente para buscar picos.
    for i in range(1, len(tramo) - 1): 
        if tramo[i] >= umbral and tramo[i] >= tramo[i - 1] and tramo[i] >= tramo[i + 1]:
            return i + minimo
    return None ##se descarta seguir busando distancia entre lineas si no se encuentran picos.


def partir_trozo(mascara, paso):
    """
    Se decide que lineas cortar de un renglon con varias lineas pegadas.
    Devuelve las filas donde cortar un trozo que contiene varios renglones.
    """
    alto = mascara.shape[0]
    perfil = suavizar(mascara.sum(axis=1) / 255.0, paso / 10)

    # PREPARACION
    con_tinta = perfil[perfil > 0.2 * perfil.max()] # se queda con las lineas que se consideran que tienen tinta de verdad
    if len(con_tinta) == 0:
        return [0, alto] # si no quedan filas con tinta (trozo sin tinta) devuelve el trozo entero
    referencia = np.median(con_tinta) # permite crear una referencia media con respecto al trozo y no un numero fijo

    # BUSQUEDA DE CORTES
    #inicializa la lista de cortes a cero  y la ventana a un cuarto de paso
    cortes = [0]
    ventana = int(paso * 0.25)
    #recorre las filas de arriba a abajo
    for y in range(int(paso * 0.5), alto - int(paso * 0.5)): 
        if y - cortes[-1] < paso * 0.6:     #asegura un minimo de distancia entre cortes para no cortar un mismo valle
            continue
        #toma la fila y, la de una ventana de arriba y la de una ventana de abajo y compara cual es la que tiene menor valor.
        #comprueba que la de menor valor ha sido la fila que se esta mirando (y), confirmando que la fila y es un minimo (ninguna linea a su alrededor tiene menos tinta)
        es_minimo = perfil[y] == perfil[max(0, y - ventana):y + ventana + 1].min() 
        if es_minimo and perfil[y] < 0.45 * referencia:     #se asegura que el minimo sea profundo
            cortes.append(y) #se guarda la fila como corte cunado se asegura que es una linea sin titna ( un minimo )
    cortes.append(alto) #añade el final del trozo como corte 
    return cortes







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
    # distancia típica entre renglones, para saber qué trozos contienen varios
    paso = estimar_paso(limpia)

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
        x1, y1, x2, y2 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1

        # un trozo más alto que 1,5 renglones tiene varios renglones pegados:
        # se parte por los valles de su perfil de filas
        if paso is not None and (y2 - y1) > 1.5 * paso:
            mascara = np.zeros((y2 - y1, x2 - x1), np.uint8)
            mascara[ys - y1, xs - x1] = 255
            cortes = partir_trozo(mascara, paso)
            for desde, hasta in zip(cortes[:-1], cortes[1:]):
                dentro = (ys - y1 >= desde) & (ys - y1 < hasta)
                if dentro.any():
                    trozos.append([int(xs[dentro].min()), int(ys[dentro].min()),
                                   int(xs[dentro].max()) + 1, int(ys[dentro].max()) + 1])
        else:
            trozos.append([x1, y1, x2, y2])


    # descarta simbolos sueltos ocmo barras o rallones en vertical para que no se recorten y se manden a la transcripcion. 
    if paso is not None:
        trozos = [c for c in trozos if not ((c[2] - c[0]) < ancho * 0.04 and (c[3] - c[1]) > paso)]
    

    # 4. junta los trozos que están a la misma altura (se comparan los centros)
    # distancia máxima entre centros: la mitad del paso entre renglones
    # (si no se pudo estimar el paso, 0.8 * la altura mediana de los trozos, como antes)
    if paso is not None:
        distancia_maxima = 0.6 * paso
    else:
        distancia_maxima = 0.8 * np.median([c[3] - c[1] for c in trozos]) if trozos else 0
    trozos.sort(key=lambda c: c[1] + c[3])
    grupos = []
    for c in trozos:
        centro = (c[1] + c[3]) / 2
        if grupos and centro - np.mean([(t[1] + t[3]) / 2 for t in grupos[-1]]) < distancia_maxima:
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










