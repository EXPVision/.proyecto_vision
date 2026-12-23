// Cada carga recibe su identificador, incluso si se repite el nombre del archivo.
const elemento = id => document.getElementById(id);

let documentoId;
let carga = 0;
let fotoLocal;
let leyendo = false;
let cargaPendiente = false;   // true si Qwen todavía no está cargado en el servidor
let soloCajas = false;
let esquinas = [];
let esquinasAnteriores = [];
let anchoOriginal;
let altoOriginal;
let ajustando = false;
let aplicando = false;
let esquinaActiva = null;
let vista = "contorno";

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

    const escala = elemento("ajuste").getScreenCTM()?.a;

    document.querySelectorAll(".esquina").forEach((circulo, indice) => {
        circulo.setAttribute("cx", esquinas[indice][0]);
        circulo.setAttribute("cy", esquinas[indice][1]);
        if (escala > 0) circulo.setAttribute("r", 8 / escala);
    });
}

function mostrarVista() {
    const preparada = Boolean(documentoId);
    const contorno = vista === "contorno";
    const error = preparada && !ajustando && elemento(vista).hasAttribute("data-error");

    elemento("vista-vacia").hidden = preparada;
    elemento("contorno").hidden = !preparada || !contorno || ajustando || error;
    elemento("rectificada").hidden = !preparada || contorno || error;
    elemento("error-vista").hidden = !error;
    
    if (error) {
        elemento("mensaje-vista").textContent = contorno
            ? "No se pudo cargar el contorno."
            : "No se pudo cargar el folio rectificado.";
    }
    
    elemento("ajuste").toggleAttribute("hidden", !ajustando);
    elemento("ajustar").hidden = !preparada || !contorno || ajustando;
    elemento("aplicar").hidden = !ajustando;
    elemento("cancelar").hidden = !ajustando;
    elemento("ver-contorno").disabled = !preparada || ajustando || leyendo;
    elemento("ver-rectificada").disabled = !preparada || ajustando || leyendo;
    elemento("ver-contorno").setAttribute("aria-pressed", contorno);
    elemento("ver-rectificada").setAttribute("aria-pressed", !contorno);
}

function mostrarAjuste(activo) {
    ajustando = activo;
    mostrarVista();
    elemento("leer").disabled = activo;
}

function actualizarVistas() {
    cargarVista("contorno");
    cargarVista("rectificada");
}

function cargarVista(nombre) {
    const imagen = elemento(nombre);
    imagen.removeAttribute("data-error");
    imagen.src = "/api/" + documentoId + "/" + nombre + "?t=" + Date.now();
}

for (const nombre of ["contorno", "rectificada"]) {
    elemento(nombre).addEventListener("error", evento => {
        evento.currentTarget.setAttribute("data-error", "");
        mostrarVista();
    });
}

elemento("recargar-vista").onclick = () => {
    cargarVista(vista);
    mostrarVista();
    elemento("ver-" + vista).focus();
};

function mostrarFoto(visible) {
    elemento("foto").hidden = !visible;
    elemento("datos-foto").hidden = !visible;
    elemento("cambiar-foto").hidden = !visible;
    elemento("cargar-foto").hidden = visible;
}

function bloquearCarga(bloqueada) {
    elemento("archivo").disabled = bloqueada;
    elemento("cambiar-foto").disabled = bloqueada;
    elemento("seleccionar-foto").disabled = bloqueada;
}

async function preparar(archivo) {
    if (!archivo || leyendo || aplicando) return;
    
    ajustando = false;
    esquinaActiva = null;
    vista = "contorno";
    const turno = ++carga;
    documentoId = null;
    
    elemento("leer").disabled = true;
    elemento("texto-leer").textContent = "Reconocer líneas";
    elemento("revisar").hidden = true;
    mostrarVista();
    elemento("espera").textContent = "Buscando las esquinas…";
    elemento("espera").dataset.estado = "procesando";
    elemento("estado").textContent = "";
    
    delete elemento("estado").dataset.estado;
    
    if (fotoLocal) URL.revokeObjectURL(fotoLocal);
    
    fotoLocal = URL.createObjectURL(archivo);
    
    elemento("foto").src = fotoLocal;
    elemento("nombre-foto").textContent = archivo.name;
    elemento("nombre-foto").title = archivo.name;
    elemento("dimensiones-foto").textContent = "";
    mostrarFoto(true);
    
    const formulario = new FormData();
    formulario.append("imagen", archivo);
    
    try {
        const datos = await respuestaJSON(await fetch("/api/preparar", {method:"POST", body:formulario}));
        if (turno !== carga) return;
        documentoId = datos.id;
        anchoOriginal = datos.ancho_px;
        altoOriginal = datos.alto_px;
        esquinas = esquinasIniciales(datos);

        elemento("dimensiones-foto").textContent = anchoOriginal + " × " + altoOriginal + " px";
        actualizarVistas();
        mostrarVista();
        elemento("ajustar").disabled = false;

        if (datos.detectado) {
            elemento("estado").textContent = "Comprueba el contorno antes de reconocer las líneas.";
        } else {
            elemento("texto-leer").textContent = "Reconocer foto completa";
            elemento("estado").textContent = datos.aviso;
        }

        elemento("leer").disabled = false;
    
    } catch (error) {
        if (turno === carga) {
            mostrarFoto(false);
            URL.revokeObjectURL(fotoLocal);
            fotoLocal = null;
            elemento("foto").removeAttribute("src");
            elemento("espera").textContent = error.message;
            elemento("espera").dataset.estado = "error";
        }
    }
}

elemento("ver-contorno").onclick = () => {
    vista = "contorno";
    mostrarVista();
};

elemento("ver-rectificada").onclick = () => {
    vista = "rectificada";
    mostrarVista();
};

elemento("ajustar").onclick = () => {
    esquinasAnteriores = esquinas.map(punto => [...punto]);
    const svg = elemento("ajuste");

    svg.setAttribute("viewBox", `0 0 ${anchoOriginal} ${altoOriginal}`);

    const imagen = elemento("imagen-ajuste");

    imagen.setAttribute("href", "/api/" + documentoId + "/original");
    imagen.setAttribute("width", anchoOriginal);
    imagen.setAttribute("height", altoOriginal);

    mostrarAjuste(true);
    dibujarEsquinas();

    elemento("estado").textContent = "Arrastra las cuatro esquinas hasta los límites del folio.";
    delete elemento("estado").dataset.estado;
};

new ResizeObserver(() => {
    if (ajustando) dibujarEsquinas();
}).observe(elemento("ajuste"));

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
    delete elemento("estado").dataset.estado;
};

elemento("aplicar").onclick = async () => {
    aplicando = true;
    elemento("aplicar").disabled = true;
    elemento("cancelar").disabled = true;
    bloquearCarga(true);
    elemento("estado").textContent = "Corrigiendo el contorno...";
    elemento("estado").dataset.estado = "procesando";

    try {
        const ruta = "/api/" + documentoId + "/contorno";

        const datos = await respuestaJSON(await fetch(ruta, {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify(esquinas)
        }));

        esquinas = datos.esquinas;

        actualizarVistas();
        elemento("texto-leer").textContent = "Reconocer líneas";

        mostrarAjuste(false);

        elemento("estado").textContent = "Contorno corregido. Ya puedes reconocer el documento.";
        delete elemento("estado").dataset.estado;

    } catch (error) {
        elemento("estado").textContent = error.message;
        elemento("estado").dataset.estado = "error";

    } finally {
        aplicando = false;
        elemento("aplicar").disabled = false;
        elemento("cancelar").disabled = false;
        bloquearCarga(false);
    }
};

elemento("seleccionar-foto").onclick = elemento("cambiar-foto").onclick = () => elemento("archivo").click();

elemento("archivo").onchange = evento => {
    const archivo = evento.target.files[0];
    evento.target.value = "";
    preparar(archivo);
};

const zona = elemento("zona");

zona.ondragover = evento => {
    evento.preventDefault();
    evento.dataTransfer.dropEffect = leyendo || aplicando ? "none" : "copy";
    if (!leyendo && !aplicando) zona.classList.add("activa");
};

zona.ondragleave = evento => {
    if (!zona.contains(evento.relatedTarget)) zona.classList.remove("activa");
};

zona.ondrop = evento => {
    evento.preventDefault();
    zona.classList.remove("activa");
    preparar(evento.dataTransfer.files[0]);
};

elemento("leer").onclick = async () => {
    leyendo = true;
    mostrarVista();
    elemento("ajustar").disabled = true;
    bloquearCarga(true);
    elemento("leer").disabled = true;
    elemento("texto-leer").textContent = "Procesando...";
    elemento("estado").textContent = "Procesando el folio…";
    elemento("estado").dataset.estado = "procesando";

    actualizarMensajeReconocimiento();
    const modal = elemento("modal-reconocimiento");
    modal.showModal();
    let siguiente = elemento("leer");

    try {
        const ruta = "/api/" + documentoId + "/reconocer";
        const datos = await respuestaJSON(await fetch(ruta, {method: "POST"}));

        let resumen = datos.lineas + " líneas · " + datos.segundos + " s";

        if (datos.pico !== null) {
            resumen += " · Pico de VRAM de PyTorch " + datos.pico + " GiB";
        }

        elemento("estado").textContent = resumen;
        delete elemento("estado").dataset.estado;
        elemento("texto-leer").textContent = "Reconocimiento completado";
        elemento("revisar").href = "/documentos/" + documentoId + "/";
        elemento("revisar").hidden = false;
        siguiente = elemento("revisar");

    } catch (error) {
        elemento("estado").textContent = error.message;
        elemento("estado").dataset.estado = "error";
        elemento("texto-leer").textContent = "Reintentar reconocimiento";
        elemento("leer").disabled = false;
        elemento("ajustar").disabled = false;

    } finally {
        leyendo = false;
        bloquearCarga(false);
        mostrarVista();
        modal.close();
        siguiente.focus({preventScroll: true});
        actualizarCarga().catch(() => { /* Se conserva la información del equipo. */ });
    }
};

elemento("modal-reconocimiento").addEventListener("cancel", evento => evento.preventDefault());

function actualizarMensajeReconocimiento() {
    elemento("titulo-reconocimiento").textContent = soloCajas ? "Detectando líneas" : "Reconociendo el folio";
    elemento("mensaje-reconocimiento").textContent = soloCajas
        ? "Se están localizando las cajas para la transcripción manual."
        : cargaPendiente
            ? "Esta solicitud puede incluir la carga del modelo de transcripción."
            : "Se están procesando las líneas manuscritas.";
}

function actualizarCarga() {
    return fetch("/api/equipo").then(respuestaJSON).then(datos => {
        cargaPendiente = datos.carga_pendiente;
        // Se comprueba si está activado el modo solo cajas.
        soloCajas = datos.equipo === "Solo cajas · transcripción manual";
        if (leyendo) actualizarMensajeReconocimiento();
        return datos;
    });
}

actualizarCarga().then(datos => {
    elemento("equipo").textContent = datos.equipo;
}).catch(() => { elemento("equipo").textContent = "Equipo sin identificar"; });

elemento("como-funciona").addEventListener("click", async evento => {
    if (evento.ctrlKey || evento.metaKey || evento.shiftKey || evento.altKey) return;
    evento.preventDefault();
    const enlace = evento.currentTarget;
    const contenido = elemento("contenido-ayuda");
    const estado = elemento("estado-ayuda");
    const alternativa = elemento("ayuda-aparte");

    elemento("modal-ayuda").showModal();
    if (contenido.firstElementChild || estado.getAttribute("aria-busy") === "true") return;

    estado.textContent = "Cargando las etapas…";
    estado.setAttribute("aria-busy", "true");
    alternativa.hidden = true;

    try {
        const respuesta = await fetch(enlace.href);

        if (!respuesta.ok) throw new Error();

        const pagina = new DOMParser().parseFromString(await respuesta.text(), "text/html");
        const etapas = pagina.querySelector(".etapas-flujo");

        if (!etapas) throw new Error();
        
        contenido.appendChild(etapas);
        estado.hidden = true;
    } catch {
        estado.textContent = "No se pudo cargar la ayuda.";
        alternativa.hidden = false;
    } finally {
        estado.removeAttribute("aria-busy");
    }
});
