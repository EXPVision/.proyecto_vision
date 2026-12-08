// Carga del documento y acciones de guardar y exportar.

async function enviarCambios(ruta, datos) {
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
}

async function guardar() {
    try {
        indicarEstado("Guardando...");
        const resultado = await enviarCambios("guardar", { bloques: documento.bloques });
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
            formato: formato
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

iniciar();
