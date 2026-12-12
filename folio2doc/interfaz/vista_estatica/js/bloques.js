// Edición de texto, títulos, listas y borrado o restauración de bloques.

function unirConAnterior(contenedor) {
    const bloque = contenedor.bloqueDatos;
    let anterior = contenedor.previousElementSibling;
    while (anterior && anterior.bloqueDatos.eliminado) {
        anterior = anterior.previousElementSibling;
    }

    if (!anterior || bloque.eliminado) {
        return;
    }

    const superior = anterior.bloqueDatos;
    const fragmentos = documento.bloques.filter(fragmento => fragmento.unido_a === bloque.id_bloque);
    const textoAnterior = superior.texto;
    superior.texto = [superior.texto.trim(), bloque.texto.trim()].filter(Boolean).join(" ");
    superior.uniones ??= [];
    superior.uniones.push({
        absorbido: bloque.id_bloque,
        fragmentos: fragmentos.map(fragmento => fragmento.id_bloque),
        texto_anterior: textoAnterior,
        texto_unido: superior.texto
    });
    anterior.querySelector(".contenido").textContent = superior.texto;
    anterior.classList.toggle("sospechoso", superior.texto.includes("[ilegible]"));

    for (const fragmento of fragmentos) {
        fragmento.unido_a = superior.id_bloque;
    }
    bloque.unido_a = superior.id_bloque;
    bloque.eliminado = true;
    contenedor.classList.add("eliminado");

    actualizarVisibilidad();
    mostrarRegion(superior, anterior);
    marcarCambios();
}

function deshacerUnion(contenedor) {
    const superior = contenedor.bloqueDatos;
    const operacion = superior.uniones?.at(-1);
    if (!operacion || superior.eliminado) {
        return;
    }

    const anterior = [...contenedor.parentElement.children].find(
        elemento => elemento.bloqueDatos?.id_bloque === operacion.absorbido
    );
    if (anterior?.bloqueDatos.unido_a !== superior.id_bloque) {
        return;
    }

    const restaurado = anterior.bloqueDatos;
    let textoSuperior = operacion.texto_anterior;
    let textoRestaurado = restaurado.texto;
    if (superior.texto !== operacion.texto_unido) {
        textoSuperior = window.prompt(
            "El texto se corrigió después de unir. Indica qué texto corregido debe quedar en el bloque superior. Cancela para mantener la unión.",
            superior.texto
        );
        if (textoSuperior === null) {
            return;
        }
        textoRestaurado = window.prompt(
            "Indica el texto del bloque que se restaura. El contenido original era: " + restaurado.texto,
            ""
        );
        if (textoRestaurado === null) {
            return;
        }
    }

    superior.uniones.pop();
    superior.texto = textoSuperior;
    restaurado.texto = textoRestaurado;
    restaurado.eliminado = false;
    delete restaurado.unido_a;
    const fragmentos = new Set(operacion.fragmentos);
    for (const fragmento of documento.bloques) {
        if (fragmentos.has(fragmento.id_bloque)) {
            fragmento.unido_a = restaurado.id_bloque;
        }
    }

    const actualizado = crearBloque(superior);
    contenedor.replaceWith(actualizado);
    anterior.replaceWith(crearBloque(restaurado));
    actualizarVisibilidad();
    mostrarRegion(superior, actualizado);
    marcarCambios();
}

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
        if (bloque.unido_a) {
            return;
        }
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

    const unir = document.createElement("button");
    unir.type = "button";
    unir.className = "unir-bloque";
    unir.textContent = "Unir con anterior";
    unir.hidden = true;
    unir.addEventListener("click", function (evento) {
        evento.stopPropagation();
        unirConAnterior(contenedor);
    });

    const deshacer = document.createElement("button");
    deshacer.type = "button";
    deshacer.className = "deshacer-union";
    deshacer.textContent = "Deshacer unión";
    deshacer.hidden = true;
    deshacer.addEventListener("click", function (evento) {
        evento.stopPropagation();
        deshacerUnion(contenedor);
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
    acciones.appendChild(unir);
    acciones.appendChild(deshacer);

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
