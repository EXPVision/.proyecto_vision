// El zoom se expresa respecto al tamaño que cabe en el visor.
{
    const visor = document.querySelector(".visor-imagen");
    const encuadre = visor.querySelector(".encuadre");
    const foto = visor.querySelector(".foto");
    const imagen = document.getElementById("imagen");
    const reducir = document.getElementById("zoom-menos");
    const aumentar = document.getElementById("zoom-mas");
    const porcentaje = document.getElementById("porcentaje-zoom");
    const niveles = [50, 67, 80, 100, 125, 150, 200, 250, 300, 400];
    let nivel = niveles.indexOf(100);

    function aplicarZoom() {
        reducir.disabled = nivel === 0;
        aumentar.disabled = nivel === niveles.length - 1;
        porcentaje.value = niveles[nivel] + " %";

        if (!imagen.naturalWidth || !visor.clientWidth || !visor.clientHeight) return;

        const area = visor.getBoundingClientRect();
        const anterior = imagen.getBoundingClientRect();
        const centroX = (area.left + visor.clientWidth / 2 - anterior.left) / anterior.width;
        const centroY = (area.top + visor.clientHeight / 2 - anterior.top) / anterior.height;
        const margen = 2 * parseFloat(getComputedStyle(encuadre).paddingLeft);
        const proporcion = imagen.naturalWidth / imagen.naturalHeight;
        const ajuste = Math.min(visor.clientWidth - margen, (visor.clientHeight - margen) * proporcion);

        foto.style.width = Math.max(1, Math.floor(ajuste * niveles[nivel] / 100)) + "px";

        const actual = imagen.getBoundingClientRect();
        visor.scrollLeft += actual.left + centroX * actual.width - area.left - visor.clientWidth / 2;
        visor.scrollTop += actual.top + centroY * actual.height - area.top - visor.clientHeight / 2;
    }

    reducir.addEventListener("click", () => { nivel--; aplicarZoom(); });
    aumentar.addEventListener("click", () => { nivel++; aplicarZoom(); });
    document.getElementById("ajustar-imagen").addEventListener("click", () => {
        nivel = niveles.indexOf(100);
        aplicarZoom();
    });

    document.getElementById("mostrar-cajas").addEventListener("click", evento => {
        const boton = evento.currentTarget;
        const mostrar = boton.getAttribute("aria-pressed") !== "true";
        boton.setAttribute("aria-pressed", String(mostrar));
        document.getElementById("cajas-activas").toggleAttribute("hidden", !mostrar);
        dibujarCajasActivas();
    });

    imagen.addEventListener("load", aplicarZoom);
    new ResizeObserver(aplicarZoom).observe(visor);
}

// El separador solo cambia la proporción entre los dos paneles.
{
    const separador = document.getElementById("separador-editor");
    const columnas = separador.parentElement;
    const minimo = Number(separador.getAttribute("aria-valuemin"));
    const maximo = Number(separador.getAttribute("aria-valuemax"));
    let porcentaje = Number(separador.getAttribute("aria-valuenow"));
    let arrastre = null;

    function repartirPaneles(valor) {
        porcentaje = Math.min(maximo, Math.max(minimo, Math.round(valor)));
        columnas.style.setProperty("--ancho-imagen", porcentaje + "fr");
        columnas.style.setProperty("--ancho-documento", (100 - porcentaje) + "fr");
        separador.setAttribute("aria-valuenow", porcentaje);
        separador.setAttribute("aria-valuetext", "Imagen " + porcentaje + " %, documento " + (100 - porcentaje) + " %");
    }

    separador.addEventListener("pointerdown", evento => {
        if (evento.button !== 0 || arrastre) return;

        const ancho = columnas.clientWidth - separador.offsetWidth -
            2 * parseFloat(getComputedStyle(columnas).paddingLeft);
        arrastre = { id: evento.pointerId, x: evento.clientX, ancho, porcentaje };
        separador.setPointerCapture(evento.pointerId);
        separador.classList.add("arrastrando");
        columnas.classList.add("redimensionando");
    });

    window.addEventListener("pointermove", evento => {
        if (arrastre?.id === evento.pointerId) {
            repartirPaneles(arrastre.porcentaje + (evento.clientX - arrastre.x) / arrastre.ancho * 100);
        }
    });

    function terminarArrastre() {
        arrastre = null;
        separador.classList.remove("arrastrando");
        columnas.classList.remove("redimensionando");
    }

    for (const tipo of ["pointerup", "pointercancel"]) {
        window.addEventListener(tipo, evento => {
            if (arrastre?.id === evento.pointerId) terminarArrastre();
        });
    }
    window.addEventListener("blur", terminarArrastre);
    separador.addEventListener("lostpointercapture", terminarArrastre);

    separador.addEventListener("keydown", evento => {
        switch (evento.key) {
        case "ArrowLeft": repartirPaneles(porcentaje - 3); break;
        case "ArrowRight": repartirPaneles(porcentaje + 3); break;
        case "Home": repartirPaneles(minimo); break;
        case "End": repartirPaneles(maximo); break;
        default: return;
        }
        evento.preventDefault();
    });
}
