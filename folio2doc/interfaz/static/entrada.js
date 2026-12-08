// Cada carga recibe su identificador, incluso si se repite el nombre del archivo.
const elemento = id => document.getElementById(id);
let documentoId;
let carga = 0;
let fotoLocal;
let leyendo = false;

async function respuestaJSON(respuesta) {
    if (!respuesta.ok) {
        let mensaje = "El servidor no pudo completar la operación.";
        try {
            const error = await respuesta.json();
            if (error.detail) mensaje = error.detail;
        } catch { /* Se conserva el mensaje si el servidor no envía JSON. */ }
        throw new Error(mensaje);
    }
    return respuesta.json();
}

async function preparar(archivo) {
    if (!archivo || leyendo) return;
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
        elemento("contorno").src = "/api/" + documentoId + "/contorno";
        elemento("contorno").hidden = false;
        elemento("espera").hidden = true;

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
    elemento("archivo").disabled = true;
    elemento("leer").disabled = true;
    elemento("leer").textContent = "Procesando...";
    elemento("estado").textContent = "Reconociendo el documento. La primera carga del modelo puede tardar más de lo habitual.";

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

    } finally {
        leyendo = false;
        elemento("archivo").disabled = false;
    }
};
fetch("/api/equipo").then(respuestaJSON).then(datos => {
    elemento("equipo").textContent = datos.equipo;
}).catch(() => { elemento("equipo").textContent = "Equipo sin identificar"; });
