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
    mostrarRegion(anterior);
    anterior.querySelector(".contenido").focus({preventScroll: true});
    marcarCambios();
}

function costesEdicion(origen, destino) {
    let costes = Array.from({ length: destino.length + 1 }, (_, indice) => indice);
    
    for (let i = 0; i < origen.length; i++) {
        let diagonal = costes[0]++;
        
        for (let j = 0; j < destino.length; j++) {
            const anterior = costes[j + 1];
            costes[j + 1] = Math.min(anterior + 1, costes[j] + 1,
                diagonal + (origen[i] === destino[j] ? 0 : 1));
            diagonal = anterior;
        }

    }

    return costes;
}

function repartirTextoUnido(operacion, texto, textoAbsorbido) {
    const original = Array.from(operacion.texto_unido);
    const corregido = Array.from(texto);
    const frontera = Array.from(operacion.texto_anterior.trim()).length;

    if (texto === operacion.texto_unido) {
        return [operacion.texto_anterior, textoAbsorbido];
    }

    let inicio = 0;
    
    while (inicio < frontera && original[inicio] === corregido[inicio]) {
        inicio++;
    }
    
    let fin = 0;
    
    while (fin < original.length - frontera && fin < corregido.length - inicio &&
           original[original.length - 1 - fin] === corregido[corregido.length - 1 - fin]) {
        fin++;
    }
    
    const zona = corregido.slice(inicio, corregido.length - fin);
    const izquierda = original.slice(inicio, frontera);
    const derecha = original.slice(frontera, original.length - fin);
    const proporcion = izquierda.length / Math.max(1, izquierda.length + derecha.length);
    const estimado = proporcion * zona.length;
    // Se limita el cálculo de la distancia de edición para textos largos.
    const alinear = original.length - inicio - fin > 0 &&
        zona.length * (izquierda.length + derecha.length) <= 4000000;
    const antes = alinear ? costesEdicion(izquierda, zona) : null;
    const despues = alinear ? costesEdicion(derecha.reverse(), zona.slice().reverse()) : null;
    
    let mejorCoste = Infinity;
    let mejorDistancia = Infinity;
    let corte = 0;
    
    for (let i = 0; i <= zona.length; i++) {
        const absoluto = inicio + i;
        const entrePalabras = absoluto === 0 || absoluto === corregido.length ||
            /\s/.test(corregido[absoluto - 1]) || /\s/.test(corregido[absoluto]);
        const coste = alinear ? antes[i] + despues[zona.length - i] : 0;
        const distancia = Math.abs(i - estimado);
    
        if (entrePalabras && (coste < mejorCoste || (coste === mejorCoste && distancia < mejorDistancia))) {
            mejorCoste = coste;
            mejorDistancia = distancia;
            corte = i;
        }
    
    }
    
    const indice = inicio + (mejorCoste === Infinity ? Math.round(estimado) : corte);
    
    return [corregido.slice(0, indice).join(""), corregido.slice(indice).join("")];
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
    const [textoSuperior, textoRestaurado] = repartirTextoUnido(operacion, superior.texto, restaurado.texto);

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

    const actualizado = crearBloque(superior, false);
    contenedor.replaceWith(actualizado);
    anterior.replaceWith(crearBloque(restaurado, false));
    actualizarVisibilidad();
    mostrarRegion(actualizado);
    actualizado.querySelector(".contenido").focus({preventScroll: true});
    marcarCambios();
}

function crearBloque(bloque, limpiarLista = true) {
    const contenedor = document.createElement("div");
    contenedor.className = "bloque " + bloque.tipo;
    contenedor.bloqueDatos = bloque;
    bloque.eliminado = Boolean(bloque.eliminado);

    if (!ESTILOS_LISTA.includes(bloque.marcador_lista)) {
        bloque.marcador_lista = detectarEstiloLista(bloque.texto);
    }

    if (limpiarLista && bloque.tipo == "lista") {
        bloque.texto = limpiarPrefijoLista(bloque.texto);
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

        selectorMarcador.hidden = bloque.tipo !== "lista";
        separacion.hidden = !["texto", "lista"].includes(bloque.tipo);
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
    selectorMarcador.hidden = bloque.tipo !== "lista";
    selectorMarcador.addEventListener("change", function () {
        bloque.marcador_lista = selectorMarcador.value;
        actualizarMarcadores();
        marcarCambios();
    });

    const contenido = document.createElement("div");
    contenido.className = "contenido";
    contenido.tabIndex = 0;
    contenido.setAttribute("role", "textbox");
    contenido.setAttribute("aria-label", "Contenido del bloque");
    contenido.setAttribute("aria-multiline", "true");
    contenido.setAttribute("aria-keyshortcuts", "Alt+ArrowUp");
    contenido.setAttribute("aria-readonly", String(bloque.eliminado));
    contenido.contentEditable = "plaintext-only";
    
    if (bloque.eliminado) {
        contenido.contentEditable = "false";
    }
    
    contenido.spellcheck = false;
    contenido.textContent = bloque.texto;
    contenido.dataset.placeholder = bloque.creado_manualmente ? "Escribe aquí el texto nuevo…" : "Bloque vacío";

    contenido.addEventListener("focus", () => mostrarRegion(contenedor));
    contenedor.addEventListener("click", () => mostrarRegion(contenedor));
    contenido.addEventListener("keydown", evento => {
    
        if (evento.altKey && evento.key === "ArrowUp") {
            evento.preventDefault();
            const primero = contenedor.herramientasBloque.querySelector("select:not(:disabled), button:not(:disabled):not([hidden])");
            primero?.focus();
        }
    
    });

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
        contenido.setAttribute("aria-readonly", String(bloque.eliminado));
    
        if (ajustes) ajustes.hidden = bloque.eliminado;

        if (bloque.eliminado) {
            eliminar.textContent = "Restaurar";
            contenido.contentEditable = "false";
        } else {
            eliminar.textContent = "Eliminar";
            contenido.contentEditable = "plaintext-only";
        }

        actualizarVisibilidad();
    
        if (contenedor.hidden) document.getElementById("mostrar-eliminados").focus();
    
        marcarCambios();
    });

    // Permite corregir la separación detectada entre bloques.
    const separacion = document.createElement("button");
    separacion.type = "button";
    separacion.className = "separar-bloque";
    separacion.textContent = bloque.separacion_antes ? "Quitar espacio" : "Separar";
    separacion.disabled = bloque.eliminado;
    separacion.hidden = !["texto", "lista"].includes(bloque.tipo);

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
    aviso.hidden = true;

    const acciones = document.createElement("div");
    acciones.className = "acciones-bloque";
    acciones.toggleAttribute("data-caja-manual", Boolean(bloque.creado_manualmente));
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

    contenedor.appendChild(filaTexto);

    const herramientas = document.createElement("div");
    herramientas.appendChild(acciones);
    contenedor.herramientasBloque = herramientas;

    // Solo las cajas añadidas a mano permiten ajustar sus coordenadas.
    const ajustes = bloque.creado_manualmente ? crearAjustesCaja(bloque, contenedor) : null;

    if (ajustes) {
        ajustes.hidden = bloque.eliminado;
        herramientas.appendChild(ajustes);
    }

    return contenedor;
}
