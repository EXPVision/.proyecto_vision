import itertools
import math

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps

# fracción del folio que se recorta hacia dentro para no dejar franjas de fondo
RECORTE_INTERIOR = 0.002

# deben coincidir con el "size" del AutoProcessor del script de inferencia
FACTOR = 28
MIN_PIXELES = 256 * 28 * 28
MAX_PIXELES = 1600 * 28 * 28  # usa el mismo valor en "longest_edge"


def ordenar_esquinas(puntos):
    """Recibe 4 puntos y los devuelve en sentido horario, empezando por la esquina superior izquierda."""
    p = np.asarray(puntos, np.float32).reshape(4, 2)
    c = p.mean(axis=0)
    p = p[np.argsort(np.arctan2(p[:, 1] - c[1], p[:, 0] - c[0]))]
    return np.roll(p, -int(np.argmin(p.sum(axis=1))), axis=0)


def cortar_rectas(rectas, umbral=1e-3):
    """Recibe 4 rectas (punto, dirección) y devuelve las 4 esquinas donde se cortan (None si hay dos paralelas)."""
    esquinas = []
    for i in range(4):
        (p1, d1), (p2, d2) = rectas[i - 1], rectas[i]
        A = np.column_stack([d1, -d2])
        if abs(np.linalg.det(A)) < umbral:
            return None
        esquinas.append(p1 + np.linalg.solve(A, p2 - p1)[0] * d1)
    return np.float32(esquinas)


def reducir(array, lado):
    """Recibe una imagen y devuelve (copia con el lado mayor igual a `lado`, factor de escala)."""
    escala = lado / max(array.shape[:2])
    return cv2.resize(array, None, fx=escala, fy=escala, interpolation=cv2.INTER_AREA), escala


# ---------------------------------------------------------------------
# DETECCIÓN DEL FOLIO
# ---------------------------------------------------------------------
def mascaras_candidatas(array):
    """Recibe una imagen y genera varias máscaras de "esto podría ser papel" (ningún umbral sirve para todas las fotos)."""
    # 1. luminosidad, saturación y umbral de Otsu
    lab = cv2.cvtColor(array, cv2.COLOR_RGB2LAB)
    luz = cv2.GaussianBlur(lab[:, :, 0], (5, 5), 0)
    sat = cv2.cvtColor(array, cv2.COLOR_RGB2HSV)[:, :, 1]
    otsu, _ = cv2.threshold(luz, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    # 2. varias máscaras de zonas claras, con y sin filtro de saturación
    for desplazamiento in (-30, -15, 0, 15, 30, 45):
        clara = (luz > otsu + desplazamiento).astype(np.uint8) * 255
        yield clara
        yield clara & ((sat < 70).astype(np.uint8) * 255)

    # 3. grabcut: separa primer plano y fondo usando el color
    h, w = luz.shape
    m = np.zeros((h, w), np.uint8)
    cv2.setRNGSeed(0)
    rect = (int(.04 * w), int(.04 * h), int(.92 * w), int(.92 * h))
    cv2.grabCut(cv2.cvtColor(array, cv2.COLOR_RGB2BGR), m, rect,
                np.zeros((1, 65)), np.zeros((1, 65)), 5, cv2.GC_INIT_WITH_RECT)
    yield np.isin(m, (cv2.GC_FGD, cv2.GC_PR_FGD)).astype(np.uint8) * 255


def ajustar_lados(quad, contorno):
    """Recibe un cuadrilátero y el contorno del que sale, y devuelve el cuadrilátero con cada lado ajustado a una recta."""
    # 1. contorno denso: un punto por píxel de recorrido
    denso = []
    pts = contorno.reshape(-1, 2).astype(np.float32)
    for a, b in zip(pts, np.roll(pts, -1, axis=0)):
        n = max(1, int(np.linalg.norm(b - a)))
        denso.extend(a + (b - a) * (np.arange(n) / n)[:, None])
    denso = np.float32(denso)

    # 2. recta robusta por los puntos del contorno cercanos a cada lado
    rectas = []
    for i in range(4):
        a, b = quad[i], quad[(i + 1) % 4]
        largo = np.linalg.norm(b - a)
        u = (b - a) / largo
        t = (denso - a) @ u / largo
        d = np.abs((denso - a) @ np.array([-u[1], u[0]]))
        cerca = denso[(t > .08) & (t < .92) & (d < .03 * largo)]
        if len(cerca) < 20:
            return quad
        vx, vy, x, y = cv2.fitLine(cerca, cv2.DIST_HUBER, 0, .01, .01).ravel()
        rectas.append((np.array([x, y]), np.array([vx, vy])))

    # 3. las nuevas esquinas son los cortes de rectas contiguas
    nuevas = cortar_rectas(rectas)
    if nuevas is None:
        return quad
    if np.abs(nuevas - quad).max() > .08 * max(np.ptp(quad[:, 0]), np.ptp(quad[:, 1])):
        return quad
    return nuevas


def cuadrilatero_por_lados(casco, ancho, alto):
    """Recibe el casco convexo y el tamaño de la foto, y devuelve el cuadrilátero formado por sus 4 lados reales más largos (o None)."""
    # 1. polígono simplificado del casco
    p = cv2.approxPolyDP(casco, .008 * cv2.arcLength(casco, True), True)
    p = p.reshape(-1, 2).astype(np.float64)

    # 2. lados que no están pegados al límite de la foto (los cortes de la cámara no cuentan)
    lados = []
    for i in range(len(p)):
        a, b = p[i], p[(i + 1) % len(p)]
        en_limite = any(
            abs(a[eje] - v) < 4 and abs(b[eje] - v) < 4
            for eje, v in ((0, 0), (0, ancho - 1), (1, 0), (1, alto - 1)))
        if not en_limite:
            lados.append((np.linalg.norm(b - a), i, a, b - a))
    if len(lados) < 4:
        return None

    # 3. los 4 más largos, en el orden en que recorren el contorno
    lados = sorted(sorted(lados, key=lambda l: -l[0])[:4], key=lambda l: l[1])

    # 4. esquinas donde se cortan lados contiguos
    esquinas = []
    for k in range(4):
        _, _, p1, d1 = lados[k - 1]
        _, _, p2, d2 = lados[k]
        A = np.column_stack([d1, -d2])
        if abs(np.linalg.det(A)) < .25 * np.linalg.norm(d1) * np.linalg.norm(d2):
            return None  # lados casi paralelos: no forman esquina
        esquinas.append(p1 + np.linalg.solve(A, p2 - p1)[0] * d1)
    q = np.float32(esquinas)

    # 5. el resultado tiene que ser razonable
    limite = np.float32([ancho, alto])
    if (q < -.15 * limite).any() or (q > 1.15 * limite).any():
        return None
    if not cv2.isContourConvex(q):
        return None
    return q


def apoyo_en_bordes(quad, bordes):
    """Recibe un cuadrilátero y el mapa de bordes, y devuelve por lado (fracción que coincide con un borde, si está pegado al límite de la foto)."""
    h, w = bordes.shape
    resultado = []
    for i in range(4):
        a, b = quad[i], quad[(i + 1) % 4]
        t = np.linspace(.03, .97, 150)[:, None]
        pts = a + t * (b - a)
        x, y = pts[:, 0], pts[:, 1]
        en_limite = (x < 4) | (x > w - 5) | (y < 4) | (y > h - 5)
        xi = np.clip(x.astype(int), 0, w - 1)
        yi = np.clip(y.astype(int), 0, h - 1)
        # los tramos pegados al límite de la foto no se pueden comprobar
        dentro = ~en_limite
        apoyo = float((bordes[yi, xi][dentro] > 0).mean()) if dentro.any() else 0.0
        resultado.append((apoyo, bool(en_limite.mean() > .6)))
    return resultado


def recolocar_lado_debil(q, bordes):
    """Recibe un cuadrilátero y el mapa de bordes, y devuelve el cuadrilátero con el lado peor apoyado movido a un borde real."""
    # 1. lado interior con menos apoyo
    lados = apoyo_en_bordes(q, bordes)
    interiores = [(a, i) for i, (a, limite) in enumerate(lados) if not limite]
    if not interiores:
        return q
    apoyo, i = min(interiores)
    if apoyo >= .55:
        return q

    # 2. se mueven sus dos extremos a lo largo de los lados vecinos (mejor hacia fuera, para no cortar texto)
    j = (i + 1) % 4
    di = q[i] - q[(i - 1) % 4]  # dirección hacia fuera desde el extremo i
    dj = q[j] - q[(j + 1) % 4]
    pasos = np.linspace(-.05, .2, 51)
    mejor, mejor_punt = q, 0.0
    for u in pasos:
        for v in pasos:
            nuevo = q.copy()
            nuevo[i] = q[i] + u * di
            nuevo[j] = q[j] + v * dj
            a = apoyo_en_bordes(nuevo, bordes)[i][0]
            punt = a + .15 * (u + v)
            if a >= .6 and a > apoyo + .3 and punt > mejor_punt:
                mejor, mejor_punt = nuevo, punt
    return mejor


def puntuar(q, contorno, bordes, relajado=False):
    """Recibe un cuadrilátero candidato y devuelve su puntuación de 0 a 1 (0 = descartado)."""
    alto, ancho = bordes.shape

    # 1. área visible, la que cae dentro de la foto
    relleno = np.zeros((alto, ancho), np.uint8)
    cv2.fillConvexPoly(relleno, q.astype(np.int32), 255)
    area = (relleno > 0).sum() / (alto * ancho)
    if not .25 < area < .95:
        return 0.0

    # 2. parecido entre la región de papel y el cuadrilátero
    region = np.zeros_like(relleno)
    cv2.drawContours(region, [contorno], -1, 255, -1)
    iou = ((relleno & region) > 0).sum() / ((relleno | region) > 0).sum()

    # 3. apoyo de los lados en bordes reales
    lados = apoyo_en_bordes(q, bordes)
    interiores = sorted(a for a, limite in lados if not limite)
    if relajado:
        # folio parcial: dos lados coinciden con el marco de la foto (página cortada por la cámara)
        if len(interiores) < 2 or iou < .93 or min(interiores) < .6:
            return 0.0
        return float(iou ** 3 * np.mean(interiores) * (.7 + .3 * area)) * .8
    if len(interiores) < 3 or iou < .90:
        return 0.0
    # se tolera UN lado débil (sombra, poco contraste) si el resto coincide muy bien con bordes reales
    if interiores[1] < .55 or (interiores[0] < .55 and np.mean(interiores[1:]) < .85):
        return 0.0
    return float(iou ** 3 * np.mean(interiores) * (.7 + .3 * area))


def detectar_por_bordes(array):
    """Recibe una imagen (array RGB) y devuelve las esquinas del folio buscando una región clara con 4 bordes (None si no hay)."""
    # 1. imagen reducida y mapa de bordes
    peq, escala = reducir(array, 800)
    ph, pw = peq.shape[:2]
    gris = cv2.GaussianBlur(cv2.cvtColor(peq, cv2.COLOR_RGB2GRAY), (5, 5), 0)
    bordes = cv2.dilate(cv2.Canny(gris, 20, 60), np.ones((7, 7), np.uint8))

    # 2. se prueban muchas máscaras; primero se exige folio completo y, si no hay, folio parcial
    mascaras = list(mascaras_candidatas(peq))
    mejor, mejor_punt = None, 0.0
    for relajado in (False, True):
        if mejor is not None and mejor_punt >= .45:
            break
        for mascara in mascaras:
            for k in (5, 13):  # la apertura rompe uniones finas con otros objetos
                m = cv2.morphologyEx(mascara, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
                m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
                contornos, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                for c in sorted(contornos, key=cv2.contourArea, reverse=True)[:3]:
                    if cv2.contourArea(c) < .25 * ph * pw:
                        continue

                    # 3. candidatos: aproximaciones del casco convexo y cuadrilátero por lados
                    casco = cv2.convexHull(c)
                    perimetro = cv2.arcLength(casco, True)
                    candidatos = []
                    for f in (.01, .02, .03, .045, .06):
                        q = cv2.approxPolyDP(casco, f * perimetro, True)
                        if len(q) == 4:
                            candidatos.append(ajustar_lados(ordenar_esquinas(q), c))
                    q = cuadrilatero_por_lados(casco, pw, ph)
                    if q is not None:
                        candidatos.append(ordenar_esquinas(q))

                    # 4. nos quedamos con el mejor puntuado
                    for q in candidatos:
                        punt = puntuar(q, c, bordes, relajado)
                        if punt > mejor_punt:
                            mejor, mejor_punt = q, punt

    # 5. si es fiable, se recoloca el lado más débil y se devuelve a tamaño original
    if mejor is None or mejor_punt < .45:
        return None
    mejor = recolocar_lado_debil(mejor, bordes)
    return mejor / escala


def detectar_por_color(array):
    """Recibe una imagen (array RGB) y devuelve las esquinas del folio buscando el color del papel (None si no hay)."""
    # 1. color del papel: mediana de a/b en el centro de la foto, que casi siempre es papel
    peq, escala = reducir(array, 1000)
    h, w = peq.shape[:2]
    luz, ca, cb = cv2.split(cv2.cvtColor(peq, cv2.COLOR_RGB2LAB))
    y1, y2, x1, x2 = int(.25 * h), int(.75 * h), int(.25 * w), int(.75 * w)
    ref_a, ref_b = float(np.median(ca[y1:y2, x1:x2])), float(np.median(cb[y1:y2, x1:x2]))
    dist = np.hypot(ca.astype(np.float32) - ref_a, cb.astype(np.float32) - ref_b)

    # 2. tolerancias de color y umbrales de luz que se van a probar
    p90 = float(np.percentile(dist[y1:y2, x1:x2], 90))
    p10_luz = float(np.percentile(luz[y1:y2, x1:x2], 10))
    tolerancias = sorted({float(np.clip(max(4, p90 + 2), 4, 14)),
                          float(np.clip(max(5, p90 + 4), 5, 14)),
                          float(np.clip(max(7, p90 + 6), 7, 15)), 10.0, 13.0})
    umbrales = sorted({int(np.clip(p10_luz - 55, 65, 190)),
                       int(np.clip(p10_luz - 35, 75, 205)), 100, 120, 140})

    # 3. mapa de bordes
    gris = cv2.cvtColor(peq, cv2.COLOR_RGB2GRAY)
    bordes = cv2.dilate(cv2.Canny(cv2.GaussianBlur(gris, (5, 5), 0), 25, 85),
                        np.ones((3, 3), np.uint8))

    # 4. para cada combinación se busca el papel y se prueban cuadriláteros sobre su contorno
    kc = max(3, int(min(h, w) * .008) | 1)
    mejor, mejor_punt = None, 0.0
    for tol in tolerancias:
        for ul in umbrales:
            m = np.uint8((luz > ul) & (dist < tol)) * 255
            m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
            m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((kc, kc), np.uint8))
            contornos, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for c in sorted(contornos, key=cv2.contourArea, reverse=True)[:6]:
                if not .18 <= cv2.contourArea(c) / (h * w) <= .98:
                    continue
                per = cv2.arcLength(c, True)
                for eps in (.003, .005, .008, .01, .015, .02, .025, .03):
                    ap = cv2.approxPolyDP(c, eps * per, True)
                    if len(ap) != 4:
                        continue
                    q = ordenar_esquinas(ap.reshape(4, 2))

                    # 5. descarta cuadriláteros que no pueden ser un folio
                    if not cv2.isContourConvex(q.astype(np.int32)):
                        continue
                    if q[:, 0].min() < -2 or q[:, 1].min() < -2 or q[:, 0].max() > w + 1 or q[:, 1].max() > h + 1:
                        continue
                    tx, ty = w * .015, h * .015
                    en_marco = sum(x <= tx or x >= w - 1 - tx or y <= ty or y >= h - 1 - ty for x, y in q)
                    if en_marco >= 3:
                        continue
                    lados = [np.linalg.norm(q[(i + 1) % 4] - q[i]) for i in range(4)]
                    if min(lados) < .10 * min(h, w) or max(lados) / max(min(lados), 1) > 5.5:
                        continue

                    # 6. puntuación: parecido con el contorno, densidad de papel y apoyo en bordes
                    rq = np.zeros((h, w), np.uint8)
                    cv2.fillConvexPoly(rq, q.astype(np.int32), 255)
                    rc = np.zeros_like(rq)
                    cv2.drawContours(rc, [c], -1, 255, -1)
                    iou = np.count_nonzero((rq > 0) & (rc > 0)) / max(np.count_nonzero((rq > 0) | (rc > 0)), 1)
                    dens = float(np.mean(m[rq > 0] > 0))
                    comprobables = [a for a, limite in apoyo_en_bordes(q, bordes) if not limite]
                    if len(comprobables) < 2 or np.mean(comprobables) < .12 or iou < .72:
                        continue
                    punt = .35 * iou + .35 * dens + .30 * float(np.mean(comprobables))
                    if punt > mejor_punt:
                        mejor, mejor_punt = q.copy(), float(punt)

    if mejor is None or mejor_punt < .60:
        return None
    return (mejor / escala).astype(np.float32)


def lineas_hough(bordes, alto, ancho):
    """Recibe un mapa de bordes y devuelve las rectas largas como (rho, theta), sin repetir las casi iguales."""
    rectas = cv2.HoughLines(bordes, 1, np.pi / 360, int(.22 * min(alto, ancho)))
    if rectas is None:
        return []
    diagonal = np.hypot(alto, ancho)
    elegidas = []
    for rho, theta in rectas[:, 0, :]:
        n = np.array([np.cos(theta), np.sin(theta)])
        d = np.array([-n[1], n[0]])
        puntos = [n * rho + d * s for s in np.linspace(-.5 * diagonal, .5 * diagonal, 5)]
        # una recta es repetida si cinco puntos suyos están a menos de 8 px de otra ya elegida
        repetida = any(all(abs(p @ np.array([np.cos(t2), np.sin(t2)]) - r2) < 8 for p in puntos)
                       for r2, t2 in elegidas)
        if not repetida:
            elegidas.append((float(rho), float(theta)))
        if len(elegidas) >= 40:
            break
    return elegidas


def apoyo_por_contraste(quad, suave, umbral=3.0, distancia=4):
    """Recibe un cuadrilátero y la imagen en gris suavizada, y devuelve por lado (fracción con contraste a ambos lados, si está pegado al límite)."""
    h, w = suave.shape
    resultado = []
    for i in range(4):
        a, b = quad[i], quad[(i + 1) % 4]
        t = np.linspace(.03, .97, 150)[:, None]
        pts = a + t * (b - a)
        u = (b - a) / np.linalg.norm(b - a)
        n = np.array([u[1], -u[0]])
        en_limite = (pts[:, 0] < 4) | (pts[:, 0] > w - 5) | (pts[:, 1] < 4) | (pts[:, 1] > h - 5)

        def gris_a(desplazamiento):
            p = pts + n * desplazamiento
            x = np.clip(np.round(p[:, 0]).astype(int), 0, w - 1)
            y = np.clip(np.round(p[:, 1]).astype(int), 0, h - 1)
            return suave[y, x]

        # contraste entre un lado y el otro de la recta (un borde de papel casi blanco da pocos niveles)
        contraste = np.abs(gris_a(distancia) - gris_a(-distancia))
        comprobable = ~en_limite
        apoyo = float((contraste[comprobable] >= umbral).mean()) if comprobable.any() else 0.0
        resultado.append((apoyo, bool(en_limite.mean() > .6)))
    return resultado


def tinta_en_lados(quad, trazos):
    """Recibe un cuadrilátero y una máscara de trazos, y devuelve la mayor fracción de un lado con trazos justo por dentro."""
    h, w = trazos.shape
    centro = quad.mean(axis=0)
    peor = 0.0
    for i in range(4):
        a, b = quad[i], quad[(i + 1) % 4]
        u = (b - a) / np.linalg.norm(b - a)
        n = np.array([u[1], -u[0]])
        if np.dot(n, centro - (a + b) / 2) < 0:
            n = -n  # normal hacia dentro
        t = np.linspace(.03, .97, 150)[:, None]
        pts = a + t * (b - a) + n * 4  # justo dentro del lado: un borde de papel no tiene escritura ahí
        dentro = (pts[:, 0] >= 0) & (pts[:, 0] < w) & (pts[:, 1] >= 0) & (pts[:, 1] < h)
        if dentro.sum() < 30:
            continue
        x = pts[dentro, 0].astype(int)
        y = pts[dentro, 1].astype(int)
        peor = max(peor, float(trazos[y, x].mean()))
    return peor


def detectar_por_lineas(array):
    """Recibe una imagen (array RGB) y devuelve las esquinas del folio buscando sus 4 bordes rectos (None si no hay).

    Sirve cuando el folio apenas se distingue del fondo por brillo o color (papel blanco sobre otros papeles).
    """
    # 1. rectas largas de la imagen reducida
    peq, escala = reducir(array, 800)
    ph, pw = peq.shape[:2]
    gris = cv2.cvtColor(peq, cv2.COLOR_RGB2GRAY)
    suave = cv2.GaussianBlur(gris, (0, 0), 2.0).astype(np.float32)
    bordes = cv2.Canny(cv2.GaussianBlur(gris, (5, 5), 0), 15, 45)
    rectas = lineas_hough(bordes, ph, pw)
    # trazos finos y oscuros (escritura): un borde de folio no pasa por encima de ellos
    trazos = (cv2.morphologyEx(gris, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8)).astype(np.int16) - gris) > 25
    trazos = cv2.dilate(trazos.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0

    # 2. rectas casi horizontales y casi verticales (más los 4 lados de la foto como posibles bordes)
    horizontales = [r for r in rectas if abs(np.sin(r[1])) > .82] + [(0., np.pi / 2), (ph - 1., np.pi / 2)]
    verticales = [r for r in rectas if abs(np.cos(r[1])) > .82] + [(0., 0.), (pw - 1., 0.)]
    y_centro = lambda r: (r[0] - pw / 2 * np.cos(r[1])) / np.sin(r[1])
    x_centro = lambda r: (r[0] - ph / 2 * np.sin(r[1])) / np.cos(r[1])
    horizontales.sort(key=y_centro)
    verticales.sort(key=x_centro)

    def cortar(r1, r2):
        A = np.array([[np.cos(r1[1]), np.sin(r1[1])], [np.cos(r2[1]), np.sin(r2[1])]])
        if abs(np.linalg.det(A)) < .25:
            return None
        return np.linalg.solve(A, [r1[0], r2[0]])

    # 3. se prueba cada pareja de horizontales con cada pareja de verticales
    mejor, mejor_punt = None, 0.0
    tam = np.float32([pw, ph])
    for h1, h2 in itertools.combinations(horizontales, 2):
        if y_centro(h2) - y_centro(h1) < .3 * ph:
            continue
        for v1, v2 in itertools.combinations(verticales, 2):
            if x_centro(v2) - x_centro(v1) < .3 * pw:
                continue
            puntos = [cortar(h1, v1), cortar(h1, v2), cortar(h2, v2), cortar(h2, v1)]
            if any(p is None for p in puntos):
                continue
            q = np.float32(puntos)

            # 4. descarta cuadriláteros imposibles: fuera de la foto, no convexos, sin el centro,
            # demasiado grandes o pequeños, o con proporciones que no son de folio
            if (q < -.15 * tam).any() or (q > 1.15 * tam).any() or not cv2.isContourConvex(q):
                continue
            if cv2.pointPolygonTest(q.reshape(-1, 1, 2), (pw / 2, ph / 2), False) < 0:
                continue
            relleno = np.zeros((ph, pw), np.uint8)
            cv2.fillConvexPoly(relleno, q.astype(np.int32), 255)
            area = (relleno > 0).sum() / (ph * pw)
            if not .25 < area < .95:
                continue
            ancho = (np.linalg.norm(q[1] - q[0]) + np.linalg.norm(q[2] - q[3])) / 2
            alto = (np.linalg.norm(q[3] - q[0]) + np.linalg.norm(q[2] - q[1])) / 2
            if not 1.05 < max(ancho, alto) / min(ancho, alto) < 2.1:
                continue

            # 5. puntuación: los lados visibles deben tener contraste real; los lados pegados al marco valen poco
            if tinta_en_lados(q, trazos) > .10:
                continue
            lados = apoyo_por_contraste(q, suave)
            interiores = [a for a, limite in lados if not limite]
            if len(interiores) < 3 or min(interiores) < .6 or np.mean(interiores) < .7:
                continue
            punt = float(np.mean([.3 if limite else a for a, limite in lados])) + .1 * area
            if punt > mejor_punt:
                mejor, mejor_punt = q, punt

    if mejor is None:
        return None
    return (mejor / escala).astype(np.float32)


def refinar_lados(q, array, banda=.06):
    """Recibe las esquinas y la imagen, y devuelve las esquinas con cada lado colocado sobre el borde real del papel."""
    # 1. color del papel dentro del cuadrilátero y mapa de píxeles que lo parecen
    peq, esc = reducir(array, 1000)
    h, w = peq.shape[:2]
    lab = cv2.cvtColor(cv2.GaussianBlur(peq, (5, 5), 0), cv2.COLOR_RGB2LAB).astype(np.float32)
    q = np.asarray(q, np.float64) * esc
    centro = q.mean(axis=0)
    nucleo = np.zeros((h, w), np.uint8)
    cv2.fillConvexPoly(nucleo, (centro + (q - centro) * .8).astype(np.int32), 255)
    dentro = nucleo > 0
    if dentro.sum() < 500:
        return np.asarray(q / esc, np.float32)
    ref = np.median(lab[dentro], axis=0)
    peso = np.array([.5, 1.0, 1.0], np.float32)
    dist = np.sqrt((((lab - ref) * peso) ** 2).sum(axis=2))
    tol = float(np.clip(np.percentile(dist[dentro], 95) * 1.4, 10, 28))
    papel = (dist < tol).astype(np.uint8) * 255
    papel = cv2.medianBlur(papel, 5)
    papel = cv2.morphologyEx(papel, cv2.MORPH_CLOSE, np.ones((11, 11), np.uint8)) > 0  # la tinta cuenta como papel

    # 2. en unos 70 puntos de cada lado se busca la transición fondo -> papel
    banda_px = banda * max(h, w)
    ss = np.arange(-banda_px, banda_px + 1, 1.0)
    ts = np.linspace(.06, .94, 70)
    ventana = 10
    rectas = []
    for i in range(4):
        a, b = q[i], q[(i + 1) % 4]
        largo = np.linalg.norm(b - a)
        d = (b - a) / largo
        n = np.array([d[1], -d[0]])
        if np.dot(n, centro - (a + b) / 2) < 0:
            n = -n  # normal hacia dentro
        pts_t, pts_s = [], []
        for tt in ts:
            base = a + tt * (b - a)
            xy = base[None, :] + ss[:, None] * n[None, :]
            x = np.round(xy[:, 0]).astype(int)
            y = np.round(xy[:, 1]).astype(int)
            ok = (x >= 0) & (x < w) & (y >= 0) & (y < h)
            perfil = np.where(ok, papel[np.clip(y, 0, h - 1), np.clip(x, 0, w - 1)], np.nan)
            primero = int(np.argmax(ok)) if ok.any() else None
            if primero is None:
                continue
            mejor_j, mejor_sc = None, 0.0
            for j in range(primero + 4, len(ss) - ventana):
                if not ok[j:j + ventana].all():
                    continue
                fuera = perfil[max(primero, j - ventana):j]
                if np.isnan(fuera).any() or len(fuera) < 4:
                    continue
                sc = float(perfil[j:j + ventana].mean() - fuera.mean())
                if sc > mejor_sc:
                    mejor_j, mejor_sc = j, sc
            if mejor_j is not None and mejor_sc > .7:
                pts_t.append(tt)
                pts_s.append(ss[mejor_j])

        # 3. recta robusta por esos puntos (si no hay transición clara, el lado no se toca)
        s0, s1 = 0.0, 0.0
        if len(pts_s) >= 18:
            pts_t, pts_s = np.array(pts_t), np.array(pts_s)
            med = np.median(pts_s)
            mad = np.median(np.abs(pts_s - med))
            bien = np.abs(pts_s - med) <= max(3.0, 2.5 * mad)
            if bien.sum() >= 15:
                beta, alfa = np.polyfit(pts_t[bien], pts_s[bien], 1)
                if abs(beta) <= .06 * largo and abs(alfa) <= banda_px and abs(alfa + beta) <= banda_px:
                    s0, s1 = alfa, alfa + beta
        pa, pb = a + n * s0, b + n * s1
        rectas.append((pa, pb - pa))

    # 4. nuevas esquinas; se descarta el resultado si cambia demasiado el área
    nuevas = cortar_rectas(rectas, 1e-6)
    if nuevas is None:
        return np.asarray(q / esc, np.float32)
    area0 = abs(cv2.contourArea(q.astype(np.float32)))
    area1 = abs(cv2.contourArea(nuevas))
    if not .7 < area1 / max(area0, 1) < 1.3:
        return np.asarray(q / esc, np.float32)
    return nuevas / esc


def ajustar_borde_interior(q, array, maximo=.08):
    """Recibe las esquinas y la imagen, y devuelve las esquinas con los lados metidos hacia dentro si junto a ellos hay una franja que no es papel."""
    # 1. qué píxeles no parecen papel (muy saturados o muy oscuros)
    peq, esc = reducir(array, 800)
    gris = cv2.cvtColor(peq, cv2.COLOR_RGB2GRAY)
    sat = cv2.cvtColor(peq, cv2.COLOR_RGB2HSV)[:, :, 1]
    gh, gw = gris.shape
    q = np.asarray(q, np.float64) * esc
    relleno = np.zeros((gh, gw), np.uint8)
    cv2.fillConvexPoly(relleno, q.astype(np.int32), 255)
    dentro = relleno > 0
    papel = float(np.median(gris[dentro]))
    sat_papel = float(np.median(sat[dentro]))
    no_papel = (sat > max(90, sat_papel + 55)) | (gris < .5 * papel)
    centro = q.mean(axis=0)
    largo = max(np.linalg.norm(q[(i + 1) % 4] - q[i]) for i in range(4))

    def fraccion(a, b, n, desplaz):
        """Fracción de la franja junto al lado que no parece papel."""
        t = np.linspace(.1, .9, 100)[:, None]
        fr = []
        for grosor in (1, 3, 5):  # franja de unos px justo dentro del lado
            pts = a + t * (b - a) + n * (desplaz + grosor)
            x = np.round(pts[:, 0]).astype(int)
            y = np.round(pts[:, 1]).astype(int)
            ok = (x >= 0) & (x < gw) & (y >= 0) & (y < gh)
            if ok.sum() < 30:
                return 0.0
            fr.append(no_papel[y[ok], x[ok]].mean())
        return float(np.mean(fr))

    # 2. cada lado se mete hacia dentro hasta que la franja vuelve a ser papel
    rectas = []
    for i in range(4):
        a, b = q[i], q[(i + 1) % 4]
        d = (b - a) / np.linalg.norm(b - a)
        n = np.array([d[1], -d[0]])
        if np.dot(n, (a + b) / 2 - centro) > 0:
            n = -n  # normal hacia dentro
        s_ = 0.0
        if fraccion(a, b, n, 0) > .2:
            while s_ < maximo * largo and fraccion(a, b, n, s_) > .08:
                s_ += 1.0
            s_ = s_ + 2 if s_ < maximo * largo else 0.0
        rectas.append((a + n * s_, d))

    # 3. nuevas esquinas
    nuevas = cortar_rectas(rectas)
    if nuevas is None:
        return np.asarray(q, np.float32) / esc
    return nuevas / esc


def expandir_por_contenido(q, array, maximo=.05):
    """Recibe las esquinas y la imagen, y devuelve las esquinas con los lados sacados hacia fuera si hay tinta tocando el borde."""
    # 1. qué píxeles son tinta: muy oscuros, más oscuros que su entorno o coloreados
    peq, esc = reducir(array, 800)
    gris = cv2.cvtColor(peq, cv2.COLOR_RGB2GRAY)
    sat = cv2.cvtColor(peq, cv2.COLOR_RGB2HSV)[:, :, 1]
    gh, gw = gris.shape
    q = np.asarray(q, np.float64) * esc
    relleno = np.zeros((gh, gw), np.uint8)
    cv2.fillConvexPoly(relleno, q.astype(np.int32), 255)
    papel = float(np.median(gris[relleno > 0]))
    fondo = cv2.morphologyEx(gris, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    oscuro = (gris < .6 * papel) | ((fondo.astype(np.int16) - gris) > 28) | (sat > 110)
    fondo_oscuro = gris < .6 * papel
    centro = q.mean(axis=0)
    largo = max(np.linalg.norm(q[(i + 1) % 4] - q[i]) for i in range(4))

    def tinta(a, b, n, desplaz, mascara=None):
        """Fracción de la línea paralela al lado (desplazada `desplaz`) que cae sobre la máscara."""
        mascara = oscuro if mascara is None else mascara
        t = np.linspace(.06, .94, 120)[:, None]
        n_px = []
        for grosor in (0, 1, 2):
            p = a + t * (b - a) + n * (desplaz - grosor)
            x = np.round(p[:, 0]).astype(int)
            y = np.round(p[:, 1]).astype(int)
            ok = (x >= 0) & (x < gw) & (y >= 0) & (y < gh)
            if ok.sum() < 30:
                return 0.0
            n_px.append(mascara[y[ok], x[ok]].mean())
        return float(max(n_px))

    # 2. cada lado con tinta tocándolo se saca hacia fuera hasta que la franja queda libre
    rectas = []
    for i in range(4):
        a, b = q[i], q[(i + 1) % 4]
        d = (b - a) / np.linalg.norm(b - a)
        n = np.array([d[1], -d[0]])
        if np.dot(n, (a + b) / 2 - centro) < 0:
            n = -n
        paso, s_, total = max(1.0, .004 * largo), 0.0, 0.0
        f0 = tinta(a, b, n, 0)
        # si justo fuera del lado hay fondo oscuro, el lado ya es el borde del papel
        if tinta(a, b, n, 6, fondo_oscuro) > .4:
            f0 = 0.0
        # la tinta es escasa (<35 % del borde); si casi todo es oscuro es el fondo y no se expande
        if .012 < f0 < .35:
            while s_ < maximo * largo and tinta(a, b, n, s_) > .012:
                s_ += paso
            total = s_ + 2 * paso + .012 * largo if s_ < maximo * largo else 0.0
        rectas.append((a + n * total, d))

    # 3. nuevas esquinas
    nuevas = cortar_rectas(rectas)
    if nuevas is None:
        return np.asarray(q, np.float32) / esc
    return nuevas / esc


def detectar_folio(imagen):
    """Recibe una imagen y devuelve las 4 esquinas del folio (sup-izq, sup-der, inf-der, inf-izq) o None si no lo encuentra."""
    array = np.array(imagen)

    # 1. primero por bordes y, si falla, por el color del papel y, como último recurso, por líneas rectas
    esquinas = detectar_por_bordes(array)
    if esquinas is None:
        esquinas = detectar_por_color(array)
    if esquinas is None:
        esquinas = detectar_por_lineas(array)
    if esquinas is None:
        return None

    # 2. ajuste fino de los lados sobre el borde real del papel
    esquinas = ordenar_esquinas(refinar_lados(esquinas, array))
    esquinas = ordenar_esquinas(ajustar_borde_interior(esquinas, array))
    esquinas = ordenar_esquinas(expandir_por_contenido(esquinas, array))
    return esquinas


# ---------------------------------------------------------------------
# TRANSFORMACIONES
# ---------------------------------------------------------------------
def recortar_a_valido(array, valido):
    """Recibe una imagen y su máscara de píxeles con información, y devuelve la imagen recortada sin relleno negro."""
    t, b, l, r = 0, valido.shape[0], 0, valido.shape[1]
    for _ in range(valido.shape[0] + valido.shape[1]):
        zona = valido[t:b, l:r]
        if zona.size == 0:
            return array
        malos = [(~zona[0]).mean(), (~zona[-1]).mean(),
                 (~zona[:, 0]).mean(), (~zona[:, -1]).mean()]
        k = int(np.argmax(malos))
        if malos[k] <= .002:
            break
        if k == 0: t += 1
        elif k == 1: b -= 1
        elif k == 2: l += 1
        else: r -= 1
    return array[t:b, l:r]


def limpiar_bordes(array, maximo=.015):
    """Recibe una imagen ya enderezada y devuelve la imagen sin las filas/columnas del borde donde todavía se ve fondo."""
    # 1. qué píxeles parecen papel (la tinta cuenta como papel)
    h, w = array.shape[:2]
    lab = cv2.cvtColor(cv2.GaussianBlur(array, (5, 5), 0), cv2.COLOR_RGB2LAB).astype(np.float32)
    centro = (slice(h // 5, 4 * h // 5), slice(w // 5, 4 * w // 5))
    ref = np.median(lab[centro].reshape(-1, 3), axis=0)
    dist = np.sqrt((((lab - ref) * np.array([.5, 1, 1], np.float32)) ** 2).sum(axis=2))
    tol = float(np.clip(np.percentile(dist[centro], 95) * 1.4, 10, 28))
    papel = (dist < tol).astype(np.uint8) * 255
    papel = cv2.morphologyEx(cv2.medianBlur(papel, 5), cv2.MORPH_CLOSE, np.ones((11, 11), np.uint8)) > 0

    # 2. cada lado puede perder como mucho el 1,5 % y solo si más de la mitad de su línea no es papel
    lim = [int(maximo * h), int(maximo * h), int(maximo * w), int(maximo * w)]
    quitado = [0, 0, 0, 0]
    t, b, l, r = 0, h, 0, w
    while True:
        z = papel[t:b, l:r]
        malo = [1 - z[0].mean(), 1 - z[-1].mean(), 1 - z[:, 0].mean(), 1 - z[:, -1].mean()]
        k = max((i for i in range(4) if quitado[i] < lim[i]), key=lambda i: malo[i], default=None)
        if k is None or malo[k] < .5:
            break
        quitado[k] += 1
        if k == 0: t += 1
        elif k == 1: b -= 1
        elif k == 2: l += 1
        else: r -= 1
    return array[t:b, l:r]


def rectificar(imagen, esquinas):
    """Recibe una imagen y las esquinas del folio, y devuelve el folio enderezado y recortado (sin fondo)."""
    array = np.array(imagen)

    # 1. esquinas metidas un poco hacia dentro para no dejar franjas de fondo
    q = ordenar_esquinas(esquinas)
    centro = q.mean(axis=0)
    q = (centro + (q - centro) * (1 - 2 * RECORTE_INTERIOR)).astype(np.float32)

    # 2. tamaño del folio enderezado
    tl, tr, br, bl = q
    ancho = int(round(max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl))))
    alto = int(round(max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr))))

    # 3. transformación de perspectiva
    destino = np.float32([[0, 0], [ancho, 0], [ancho, alto], [0, alto]])
    H = cv2.getPerspectiveTransform(q, destino)
    salida = cv2.warpPerspective(array, H, (ancho, alto), flags=cv2.INTER_CUBIC,
                                 borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))

    # 4. se quitan las zonas que quedaron fuera de la foto original (esquinas cortadas)
    valido = cv2.warpPerspective(np.full(array.shape[:2], 255, np.uint8), H, (ancho, alto),
                                 flags=cv2.INTER_NEAREST) > 0
    valido = cv2.erode(valido.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    salida = recortar_a_valido(salida, valido)

    # 5. último repaso de los bordes
    salida = limpiar_bordes(salida)
    return Image.fromarray(salida)


def tamano_qwen(ancho, alto):
    """Recibe el tamaño de una imagen y devuelve el (ancho, alto) que calcula el procesador de Qwen2.5-VL."""
    # lados múltiplos de 28 y número de píxeles entre MIN_PIXELES y MAX_PIXELES
    w = max(FACTOR, round(ancho / FACTOR) * FACTOR)
    h = max(FACTOR, round(alto / FACTOR) * FACTOR)
    if w * h > MAX_PIXELES:
        b = math.sqrt(ancho * alto / MAX_PIXELES)
        w = max(FACTOR, math.floor(ancho / b / FACTOR) * FACTOR)
        h = max(FACTOR, math.floor(alto / b / FACTOR) * FACTOR)
    elif w * h < MIN_PIXELES:
        b = math.sqrt(MIN_PIXELES / (ancho * alto))
        w = math.ceil(ancho * b / FACTOR) * FACTOR
        h = math.ceil(alto * b / FACTOR) * FACTOR
    return w, h


def realzar_texto(imagen):
    """Recibe una imagen ya preprocesada y devuelve la imagen con la escritura más nítida y oscura sobre un papel uniforme."""
    array = np.array(imagen)
    lab = cv2.cvtColor(array, cv2.COLOR_RGB2LAB)
    luz = lab[:, :, 0].astype(np.float32)
    h, w = luz.shape

    # 1. brillo del papel bajo la escritura: el cierre borra los trazos (más finos que el núcleo)
    # y el suavizado quita los escalones
    k = int(max(25, max(h, w) / 30)) | 1
    fondo = cv2.morphologyEx(luz, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    fondo = cv2.GaussianBlur(fondo, (k, k), 0)
    # las zonas grandes y oscuras (dibujos rellenos) no son sombra: la corrección no pasa de un 33 %
    fondo = np.maximum(fondo, .75 * np.percentile(fondo, 90))

    # 2. se aplana la iluminación: el papel queda uniforme y casi blanco
    plana = np.clip(luz * 245.0 / fondo, 0, 255)

    # 3. se oscurecen los trazos con una curva gamma; cuanto más tenue es la escritura (lápiz), más fuerte
    contraste = 245.0 - float(np.percentile(plana, .5))
    gamma = float(np.interp(contraste, [60, 160], [2.0, 1.3]))
    curva = 255.0 * (plana / 255.0) ** gamma

    # 4. máscara de enfoque: resalta los bordes de las letras sin amplificar la textura del papel
    desenfocada = cv2.GaussianBlur(curva, (0, 0), 1.5)
    diferencia = curva - desenfocada
    diferencia = np.where(np.abs(diferencia) < 4, 0, diferencia)
    nitida = np.clip(curva + .8 * diferencia, 0, 255)

    # 5. el tinte del papel (blanco azulado, amarillento) se neutraliza; la tinta de color se conserva
    a = lab[:, :, 1].astype(np.float32) - 128
    b = lab[:, :, 2].astype(np.float32) - 128
    es_papel = np.clip((luz / fondo - .90) / .08, 0, 1) * np.clip((16 - np.hypot(a, b)) / 6, 0, 1)
    es_papel = cv2.GaussianBlur(es_papel, (0, 0), 1.0)
    lab[:, :, 0] = np.clip(nitida, 0, 255).astype(np.uint8)
    lab[:, :, 1] = np.clip(128 + a * (1 - .8 * es_papel), 0, 255).astype(np.uint8)
    lab[:, :, 2] = np.clip(128 + b * (1 - .8 * es_papel), 0, 255).astype(np.uint8)
    return Image.fromarray(cv2.cvtColor(lab, cv2.COLOR_LAB2RGB))


# ---------------------------------------------------------------------
# FUNCIONES PÚBLICAS
# ---------------------------------------------------------------------
def prepocesamiento(imagen, esquinas=None, realzar=True):
    """Recibe una foto de un folio y devuelve (imagen preprocesada para Qwen, esquinas del folio o None)."""
    # 1. orientación EXIF y paso a RGB (las zonas transparentes se rellenan de blanco)
    imagen = ImageOps.exif_transpose(imagen)
    if imagen.mode in ("RGBA", "LA", "PA") or "transparency" in imagen.info:
        imagen = imagen.convert("RGBA")
        imagen = Image.alpha_composite(Image.new("RGBA", imagen.size, "white"), imagen)
    imagen = imagen.convert("RGB")

    # 2. localiza el folio (o usa las esquinas indicadas a mano: sup-izq, sup-der, inf-der, inf-izq)
    if esquinas is not None:
        esquinas = ordenar_esquinas(esquinas)
    else:
        esquinas = detectar_folio(imagen)

    # 3. endereza y recorta; si no se encuentra el folio, se conserva la foto completa
    resultado = imagen if esquinas is None else rectificar(imagen, esquinas)

    # 4. tamaño exacto que usará Qwen: así el procesador no vuelve a escalar
    # y las cajas salen en píxeles de ESTA imagen
    ancho, alto = resultado.size
    w, h = tamano_qwen(ancho, alto)
    interpolacion = cv2.INTER_AREA if w * h < ancho * alto else cv2.INTER_CUBIC
    resultado = Image.fromarray(cv2.resize(np.array(resultado), (w, h), interpolation=interpolacion))

    # 5. filtros finales para que la escritura se vea mejor (realzar=False los desactiva)
    if realzar:
        resultado = realzar_texto(resultado)
    return resultado, esquinas


def dibujar_marco(imagen, esquinas):
    """Devuelve una copia de la imagen con el marco verde del folio detectado."""
    resultado = imagen.copy()  # no modifica la imagen original
    if esquinas is None:
        return resultado
    dibujo = ImageDraw.Draw(resultado)

    # el grosor se adapta al tamaño de la imagen
    grosor = max(3, max(resultado.size) // 250)
    puntos = [tuple(float(v) for v in p) for p in esquinas]
    dibujo.line(puntos + [puntos[0]], fill=(0, 255, 0), width=grosor, joint="curve")
    return resultado