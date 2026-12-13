// El marcador de la lista se guarda separado del texto para no duplicarlo.
const ESTILOS_LISTA = ["guion", "punto", "estrella", "numero", "letra", "flecha", "check"];


function detectarEstiloLista(texto) {
    let estilo = "guion";

    if (/^\s*\d+[.)]\s+/.test(texto)) {
        estilo = "numero";
    } else if (/^\s*[A-Za-z][.)]\s+/.test(texto)) {
        estilo = "letra";
    } else if (/^\s*[•·]\s+/.test(texto)) {
        estilo = "punto";
    } else if (/^\s*[★*]\s+/.test(texto)) {
        estilo = "estrella";
    } else if (/^\s*(?:→|➜|->)\s+/.test(texto)) {
        estilo = "flecha";
    } else if (/^\s*[✓✔]\s+/.test(texto)) {
        estilo = "check";
    }

    return estilo;
}

function limpiarPrefijoLista(texto) {
    // El marcador se muestra por separado para poder cambiarlo sin tocar el texto.
    const patron = /^\s*(?:\d+[.)]|[A-Za-z][.)]|->|[-–—*•·★→➜✓✔])\s+/;
    return texto.replace(patron, "");
}

function letraDeLista(indice) {
    // Convierte 1, 2, 27... en a, b, aa... para las listas alfabéticas.
    let numero = indice;
    let letras = "";

    while (numero > 0) {
        numero = numero - 1;
        const codigo = 97 + numero % 26;
        letras = String.fromCharCode(codigo) + letras;
        numero = Math.floor(numero / 26);
    }

    return letras + ")";
}

function actualizarMarcadores() {
    // Los elementos consecutivos pueden numerarse juntos; cada bloque elige su estilo.
    let estiloAnterior = "";
    let numero = 0;
    const contenedores = document.querySelectorAll(".bloque");

    for (const contenedor of contenedores) {
        const bloque = contenedor.bloqueDatos;
        const marcador = contenedor.querySelector(".marcador-visual");
        marcador.textContent = "";

        if (bloque.eliminado) {
            continue;
        }

        if (bloque.tipo != "lista") {
            estiloAnterior = "";
            numero = 0;
            continue;
        }

        const estilo = bloque.marcador_lista;

        if (estilo != estiloAnterior || bloque.separacion_antes) {
            numero = 0;
        }

        numero = numero + 1;

        if (estilo == "numero") {
            marcador.textContent = numero + ".";
        } else if (estilo == "letra") {
            marcador.textContent = letraDeLista(numero);
        } else if (estilo == "punto") {
            marcador.textContent = "•";
        } else if (estilo == "estrella") {
            marcador.textContent = "★";
        } else if (estilo == "flecha") {
            marcador.textContent = "→";
        } else if (estilo == "check") {
            marcador.textContent = "✓";
        } else {
            marcador.textContent = "-";
        }

        estiloAnterior = estilo;
    }
}

function actualizarAdvertencias() {
    // Se buscan cajas con las cuatro coordenadas idénticas.
    const repeticiones = new Map();
    const contenedores = document.querySelectorAll(".bloque");

    for (const contenedor of contenedores) {
        const bloque = contenedor.bloqueDatos;

        if (!bloque.eliminado && Array.isArray(bloque.bbox_px)) {
            const clave = JSON.stringify(bloque.bbox_px);

            if (!repeticiones.has(clave)) {
                repeticiones.set(clave, []);
            }

            repeticiones.get(clave).push(contenedor);
        }
    }

    for (const contenedor of contenedores) {
        const bloque = contenedor.bloqueDatos;
        const aviso = contenedor.herramientasBloque.querySelector(".aviso-caja");
        let cantidad = 0;

        if (!bloque.eliminado && Array.isArray(bloque.bbox_px)) {
            const clave = JSON.stringify(bloque.bbox_px);
            cantidad = repeticiones.get(clave).length;
        }

        if (cantidad > 1) {
            contenedor.classList.add("caja-duplicada");
            aviso.hidden = false;
            aviso.textContent = "⚠ Caja compartida (" + cantidad + ")";
            aviso.title = "Hay " + cantidad + " textos asociados a las mismas coordenadas. Revisa la fotografía: pueden ser fragmentos legítimos o un error de segmentación.";
        } else {
            contenedor.classList.remove("caja-duplicada");
            aviso.hidden = true;
            aviso.textContent = "";
            aviso.title = "";
        }
    }
}
