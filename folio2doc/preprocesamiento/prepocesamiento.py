# Preprocesamiento de fotos de folios manuscritos de la app folio2doc para el Qwen2.5-VL.
#
# Función principal: prepocesamiento(imagen, esquinas=None, realzar=True) -> (imagen PIL, esquinas o None).
#
# Pasos:
#   1. Orientación EXIF y paso a RGB.
#   2. Detección del folio: bordes, líneas rectas o color del papel (en cascada) y ajuste fino de las esquinas.
#   3. Rectificación: la perspectiva se corrige y se recorta lo que no es papel.
#   4. Tamaño: lados múltiplos de 28 y píxeles entre MIN_PIXELES y MAX_PIXELES, como espera el modelo.
#   5. Realce del texto: iluminación plana, gamma, enfoque y tinte del papel neutro.

# =====================================================================
# LIBRERÍAS
# =====================================================================
import math
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps


# =====================================================================
# CONSTANTES
# =====================================================================
# Fracción del folio que se recorta hacia dentro para no dejar franjas de fondo:
# rectificar() acerca las esquinas al centro un (1 - 2 · RECORTE_INTERIOR), así cada lado entra ~0,2 %
RECORTE_INTERIOR = 0.002

# Deben coincidir con el "size" del AutoProcessor del script de inferencia
# 28 = parche de 14 px de Qwen2.5-VL por fusión 2x2: el modelo solo admite lados múltiplos de 28
FACTOR = 28

# 256 y 1600 son el mínimo y el máximo de "tokens" visuales; cada token cubre 28x28 píxeles
MIN_PIXELES = 256 * 28 * 28
MAX_PIXELES = 1600 * 28 * 28  # usa el mismo valor en "longest_edge"

# Lado mayor de las copias reducidas sobre las que se detecta: 800 px bastan para localizar el folio y aceleran mucho
LADO_REDUCIDO = 800

# Copia algo mayor para los métodos que miden el color del papel y los ajustes finos de las esquinas
LADO_REDUCIDO_FINO = 1000

# Puntos que se miden a lo largo de cada lado del cuadrilátero
PUNTOS_POR_LADO = 150

# Nota (de evaluar_folio) a partir de la cual se da el folio por bueno y se dejan de probar métodos
NOTA_DE_FOLIO_SEGURO = .85

# El método por color solo se prueba si los otros dos no han dado un folio con al menos esta nota: es el que
# menos veces gana y solo hace falta cuando bordes y líneas fallan o dudan
NOTA_PARA_NO_PROBAR_COLOR = .60

# Constantes de puntuación de cuadriláteros candidatos: se premia que coincidan con bordes reales y que sean rectos.
# Una hoja fotografiada tiene los lados opuestos casi paralelos; por encima de estos grados de diferencia entre lados opuestos (cuña) la nota se penaliza un 2 % por grado, hasta un 30 %, para preferir cuadriláteros rectos
GRADOS_DE_CUNA_SIN_PENALIZAR = 4.0
PENALIZACION_POR_GRADO_DE_CUNA = .02
PENALIZACION_MAXIMA_POR_CUNA = .30

# La luminosidad pesa la mitad que el color (a, b) al medir la distancia al color del papel: una sombra sobre el papel no debe contar como fondo
PESO_LAB = np.array([.5, 1.0, 1.0], np.float32)


# =====================================================================
# UTILIDADES
# Funciones pequeñas que usan casi todas las demás.
# =====================================================================
def ordenar_esquinas(puntos):
    # Recibe 4 puntos y los devuelve en sentido horario, empezando por la esquina superior izquierda.
    
    # 1. Se ordenan por ángulo alrededor del centro (sentido horario en coordenadas de imagen, donde y crece hacia abajo)
    puntos = np.asarray(puntos, np.float32).reshape(4, 2)
    centro = puntos.mean(axis=0)
    angulos = np.arctan2(puntos[:, 1] - centro[1], puntos[:, 0] - centro[0])
    puntos = puntos[np.argsort(angulos)]

    # 2. Se rota la lista para que empiece por la esquina superior izquierda, que es la de menor x + y
    indice_superior_izquierda = int(np.argmin(puntos.sum(axis=1)))
    
    return np.roll(puntos, -indice_superior_izquierda, axis=0)


def cortar_rectas(rectas, umbral=1e-3):
    # Recibe 4 rectas (punto, dirección) y devuelve las 4 esquinas donde se cortan (None si hay dos paralelas).
    
    esquinas = []
    hay_rectas_paralelas = False
    for i in range(4):
        
        # La esquina i es el corte de la recta anterior con la actual: punto1 + t·dir1 = punto2 + s·dir2
        punto_anterior, direccion_anterior = rectas[i - 1]
        punto_actual, direccion_actual = rectas[i]
        sistema = np.column_stack([direccion_anterior, -direccion_actual])
        # determinante casi 0 = rectas paralelas, no hay esquina
        if abs(np.linalg.det(sistema)) < umbral:
            hay_rectas_paralelas = True
            break
        t = np.linalg.solve(sistema, punto_actual - punto_anterior)[0]
        esquinas.append(punto_anterior + t * direccion_anterior)

    resultado = None
    if not hay_rectas_paralelas:
        resultado = np.float32(esquinas)
    
    return resultado


def reducir(array, lado):
    # Recibe una imagen y devuelve (copia con el lado mayor igual a `lado`, factor de escala).
    
    # Las detecciones se hacen sobre una copia reducida (más rápida y sin ruido fino); las esquinas se devuelven a la foto original dividiendo entre `escala`
    escala = lado / max(array.shape[:2])
    # INTER_AREA promedia píxeles al reducir y evita el aliasing
    reducida = cv2.resize(array, None, fx=escala, fy=escala, interpolation=cv2.INTER_AREA)
    
    return reducida, escala


def mascara_del_poligono(esquinas, alto, ancho):
    # Recibe las esquinas de un polígono convexo y el tamaño de la imagen, y devuelve la máscara (255 dentro, 0 fuera).
    mascara = np.zeros((alto, ancho), np.uint8)
    cv2.fillConvexPoly(mascara, esquinas.astype(np.int32), 255)
   
    return mascara


def nucleo_del_cuadrilatero(esquinas, centro, alto, ancho):
    # Recibe un cuadrilátero y su centro, y devuelve la máscara booleana del cuadrilátero encogido al 80 % (seguro papel).
    
    # El núcleo es lo que seguro es papel: sin bordes ni fondo
    esquinas_encogidas = centro + (esquinas - centro) * .8
    
    return mascara_del_poligono(esquinas_encogidas, alto, ancho) > 0


def normal_del_lado(inicio, fin, centro, hacia_dentro):
    # Recibe los extremos de un lado y el centro del cuadrilátero, y devuelve la normal unitaria del lado (hacia dentro o hacia fuera).
   
    direccion = (fin - inicio) / np.linalg.norm(fin - inicio)
    normal = np.array([direccion[1], -direccion[0]])
    producto_hacia_centro = np.dot(normal, centro - (inicio + fin) / 2)
    
    # hacia dentro: la normal apunta al centro; hacia fuera: apunta al lado contrario
    if hacia_dentro:
        debe_invertirse = producto_hacia_centro < 0
    else:
        debe_invertirse = producto_hacia_centro > 0
    if debe_invertirse:
        normal = -normal
   
    return normal


def puntos_del_lado(inicio, fin, desde, hasta, cantidad):
    # Recibe los extremos de un lado y devuelve `cantidad` puntos repartidos entre las posiciones `desde` y `hasta` (0 a 1).
    posiciones = np.linspace(desde, hasta, cantidad)[:, None]
    
    return inicio + posiciones * (fin - inicio)


def lado_mas_largo(esquinas):
    # Recibe un cuadrilátero y devuelve la longitud de su lado mayor.
    mayor = 0.0
    for i in range(4):
        largo = np.linalg.norm(esquinas[(i + 1) % 4] - esquinas[i])
        if largo > mayor:
            mayor = largo
   
    return mayor


def distancia_a_papel(lab, zona_de_referencia):
    # Recibe la imagen en LAB y una zona que es papel, y devuelve la distancia de cada píxel al color típico de esa zona.
    
    # El color del papel es la mediana de la zona de referencia
    pixeles_de_referencia = lab[zona_de_referencia].reshape(-1, 3)
    color_papel = np.median(pixeles_de_referencia, axis=0)
    
    return np.sqrt((((lab - color_papel) * PESO_LAB) ** 2).sum(axis=2))


def mascara_de_papel(lab, zona_de_referencia, suavizar_con_mediana=True):
    # Recibe la imagen en LAB y una zona que es papel, y devuelve la máscara booleana de los píxeles que parecen papel (la tinta cuenta como papel)."""
    
    distancia = distancia_a_papel(lab, zona_de_referencia)
    # tolerancia: lo que se aleja el propio papel (percentil 95) con un margen de 1,4 y límites 10-28
    tolerancia = float(np.clip(np.percentile(distancia[zona_de_referencia], 95) * 1.4, 10, 28))
    papel = (distancia < tolerancia).astype(np.uint8) * 255
    if suavizar_con_mediana:
        # La mediana elimina píxeles sueltos
        papel = cv2.medianBlur(papel, 5)
    # El cierre rellena la escritura: la tinta cuenta como papel
    papel = cv2.morphologyEx(papel, cv2.MORPH_CLOSE, np.ones((11, 11), np.uint8))
   
    return papel > 0


def mascara_de_trazos(gris):
    # Recibe una imagen en gris y devuelve la máscara booleana de trazos finos y oscuros (escritura).
    
    # El cierre borra los trazos finos; lo que cambia respecto al gris original son los trazos
    sin_trazos = cv2.morphologyEx(gris, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    trazos = (sin_trazos.astype(np.int16) - gris) > 25
    
    return cv2.dilate(trazos.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0


# =====================================================================
# DETECCIÓN DEL FOLIO POR BORDES
# Busca una región clara con 4 bordes: se generan muchas máscaras, se proponen cuadriláteros y se puntúan.
# =====================================================================
def mascaras_por_brillo(array):
    # Recibe una imagen y devuelve una lista de máscaras de "esto podría ser papel" según su brillo (ningún umbral sirve para todas las fotos).
    mascaras = []

    # 1. Luminosidad, saturación y umbral de Otsu
    lab = cv2.cvtColor(array, cv2.COLOR_RGB2LAB)

    # La luminosidad L de LAB se suaviza para que la textura del papel y la escritura no fragmenten las máscaras
    luz = cv2.GaussianBlur(lab[:, :, 0], (5, 5), 0)

    # La saturación separa el papel (casi sin color) de mesas de madera, manos, etc.
    saturacion = cv2.cvtColor(array, cv2.COLOR_RGB2HSV)[:, :, 1]

    # Otsu da el umbral que mejor separa claro y oscuro en ESTA foto; los desplazamientos de abajo cubren los casos enque queda demasiado alto o bajo
    otsu, _ = cv2.threshold(luz, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    # 2. Varias máscaras de zonas claras, con y sin filtro de saturación
    for desplazamiento in (-30, -15, 0, 15, 30, 45):
        clara = (luz > otsu + desplazamiento).astype(np.uint8) * 255
        mascaras.append(clara)
        # La misma máscara pidiendo poco color: descarta fondos claros pero coloreados
        poco_color = (saturacion < 70).astype(np.uint8) * 255
        mascaras.append(clara & poco_color)
    
    return mascaras


def mascara_grabcut(array):
    # Recibe una imagen y devuelve la máscara de primer plano que separa GrabCut usando el color.

    alto, ancho = array.shape[:2]
    etiquetas = np.zeros((alto, ancho), np.uint8)
    
    # Semilla fija: GrabCut usa números aleatorios y así el resultado es reproducible (la semilla es propia de cada hilo, por eso se fija aquí dentro, en el mismo hilo que ejecuta GrabCut)
    cv2.setRNGSeed(0)
    
    # El rectángulo inicial deja un 4 % de margen que GrabCut da por fondo seguro; lo de dentro lo decide por color
    rectangulo = (int(.04 * ancho), int(.04 * alto), int(.92 * ancho), int(.92 * alto))
    cv2.grabCut(cv2.cvtColor(array, cv2.COLOR_RGB2BGR), etiquetas, rectangulo,
                np.zeros((1, 65)), np.zeros((1, 65)), 5, cv2.GC_INIT_WITH_RECT)
    primer_plano = np.isin(etiquetas, (cv2.GC_FGD, cv2.GC_PR_FGD))
    
    return primer_plano.astype(np.uint8) * 255


def contorno_denso_de(contorno):
    # Recibe un contorno y devuelve sus puntos con uno por píxel de recorrido (interpolados entre vértices).
  
    tramos = []
    vertices = contorno.reshape(-1, 2).astype(np.float32)
    for inicio, fin in zip(vertices, np.roll(vertices, -1, axis=0)):
        # n puntos interpolados entre cada par de vértices (uno por píxel de recorrido)
        cantidad = max(1, int(np.linalg.norm(fin - inicio)))
        tramos.append(inicio + (fin - inicio) * (np.arange(cantidad) / cantidad)[:, None])
    
    return np.float32(np.concatenate(tramos))


def ajustar_lados(cuadrilatero, contorno_denso):
    # Recibe un cuadrilátero y el contorno denso del que sale, y devuelve el cuadrilátero con cada lado ajustado a una recta.
    
    # 1. Recta robusta por los puntos del contorno cercanos a cada lado
    rectas = []
    faltan_puntos = False
    for i in range(4):
        inicio, fin = cuadrilatero[i], cuadrilatero[(i + 1) % 4]
        largo = np.linalg.norm(fin - inicio)
        
        # direccion = dirección del lado; posicion = posición de cada punto proyectada sobre el lado (0 a 1);
        # distancia = distancia perpendicular de cada punto al lado
        direccion = (fin - inicio) / largo
        posicion = (contorno_denso - inicio) @ direccion / largo
        distancia = np.abs((contorno_denso - inicio) @ np.array([-direccion[1], direccion[0]]))
        
        # Solo cuentan los puntos del 8 al 92 % del lado (las esquinas redondeadas engañan) y a menos del 3 % de su longitud
        es_cercano = (posicion > .08) & (posicion < .92) & (distancia < .03 * largo)
        puntos_cercanos = contorno_denso[es_cercano]
        
        # Demasiados pocos puntos para ajustar una recta: se deja el cuadrilátero como estaba
        if len(puntos_cercanos) < 20:
            faltan_puntos = True
            break
        # DIST_HUBER pondera menos los puntos lejanos: una mancha o un dedo en el borde no tuerce la recta
        vx, vy, x, y = cv2.fitLine(puntos_cercanos, cv2.DIST_HUBER, 0, .01, .01).ravel()
        rectas.append((np.array([x, y]), np.array([vx, vy])))

    # 2. Las nuevas esquinas son los cortes de rectas contiguas
    resultado = cuadrilatero
    if not faltan_puntos:
        nuevas = cortar_rectas(rectas)
        if nuevas is not None:
            # Si una esquina se mueve más del 8 % del tamaño del cuadrilátero, el ajuste se considera erróneo
            tamano = max(np.ptp(cuadrilatero[:, 0]), np.ptp(cuadrilatero[:, 1]))
            movimiento_maximo = np.abs(nuevas - cuadrilatero).max()
            movimiento_razonable = movimiento_maximo <= .08 * tamano
            if movimiento_razonable:
                resultado = nuevas
    
    return resultado


def lado_en_limite_de_foto(inicio, fin, ancho, alto):
    # Recibe los extremos de un lado y el tamaño de la foto, y devuelve True si el lado está pegado al límite de la foto.
    
    # Un lado está en el límite si sus dos extremos quedan a menos de 4 px del mismo borde de la foto
    esta_en_limite = False
    for eje, valor_del_borde in ((0, 0), (0, ancho - 1), (1, 0), (1, alto - 1)):
        inicio_cerca_del_borde = abs(inicio[eje] - valor_del_borde) < 4
        fin_cerca_del_borde = abs(fin[eje] - valor_del_borde) < 4
        if inicio_cerca_del_borde and fin_cerca_del_borde:
            esta_en_limite = True
    
    return esta_en_limite


def cuadrilatero_por_lados(casco, ancho, alto):
    # Recibe el casco convexo y el tamaño de la foto, y devuelve el cuadrilátero formado por sus 4 lados reales más largos (o None).
   
    resultado = None

    # 1. Polígono simplificado del casco: tolerancia del 0,8 % del perímetro, así quedan pocos vértices (uno por esquina o curva)
    poligono = cv2.approxPolyDP(casco, .008 * cv2.arcLength(casco, True), True)
    poligono = poligono.reshape(-1, 2).astype(np.float64)

    # 2. Lados que no están pegados al límite de la foto (los cortes de la cámara no cuentan)
    inicios, vectores, largos = [], [], []
    for i in range(len(poligono)):
        inicio, fin = poligono[i], poligono[(i + 1) % len(poligono)]
        if not lado_en_limite_de_foto(inicio, fin, ancho, alto):
            inicios.append(inicio)
            vectores.append(fin - inicio)
            largos.append(np.linalg.norm(fin - inicio))

    if len(largos) >= 4:
        # 3. Los 4 más largos, en el orden en que recorren el contorno
        mas_largos = np.argsort(-np.array(largos), kind='stable')[:4]
        elegidos = sorted(mas_largos.tolist())

        # 4. Esquinas donde se cortan lados contiguos
        esquinas = []
        hay_lados_paralelos = False
        for k in range(4):
            anterior, actual = elegidos[k - 1], elegidos[k]
            sistema = np.column_stack([vectores[anterior], -vectores[actual]])
            # det = |d1|·|d2|·sen(ángulo): por debajo de 0,25 el ángulo entre lados es menor de ~14,5°
            seno_minimo = .25 * np.linalg.norm(vectores[anterior]) * np.linalg.norm(vectores[actual])
            if abs(np.linalg.det(sistema)) < seno_minimo:
                hay_lados_paralelos = True  # lados casi paralelos: no forman esquina
                break
            t = np.linalg.solve(sistema, inicios[actual] - inicios[anterior])[0]
            esquinas.append(inicios[anterior] + t * vectores[anterior])

        # 5. El resultado tiene que ser razonable: se admite que el folio sobresalga hasta un 15 % de la foto
        # (esquinas cortadas por la cámara), pero no más, y tiene que ser convexo
        if not hay_lados_paralelos:
            cuadrilatero = np.float32(esquinas)
            limite = np.float32([ancho, alto])
            se_sale_demasiado = (cuadrilatero < -.15 * limite).any() or (cuadrilatero > 1.15 * limite).any()
            es_convexo = cv2.isContourConvex(cuadrilatero)
            if not se_sale_demasiado and es_convexo:
                resultado = cuadrilatero
    
    return resultado


def apoyo_de_un_lado(inicio, fin, bordes):
    # Recibe los extremos de un lado y el mapa de bordes, y devuelve (fracción del lado que coincide con un borde, si está pegado al límite de la foto).
    
    alto, ancho = bordes.shape
    # 150 puntos por lado, sin el 3 % de cada extremo: en las esquinas suelen cruzarse bordes de otros lados
    puntos = puntos_del_lado(inicio, fin, .03, .97, PUNTOS_POR_LADO)
    xs, ys = puntos[:, 0], puntos[:, 1]
    en_limite = (xs < 4) | (xs > ancho - 5) | (ys < 4) | (ys > alto - 5)
    columnas = np.clip(xs.astype(int), 0, ancho - 1)
    filas = np.clip(ys.astype(int), 0, alto - 1)

    # Los tramos pegados al límite de la foto no se pueden comprobar
    comprobables = ~en_limite
    apoyo = 0.0
    if comprobables.any():
        apoyo = float((bordes[filas, columnas][comprobables] > 0).mean())
    
    # El lado se marca como "no juzgable" si más del 60 % está pegado al límite de la foto
    esta_en_limite = bool(en_limite.mean() > .6)
  
    return apoyo, esta_en_limite


def apoyo_en_bordes(cuadrilatero, bordes):
    # Recibe un cuadrilátero y el mapa de bordes, y devuelve por lado (fracción que coincide con un borde, si está pegado al límite de la foto).
    
    resultado = []
    for i in range(4):
        resultado.append(apoyo_de_un_lado(cuadrilatero[i], cuadrilatero[(i + 1) % 4], bordes))
    
    return resultado


def recolocar_lado_debil(cuadrilatero, bordes):
    # Recibe un cuadrilátero y el mapa de bordes, y devuelve el cuadrilátero con el lado peor apoyado movido a un borde real.
    
    resultado = cuadrilatero

    # 1. Lado interior (no pegado al límite de la foto) con menos apoyo
    lados = apoyo_en_bordes(cuadrilatero, bordes)
    interiores = []
    for i in range(4):
        apoyo, esta_en_limite = lados[i]
        if not esta_en_limite:
            interiores.append((apoyo, i))

    if len(interiores) > 0:
        apoyo_del_peor, i = min(interiores)
        # Con un apoyo del 55 % o más el lado es aceptable y no se toca
        if apoyo_del_peor < .55:
            # 2. Se mueven sus dos extremos a lo largo de los lados vecinos
            j = (i + 1) % 4
            direccion_i = cuadrilatero[i] - cuadrilatero[(i - 1) % 4]  # dirección hacia fuera desde el extremo i
            direccion_j = cuadrilatero[j] - cuadrilatero[(j + 1) % 4]
            # Desplazamientos que se prueban en cada extremo, como fracción del lado vecino: de -5 % (hacia dentro) a
            # +20 % (hacia fuera); fuera es más seguro porque no corta texto
            pasos = np.linspace(-.05, .2, 51)
            mejor_puntuacion = 0.0
            for paso_i in pasos:
                for paso_j in pasos:
                    nuevo = cuadrilatero.copy()
                    nuevo[i] = cuadrilatero[i] + paso_i * direccion_i
                    nuevo[j] = cuadrilatero[j] + paso_j * direccion_j
                    
                    # Solo cambia el lado i, así que no hace falta medir los otros tres
                    apoyo_nuevo = apoyo_de_un_lado(nuevo[i], nuevo[j], bordes)[0]
                    
                    # A igualdad de apoyo se premia un poco mover hacia fuera (pasos positivos)
                    puntuacion = apoyo_nuevo + .15 * (paso_i + paso_j)
                   
                    # Solo se acepta si el lado queda bien apoyado (>= 60 %) y mejora claramente (+30 puntos)
                    queda_bien_apoyado = apoyo_nuevo >= .6
                    mejora_claramente = apoyo_nuevo > apoyo_del_peor + .3
                    
                    if queda_bien_apoyado and mejora_claramente and puntuacion > mejor_puntuacion:
                        resultado, mejor_puntuacion = nuevo, puntuacion
    
    return resultado


def puntuar(cuadrilatero, contorno, bordes, relajado=False):
    # Recibe un cuadrilátero candidato y devuelve su puntuación de 0 a 1 (0 = descartado).
    alto, ancho = bordes.shape
    puntuacion = 0.0

    # 1. Área visible, la que cae dentro de la foto: un folio ocupa buena parte de la foto pero no toda, y fuera del 25-95 % casi seguro es un falso positivo
    relleno = mascara_del_poligono(cuadrilatero, alto, ancho)
    fraccion_de_area = (relleno > 0).sum() / (alto * ancho)
    area_razonable = .25 < fraccion_de_area < .95

    if area_razonable:
        
        # 2. Parecido entre la región de papel y el cuadrilátero: IoU = intersección / unión, vale 1 si el
        # cuadrilátero coincide exactamente con la región de papel
        region = np.zeros_like(relleno)
        cv2.drawContours(region, [contorno], -1, 255, -1)
        iou = ((relleno & region) > 0).sum() / ((relleno | region) > 0).sum()

        # 3. Apoyo de los lados en bordes reales (solo los lados que no están pegados al límite de la foto)
        apoyos_interiores = []
        for apoyo, esta_en_limite in apoyo_en_bordes(cuadrilatero, bordes):
            if not esta_en_limite:
                apoyos_interiores.append(apoyo)
        apoyos_interiores.sort()
        cantidad = len(apoyos_interiores)

        if relajado:
            # Folio parcial: dos lados coinciden con el marco de la foto (página cortada por la cámara)
            hay_lados_suficientes = cantidad >= 2
            es_parecido = iou >= .93
            if hay_lados_suficientes and es_parecido and min(apoyos_interiores) >= .6:
                puntuacion = float(iou ** 3 * np.mean(apoyos_interiores) * (.7 + .3 * fraccion_de_area)) * .8
        else:
            # Modo estricto: tres lados comprobables y un IoU alto
            hay_lados_suficientes = cantidad >= 3
            es_parecido = iou >= .90
            if hay_lados_suficientes and es_parecido:
               
                # Se tolera 1 lado débil (sombra, poco contraste) si el resto coincide muy bien con bordes reales
                segundo_lado_debil = apoyos_interiores[1] < .55
                un_lado_debil_y_resto_flojo = apoyos_interiores[0] < .55 and np.mean(apoyos_interiores[1:]) < .85
                if not segundo_lado_debil and not un_lado_debil_y_resto_flojo:
                    # IoU al cubo castiga mucho las diferencias de forma; a igualdad de ajuste se prefiere el cuadrilátero grande
                    puntuacion = float(iou ** 3 * np.mean(apoyos_interiores) * (.7 + .3 * fraccion_de_area))
   
    return puntuacion


def contornos_de_mascara(mascara, tamano_apertura):
    # Recibe una máscara y devuelve sus 3 contornos exteriores más grandes, después de limpiarla con una apertura y un cierre.

    # La apertura rompe uniones finas con otros objetos y el cierre tapa agujeros pequeños
    limpia = cv2.morphologyEx(mascara, cv2.MORPH_OPEN, np.ones((tamano_apertura, tamano_apertura), np.uint8))
    limpia = cv2.morphologyEx(limpia, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    contornos, _ = cv2.findContours(limpia, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    
    return sorted(contornos, key=cv2.contourArea, reverse=True)[:3]


def candidatos_de_contorno(contorno, ancho, alto):
    # Recibe un contorno y el tamaño de la imagen, y devuelve una lista de cuadriláteros que podrían ser el folio.

    casco = cv2.convexHull(contorno)
    perimetro = cv2.arcLength(casco, True)
    candidatos = []
    
    # El contorno denso es el mismo para todas las aproximaciones: se calcula una sola vez
    contorno_denso = contorno_denso_de(contorno)

    # Aproximaciones del casco con varias tolerancias de simplificación: la buena depende de lo redondeadas que estén las esquinas
    for factor in (.01, .02, .03, .045, .06):
        aproximado = cv2.approxPolyDP(casco, factor * perimetro, True)
        if len(aproximado) == 4:
            candidatos.append(ajustar_lados(ordenar_esquinas(aproximado), contorno_denso))

    # Cuadrilátero formado por los 4 lados reales más largos del casco
    por_lados = cuadrilatero_por_lados(casco, ancho, alto)
    if por_lados is not None:
        candidatos.append(ordenar_esquinas(por_lados))
    
    return candidatos


def mejor_cuadrilatero_de_mascaras(mascaras, relajado, bordes, mejor, mejor_puntuacion):
    # Recibe máscaras, el modo de puntuación y el mejor candidato hasta ahora, y devuelve (mejor candidato, su puntuación) tras probar esas máscaras."""
    
    alto, ancho = bordes.shape
    for mascara in mascaras:
        for tamano_apertura in (5, 13):
            for contorno in contornos_de_mascara(mascara, tamano_apertura):
                # un folio ocupa al menos el 25 % de la foto
                es_demasiado_pequeno = cv2.contourArea(contorno) < .25 * alto * ancho
                if es_demasiado_pequeno:
                    continue

                # candidatos de este contorno: nos quedamos con el mejor puntuado
                for candidato in candidatos_de_contorno(contorno, ancho, alto):
                    puntuacion = puntuar(candidato, contorno, bordes, relajado)
                    if puntuacion > mejor_puntuacion:
                        mejor, mejor_puntuacion = candidato, puntuacion
    
    return mejor, mejor_puntuacion


def detectar_por_bordes(array):
    # Recibe una imagen (array RGB) y devuelve las esquinas del folio buscando una región clara con 4 bordes (None si no hay)."""
    
    # 1. Imagen reducida y mapa de bordes
    reducida, escala = reducir(array, LADO_REDUCIDO)
    alto, ancho = reducida.shape[:2]
    gris = cv2.GaussianBlur(cv2.cvtColor(reducida, cv2.COLOR_RGB2GRAY), (5, 5), 0)
    
    # Canny con umbrales bajos (20-60) capta también bordes de papel blanco; la dilatación 7x7 tolera pequeñas
    # desviaciones al comprobar si un lado cae sobre un borde
    bordes = cv2.dilate(cv2.Canny(gris, 20, 60), np.ones((7, 7), np.uint8))

    # 2. GrabCut es con diferencia lo más lento: se lanza en otro hilo (OpenCV libera el hilo principal mientras
    # trabaja) y mientras tanto se prueban las máscaras por brillo; la máscara de GrabCut se prueba la última, igual
    # que si todo fuera en orden, así que el resultado es el mismo
    with ThreadPoolExecutor(max_workers=1) as hilo:
        espera_de_grabcut = hilo.submit(mascara_grabcut, reducida)
        mascaras = mascaras_por_brillo(reducida)

        # 3. Primero se exige folio completo y, si no hay, folio parcial
        mejor, mejor_puntuacion = mejor_cuadrilatero_de_mascaras(mascaras, False, bordes, None, 0.0)
        mascaras.append(espera_de_grabcut.result())
    
    mejor, mejor_puntuacion = mejor_cuadrilatero_de_mascaras(mascaras[-1:], False, bordes, mejor, mejor_puntuacion)

    # Si el modo estricto ya dio un resultado fiable (nota >= 0,45) no se prueba el relajado
    resultado_fiable = mejor is not None and mejor_puntuacion >= .45
    if not resultado_fiable:
        mejor, mejor_puntuacion = mejor_cuadrilatero_de_mascaras(mascaras, True, bordes, mejor, mejor_puntuacion)

    # 4. Si es fiable, se recoloca el lado más débil y se devuelve a tamaño original; por debajo de 0,45 es
    # preferible no detectar nada (y probar el siguiente método) que recortar mal
    resultado = None
    if mejor is not None and mejor_puntuacion >= .45:
        mejor = recolocar_lado_debil(mejor, bordes)
        resultado = mejor / escala
    
    return resultado


# =====================================================================
# DETECCIÓN DEL FOLIO POR COLOR
# Busca los píxeles con el color del papel (el del centro de la foto) y prueba cuadriláteros sobre su contorno.
# =====================================================================
def tolerancias_y_umbrales_de_color(distancia, luz, zona_central):
    # Recibe la distancia de color, la luminosidad y la zona central, y devuelve (tolerancias de color, umbrales de luz) que se van a probar.
    
    percentil_90_distancia = float(np.percentile(distancia[zona_central], 90))
    percentil_10_luz = float(np.percentile(luz[zona_central], 10))
    
    # Tolerancias adaptadas a la foto (p90 de la distancia del centro, con mínimo y máximo) más valores fijos de respaldo
    tolerancias = sorted({float(np.clip(max(4, percentil_90_distancia + 2), 4, 14)),
                          float(np.clip(max(5, percentil_90_distancia + 4), 5, 14)),
                          float(np.clip(max(7, percentil_90_distancia + 6), 7, 15)), 10.0, 13.0})
    
    # Umbrales de luminosidad: algo por debajo del p10 del centro (la zona más oscura del papel) más valores fijos
    umbrales = sorted({int(np.clip(percentil_10_luz - 55, 65, 190)),
                       int(np.clip(percentil_10_luz - 35, 75, 205)), 100, 120, 140})
    return tolerancias, umbrales


def cuadrilatero_posible_como_folio(cuadrilatero, alto, ancho):
    # Recibe un cuadrilátero y el tamaño de la imagen, y devuelve True si por forma y posición podría ser un folio.
    
    # 1. Convexo y casi dentro de la foto
    es_convexo = cv2.isContourConvex(cuadrilatero.astype(np.int32))
    se_sale_de_la_foto = (cuadrilatero[:, 0].min() < -2 or cuadrilatero[:, 1].min() < -2
                          or cuadrilatero[:, 0].max() > ancho + 1 or cuadrilatero[:, 1].max() > alto + 1)
    es_posible = es_convexo and not se_sale_de_la_foto

    # 2. Una esquina está en el marco si queda a menos del 1,5 % del borde de la foto; con 3 o más es la silueta de la
    # foto entera, no un folio
    if es_posible:
        margen_x, margen_y = ancho * .015, alto * .015
        esquinas_en_marco = 0
        for x, y in cuadrilatero:
            cerca_en_x = x <= margen_x or x >= ancho - 1 - margen_x
            cerca_en_y = y <= margen_y or y >= alto - 1 - margen_y
            if cerca_en_x or cerca_en_y:
                esquinas_en_marco += 1
        es_posible = esquinas_en_marco < 3

    # 3. Lado mínimo y proporción razonables para un folio
    if es_posible:
        largos = []
        for i in range(4):
            largos.append(np.linalg.norm(cuadrilatero[(i + 1) % 4] - cuadrilatero[i]))
        lado_corto, lado_largo = min(largos), max(largos)
        lado_corto_suficiente = lado_corto >= .10 * min(alto, ancho)
        proporcion_razonable = lado_largo / max(lado_corto, 1) <= 5.5
        es_posible = lado_corto_suficiente and proporcion_razonable
  
    return es_posible


def puntuar_por_color(cuadrilatero, contorno, mascara, bordes):
    # Recibe un cuadrilátero, su contorno, la máscara de papel y el mapa de bordes, y devuelve su puntuación (0 = descartado).
    
    alto, ancho = mascara.shape
    puntuacion = 0.0

    # Parecido con el contorno (IoU), densidad de papel dentro del cuadrilátero y apoyo en bordes
    relleno_cuadrilatero = mascara_del_poligono(cuadrilatero, alto, ancho)
    relleno_contorno = np.zeros_like(relleno_cuadrilatero)
    cv2.drawContours(relleno_contorno, [contorno], -1, 255, -1)
    interseccion = np.count_nonzero((relleno_cuadrilatero > 0) & (relleno_contorno > 0))
    union = np.count_nonzero((relleno_cuadrilatero > 0) | (relleno_contorno > 0))
    iou = interseccion / max(union, 1)
    densidad = float(np.mean(mascara[relleno_cuadrilatero > 0] > 0))
    apoyos_comprobables = []
    for apoyo, esta_en_limite in apoyo_en_bordes(cuadrilatero, bordes):
        if not esta_en_limite:
            apoyos_comprobables.append(apoyo)

    # el apoyo exigido es bajo (12 %): el papel ya está localizado por color y los bordes solo lo confirman
    hay_lados_suficientes = len(apoyos_comprobables) >= 2
    if hay_lados_suficientes:
        apoyo_medio = float(np.mean(apoyos_comprobables))
        if apoyo_medio >= .12 and iou >= .72:
            puntuacion = float(.35 * iou + .35 * densidad + .30 * apoyo_medio)
    return puntuacion


def detectar_por_color(array):
    # Recibe una imagen (array RGB) y devuelve las esquinas del folio buscando el color del papel (None si no hay).
    
    # 1. Color del papel: mediana de a/b en el centro de la foto, que casi siempre es papel
    reducida, escala = reducir(array, LADO_REDUCIDO_FINO)
    alto, ancho = reducida.shape[:2]
    luz, canal_a, canal_b = cv2.split(cv2.cvtColor(reducida, cv2.COLOR_RGB2LAB))
    
    # Rectángulo central: del 25 al 75 % en cada eje
    zona_central = (slice(int(.25 * alto), int(.75 * alto)), slice(int(.25 * ancho), int(.75 * ancho)))
    referencia_a = float(np.median(canal_a[zona_central]))
    referencia_b = float(np.median(canal_b[zona_central]))
    
    # Distancia de color ignorando la luminosidad: las sombras cambian L pero casi no a ni b
    distancia = np.hypot(canal_a.astype(np.float32) - referencia_a, canal_b.astype(np.float32) - referencia_b)

    # 2. Tolerancias de color y umbrales de luz que se van a probar
    tolerancias, umbrales = tolerancias_y_umbrales_de_color(distancia, luz, zona_central)

    # 3. Mapa de bordes
    gris = cv2.cvtColor(reducida, cv2.COLOR_RGB2GRAY)
    bordes = cv2.dilate(cv2.Canny(cv2.GaussianBlur(gris, (5, 5), 0), 25, 85), np.ones((3, 3), np.uint8))

    # 4. Para cada combinación se busca el papel y se prueban cuadriláteros sobre su contorno
    # núcleo del cierre proporcional a la foto (0,8 % del lado menor) y siempre impar
    tamano_cierre = max(3, int(min(alto, ancho) * .008) | 1)
    mejor, mejor_puntuacion = None, 0.0
    for tolerancia in tolerancias:
        for umbral_luz in umbrales:
            mascara = np.uint8((luz > umbral_luz) & (distancia < tolerancia)) * 255
            mascara = cv2.morphologyEx(mascara, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
            mascara = cv2.morphologyEx(mascara, cv2.MORPH_CLOSE, np.ones((tamano_cierre, tamano_cierre), np.uint8))
            contornos, _ = cv2.findContours(mascara, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for contorno in sorted(contornos, key=cv2.contourArea, reverse=True)[:6]:
                
                # El papel ocupa entre el 18 y el 98 % de la foto
                fraccion_de_foto = cv2.contourArea(contorno) / (alto * ancho)
                if not .18 <= fraccion_de_foto <= .98:
                    continue
                perimetro = cv2.arcLength(contorno, True)
                # Tolerancias de simplificación desde muy finas a más gruesas hasta que salgan 4 vértices
                for epsilon in (.003, .005, .008, .01, .015, .02, .025, .03):
                    aproximado = cv2.approxPolyDP(contorno, epsilon * perimetro, True)
                    if len(aproximado) != 4:
                        continue
                    cuadrilatero = ordenar_esquinas(aproximado.reshape(4, 2))

                    # 5. Se descartan los que no pueden ser un folio y se puntúa el resto
                    if cuadrilatero_posible_como_folio(cuadrilatero, alto, ancho):
                        puntuacion = puntuar_por_color(cuadrilatero, contorno, mascara, bordes)
                        if puntuacion > mejor_puntuacion:
                            mejor, mejor_puntuacion = cuadrilatero.copy(), puntuacion

    # Solo se acepta con una nota de 0,60 o más
    resultado = None
    if mejor is not None and mejor_puntuacion >= .60:
        resultado = (mejor / escala).astype(np.float32)
    
    return resultado


# =====================================================================
# DETECCIÓN DEL FOLIO POR LÍNEAS RECTAS
# Sirve cuando el folio apenas se distingue del fondo por brillo o color (papel blanco sobre otros papeles).
# =====================================================================
def recta_repetida(puntos, elegidas):
    # Recibe cinco puntos de una recta y las rectas ya elegidas, y devuelve True si alguna elegida pasa a menos de 8 px de los cinco.
    
    es_repetida = False
    for rho, theta in elegidas:
        normal = np.array([np.cos(theta), np.sin(theta)])
        todos_cerca = True
        for punto in puntos:
            if abs(punto @ normal - rho) >= 8:
                todos_cerca = False
        if todos_cerca:
            es_repetida = True
    
    return es_repetida


def lineas_hough(bordes, alto, ancho):
    # Recibe un mapa de bordes y devuelve las rectas largas como (rho, theta), sin repetir las casi iguales.

    # Resolución de 1 px y medio grado; cada recta necesita votos de al menos el 22 % del lado menor, así que solo salen rectas largas
    rectas = cv2.HoughLines(bordes, 1, np.pi / 360, int(.22 * min(alto, ancho)))
    elegidas = []
    if rectas is not None:
        diagonal = np.hypot(alto, ancho)
        for rho, theta in rectas[:, 0, :]:
            normal = np.array([np.cos(theta), np.sin(theta)])
            direccion = np.array([-normal[1], normal[0]])
            # cinco puntos repartidos a lo largo de la recta, para compararla con las ya elegidas
            puntos = []
            for posicion in np.linspace(-.5 * diagonal, .5 * diagonal, 5):
                puntos.append(normal * rho + direccion * posicion)
            if not recta_repetida(puntos, elegidas):
                elegidas.append((float(rho), float(theta)))
            # con 40 rectas hay de sobra y se limita el coste de probar combinaciones
            if len(elegidas) >= 40:
                break
    return elegidas


def apoyo_por_contraste(cuadrilatero, gris_suave, umbral=3.0, distancia=4):
    # Recibe un cuadrilátero y la imagen en gris suavizada, y devuelve por lado (fracción con contraste a ambos lados, si está pegado al límite).
   
    alto, ancho = gris_suave.shape
    resultado = []
    for i in range(4):
        inicio, fin = cuadrilatero[i], cuadrilatero[(i + 1) % 4]
        
        # Mismos 150 puntos que en apoyo_en_bordes
        puntos = puntos_del_lado(inicio, fin, .03, .97, PUNTOS_POR_LADO)
        direccion = (fin - inicio) / np.linalg.norm(fin - inicio)
        normal = np.array([direccion[1], -direccion[0]])
        en_limite = (puntos[:, 0] < 4) | (puntos[:, 0] > ancho - 5) | (puntos[:, 1] < 4) | (puntos[:, 1] > alto - 5)

        # Contraste entre un lado y el otro de la recta (un borde de papel casi blanco da pocos niveles)
        gris_a_un_lado = gris_desplazado(gris_suave, puntos, normal, distancia)
        gris_al_otro = gris_desplazado(gris_suave, puntos, normal, -distancia)
        contraste = np.abs(gris_a_un_lado - gris_al_otro)
        comprobables = ~en_limite
        apoyo = 0.0
        if comprobables.any():
            apoyo = float((contraste[comprobables] >= umbral).mean())
        resultado.append((apoyo, bool(en_limite.mean() > .6)))
    
    return resultado


def gris_desplazado(gris_suave, puntos, normal, desplazamiento):
    # Recibe la imagen en gris, unos puntos y una normal, y devuelve el gris de cada punto desplazado `desplazamiento` px en esa dirección.
    
    alto, ancho = gris_suave.shape
    desplazados = puntos + normal * desplazamiento
    columnas = np.clip(np.round(desplazados[:, 0]).astype(int), 0, ancho - 1)
    filas = np.clip(np.round(desplazados[:, 1]).astype(int), 0, alto - 1)
    
    return gris_suave[filas, columnas]


def posicion_y_en_centro(recta, ancho):
    # Recibe una recta (rho, theta) y el ancho de la foto, y devuelve la y a la que cruza el centro horizontal de la foto.
   
    rho, theta = recta
    return (rho - ancho / 2 * np.cos(theta)) / np.sin(theta)


def posicion_x_en_centro(recta, alto):
    # Recibe una recta (rho, theta) y el alto de la foto, y devuelve la x a la que cruza el centro vertical de la foto.
    
    rho, theta = recta
    return (rho - alto / 2 * np.sin(theta)) / np.cos(theta)


def cortar_rectas_polares(recta1, recta2):
    # Recibe dos rectas (rho, theta) y devuelve el punto donde se cortan (None si son casi paralelas).
   
    sistema = np.array([[np.cos(recta1[1]), np.sin(recta1[1])],
                        [np.cos(recta2[1]), np.sin(recta2[1])]])
    punto = None
    if abs(np.linalg.det(sistema)) >= .25:
        punto = np.linalg.solve(sistema, [recta1[0], recta2[0]])
   
    return punto


def ordenar_rectas_por_posicion(rectas, posiciones):
    # Recibe una lista de rectas y la posición de cada una, y devuelve (rectas, posiciones) ordenadas de menor a mayor posición.
   
    orden = np.argsort(posiciones, kind='stable')
    rectas_ordenadas, posiciones_ordenadas = [], []
    for indice in orden:
        rectas_ordenadas.append(rectas[indice])
        posiciones_ordenadas.append(posiciones[indice])
    
    return rectas_ordenadas, posiciones_ordenadas


def fraccion_de_area_posible(cuadrilatero, alto, ancho):
    # Recibe un cuadrilátero y el tamaño de la imagen, y devuelve la fracción de la foto que ocupa si puede ser un folio (0.0 si no).
    
    tamano = np.float32([ancho, alto])
    
    # 1. Convexo, casi dentro de la foto y con el centro de la foto dentro
    se_sale_de_la_foto = (cuadrilatero < -.15 * tamano).any() or (cuadrilatero > 1.15 * tamano).any()
    es_convexo = cv2.isContourConvex(cuadrilatero)
    es_posible = es_convexo and not se_sale_de_la_foto 
    if es_posible:
        centro_de_la_foto = (ancho / 2, alto / 2)
        es_posible = cv2.pointPolygonTest(cuadrilatero.reshape(-1, 1, 2), centro_de_la_foto, False) >= 0

    # 2. Ni demasiado grande ni demasiado pequeño
    fraccion = 0.0
    if es_posible:
        relleno = mascara_del_poligono(cuadrilatero, alto, ancho)
        fraccion = (relleno > 0).sum() / (alto * ancho)
        es_posible = .25 < fraccion < .95

    # 3. Un folio es más largo que ancho: proporción entre 1,05 y 2,1 (un A4 vale ~1,41)
    if es_posible:
        ancho_folio = (np.linalg.norm(cuadrilatero[1] - cuadrilatero[0])
                       + np.linalg.norm(cuadrilatero[2] - cuadrilatero[3])) / 2
        alto_folio = (np.linalg.norm(cuadrilatero[3] - cuadrilatero[0])
                      + np.linalg.norm(cuadrilatero[2] - cuadrilatero[1])) / 2
        proporcion = max(ancho_folio, alto_folio) / min(ancho_folio, alto_folio)
        es_posible = 1.05 < proporcion < 2.1

    resultado = 0.0
    if es_posible:
        resultado = fraccion
    
    return resultado


def detectar_por_lineas(array):
    # Recibe una imagen (array RGB) y devuelve las esquinas del folio buscando sus 4 bordes rectos (None si no hay).

    # 1. Rectas largas de la imagen reducida
    reducida, escala = reducir(array, LADO_REDUCIDO)
    alto, ancho = reducida.shape[:2]
    gris = cv2.cvtColor(reducida, cv2.COLOR_RGB2GRAY)
    
    # Gris muy suavizado: sirve para medir el contraste entre los dos lados de una recta sin ruido
    gris_suave = cv2.GaussianBlur(gris, (0, 0), 2.0).astype(np.float32)
    
    # Umbrales de Canny muy bajos para captar bordes casi invisibles (papel sobre papel)
    bordes = cv2.Canny(cv2.GaussianBlur(gris, (5, 5), 0), 15, 45)
    rectas = lineas_hough(bordes, alto, ancho)
    
    # Trazos finos y oscuros (escritura): un borde de folio no pasa por encima de ellos
    trazos = mascara_de_trazos(gris)

    # 2. rectas casi horizontales y casi verticales (más los 4 lados de la foto como posibles bordes)
    horizontales, verticales = [], []
    for recta in rectas:
        if abs(np.sin(recta[1])) > .82:
            horizontales.append(recta)
        if abs(np.cos(recta[1])) > .82:
            verticales.append(recta)
    horizontales += [(0., np.pi / 2), (alto - 1., np.pi / 2)]
    verticales += [(0., 0.), (ancho - 1., 0.)]
    # posición de cada recta en el centro de la foto: sirve para ordenarlas y medir separaciones
    ys = []
    for recta in horizontales:
        ys.append(posicion_y_en_centro(recta, ancho))
    xs = []
    for recta in verticales:
        xs.append(posicion_x_en_centro(recta, alto))
    horizontales, ys = ordenar_rectas_por_posicion(horizontales, ys)
    verticales, xs = ordenar_rectas_por_posicion(verticales, xs)

    # 3. se prueba cada pareja de horizontales con cada pareja de verticales
    mejor, mejor_puntuacion = None, 0.0
    for i1 in range(len(horizontales)):
        for i2 in range(i1 + 1, len(horizontales)):
            # las dos horizontales deben estar separadas al menos el 30 % del alto
            if ys[i2] - ys[i1] < .3 * alto:
                continue
            for j1 in range(len(verticales)):
                for j2 in range(j1 + 1, len(verticales)):
                    # y las dos verticales al menos el 30 % del ancho
                    if xs[j2] - xs[j1] < .3 * ancho:
                        continue
                    horizontal1, horizontal2 = horizontales[i1], horizontales[i2]
                    vertical1, vertical2 = verticales[j1], verticales[j2]
                    puntos = [cortar_rectas_polares(horizontal1, vertical1),
                              cortar_rectas_polares(horizontal1, vertical2),
                              cortar_rectas_polares(horizontal2, vertical2),
                              cortar_rectas_polares(horizontal2, vertical1)]
                    hay_rectas_paralelas = False
                    for punto in puntos:
                        if punto is None:
                            hay_rectas_paralelas = True
                    if hay_rectas_paralelas:
                        continue
                    cuadrilatero = np.float32(puntos)

                    # 4. se descartan los cuadriláteros imposibles: fuera de la foto, no convexos, sin el centro,
                    # demasiado grandes o pequeños, o con proporciones que no son de folio
                    fraccion_de_area = fraccion_de_area_posible(cuadrilatero, alto, ancho)
                    if fraccion_de_area == 0.0:
                        continue

                    # 5. puntuación: los lados visibles deben tener contraste real y no llevar escritura pegada;
                    # los lados pegados al marco valen poco
                    maxima_tinta = max(tinta_por_lado(cuadrilatero, trazos))
                    if maxima_tinta > .10:
                        continue
                    lados = apoyo_por_contraste(cuadrilatero, gris_suave)
                    apoyos_interiores = []
                    valores_de_lados = []
                    for apoyo, esta_en_limite in lados:
                        if esta_en_limite:
                            valores_de_lados.append(.3)
                        else:
                            valores_de_lados.append(apoyo)
                            apoyos_interiores.append(apoyo)
                    hay_lados_suficientes = len(apoyos_interiores) >= 3
                    if not hay_lados_suficientes:
                        continue
                    todos_tienen_contraste = min(apoyos_interiores) >= .6 and np.mean(apoyos_interiores) >= .7
                    if not todos_tienen_contraste:
                        continue
                    puntuacion = float(np.mean(valores_de_lados)) + .1 * fraccion_de_area
                    if puntuacion > mejor_puntuacion:
                        mejor, mejor_puntuacion = cuadrilatero, puntuacion

    resultado = None
    if mejor is not None:
        resultado = (mejor / escala).astype(np.float32)
    
    return resultado


# =====================================================================
# AJUSTE FINO DE LAS ESQUINAS
# Tres funciones que corrigen unos píxeles el cuadrilátero que dieron los detectores.
# =====================================================================
def perfil_de_papel(papel, punto_base, normal, desplazamientos):
    # Recibe la máscara de papel, un punto, una normal y unos desplazamientos, y devuelve (perfil de papel, si cada posición cae dentro de la foto).
    
    alto, ancho = papel.shape
    posiciones = punto_base[None, :] + desplazamientos[:, None] * normal[None, :]
    columnas = np.round(posiciones[:, 0]).astype(int)
    filas = np.round(posiciones[:, 1]).astype(int)
    dentro_de_la_foto = (columnas >= 0) & (columnas < ancho) & (filas >= 0) & (filas < alto)
    
    # Fuera de la foto el perfil vale NaN: no se sabe si hay papel
    valores = papel[np.clip(filas, 0, alto - 1), np.clip(columnas, 0, ancho - 1)]
    perfil = np.where(dentro_de_la_foto, valores, np.nan)
   
    return perfil, dentro_de_la_foto


def mejor_transicion(perfil, dentro_de_la_foto, ventana):
    # Recibe un perfil de papel y su validez, y devuelve (posición donde pasa de fondo a papel o None, nota de 0 a 1 de lo clara que es)."""
   
    mejor_posicion, mejor_nota = None, 0.0
    if dentro_de_la_foto.any():
        primera_valida = int(np.argmax(dentro_de_la_foto))
        # se prueban todas las posiciones del perfil; la mejor es donde los 10 px de dentro son papel y los 10 de
        # fuera no
        for posicion in range(primera_valida + 4, len(perfil) - ventana):
            if not dentro_de_la_foto[posicion:posicion + ventana].all():
                continue
            fuera = perfil[max(primera_valida, posicion - ventana):posicion]
            if np.isnan(fuera).any() or len(fuera) < 4:
                continue
            nota = float(perfil[posicion:posicion + ventana].mean() - fuera.mean())
            if nota > mejor_nota:
                mejor_posicion, mejor_nota = posicion, nota

    return mejor_posicion, mejor_nota


def desplazamientos_robustos_del_lado(posiciones, desplazamientos, largo, banda_px):
    # Recibe los puntos del lado con transición clara y su desplazamiento, y devuelve (desplazamiento en el inicio, en el final) de una recta robusta.
    
    desplazamiento_inicio, desplazamiento_fin = 0.0, 0.0
  
    # Hacen falta al menos 18 de los 70 puntos con transición clara
    if len(desplazamientos) >= 18:
        posiciones = np.array(posiciones)
        desplazamientos = np.array(desplazamientos)
        mediana = np.median(desplazamientos)
        desviacion = np.median(np.abs(desplazamientos - mediana))
       
        # Se descartan los atípicos: a más de 2,5 MAD de la mediana (mínimo 3 px)
        es_fiable = np.abs(desplazamientos - mediana) <= max(3.0, 2.5 * desviacion)
        if es_fiable.sum() >= 15:
            # recta s = alfa + beta·t: alfa = desplazamiento en un extremo y beta = giro del lado
            beta, alfa = np.polyfit(posiciones[es_fiable], desplazamientos[es_fiable], 1)
            
            # Solo se aceptan correcciones pequeñas: el lado no puede girar ni moverse más que la banda
            giro_pequeno = abs(beta) <= .06 * largo
            dentro_de_la_banda = abs(alfa) <= banda_px and abs(alfa + beta) <= banda_px
            if giro_pequeno and dentro_de_la_banda:
                desplazamiento_inicio, desplazamiento_fin = alfa, alfa + beta
   
    return desplazamiento_inicio, desplazamiento_fin


def refinar_lados(esquinas, array, banda=.06):
    # Recibe las esquinas y la imagen, y devuelve las esquinas con cada lado colocado sobre el borde real del papel.
    
    # 1. Color del papel dentro del cuadrilátero y mapa de píxeles que lo parecen
    reducida, escala = reducir(array, LADO_REDUCIDO_FINO)
    alto, ancho = reducida.shape[:2]
    lab = cv2.cvtColor(cv2.GaussianBlur(reducida, (5, 5), 0), cv2.COLOR_RGB2LAB).astype(np.float32)
    esquinas_reducidas = np.asarray(esquinas, np.float64) * escala
    centro = esquinas_reducidas.mean(axis=0)
    nucleo = nucleo_del_cuadrilatero(esquinas_reducidas, centro, alto, ancho)

    # Si algo falla se devuelven las esquinas de entrada
    resultado = np.asarray(esquinas_reducidas / escala, np.float32)
    if nucleo.sum() >= 500:
        papel = mascara_de_papel(lab, nucleo)

        # 2. En unos 70 puntos de cada lado se busca la transición fondo -> papel
        # banda = cuánto puede moverse cada lado hacia cada lado de la recta (6 % del tamaño de la foto)
        banda_px = banda * max(alto, ancho)
        desplazamientos = np.arange(-banda_px, banda_px + 1, 1.0)
        posiciones_en_el_lado = np.linspace(.06, .94, 70)
      
        # ventana = píxeles a cada lado de la transición que se comparan
        ventana = 10
        rectas = []
        for i in range(4):
            inicio, fin = esquinas_reducidas[i], esquinas_reducidas[(i + 1) % 4]
            largo = np.linalg.norm(fin - inicio)
            normal = normal_del_lado(inicio, fin, centro, True)
            posiciones_claras, desplazamientos_claros = [], []
            for posicion in posiciones_en_el_lado:
                punto_base = inicio + posicion * (fin - inicio)
                perfil, dentro_de_la_foto = perfil_de_papel(papel, punto_base, normal, desplazamientos)
                indice, nota = mejor_transicion(perfil, dentro_de_la_foto, ventana)
                # Se exige una diferencia media clara (> 0,7 sobre un máximo de 1)
                if indice is not None and nota > .7:
                    posiciones_claras.append(posicion)
                    desplazamientos_claros.append(desplazamientos[indice])

            # 3. Recta robusta por esos puntos (si no hay transición clara, el lado no se toca)
            desplazamiento_inicio, desplazamiento_fin = desplazamientos_robustos_del_lado(posiciones_claras, desplazamientos_claros, largo, banda_px)
            nuevo_inicio = inicio + normal * desplazamiento_inicio
            nuevo_fin = fin + normal * desplazamiento_fin
            rectas.append((nuevo_inicio, nuevo_fin - nuevo_inicio))

        # 4. Nuevas esquinas; se descarta el resultado si cambia demasiado el área
        nuevas = cortar_rectas(rectas, 1e-6)
        if nuevas is not None:
            area_antes = abs(cv2.contourArea(esquinas_reducidas.astype(np.float32)))
            area_despues = abs(cv2.contourArea(nuevas))
            if .7 < area_despues / max(area_antes, 1) < 1.3:
                resultado = nuevas / escala
    
    return resultado


def preparar_zona_del_folio(array, esquinas):
    # Recibe la imagen y las esquinas, y devuelve (gris, saturación, esquinas reducidas, píxeles dentro del folio, escala) de la copia reducida.
    
    reducida, escala = reducir(array, LADO_REDUCIDO)
    gris = cv2.cvtColor(reducida, cv2.COLOR_RGB2GRAY)
    saturacion = cv2.cvtColor(reducida, cv2.COLOR_RGB2HSV)[:, :, 1]
    esquinas_reducidas = np.asarray(esquinas, np.float64) * escala
    alto, ancho = gris.shape
    dentro_del_folio = mascara_del_poligono(esquinas_reducidas, alto, ancho) > 0
  
    return gris, saturacion, esquinas_reducidas, dentro_del_folio, escala


def fraccion_de_franja_no_papel(no_papel, inicio, fin, normal, desplazamiento):
    # Recibe la máscara de no papel y un lado, y devuelve la fracción de la franja justo dentro del lado (desplazada) que no parece papel.
    
    alto, ancho = no_papel.shape
    fracciones = []
    faltan_puntos = False
   
    # Franja de unos px justo dentro del lado
    for grosor in (1, 3, 5):
        puntos = puntos_del_lado(inicio, fin, .1, .9, 100) + normal * (desplazamiento + grosor)
        columnas = np.round(puntos[:, 0]).astype(int)
        filas = np.round(puntos[:, 1]).astype(int)
        dentro_de_la_foto = (columnas >= 0) & (columnas < ancho) & (filas >= 0) & (filas < alto)
        if dentro_de_la_foto.sum() < 30:
            faltan_puntos = True
            break
        fracciones.append(no_papel[filas[dentro_de_la_foto], columnas[dentro_de_la_foto]].mean())
    
    resultado = 0.0
    if not faltan_puntos:
        resultado = float(np.mean(fracciones))
 
    return resultado


def ajustar_borde_interior(esquinas, array, maximo=.08):
    # Recibe las esquinas y la imagen, y devuelve las esquinas con los lados metidos hacia dentro si junto a ellos hay una franja que no es papel.
    
    # 1. Qué píxeles no parecen papel (muy saturados o muy oscuros)
    gris, saturacion, esquinas_reducidas, dentro_del_folio, escala = preparar_zona_del_folio(array, esquinas)
    gris_papel = float(np.median(gris[dentro_del_folio]))
    saturacion_papel = float(np.median(saturacion[dentro_del_folio]))
    # no papel = muy coloreado (mesa, mano, tapete) o mucho más oscuro que el papel (sombra fuerte, fondo oscuro)
    no_papel = (saturacion > max(90, saturacion_papel + 55)) | (gris < .5 * gris_papel)
    centro = esquinas_reducidas.mean(axis=0)
    desplazamiento_maximo = maximo * lado_mas_largo(esquinas_reducidas)

    # 2. Cada lado se mete hacia dentro hasta que la franja vuelve a ser papel
    rectas = []
    for i in range(4):
        inicio, fin = esquinas_reducidas[i], esquinas_reducidas[(i + 1) % 4]
        direccion = (fin - inicio) / np.linalg.norm(fin - inicio)
        normal = normal_del_lado(inicio, fin, centro, True)
        desplazamiento = 0.0
        # solo se actúa si más del 20 % de la franja actual es fondo
        if fraccion_de_franja_no_papel(no_papel, inicio, fin, normal, 0) > .2:
            
            # Se avanza 1 px cada vez hasta que queda menos del 8 % de fondo, con un tope del 8 % del lado mayor
            while (desplazamiento < desplazamiento_maximo
                   and fraccion_de_franja_no_papel(no_papel, inicio, fin, normal, desplazamiento) > .08):
                desplazamiento += 1.0
          
            # +2 px de margen; si se llegó al tope no se mueve (lo normal es un fondo oscuro grande, no una franja)
            if desplazamiento < desplazamiento_maximo:
                desplazamiento += 2
            else:
                desplazamiento = 0.0
        rectas.append((inicio + normal * desplazamiento, direccion))

    # 3. Nuevas esquinas
    nuevas = cortar_rectas(rectas)
    resultado = np.asarray(esquinas_reducidas, np.float32) / escala
    if nuevas is not None:
        resultado = nuevas / escala
   
    return resultado


def fraccion_de_marca(marca, inicio, fin, normal, desplazamiento):
    # Recibe una máscara y un lado, y devuelve la fracción de la línea paralela al lado (desplazada) que cae sobre la máscara.
    
    alto, ancho = marca.shape
    fracciones = []
    faltan_puntos = False
    for grosor in (0, 1, 2):
        puntos = puntos_del_lado(inicio, fin, .06, .94, 120) + normal * (desplazamiento - grosor)
        columnas = np.round(puntos[:, 0]).astype(int)
        filas = np.round(puntos[:, 1]).astype(int)
        dentro_de_la_foto = (columnas >= 0) & (columnas < ancho) & (filas >= 0) & (filas < alto)
        if dentro_de_la_foto.sum() < 30:
            faltan_puntos = True
            break
        fracciones.append(marca[filas[dentro_de_la_foto], columnas[dentro_de_la_foto]].mean())
    resultado = 0.0
    
    if not faltan_puntos:
        resultado = float(max(fracciones))
 
    return resultado


def expandir_por_contenido(esquinas, array, maximo=.05):
    # Recibe las esquinas y la imagen, y devuelve las esquinas con los lados sacados hacia fuera si hay tinta tocando el borde.

    # 1. Qué píxeles son tinta: muy oscuros, más oscuros que su entorno o coloreados
    gris, saturacion, esquinas_reducidas, dentro_del_folio, escala = preparar_zona_del_folio(array, esquinas)
    gris_papel = float(np.median(gris[dentro_del_folio]))
    
    # El cierre borra la escritura fina y deja el gris del papel alrededor; comparar con él detecta trazos más oscuros que su entorno
    gris_sin_trazos = cv2.morphologyEx(gris, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    es_tinta = ((gris < .6 * gris_papel) | ((gris_sin_trazos.astype(np.int16) - gris) > 28) | (saturacion > 110))
    
    # Máscara solo de zonas muy oscuras: distingue el fondo oscuro grande de la tinta fina
    fondo_oscuro = gris < .6 * gris_papel
    centro = esquinas_reducidas.mean(axis=0)
    largo_mayor = lado_mas_largo(esquinas_reducidas)

    # 2. Cada lado con tinta tocándolo se saca hacia fuera hasta que la franja queda libre
    rectas = []
    for i in range(4):
        inicio, fin = esquinas_reducidas[i], esquinas_reducidas[(i + 1) % 4]
        direccion = (fin - inicio) / np.linalg.norm(fin - inicio)
        normal = normal_del_lado(inicio, fin, centro, False)
        
        # paso = 0,4 % del lado mayor; desplazamiento_final = lo que se saca el lado hacia fuera
        paso = max(1.0, .004 * largo_mayor)
        desplazamiento, desplazamiento_final = 0.0, 0.0
        tinta_en_el_lado = fraccion_de_marca(es_tinta, inicio, fin, normal, 0)
       
        # Si justo fuera del lado hay fondo oscuro, el lado ya es el borde del papel
        hay_fondo_oscuro_fuera = fraccion_de_marca(fondo_oscuro, inicio, fin, normal, 6) > .4
        if hay_fondo_oscuro_fuera:
            tinta_en_el_lado = 0.0
       
        # La tinta es escasa (<35 % del borde); si casi todo es oscuro es el fondo y no se expande
        if .012 < tinta_en_el_lado < .35:
            while (desplazamiento < maximo * largo_mayor
                   and fraccion_de_marca(es_tinta, inicio, fin, normal, desplazamiento) > .012):
                desplazamiento += paso
            
            # Al desplazamiento se le suma un margen; si se llegó al tope (5 %) el lado no se mueve
            if desplazamiento < maximo * largo_mayor:
                desplazamiento_final = desplazamiento + 2 * paso + .012 * largo_mayor
        rectas.append((inicio + normal * desplazamiento_final, direccion))

    # 3. Nuevas esquinas
    nuevas = cortar_rectas(rectas)
    resultado = np.asarray(esquinas_reducidas, np.float32) / escala
    if nuevas is not None:
        resultado = nuevas / escala
 
    return resultado


# =====================================================================
# ELECCIÓN DEL MEJOR CANDIDATO
# Cada detector propone un cuadrilátero; aquí se mide cuánto se parece al borde de un folio
# y se corrigen los lados que cortan la hoja.
# =====================================================================
def lados_en_marco(cuadrilatero, ancho, alto, margen=.03):
    # Recibe un cuadrilátero y el tamaño de la foto, y devuelve por lado True si está pegado al marco de la foto.
    # un lado está en el marco si sus dos extremos quedan a menos del 3 % del mismo borde de la foto
    
    resultado = []
    for i in range(4):
        inicio, fin = cuadrilatero[i], cuadrilatero[(i + 1) % 4]
        esta_en_marco = False
      
        for eje, valor_del_borde in ((0, 0), (0, ancho), (1, 0), (1, alto)):
            tolerancia = margen * (ancho if eje == 0 else alto)
            inicio_cerca = abs(inicio[eje] - valor_del_borde) < tolerancia
            fin_cerca = abs(fin[eje] - valor_del_borde) < tolerancia
            if inicio_cerca and fin_cerca:
                esta_en_marco = True
       
        resultado.append(esta_en_marco)
 
    return resultado


def tinta_por_lado(cuadrilatero, trazos):
    # Recibe un cuadrilátero y una máscara de trazos, y devuelve por lado la fracción con trazos justo por dentro.
   
    alto, ancho = trazos.shape
    centro = cuadrilatero.mean(axis=0)
    resultado = []
    
    for i in range(4):
        inicio, fin = cuadrilatero[i], cuadrilatero[(i + 1) % 4]
        normal = normal_del_lado(inicio, fin, centro, True)

        # Justo dentro del lado (4 px), donde un borde de papel no tiene escritura
        puntos = puntos_del_lado(inicio, fin, .03, .97, PUNTOS_POR_LADO) + normal * 4
        dentro_de_la_foto = (puntos[:, 0] >= 0) & (puntos[:, 0] < ancho) & (puntos[:, 1] >= 0) & (puntos[:, 1] < alto)
        fraccion = 0.0
        if dentro_de_la_foto.sum() >= 30:
            columnas = puntos[dentro_de_la_foto, 0].astype(int)
            filas = puntos[dentro_de_la_foto, 1].astype(int)
            fraccion = float(trazos[filas, columnas].mean())
        resultado.append(fraccion)
 
    return resultado


def distancias_en_franjas(distancia, puntos_base, normal, desplazamientos):
    # Recibe un mapa de distancias, puntos de un lado y desplazamientos, y devuelve una fila de distancias por desplazamiento (NaN fuera de la foto).
   
    alto, ancho = distancia.shape
    filas_de_distancias = []

    for desplazamiento in desplazamientos:
        puntos = puntos_base + normal * desplazamiento
        columnas = np.round(puntos[:, 0]).astype(int)
        filas = np.round(puntos[:, 1]).astype(int)
        dentro_de_la_foto = (columnas >= 0) & (columnas < ancho) & (filas >= 0) & (filas < alto)
        fila = np.full(len(columnas), np.nan)
        fila[dentro_de_la_foto] = distancia[filas[dentro_de_la_foto], columnas[dentro_de_la_foto]]
        filas_de_distancias.append(fila)
   
    return np.stack(filas_de_distancias)


def contraste_con_fondo(cuadrilatero, array):
    # Recibe un cuadrilátero y la imagen, y devuelve por lado la fracción con papel dentro y algo distinto fuera (None si no se puede medir).
    
    # 1. Color del papel: mediana del núcleo del cuadrilátero, y distancia de cada píxel a él
    reducida, escala = reducir(array, LADO_REDUCIDO)
    alto, ancho = reducida.shape[:2]
    lab = cv2.cvtColor(cv2.GaussianBlur(reducida, (5, 5), 0), cv2.COLOR_RGB2LAB).astype(np.float32)
    esquinas_reducidas = np.asarray(cuadrilatero, np.float64) * escala
    centro = esquinas_reducidas.mean(axis=0)
    nucleo = nucleo_del_cuadrilatero(esquinas_reducidas, centro, alto, ancho)
    distancia = distancia_a_papel(lab, nucleo)

    # 2. Para cada lado se compara una franja de 5 a 11 px por dentro con otra por fuera
    resultado = []
    for i in range(4):
        inicio, fin = esquinas_reducidas[i], esquinas_reducidas[(i + 1) % 4]
        normal = normal_del_lado(inicio, fin, centro, True)
        puntos_base = puntos_del_lado(inicio, fin, .08, .92, 120)
        fuera = distancias_en_franjas(distancia, puntos_base, normal, (-5, -8, -11))
        puntos_medibles = ~np.isnan(fuera).any(axis=0)

        if puntos_medibles.mean() < .5:
            resultado.append(None)  # el lado cae fuera de la foto: no se puede medir
        else:
            # 3. Dentro basta con que una de las tres franjas parezca papel (la tinta no cuenta); fuera tienen que
            # diferir las tres (si alguna parece papel, el lado atraviesa la hoja)
            interior = distancias_en_franjas(distancia, puntos_base, normal, (5, 8, 11))
            dentro = np.nanmin(np.where(np.isnan(interior), 0.0, interior), axis=0)
            separa_papel_de_fondo = (fuera.min(axis=0) - dentro) > 6
            resultado.append(float(np.mean(separa_papel_de_fondo[puntos_medibles])))
   
    return resultado


def lados_dudosos(cuadrilatero, array):
    # Recibe un cuadrilátero y la imagen, y devuelve por lado (si parece un corte a través de la hoja, contraste con el fondo, si está en el marco)."""
    
    # 1. Tinta, contraste y marco de cada lado
    reducida, escala = reducir(array, LADO_REDUCIDO)
    alto, ancho = reducida.shape[:2]
    esquinas_reducidas = np.asarray(cuadrilatero, np.float64) * escala
    marco = lados_en_marco(esquinas_reducidas, ancho, alto)
    trazos = mascara_de_trazos(cv2.cvtColor(reducida, cv2.COLOR_RGB2GRAY))
    tinta = tinta_por_lado(esquinas_reducidas.astype(np.float32), trazos)
    contraste = contraste_con_fondo(cuadrilatero, array)

    # 2. Un lado es dudoso si casi no separa papel de fondo, o si lleva tinta pegada y tampoco separa del todo;
    # la tinta sola no basta (un cuaderno de espiral o un borde algo desplazado también la dan) y los lados del marcono se juzgan
    resultado = []
    for i in range(4):
        se_puede_juzgar = (not marco[i]) and contraste[i] is not None
        es_dudoso = False
        if se_puede_juzgar:
            casi_no_separa = contraste[i] < .35
            lleva_tinta_y_separa_poco = tinta[i] > .10 and contraste[i] < .7
            es_dudoso = casi_no_separa or lleva_tinta_y_separa_poco
        resultado.append((bool(es_dudoso), contraste[i], marco[i]))
   
    return resultado


def evaluar_folio(cuadrilatero, array):
    # Recibe un cuadrilátero y la imagen, y devuelve una nota de 0 a 1 de lo bien que parece el borde de un folio (0 = descartado).
    
    reducida, escala = reducir(array, LADO_REDUCIDO)
    alto, ancho = reducida.shape[:2]
    esquinas_reducidas = np.asarray(cuadrilatero, np.float64) * escala
    nota = 0.0

    # 1. Ángulos de las esquinas: una hoja fotografiada de frente o algo inclinada tiene esquinas entre 70° y 110°
    angulos_correctos = True
    for i in range(4):
        vector_anterior = esquinas_reducidas[i - 1] - esquinas_reducidas[i]
        vector_siguiente = esquinas_reducidas[(i + 1) % 4] - esquinas_reducidas[i]
        coseno = vector_anterior @ vector_siguiente / (np.linalg.norm(vector_anterior)
                                                       * np.linalg.norm(vector_siguiente))
        angulo = np.degrees(np.arccos(np.clip(coseno, -1, 1)))
        if not 70 < angulo < 110:
            angulos_correctos = False

    # 2. Una esquina solo puede salirse de la foto un poco (hoja cortada por la cámara), no un 5 % o más
    tamano = np.float64([ancho, alto])
    esquinas_dentro_de_la_foto = False
    if angulos_correctos:
        se_sale_por_arriba_o_izquierda = (esquinas_reducidas < -.05 * tamano).any()
        se_sale_por_abajo_o_derecha = (esquinas_reducidas > 1.05 * tamano).any()
        esquinas_dentro_de_la_foto = not se_sale_por_arriba_o_izquierda and not se_sale_por_abajo_o_derecha

    if esquinas_dentro_de_la_foto:
        # 3. Ningún lado medible puede parecer un corte a través de la hoja
        lados = lados_dudosos(cuadrilatero, array)
        hay_lado_dudoso = False
        contrastes = []
        for es_dudoso, contraste, esta_en_marco in lados:
            if es_dudoso:
                hay_lado_dudoso = True
            if contraste is not None and not esta_en_marco:
                contrastes.append(contraste)

        # 4. nota = contraste medio con el fondo de los lados que se pueden medir y no están en el marco
        if not hay_lado_dudoso:
            nota = 0.3
            if len(contrastes) > 0:
                nota = float(np.mean(contrastes))
   
    return nota


def borde_de_foto_mas_cercano(punto, ancho, alto):
    # Recibe un punto y el tamaño de la foto, y devuelve (un punto del borde, su dirección, su eje y su valor) del borde de la foto más cercano.
    
    bordes = [(np.array([0., 0.]), np.array([0., 1.]), 0, 0.),
              (np.array([ancho, 0.]), np.array([0., 1.]), 0, float(ancho)),
              (np.array([0., 0.]), np.array([1., 0.]), 1, 0.),
              (np.array([0., alto]), np.array([1., 0.]), 1, float(alto))]
    mas_cercano = bordes[0]
    menor_distancia = abs(punto[bordes[0][2]] - bordes[0][3])
    
    for borde in bordes[1:]:
        distancia = abs(punto[borde[2]] - borde[3])
        if distancia < menor_distancia:
            mas_cercano, menor_distancia = borde, distancia

    return mas_cercano


def forzar_marco(cuadrilatero, array):
    # Recibe un cuadrilátero y la imagen, y devuelve el cuadrilátero con los lados que cortan la hoja llevados al marco de la foto (None si no cambia)."""
    
    # 1. Lados que parecen cortar la hoja
    alto, ancho = array.shape[:2]
    dudosos = []
    for es_dudoso, contraste, esta_en_marco in lados_dudosos(cuadrilatero, array):
        dudosos.append(es_dudoso)
    cuadrilatero = np.asarray(cuadrilatero, np.float64)

    # 2. Cada uno de esos lados se sustituye por el borde de la foto más cercano, si queda a menos del 25 % de la foto
    rectas = []
    ha_cambiado = False
    for i in range(4):
        inicio, fin = cuadrilatero[i], cuadrilatero[(i + 1) % 4]
        recta = (inicio, fin - inicio)
        if dudosos[i]:
            punto_medio = (inicio + fin) / 2
            punto, direccion, eje, valor = borde_de_foto_mas_cercano(punto_medio, ancho, alto)
            if abs(punto_medio[eje] - valor) < .25 * (ancho if eje == 0 else alto):
                recta = (punto, direccion)
                ha_cambiado = True
        rectas.append(recta)

    # 3. Nuevas esquinas
    resultado = None
    nuevas = None
    if ha_cambiado:
        nuevas = cortar_rectas(rectas)
    if nuevas is not None:
        nuevas = ordenar_esquinas(nuevas)

        # 4. La franja ganada tiene que parecer papel (la hoja contigua de un cuaderno abierto) y no fondo, espiral o mesa
        reducida, escala = reducir(array, LADO_REDUCIDO)
        alto_reducido, ancho_reducido = reducida.shape[:2]
        lab = cv2.cvtColor(cv2.GaussianBlur(reducida, (5, 5), 0), cv2.COLOR_RGB2LAB).astype(np.float32)
        area_vieja = mascara_del_poligono(cuadrilatero * escala, alto_reducido, ancho_reducido) > 0
        area_nueva = mascara_del_poligono(nuevas * escala, alto_reducido, ancho_reducido) > 0
        centro = cuadrilatero.mean(axis=0) * escala
        nucleo = nucleo_del_cuadrilatero(cuadrilatero * escala, centro, alto_reducido, ancho_reducido)
        papel = mascara_de_papel(lab, nucleo, suavizar_con_mediana=False)
        franja_ganada = area_nueva & ~area_vieja
        pixeles_ganados = franja_ganada.sum()

        # La franja ganada no puede ser casi toda fondo, ni más de un tercio de la hoja (eso ya no es corregir un lado
        # dudoso, es inventarse otra hoja: fondo, espiral...)
        parece_papel = pixeles_ganados == 0 or papel[franja_ganada].mean() >= .7
        es_ganancia_razonable = pixeles_ganados <= .33 * max(area_vieja.sum(), 1)
        if parece_papel and es_ganancia_razonable:
            resultado = nuevas
  
    return resultado


def grados_entre_lados_opuestos(cuadrilatero):
    # Recibe un cuadrilátero y devuelve el mayor ángulo (en grados) entre dos lados opuestos: 0 si son paralelos.
    mayor_angulo = 0.0
    for i in range(2):
        direccion_a = cuadrilatero[(i + 1) % 4] - cuadrilatero[i]
        direccion_b = cuadrilatero[(i + 3) % 4] - cuadrilatero[i + 2]
        coseno = abs(direccion_a @ direccion_b) / (np.linalg.norm(direccion_a) * np.linalg.norm(direccion_b))
        mayor_angulo = max(mayor_angulo, float(np.degrees(np.arccos(np.clip(coseno, 0, 1)))))
   
    return mayor_angulo


def nota_con_penalizacion_de_cuna(cuadrilatero, array):
    # Recibe un cuadrilátero y la imagen, y devuelve su nota de evaluar_folio rebajada si tiene forma de cuña.
    
    nota = evaluar_folio(cuadrilatero, array)
    grados = grados_entre_lados_opuestos(np.asarray(cuadrilatero, np.float64))
    exceso = max(0.0, grados - GRADOS_DE_CUNA_SIN_PENALIZAR)
    penalizacion = min(PENALIZACION_MAXIMA_POR_CUNA, exceso * PENALIZACION_POR_GRADO_DE_CUNA)
   
    return nota * (1 - penalizacion)


def detectar_folio(imagen):
    # Recibe una imagen y devuelve las 4 esquinas del folio (sup-izq, sup-der, inf-der, inf-izq) o None si no lo encuentra.
    
    array = np.array(imagen)

    # 1. Cada método propone un cuadrilátero y se elige el que mejor parece el borde de un folio (se prueba por
    # bordes, por líneas rectas y por color; si ya hay un folio muy bueno no se siguen probando, y el color solo
    # se prueba si los otros dos no han dado un folio claro)
    mejor, mejor_nota, primero = None, 0.0, None
    for metodo in (detectar_por_bordes, detectar_por_lineas, detectar_por_color):
        es_color = metodo is detectar_por_color
        if es_color and mejor_nota >= NOTA_PARA_NO_PROBAR_COLOR:
            continue
        propuesta = metodo(array)
        if propuesta is None:
            continue
        if primero is None:
            primero = propuesta
        
        # Además del cuadrilátero se prueba la variante con los lados que cortan la hoja llevados al marco
        variantes = [propuesta]
        forzada = forzar_marco(propuesta, array)
        if forzada is not None:
            variantes.append(forzada)
        
        # La nota baja si el cuadrilátero tiene forma de cuña (lados opuestos que no son casi paralelos): entre dos
        # candidatos parecidos gana el de lados rectos
        for variante in variantes:
            nota = nota_con_penalizacion_de_cuna(variante, array)
            if nota > mejor_nota:
                mejor, mejor_nota = variante, nota
        if mejor_nota >= NOTA_DE_FOLIO_SEGURO:
            break

    # Si ninguno convence se usa el primero que apareció (la nota es exigente y algunos folios reales con poco
    # contraste no llegan)
    esquinas = mejor if mejor is not None else primero

    # 2. Ajuste fino de los lados sobre el borde real del papel; el orden importa: refinar_lados coloca cada lado en
    # el borde real, ajustar_borde_interior quita franjas de fondo y expandir_por_contenido recupera tinta cortada
    if esquinas is not None:
        esquinas = ordenar_esquinas(refinar_lados(esquinas, array))
        esquinas = ordenar_esquinas(ajustar_borde_interior(esquinas, array))
        esquinas = ordenar_esquinas(expandir_por_contenido(esquinas, array))
   
    return esquinas


# =====================================================================
# TRANSFORMACIONES
# Enderezado del folio, recorte de lo que no es papel, tamaño para Qwen y realce del texto.
# =====================================================================
def recortar_a_valido(array, valido):
    # Recibe una imagen y su máscara de píxeles con información, y devuelve la imagen recortada sin relleno negro.
    # Arriba, abajo, izquierda, derecha = filas y columnas que delimitan la zona que se conserva
   
    arriba, abajo, izquierda, derecha = 0, valido.shape[0], 0, valido.shape[1]
    zona_vacia = False
   
    # Como mucho se quitan tantas filas y columnas como tiene la imagen: así el bucle siempre termina
    for _ in range(valido.shape[0] + valido.shape[1]):
        zona = valido[arriba:abajo, izquierda:derecha]
        if zona.size == 0:
            zona_vacia = True
            break
        
        # Fracción de píxeles sin información en cada uno de los 4 bordes (arriba, abajo, izquierda, derecha)
        fraccion_vacia = [(~zona[0]).mean(), (~zona[-1]).mean(), (~zona[:, 0]).mean(), (~zona[:, -1]).mean()]
       
        # Se atiende primero al borde más sucio
        borde_mas_sucio = int(np.argmax(fraccion_vacia))
       
        # Con menos del 0,2 % de píxeles vacíos en todos los bordes se termina
        if fraccion_vacia[borde_mas_sucio] <= .002:
            break
        if borde_mas_sucio == 0:
            arriba += 1
        elif borde_mas_sucio == 1:
            abajo -= 1
        elif borde_mas_sucio == 2:
            izquierda += 1
        else:
            derecha -= 1

    resultado = array[arriba:abajo, izquierda:derecha]
    if zona_vacia:
        resultado = array
   
    return resultado


def limpiar_bordes(array, maximo=.015):
    # Recibe una imagen ya enderezada y devuelve la imagen sin las filas/columnas del borde donde todavía se ve fondo."""
   
    # 1. Qué píxeles parecen papel (la tinta cuenta como papel); la referencia de color sale de la parte central (del
    # 20 al 80 %), que siempre es papel
    alto, ancho = array.shape[:2]
    lab = cv2.cvtColor(cv2.GaussianBlur(array, (5, 5), 0), cv2.COLOR_RGB2LAB).astype(np.float32)
    zona_central = (slice(alto // 5, 4 * alto // 5), slice(ancho // 5, 4 * ancho // 5))
    papel = mascara_de_papel(lab, zona_central)

    # 2. Cada lado puede perder como mucho el 1,5 % y solo si más de la mitad de su línea no es papel
    # límite = lo máximo que puede perder cada lado (arriba, abajo, izquierda, derecha); quitado = lo que ya ha perdido
    limite = [int(maximo * alto), int(maximo * alto), int(maximo * ancho), int(maximo * ancho)]
    quitado = [0, 0, 0, 0]
    arriba, abajo, izquierda, derecha = 0, alto, 0, ancho
    while True:
        zona = papel[arriba:abajo, izquierda:derecha]
        fraccion_sin_papel = [1 - zona[0].mean(), 1 - zona[-1].mean(), 1 - zona[:, 0].mean(), 1 - zona[:, -1].mean()]
        
        # Se elige el borde más sucio entre los que aún pueden perder filas
        borde_mas_sucio = None
        for borde in range(4):
            puede_perder_mas = quitado[borde] < limite[borde]
            es_mas_sucio = borde_mas_sucio is None or fraccion_sin_papel[borde] > fraccion_sin_papel[borde_mas_sucio]
            if puede_perder_mas and es_mas_sucio:
                borde_mas_sucio = borde
      
        # Se para cuando nadie puede perder más o el peor borde ya es mayoritariamente papel
        if borde_mas_sucio is None or fraccion_sin_papel[borde_mas_sucio] < .5:
            break
        quitado[borde_mas_sucio] += 1
        if borde_mas_sucio == 0:
            arriba += 1
        elif borde_mas_sucio == 1:
            abajo -= 1
        elif borde_mas_sucio == 2:
            izquierda += 1
        else:
            derecha -= 1
  
    return array[arriba:abajo, izquierda:derecha]


def rectificar(imagen, esquinas):
    # Recibe una imagen y las esquinas del folio, y devuelve el folio enderezado y recortado (sin fondo).

    array = np.array(imagen)

    # 1. Esquinas metidas un poco hacia dentro para no dejar franjas de fondo
    esquinas = ordenar_esquinas(esquinas)
    centro = esquinas.mean(axis=0)
    esquinas = (centro + (esquinas - centro) * (1 - 2 * RECORTE_INTERIOR)).astype(np.float32)

    # 2. Tamaño del folio enderezado: se toma el lado más largo de cada pareja para no perder resolución
    sup_izq, sup_der, inf_der, inf_izq = esquinas
    ancho = int(round(max(np.linalg.norm(sup_der - sup_izq), np.linalg.norm(inf_der - inf_izq))))
    alto = int(round(max(np.linalg.norm(inf_izq - sup_izq), np.linalg.norm(inf_der - sup_der))))

    # 3. Transformación de perspectiva: la matriz lleva las 4 esquinas del folio en la foto a las 4 esquinas de un
    # rectángulo
    destino = np.float32([[0, 0], [ancho, 0], [ancho, alto], [0, alto]])
    matriz = cv2.getPerspectiveTransform(esquinas, destino)
    # INTER_CUBIC conserva mejor el trazo fino; lo que cae fuera de la foto se rellena de negro
    enderezada = cv2.warpPerspective(array, matriz, (ancho, alto), flags=cv2.INTER_CUBIC,
                                     borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))

    # 4. Se quitan las zonas que quedaron fuera de la foto original (esquinas cortadas): se transforma una máscara
    # blanca con la misma matriz y los píxeles que salen a 0 no existían en la foto
    valido = cv2.warpPerspective(np.full(array.shape[:2], 255, np.uint8), matriz, (ancho, alto),
                                 flags=cv2.INTER_NEAREST) > 0
    # Erosión 3x3: el borde interpolado mezcla negro y papel y no es fiable
    valido = cv2.erode(valido.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    enderezada = recortar_a_valido(enderezada, valido)

    # 5. Último repaso de los bordes
    enderezada = limpiar_bordes(enderezada)
  
    return Image.fromarray(enderezada)


def tamano_qwen(ancho, alto):
    # Recibe el tamaño de una imagen y devuelve el (ancho, alto) que calcula el procesador de Qwen2.5-VL.
   
    # Lados múltiplos de 28 y número de píxeles entre MIN_PIXELES y MAX_PIXELES
    # Primero se redondea cada lado al múltiplo de 28 más cercano
    nuevo_ancho = max(FACTOR, round(ancho / FACTOR) * FACTOR)
    nuevo_alto = max(FACTOR, round(alto / FACTOR) * FACTOR)
    
    if nuevo_ancho * nuevo_alto > MAX_PIXELES:
        # Demasiado grande: se reduce con el factor de escala y se redondea hacia abajo, para no pasar del máximo
        escala = math.sqrt(ancho * alto / MAX_PIXELES)
        nuevo_ancho = max(FACTOR, math.floor(ancho / escala / FACTOR) * FACTOR)
        nuevo_alto = max(FACTOR, math.floor(alto / escala / FACTOR) * FACTOR)

    elif nuevo_ancho * nuevo_alto < MIN_PIXELES:
        # Demasiado pequeña: se amplía y se redondea hacia arriba, para llegar al mínimo
        escala = math.sqrt(MIN_PIXELES / (ancho * alto))
        nuevo_ancho = math.ceil(ancho * escala / FACTOR) * FACTOR
        nuevo_alto = math.ceil(alto * escala / FACTOR) * FACTOR
 
    return nuevo_ancho, nuevo_alto


def realzar_texto(imagen):
    # Recibe una imagen ya preprocesada y devuelve la imagen con la escritura más nítida y oscura sobre un papel uniforme.
    
    array = np.array(imagen)
    # Se trabaja en LAB para cambiar la luminosidad (L) sin tocar el color (a, b)
    lab = cv2.cvtColor(array, cv2.COLOR_RGB2LAB)
    luz = lab[:, :, 0].astype(np.float32)
    alto, ancho = luz.shape

    # 1. Brillo del papel bajo la escritura: el cierre borra los trazos (más finos que el núcleo) y el suavizado quita
    # los escalones; el núcleo mide 1/30 del lado mayor (mínimo 25 px), siempre impar, y debe ser más grueso que
    # cualquier trazo
    tamano_nucleo = int(max(25, max(alto, ancho) / 30)) | 1
    elipse = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (tamano_nucleo, tamano_nucleo))
    brillo_papel = cv2.morphologyEx(luz, cv2.MORPH_CLOSE, elipse)
    brillo_papel = cv2.GaussianBlur(brillo_papel, (tamano_nucleo, tamano_nucleo), 0)
    # las zonas grandes y oscuras (dibujos rellenos) no son sombra: la corrección no pasa de un 33 %
    brillo_papel = np.maximum(brillo_papel, .75 * np.percentile(brillo_papel, 90))

    # 2. Se aplana la iluminación: el papel queda uniforme y casi blanco (245 y no 255 deja margen para que no se
    # queme)
    plana = np.clip(luz * 245.0 / brillo_papel, 0, 255)

    # 3. Se oscurecen los trazos con una curva gamma; cuanto más tenue es la escritura (lápiz), más fuerte
    # el percentil 0,5 es el gris de los trazos más oscuros; cuanto más cerca de 245, más tenue es la escritura
    contraste_de_la_tinta = 245.0 - float(np.percentile(plana, .5))
    # contraste <= 60 (lápiz) -> gamma 2,0; contraste >= 160 (bolígrafo) -> gamma 1,3; entre medias, interpolación lineal
    gamma = float(np.interp(contraste_de_la_tinta, [60, 160], [2.0, 1.3]))
    # gamma > 1 oscurece los grises medios sin tocar el blanco (255 sigue en 255)
    con_gamma = 255.0 * (plana / 255.0) ** gamma

    # 4. Máscara de enfoque (imagen + cantidad · (imagen - desenfocada)): resalta los bordes de las letras sin
    # amplificar la textura del papel
    desenfocada = cv2.GaussianBlur(con_gamma, (0, 0), 1.5)
    diferencia = con_gamma - desenfocada
    # umbral 4: las diferencias pequeñas son grano del papel o ruido y no se realzan
    diferencia = np.where(np.abs(diferencia) < 4, 0, diferencia)
    # cantidad 0,8
    nitida = np.clip(con_gamma + .8 * diferencia, 0, 255)

    # 5. El tinte del papel (blanco azulado, amarillento) se neutraliza; la tinta de color se conserva
    # a y b se guardan desplazados 128 (el neutro es 128); aquí se centran en 0 para poder escalarlos
    canal_a = lab[:, :, 1].astype(np.float32) - 128
    canal_b = lab[:, :, 2].astype(np.float32) - 128
    
    # es_papel vale 1 si el píxel es casi tan claro como el papel (luz/brillo >= 0,98) y casi sin color (croma <= 10);
    # vale 0 si luz/brillo <= 0,90 o croma >= 16; entre medias, gradual
    es_claro = np.clip((luz / brillo_papel - .90) / .08, 0, 1)
    es_incoloro = np.clip((16 - np.hypot(canal_a, canal_b)) / 6, 0, 1)
    es_papel = es_claro * es_incoloro
    # Se suaviza para evitar halos alrededor de las letras
    es_papel = cv2.GaussianBlur(es_papel, (0, 0), 1.0)
    # L pasa a ser la imagen realzada; a y b se acercan hasta un 80 % al neutro en el papel y no cambian en la tinta
    lab[:, :, 0] = np.clip(nitida, 0, 255).astype(np.uint8)
    lab[:, :, 1] = np.clip(128 + canal_a * (1 - .8 * es_papel), 0, 255).astype(np.uint8)
    lab[:, :, 2] = np.clip(128 + canal_b * (1 - .8 * es_papel), 0, 255).astype(np.uint8)
  
    return Image.fromarray(cv2.cvtColor(lab, cv2.COLOR_LAB2RGB))


# =====================================================================
# FUNCIONES PÚBLICAS
# =====================================================================
def esquinas_manuales_validas(esquinas, ancho, alto):
    # Recibe 4 esquinas indicadas a mano y el tamaño de la foto, y devuelve las esquinas ordenadas (ValueError si no sirven).
    
    # 1. Se aceptan listas, tuplas o arrays de 4 puntos (x, y) y también diccionarios {"x": ..., "y": ...}, que es
    # como suele enviarlas una interfaz web; las coordenadas son píxeles de la foto ya girada por EXIF, igual que
    # las que devuelve esta misma función
    puntos = []
    for esquina in esquinas:
        if isinstance(esquina, dict):
            puntos.append((esquina["x"], esquina["y"]))
        else:
            puntos.append(tuple(esquina))
    try:
        puntos = np.asarray(puntos, np.float32)
    except (TypeError, ValueError) as error:
        raise ValueError("Las esquinas indicadas deben ser números (x, y).") from error
    tiene_forma_correcta = puntos.shape == (4, 2)
    if not tiene_forma_correcta:
        raise ValueError("Hacen falta exactamente 4 esquinas, cada una con (x, y).")
    if not np.isfinite(puntos).all():
        raise ValueError("Las esquinas indicadas no son números válidos.")

    # 2. Se ordenan y se comprueba que forman un cuadrilátero convexo con área y que algo cae dentro de la foto;
    # un cuadrilátero cruzado o plano daría una imagen enderezada sin sentido
    ordenadas = ordenar_esquinas(puntos)
    es_convexo = cv2.isContourConvex(ordenadas)
    area = abs(cv2.contourArea(ordenadas))
    hay_area_en_la_foto = (ordenadas[:, 0].max() > 0 and ordenadas[:, 1].max() > 0
                           and ordenadas[:, 0].min() < ancho and ordenadas[:, 1].min() < alto)
    if not es_convexo or area < 100 or not hay_area_en_la_foto:
        raise ValueError("Las esquinas indicadas no forman un folio válido (deben ser un cuadrilátero convexo).")
 
    return ordenadas


def prepocesamiento(imagen, esquinas=None, realzar=True):
    # Recibe una foto de un folio y devuelve (imagen preprocesada para Qwen, esquinas del folio o None).
    
    # 1. Orientación EXIF y paso a RGB (las zonas transparentes se rellenan de blanco)
    # los móviles guardan la foto sin girar y anotan el giro en EXIF; sin esto una foto vertical llegaría tumbada
    imagen = ImageOps.exif_transpose(imagen)
    tiene_transparencia = imagen.mode in ("RGBA", "LA", "PA") or "transparency" in imagen.info
    if tiene_transparencia:
        imagen = imagen.convert("RGBA")
        imagen = Image.alpha_composite(Image.new("RGBA", imagen.size, "white"), imagen)
    imagen = imagen.convert("RGB")

    # 2. Localiza el folio (o usa las esquinas indicadas a mano: sup-izq, sup-der, inf-der, inf-izq); las esquinas
    # pasadas a mano tienen prioridad y se omite toda la detección
    if esquinas is not None:
        esquinas = esquinas_manuales_validas(esquinas, imagen.width, imagen.height)
    else:
        esquinas = detectar_folio(imagen)

    # 3. Endereza y recorta; si no se encuentra el folio, se conserva la foto completa
    resultado = imagen
    if esquinas is not None:
        resultado = rectificar(imagen, esquinas)

    # 4. Tamaño exacto que usará Qwen: así el procesador no vuelve a escalar y las cajas salen en píxeles de ESTA
    # imagen
    ancho, alto = resultado.size
    nuevo_ancho, nuevo_alto = tamano_qwen(ancho, alto)
    # INTER_AREA al reducir (evita aliasing) e INTER_CUBIC al ampliar
    if nuevo_ancho * nuevo_alto < ancho * alto:
        interpolacion = cv2.INTER_AREA
    else:
        interpolacion = cv2.INTER_CUBIC
    redimensionada = cv2.resize(np.array(resultado), (nuevo_ancho, nuevo_alto), interpolation=interpolacion)
    resultado = Image.fromarray(redimensionada)

    # 5. Filtros finales para que la escritura se vea mejor (realzar=False los desactiva)
    if realzar:
        resultado = realzar_texto(resultado)
    # esquinas va ordenada (sup-izq, sup-der, inf-der, inf-izq) o es None si no se encontró folio
   
    return resultado, esquinas


def dibujar_marco(imagen, esquinas):
    # Recibe una imagen y las esquinas del folio, y devuelve una copia de la imagen con el marco verde del folio.
   
    resultado = imagen.copy()  # no modifica la imagen original
    if esquinas is not None:
        dibujo = ImageDraw.Draw(resultado)
        # el grosor se adapta al tamaño de la imagen
        grosor = max(3, max(resultado.size) // 250)
        puntos = []
        for esquina in esquinas:
            puntos.append((float(esquina[0]), float(esquina[1])))
        dibujo.line(puntos + [puntos[0]], fill=(0, 255, 0), width=grosor, joint="curve")
   
    return resultado