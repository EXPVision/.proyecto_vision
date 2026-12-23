// Datos de la sesión de revisión abiertos en el navegador.
let documento = null;
let cambiosPendientes = false;
let modoAnadir = false;
let bloqueSeleccionado = null;

function seleccionarBloque(contenedor) {
    if (bloqueSeleccionado === contenedor) return;

    bloqueSeleccionado?.classList.remove("seleccionado");
    bloqueSeleccionado = contenedor;

    const barra = document.getElementById("herramientas-bloque");
    barra.replaceChildren();
    
    if (contenedor) {
        contenedor.classList.add("seleccionado");
        barra.appendChild(contenedor.herramientasBloque);
    }

    document.getElementById("ayuda-bloque").hidden = Boolean(contenedor);
}

document.getElementById("herramientas-bloque").addEventListener("keydown", evento => {
    if (evento.key === "Escape") {
        evento.preventDefault();
        bloqueSeleccionado.querySelector(".contenido").focus({preventScroll: true});
    }
});

function indicarEstado(mensaje, tipo = "") {
    const estado = document.getElementById("estado");
    estado.textContent = mensaje;
    
    if (tipo) estado.dataset.estado = tipo;
    else delete estado.dataset.estado;
}

function marcarCambios() {
    cambiosPendientes = true;
    document.getElementById("archivo").hidden = true;
    indicarEstado("Cambios sin guardar", "pendiente");
}

function actualizarVisibilidad() {
    const mostrar = document.getElementById("mostrar-eliminados").checked;
    const contenedores = document.querySelectorAll(".bloque");
    let primerVisible = true;

    for (const contenedor of contenedores) {
        const { eliminado, unido_a: unidoA } = contenedor.bloqueDatos;
        const herramientas = contenedor.herramientasBloque;
        herramientas.querySelector(".unir-bloque").hidden = eliminado || primerVisible;
        herramientas.querySelector(".deshacer-union").hidden = eliminado || !contenedor.bloqueDatos.uniones?.length;

        if (unidoA || (eliminado && !mostrar)) {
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

    if (bloqueSeleccionado && (bloqueSeleccionado.hidden || !bloqueSeleccionado.isConnected)) {
        seleccionarBloque(null);
    }

    actualizarMarcadores();
    actualizarAdvertencias();
    actualizarRegiones();
}
