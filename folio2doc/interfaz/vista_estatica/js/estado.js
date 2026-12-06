// Datos de la sesión de revisión abiertos en el navegador.
let documento = null;
let cambiosPendientes = false;
let modoAnadir = false;

function indicarEstado(mensaje) {
    document.getElementById("estado").textContent = mensaje;
}

function marcarCambios() {
    cambiosPendientes = true;
    document.getElementById("archivo").hidden = true;
    indicarEstado("Cambios sin guardar");
}

function actualizarVisibilidad() {
    const mostrar = document.getElementById("mostrar-eliminados").checked;
    const contenedores = document.querySelectorAll(".bloque");
    let primerVisible = true;

    for (const contenedor of contenedores) {
        const eliminado = contenedor.bloqueDatos.eliminado;

        if (eliminado && !mostrar) {
            contenedor.hidden = true;
        } else {
            contenedor.hidden = false;
        }

        // Al eliminar un bloque, los demás ocupan su lugar sin dejar huecos.
        contenedor.classList.remove("primero-visible");

        if (!contenedor.hidden && !eliminado && primerVisible) {
            contenedor.classList.add("primero-visible");
            primerVisible = false;
        }
    }

    actualizarMarcadores();
    actualizarAdvertencias();
}
