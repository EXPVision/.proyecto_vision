// Edición de texto, títulos, listas y borrado o restauración de bloques.

function crearBloque(bloque) {
    const contenedor = document.createElement("div");
    contenedor.className = "bloque " + bloque.tipo;
    contenedor.bloqueDatos = bloque;
    bloque.eliminado = Boolean(bloque.eliminado);

    if (!ESTILOS_LISTA.includes(bloque.marcador_lista)) {
        bloque.marcador_lista = detectarEstiloLista(bloque.texto);
    }

    if (bloque.tipo == "lista") {
        bloque.texto = limpiarPrefijoLista(bloque.texto);
    }

    if (bloque.creado_manualmente) {
        contenedor.classList.add("creado-manualmente");
    }

    if (bloque.eliminado) {
        contenedor.classList.add("eliminado");
        contenedor.hidden = !document.getElementById("mostrar-eliminados").checked;
    }

    if (bloque.separacion_antes) {
        contenedor.classList.add("separacion");
    }

    const selector = document.createElement("select");
    selector.className = "tipo";
    selector.setAttribute("aria-label", "Tipo de bloque");

    const tipos = ["titulo", "subtitulo", "texto", "lista", "fecha"];

    for (const tipo of tipos) {
        const opcion = document.createElement("option");
        opcion.value = tipo;
        opcion.textContent = tipo;
        selector.appendChild(opcion);
    }

    selector.value = bloque.tipo;
    selector.disabled = bloque.eliminado;
    selector.addEventListener("change", function () {
        contenedor.classList.remove(bloque.tipo);
        bloque.tipo = selector.value;
        contenedor.classList.add(bloque.tipo);

        if (bloque.tipo == "lista") {
            const estiloDetectado = detectarEstiloLista(bloque.texto);
            const textoLimpio = limpiarPrefijoLista(bloque.texto);

            if (textoLimpio != bloque.texto) {
                bloque.marcador_lista = estiloDetectado;
                bloque.texto = textoLimpio;
                contenido.textContent = textoLimpio;
                selectorMarcador.value = estiloDetectado;
            }
        }

        actualizarMarcadores();
        marcarCambios();
    });

    // Cada elemento puede elegir su marcador, sin depender de otras listas.
    const selectorMarcador = document.createElement("select");
    selectorMarcador.className = "estilo-lista";
    selectorMarcador.setAttribute("aria-label", "Marcador de este elemento de lista");

    const nombresMarcador = {
        guion: "— Guion",
        punto: "• Punto",
        estrella: "★ Estrella",
        numero: "1. Número",
        letra: "a) Letra",
        flecha: "→ Flecha",
        check: "✓ Marca"
    };

    for (const estilo of ESTILOS_LISTA) {
        const opcion = document.createElement("option");
        opcion.value = estilo;
        opcion.textContent = nombresMarcador[estilo];
        selectorMarcador.appendChild(opcion);
    }

    selectorMarcador.value = bloque.marcador_lista;
    selectorMarcador.disabled = bloque.eliminado;
    selectorMarcador.addEventListener("change", function () {
        bloque.marcador_lista = selectorMarcador.value;
        actualizarMarcadores();
        marcarCambios();
    });

    const contenido = document.createElement("div");
    contenido.className = "contenido";
    contenido.contentEditable = "plaintext-only";
    if (bloque.eliminado) {
        contenido.contentEditable = "false";
    }
    contenido.spellcheck = false;
    contenido.textContent = bloque.texto;

    if (bloque.creado_manualmente) {
        contenido.setAttribute("data-placeholder", "Escribe aquí el texto nuevo...");
    }

    if (bloque.texto.includes("[ilegible]")) {
        contenedor.classList.add("sospechoso");
    }

    contenido.addEventListener("input", function () {
        bloque.texto = contenido.innerText;

        if (bloque.texto.includes("[ilegible]")) {
            contenedor.classList.add("sospechoso");
        } else {
            contenedor.classList.remove("sospechoso");
        }

        marcarCambios();
    });

    const eliminar = document.createElement("button");
    eliminar.type = "button";
    eliminar.className = "eliminar-bloque";
    eliminar.textContent = "Eliminar";
    if (bloque.eliminado) {
        eliminar.textContent = "Restaurar";
    }

    eliminar.addEventListener("click", function (evento) {
        evento.stopPropagation();
        bloque.eliminado = !bloque.eliminado;
        selector.disabled = bloque.eliminado;
        selectorMarcador.disabled = bloque.eliminado;
        separacion.disabled = bloque.eliminado;
        contenedor.classList.toggle("eliminado", bloque.eliminado);

        if (bloque.eliminado) {
            eliminar.textContent = "Restaurar";
            contenido.contentEditable = "false";
            document.getElementById("marco").style.display = "none";
        } else {
            eliminar.textContent = "Eliminar";
            contenido.contentEditable = "plaintext-only";
        }

        actualizarVisibilidad();
        marcarCambios();
    });

    contenedor.addEventListener("click", function () {
        if (!bloque.eliminado) {
            mostrarRegion(bloque, contenedor);
        }
    });

    // Permite corregir la separación detectada entre bloques.
    const separacion = document.createElement("button");
    separacion.type = "button";
    separacion.className = "separar-bloque";
    separacion.textContent = bloque.separacion_antes ? "Quitar espacio" : "Separar";
    separacion.disabled = bloque.eliminado;
    separacion.hidden = !["texto", "lista"].includes(bloque.tipo);

    selector.addEventListener("change", function () {
        separacion.hidden = !["texto", "lista"].includes(bloque.tipo);
    });

    separacion.addEventListener("click", function () {
        bloque.separacion_antes = !bloque.separacion_antes;

        contenedor.classList.toggle("separacion", bloque.separacion_antes);
        separacion.textContent = bloque.separacion_antes ? "Quitar espacio" : "Separar";

        actualizarMarcadores();
        marcarCambios();
    });

    const aviso = document.createElement("span");
    aviso.className = "aviso-caja";

    const acciones = document.createElement("div");
    acciones.className = "acciones-bloque";
    acciones.appendChild(selector);
    acciones.appendChild(selectorMarcador);
    acciones.appendChild(aviso);
    acciones.appendChild(eliminar);
    acciones.appendChild(separacion);

    const filaTexto = document.createElement("div");
    filaTexto.className = "fila-contenido";
    const marcadorVisual = document.createElement("span");
    marcadorVisual.className = "marcador-visual";
    marcadorVisual.setAttribute("aria-hidden", "true");
    filaTexto.appendChild(marcadorVisual);
    filaTexto.appendChild(contenido);

    contenedor.appendChild(acciones);
    contenedor.appendChild(filaTexto);

    // Solo las cajas añadidas a mano permiten ajustar sus coordenadas.
    if (bloque.creado_manualmente) {
        contenedor.appendChild(crearAjustesCaja(bloque, contenedor));
    }

    return contenedor;
}
