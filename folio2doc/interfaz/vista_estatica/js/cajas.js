// Creación y selección de regiones en la fotografía.

function cambiarModoAnadir(activar) {
    modoAnadir = activar;
    const boton = document.getElementById("anadir");
    const foto = document.querySelector(".foto");
    const instruccion = document.getElementById("instruccion-foto");

    boton.classList.toggle("activo", activar);
    boton.setAttribute("aria-pressed", String(activar));
    foto.classList.toggle("creando", activar);
    instruccion.classList.toggle("activo", activar);

    if (activar) {
        instruccion.textContent = "Haz clic en el punto de la foto donde empieza el texto nuevo. Podrás ajustar la caja después.";
    } else {
        instruccion.textContent = "Selecciona un fragmento del documento para ver su región. Para añadir texto, pulsa «Añadir caja» y luego haz clic donde empieza en la fotografía.";
    }
}

function alturaHabitual() {
    const alturas = [];

    for (const bloque of documento.bloques) {
        if (bloque.bbox_px) {
            const alto = bloque.bbox_px[3] - bloque.bbox_px[1];
            if (alto > 0) {
                alturas.push(alto);
            }
        }
    }

    alturas.sort(function (a, b) { return a - b; });
    let resultado = 40;

    if (alturas.length > 0) {
        const indice = Math.floor(alturas.length / 2);
        resultado = alturas[indice];
    }

    return Math.max(12, Math.round(resultado));
}

function colocarBloque(bloque, contenedor) {
    // El nuevo texto se coloca entre los renglones según su posición vertical.
    const indiceActual = documento.bloques.indexOf(bloque);

    if (indiceActual >= 0) {
        documento.bloques.splice(indiceActual, 1);
    }

    let indice = documento.bloques.length;
    const y = bloque.bbox_px[1];

    for (let i = 0; i < documento.bloques.length; i++) {
        const existente = documento.bloques[i];

        if (existente.bbox_px) {
            if (existente.bbox_px[1] > y) {
                indice = i;
                break;
            }
        }
    }

    documento.bloques.splice(indice, 0, bloque);
    const hoja = document.getElementById("documento");

    if (contenedor.parentElement === hoja) {
        hoja.removeChild(contenedor);
    }

    const contenedores = hoja.querySelectorAll(".bloque");

    if (indice < contenedores.length) {
        hoja.insertBefore(contenedor, contenedores[indice]);
    } else {
        hoja.appendChild(contenedor);
    }
}

function agregarCaja(evento) {
    if (!modoAnadir || !documento) {
        return;
    }

    const imagen = document.getElementById("imagen");
    const rectangulo = imagen.getBoundingClientRect();
    const anchoImagen = documento.pagina.ancho_px;
    const altoImagen = documento.pagina.alto_px;

    if (rectangulo.width <= 0 || rectangulo.height <= 0) {
        return;
    }

    // Las coordenadas de pantalla se convierten a píxeles de la foto original.
    const x = Math.round((evento.clientX - rectangulo.left) / rectangulo.width * anchoImagen);
    const y = Math.round((evento.clientY - rectangulo.top) / rectangulo.height * altoImagen);
    const x1 = Math.min(anchoImagen - 1, Math.max(0, x));
    const y1 = Math.min(altoImagen - 1, Math.max(0, y));

    // La caja llega hasta el margen derecho, con una altura inicial aproximada.
    const margenDerecho = Math.round(anchoImagen * 0.04);
    const x2 = Math.min(anchoImagen, Math.max(x1 + 1, anchoImagen - margenDerecho));
    const y2 = Math.min(altoImagen, y1 + alturaHabitual());

    const bloque = {
        id_bloque: "nuevo_" + Date.now().toString(36) + "_" + Math.random().toString(36).slice(2),
        creado_manualmente: true,
        tipo: "texto",
        texto: "",
        lineas_ids: [],
        fragmento_id: 1,
        bbox_px: [x1, y1, x2, y2],
        separacion_antes: false,
        eliminado: false,
        requiere_revision: false,
        revisada: true
    };

    const contenedor = crearBloque(bloque);
    colocarBloque(bloque, contenedor);

    cambiarModoAnadir(false);
    actualizarVisibilidad();
    mostrarRegion(bloque, contenedor);
    marcarCambios();
    contenedor.scrollIntoView({ block: "center", behavior: "smooth" });
    contenedor.querySelector(".contenido").focus();
}

function mostrarRegion(bloque, elemento) {
    const marco = document.getElementById("marco");
    const elementos = document.querySelectorAll(".bloque");

    for (const otro of elementos) {
        otro.classList.remove("seleccionado");
    }

    elemento.classList.add("seleccionado");

    const fragmentos = [bloque];
    for (const fragmento of documento.bloques) {
        if (fragmento.unido_a === bloque.id_bloque) {
            fragmentos.push(fragmento);
        }
    }
    const regiones = fragmentos.map(fragmento => fragmento.bbox_px).filter(Array.isArray);
    if (fragmentos.length > 1) {
        const lineasSinCaja = new Set(
            fragmentos.filter(fragmento => !fragmento.bbox_px).flatMap(fragmento => fragmento.lineas_ids)
        );
        for (const linea of documento.lineas) {
            if (lineasSinCaja.has(linea.id)) {
                regiones.push(linea.bbox_px);
            }
        }
    }

    if (regiones.length === 0) {
        marco.style.display = "none";
    } else {
        const caja = [
            Math.min(...regiones.map(region => region[0])),
            Math.min(...regiones.map(region => region[1])),
            Math.max(...regiones.map(region => region[2])),
            Math.max(...regiones.map(region => region[3]))
        ];
        const ancho = documento.pagina.ancho_px;
        const alto = documento.pagina.alto_px;

        marco.style.left = (caja[0] / ancho * 100) + "%";
        marco.style.top = (caja[1] / alto * 100) + "%";
        marco.style.width = ((caja[2] - caja[0]) / ancho * 100) + "%";
        marco.style.height = ((caja[3] - caja[1]) / alto * 100) + "%";
        marco.style.display = "block";
    }
}

function crearAjustesCaja(bloque, contenedor) {
    const ajustes = document.createElement("div");
    ajustes.className = "ajustes-caja";
    const campos = [];
    const nombres = ["X", "Y", "Ancho", "Alto"];
    const caja = bloque.bbox_px;
    const valores = [caja[0], caja[1], caja[2] - caja[0], caja[3] - caja[1]];

    for (let indice = 0; indice < nombres.length; indice++) {
        const etiqueta = document.createElement("label");
        etiqueta.textContent = nombres[indice];
        const entrada = document.createElement("input");
        entrada.type = "number";
        entrada.min = "0";
        entrada.step = "1";
        entrada.value = valores[indice];
        etiqueta.appendChild(entrada);
        ajustes.appendChild(etiqueta);
        campos.push(entrada);
    }

    function actualizarCaja() {
        const anchoMaximo = documento.pagina.ancho_px;
        const altoMaximo = documento.pagina.alto_px;
        const valores = [];

        for (const campo of campos) {
            const numero = Number(campo.value);
            if (!Number.isFinite(numero)) {
                indicarEstado("Las coordenadas deben ser números.");
                return;
            }
            valores.push(Math.round(numero));
        }

        const x1 = Math.min(anchoMaximo - 1, Math.max(0, valores[0]));
        const y1 = Math.min(altoMaximo - 1, Math.max(0, valores[1]));
        const ancho = Math.min(anchoMaximo - x1, Math.max(1, valores[2]));
        const alto = Math.min(altoMaximo - y1, Math.max(1, valores[3]));
        bloque.bbox_px = [x1, y1, x1 + ancho, y1 + alto];

        campos[0].value = x1;
        campos[1].value = y1;
        campos[2].value = ancho;
        campos[3].value = alto;

        colocarBloque(bloque, contenedor);
        actualizarVisibilidad();
        mostrarRegion(bloque, contenedor);
        marcarCambios();
    }

    for (const campo of campos) {
        campo.addEventListener("change", actualizarCaja);
    }

    // Evita que el clic en los campos afecte a la selección del texto.
    ajustes.addEventListener("click", function (evento) {
        evento.stopPropagation();
    });
    return ajustes;
}
