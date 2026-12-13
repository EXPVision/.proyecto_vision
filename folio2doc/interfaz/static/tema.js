(() => {
    const raiz = document.documentElement;
    const claveTema = "folio2doc-tema";
    let tema = "claro";

    try {
        if (localStorage.getItem(claveTema) === "oscuro") tema = "oscuro";
    } catch {
        // El tema claro se conserva si el almacenamiento no está disponible.
    }

    raiz.dataset.tema = tema;

    document.addEventListener("DOMContentLoaded", () => {
        const boton = document.getElementById("selector-tema");

        function aplicarTema() {
            raiz.dataset.tema = tema;
            boton.setAttribute("aria-pressed", String(tema === "oscuro"));
            boton.title = tema === "oscuro" ? "Activar tema claro" : "Activar tema oscuro";
        }

        boton.addEventListener("click", () => {
            tema = tema === "oscuro" ? "claro" : "oscuro";
            aplicarTema();
            try {
                localStorage.setItem(claveTema, tema);
            } catch {
                // El tema se aplica durante la sesión aunque no pueda guardarse.
            }
        });

        aplicarTema();
    });
})();
