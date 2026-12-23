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
    const controles = ["anadir", "guardar", "exportar"].map(id => document.getElementById(id));
    const enlace = document.getElementById("archivo");
    enlace.hidden = true;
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
    
    } catch (error) {
        try {
            const respuesta = await fetch("datos", {cache: "no-store", signal: AbortSignal.timeout(5000)});
            if (respuesta.ok) {
                const {exportacion_disponible: disponible} = await respuesta.json();
                enlace.hidden = cambiosPendientes || disponible !== true;
            }
        } catch {
            // Si no se puede comprobar la exportación, el enlace permanece oculto.
        }

        throw error;

    } finally {
        columnas.inert = false;
        controles.forEach(control => { control.disabled = false; });
    }
}

async function guardar() {
    try {
        indicarEstado("Guardando...", "procesando");
        
        const resultado = await enviarCambios("guardar", {
            bloques: documento.bloques,
            configuracion: obtenerConfiguracion()
        });
        
        indicarEstado("Guardado · " + nombreArchivo(resultado.archivo), "guardado");
    
    } catch (error) {
        indicarEstado("Error: " + error.message, "error");
    }
}

function nombreArchivo(ruta) {
    return ruta.split(/[\\/]/).at(-1);
}

async function exportar(formato) {
    try {
        indicarEstado("Exportando...", "procesando");

        const resultado = await enviarCambios("exportar", {
            bloques: documento.bloques,
            formato: formato,
            configuracion: obtenerConfiguracion()
        });

        indicarEstado("Exportado correctamente · " + nombreArchivo(resultado.archivo), "guardado");
        document.getElementById("archivo").hidden = false;
    
    } catch (error) {
        indicarEstado("Error: " + error.message, "error");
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

            // En modo solo cajas se registra el tiempo, pero no el pico de VRAM.
            if (datos.segundos !== null) {
                resumen += " · " + datos.segundos + " s";
            }

            if (datos.pico !== null) {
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

        for (const opcion of formularioExportacion.elements.formato) {
            opcion.disabled = !documento.formatos.includes(opcion.value);
            opcion.closest("label").hidden = opcion.disabled;
        }
        
        botonExportar.disabled = !formularioExportacion.querySelector("input:not(:disabled)");

        indicarEstado("Documento listo para revisar");
        document.getElementById("archivo").hidden = !documento.exportacion_disponible;
    
    } catch (error) {
        indicarEstado("Error al cargar: " + error.message, "error");
    }
}

document.getElementById("anadir").addEventListener("click", function () {
    cambiarModoAnadir(!modoAnadir);
});
document.getElementById("imagen").addEventListener("click", agregarCaja);
document.getElementById("guardar").addEventListener("click", guardar);
const botonExportar = document.getElementById("exportar");
const modalExportacion = document.getElementById("modal-exportacion");
const formularioExportacion = document.getElementById("formulario-exportacion");
let ultimoFormato = "docx";

botonExportar.addEventListener("click", () => {
    const disponibles = formularioExportacion.querySelectorAll("input:not(:disabled)");
    const opcion = [...disponibles].find(campo => campo.value === ultimoFormato) ?? disponibles[0];
    
    if (!opcion) return;

    opcion.checked = true;
    modalExportacion.showModal();
    opcion.focus();
});

document.getElementById("cancelar-exportacion").addEventListener("click", () => modalExportacion.close());

formularioExportacion.addEventListener("submit", async evento => {
    evento.preventDefault();
    const formato = new FormData(formularioExportacion).get("formato");
    
    if (!modalExportacion.open || !documento?.formatos.includes(formato)) return;

    ultimoFormato = formato;
    modalExportacion.close();
    await exportar(formato);
    
    if (document.activeElement === document.body) botonExportar.focus({preventScroll: true});
});

document.getElementById("mostrar-eliminados").addEventListener("change", actualizarVisibilidad);

window.addEventListener("beforeunload", function (evento) {
    if (cambiosPendientes) {
        evento.preventDefault();
    }
});

// Se actualiza la vista previa del documento.
document.querySelectorAll(".formato-documento select, .formato-documento input").forEach(selector => {
    selector.addEventListener("change", () => {

        if (!documento) return;
        
        mostrarFormato();
        marcarCambios();
    });
});

iniciar();
