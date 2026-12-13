// Carga del documento y acciones de guardar y exportar.
function obtenerConfiguracion() {
    return {
        fuente: document.getElementById("fuente-documento").value,
        tamano_pt: Number(document.getElementById("tamano-letra").value),
        tamano_folio: document.getElementById("tamano-folio").value,
        numerar_paginas: document.getElementById("numerar-paginas").checked
    };
}

function mostrarFormato() {
    const configuracion = obtenerConfiguracion();
    const hoja = document.getElementById("documento");

    const tamanos = {
        A3: [297, 420],
        A4: [210, 297],
        A5: [148, 210],
        Carta: [215.9, 279.4]
    };

    let [ancho, alto] = tamanos[configuracion.tamano_folio];

    if (documento.pagina.orientacion === "horizontal") {
        [ancho, alto] = [alto, ancho];
    }

    hoja.style.fontFamily = configuracion.fuente;
    hoja.style.fontSize = configuracion.tamano_pt + "pt";
    hoja.style.width = `min(${ancho}mm, 100%)`;
    hoja.style.minHeight = alto + "mm";
}

function cargarFormato() {
    document.getElementById("fuente-documento").value = documento.estilo.fuente;
    document.getElementById("tamano-letra").value = documento.estilo.tamano_pt;
    document.getElementById("tamano-folio").value = documento.pagina.tamano;
    document.getElementById("numerar-paginas").checked = documento.estilo.numerar_paginas ?? true;
    mostrarFormato();
}

async function enviarCambios(ruta, datos) {
    const columnas = document.querySelector(".columnas");
    const controles = ["anadir", "guardar", "formato", "exportar"].map(id => document.getElementById(id));
    document.getElementById("archivo").hidden = true;
    columnas.inert = true;
    controles.forEach(control => { control.disabled = true; });
    try {
        const respuesta = await fetch(ruta, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(datos)
        });
        const resultado = await respuesta.json();

        if (!respuesta.ok) {
            throw new Error(resultado.error);
        }

        cambiosPendientes = false;
        return resultado;
    } finally {
        columnas.inert = false;
        controles.forEach(control => { control.disabled = false; });
    }
}

async function guardar() {
    try {
        indicarEstado("Guardando...");
        const resultado = await enviarCambios("guardar", {
            bloques: documento.bloques,
            configuracion: obtenerConfiguracion()
        });
        indicarEstado("Guardado: " + resultado.archivo);
    } catch (error) {
        indicarEstado("Error: " + error.message);
    }
}

async function exportar() {
    try {
        indicarEstado("Exportando...");
        const formato = document.getElementById("formato").value;
        const resultado = await enviarCambios("exportar", {
            bloques: documento.bloques,
            formato: formato,
            configuracion: obtenerConfiguracion()
        });
        indicarEstado("Exportado: " + resultado.archivo);
        document.getElementById("archivo").hidden = false;
    } catch (error) {
        indicarEstado("Error: " + error.message);
    }
}

async function iniciar() {
    try {
        const respuesta = await fetch("datos");
        if (!respuesta.ok) {
            throw new Error("No se pudo cargar el documento.");
        }
        documento = await respuesta.json();
        cargarFormato();
        if (documento.reconocimiento) {
            const datos = documento.reconocimiento;
            let resumen = datos.modelo + " · " + datos.lineas + " líneas";
            if (datos.segundos !== null) {                      // En la versión --mock no aparecen ni los segundos
                resumen += " · " + datos.segundos + " s";
            }
            if (datos.pico !== null) {                          // ni el pico de PyTorch
                resumen += " · Pico PyTorch " + datos.pico + " GiB";
            }
            document.getElementById("fuentes").textContent = resumen;
            document.getElementById("nueva-foto").hidden = false;
        }

        const contenedor = document.getElementById("documento");
        for (const bloque of documento.bloques) {
            contenedor.appendChild(crearBloque(bloque));
        }
        actualizarVisibilidad();

        const selectorFormato = document.getElementById("formato");
        for (const formato of documento.formatos) {
            const opcion = document.createElement("option");
            opcion.value = formato;
            opcion.textContent = formato.toUpperCase();
            selectorFormato.appendChild(opcion);
        }

        indicarEstado("Documento listo para revisar");
        document.getElementById("archivo").hidden = !documento.exportacion_disponible;
    } catch (error) {
        indicarEstado("Error al cargar: " + error.message);
    }
}

document.getElementById("anadir").addEventListener("click", function () {
    cambiarModoAnadir(!modoAnadir);
});
document.getElementById("imagen").addEventListener("click", agregarCaja);
document.getElementById("guardar").addEventListener("click", guardar);
document.getElementById("exportar").addEventListener("click", exportar);
document.getElementById("mostrar-eliminados").addEventListener("change", actualizarVisibilidad);

window.addEventListener("beforeunload", function (evento) {
    if (cambiosPendientes) {
        evento.preventDefault();
    }
});

// Los cambios de formato se reflejan inmediatamente en el editor.
document.querySelectorAll(".formato-documento select, .formato-documento input").forEach(selector => {
    selector.addEventListener("change", () => {
        if (!documento) return;
        mostrarFormato();
        marcarCambios();
    });
});

iniciar();
