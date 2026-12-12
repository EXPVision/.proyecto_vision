// Cada carga recibe su identificador, incluso si se repite el nombre del archivo.
const elemento = id => document.getElementById(id);
let documentoId;
let carga = 0;
let fotoLocal;
let leyendo = false;
let cargaPendiente = false;   // true si Qwen todavía no está cargado en el servidor
let esquinas = [];
let esquinasAnteriores = [];
let anchoOriginal;
let altoOriginal;
let ajustando = false;
let aplicando = false;
let esquinaActiva = null;

async function respuestaJSON(respuesta) {
    if (!respuesta.ok) {
        let mensaje = "El servidor no pudo completar la operación.";

        try {
            const error = await respuesta.json();

            if (typeof error.detail === "string") {
                mensaje = error.detail;
            } else if (Array.isArray(error.detail)) {
                mensaje = error.detail.map(detalle => detalle.msg).join(". ");
            }

        } catch { /* Se conserva el mensaje si el servidor no envía JSON. */ }

        throw new Error(mensaje);
    }

    return respuesta.json();
}

function esquinasIniciales(datos) {
    if (datos.esquinas) {
        const puntos = datos.esquinas.map(([x, y]) => [
            Math.max(0, Math.min(datos.ancho_px - 1, x)),
            Math.max(0, Math.min(datos.alto_px - 1, y))
        ]);

        // Se comprueba que las cuatro esquinas formen un contorno convexo.
        const giros = puntos.map((a, i) => {
            const b = puntos[(i + 1) % 4];
            const c = puntos[(i + 2) % 4];

            return (b[0] - a[0]) * (c[1] - b[1])
                 - (b[1] - a[1]) * (c[0] - b[0]);
        });

        // Se comprueba la convexidad del contorno.
        const convexo = giros.every(giro => giro > 0) || giros.every(giro => giro < 0);

        // Se calcula el área del cuadrilátero.
        const area = Math.abs(puntos.reduce((suma, a, i) => {
            const b = puntos[(i + 1) % 4];

            return suma + a[0] * b[1] - a[1] * b[0];
        }, 0)) / 2;

        const areaMinima = datos.ancho_px * datos.alto_px * 0.01;

        if (convexo && area >= areaMinima) {
            return puntos;
        }
    }

    // Se propone un contorno rectangular dentro de la fotografía.
    const x = (datos.ancho_px - 1) * 0.05;
    const y = (datos.alto_px - 1) * 0.05;

    return [
        [x, y],
        [datos.ancho_px - 1 - x, y],
        [datos.ancho_px - 1 - x, datos.alto_px - 1 - y],
        [x, datos.alto_px - 1 - y]
    ];
}

function dibujarEsquinas() {
    elemento("poligono").setAttribute("points", esquinas.map(punto => punto.join(",")).join(" "));

    document.querySelectorAll(".esquina").forEach((circulo, indice) => {
        circulo.setAttribute("cx", esquinas[indice][0]);
        circulo.setAttribute("cy", esquinas[indice][1]);
        circulo.setAttribute("r", Math.max(anchoOriginal, altoOriginal) * 0.012);
    });
}

function mostrarAjuste(activo) {
    ajustando = activo;

    elemento("ajuste").toggleAttribute("hidden", !activo);
    elemento("contorno").hidden = activo;
    elemento("ajustar").hidden = activo;
    elemento("aplicar").hidden = !activo;
    elemento("cancelar").hidden = !activo;
    elemento("leer").disabled = activo;
}

async function preparar(archivo) {
    if (!archivo || leyendo || aplicando) return;
    ajustando = false;
    elemento("ajuste").setAttribute("hidden", "");
    elemento("ajustar").hidden = true;
    elemento("aplicar").hidden = true;
    elemento("cancelar").hidden = true;
    const turno = ++carga;
    documentoId = null;
    elemento("leer").disabled = true;
    elemento("leer").textContent = "Reconocer líneas";
    elemento("revisar").hidden = true;
    elemento("contorno").hidden = true;
    elemento("espera").hidden = false;
    elemento("espera").textContent = "Buscando las esquinas…";
    elemento("estado").textContent = "";
    if (fotoLocal) URL.revokeObjectURL(fotoLocal);
    fotoLocal = URL.createObjectURL(archivo);
    elemento("foto").src = fotoLocal;
    elemento("foto").hidden = false;
    const formulario = new FormData();
    formulario.append("imagen", archivo);
    try {
        const datos = await respuestaJSON(await fetch("/api/preparar", {method:"POST", body:formulario}));
        if (turno !== carga) return;
        documentoId = datos.id;
        anchoOriginal = datos.ancho_px;
        altoOriginal = datos.alto_px;
        esquinas = esquinasIniciales(datos);

        elemento("ajustar").hidden = false;
        elemento("contorno").src = "/api/" + documentoId + "/contorno";
        elemento("contorno").hidden = false;
        elemento("espera").hidden = true;
        elemento("ajustar").disabled = false;

        if (datos.detectado) {
            elemento("leer").textContent = "Reconocer líneas";
            elemento("estado").textContent = "Comprueba el contorno antes de reconocer las líneas.";
        } else {
            elemento("leer").textContent = "Reconocer foto completa";
            elemento("estado").textContent = datos.aviso;
        }
        elemento("leer").disabled = false;
    } catch (error) {
        if (turno === carga) elemento("espera").textContent = error.message;
    }
}

elemento("ajustar").onclick = () => {
    esquinasAnteriores = esquinas.map(punto => [...punto]);
    const svg = elemento("ajuste");

    svg.setAttribute("viewBox", `0 0 ${anchoOriginal} ${altoOriginal}`);

    const imagen = elemento("imagen-ajuste");

    imagen.setAttribute("href", "/api/" + documentoId + "/original");
    imagen.setAttribute("width", anchoOriginal);
    imagen.setAttribute("height", altoOriginal);

    dibujarEsquinas();
    mostrarAjuste(true);

    elemento("estado").textContent = "Arrastra las cuatro esquinas hasta los límites del folio.";
};

document.querySelectorAll(".esquina").forEach(circulo => {
    circulo.onpointerdown = evento => {
        if (aplicando) return;

        esquinaActiva = Number(circulo.dataset.indice);
        circulo.setPointerCapture(evento.pointerId);
    };
});

elemento("ajuste").onpointermove = evento => {
    if (esquinaActiva === null || aplicando) return;

    const svg = elemento("ajuste");
    const punto = svg.createSVGPoint();

    punto.x = evento.clientX;
    punto.y = evento.clientY;

    // Se convierten las coordenadas de la pantalla en píxeles de la fotografía.
    const posicion = punto.matrixTransform(svg.getScreenCTM().inverse());

    esquinas[esquinaActiva] = [
        Math.max(0, Math.min(anchoOriginal - 1, posicion.x)),
        Math.max(0, Math.min(altoOriginal - 1, posicion.y))
    ];

    dibujarEsquinas();
};

elemento("ajuste").onpointerup = () => {
    esquinaActiva = null;
};

elemento("ajuste").onpointercancel = () => {
    esquinaActiva = null;
};

elemento("cancelar").onclick = () => {
    esquinas = esquinasAnteriores;
    esquinaActiva = null;
    mostrarAjuste(false);
    elemento("estado").textContent = "Se conserva el contorno aplicado anteriormente.";
};

elemento("aplicar").onclick = async () => {
    aplicando = true;
    elemento("aplicar").disabled = true;
    elemento("cancelar").disabled = true;
    elemento("archivo").disabled = true;
    elemento("estado").textContent = "Corrigiendo el contorno...";

    try {
        const ruta = "/api/" + documentoId + "/contorno";

        const datos = await respuestaJSON(await fetch(ruta, {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify(esquinas)
        }));

        esquinas = datos.esquinas;

        elemento("contorno").src = ruta + "?t=" + Date.now();
        elemento("leer").textContent = "Reconocer líneas";

        mostrarAjuste(false);

        elemento("estado").textContent = "Contorno corregido. Ya puedes reconocer el documento.";

    } catch (error) {
        elemento("estado").textContent = error.message;

    } finally {
        aplicando = false;
        elemento("aplicar").disabled = false;
        elemento("cancelar").disabled = false;
        elemento("archivo").disabled = false;
    }
};

elemento("archivo").onchange = evento => {
    const archivo = evento.target.files[0];
    evento.target.value = "";
    preparar(archivo);
};
const zona = elemento("zona");
zona.ondragover = evento => { evento.preventDefault(); zona.classList.add("activa"); };
zona.ondragleave = () => zona.classList.remove("activa");
zona.ondrop = evento => {
    evento.preventDefault();
    zona.classList.remove("activa");
    preparar(evento.dataTransfer.files[0]);
};
elemento("leer").onclick = async () => {
    leyendo = true;
    elemento("ajustar").disabled = true;
    elemento("archivo").disabled = true;
    elemento("leer").disabled = true;
    elemento("leer").textContent = "Procesando...";
    elemento("estado").textContent = "Reconociendo el documento...";

    if (cargaPendiente) {
        elemento("estado").textContent += " La primera carga del modelo puede tardar más de lo habitual.";
    }

    try {
        const ruta = "/api/" + documentoId + "/reconocer";
        const datos = await respuestaJSON(await fetch(ruta, {method: "POST"}));

        elemento("equipo").textContent = datos.modelo;

        let resumen = datos.lineas + " líneas · " + datos.segundos + " s";

        if (datos.pico !== null) {
            resumen += " · Pico de VRAM de PyTorch " + datos.pico + " GiB";
        }

        elemento("estado").textContent = resumen;
        elemento("leer").textContent = "Reconocimiento completado";
        elemento("revisar").href = "/documentos/" + documentoId + "/";
        elemento("revisar").hidden = false;

    } catch (error) {
        elemento("estado").textContent = error.message;
        elemento("leer").textContent = "Reintentar reconocimiento";
        elemento("leer").disabled = false;
        elemento("ajustar").disabled = false;

    } finally {
        leyendo = false;
        elemento("archivo").disabled = false;
        actualizarCarga();
    }
};
function actualizarCarga() {
    return fetch("/api/equipo").then(respuestaJSON).then(datos => {
        cargaPendiente = datos.carga_pendiente;
        return datos;
    });
}

actualizarCarga().then(datos => {
    elemento("equipo").textContent = datos.equipo;
}).catch(() => { elemento("equipo").textContent = "Equipo sin identificar"; });
