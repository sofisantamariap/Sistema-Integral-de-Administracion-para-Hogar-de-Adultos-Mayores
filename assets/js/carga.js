// Carga sin saltos: el contenido se muestra cuando la página ya tiene sus datos,
// en lugar de ir acomodando los cuadros a la vista de la persona.
(() => {
  'use strict';
  const raiz = document.documentElement;
  const ESPERA_MAXIMA = 2500; // si algo tarda, la página se muestra igual
  const original = window.fetch;
  let pendientes = 0, lista = false, reloj = null;

  function mostrar() {
    clearTimeout(reloj);
    clearTimeout(limite);
    raiz.classList.remove('fm-cargando');
    if (window.fetch === contado) window.fetch = original;
  }
  function revisar() {
    clearTimeout(reloj);
    if (lista && !pendientes) reloj = setTimeout(mostrar, 50);
  }
  function seguir(promesa) {
    pendientes += 1;
    clearTimeout(reloj);
    const terminar = () => { pendientes -= 1; revisar(); };
    promesa.then(terminar, terminar);
    return promesa;
  }
  function contado(...datos) { return seguir(original.apply(window, datos)); }

  raiz.classList.add('fm-cargando');
  const limite = setTimeout(mostrar, ESPERA_MAXIMA);
  window.fetch = contado;
  document.addEventListener('DOMContentLoaded', () => setTimeout(() => {
    lista = true;
    if (document.fonts && document.fonts.ready) seguir(document.fonts.ready);
    revisar();
  }, 0));
  // Al volver con el botón Atrás la página ya está completa.
  window.addEventListener('pageshow', e => { if (e.persisted) mostrar(); });
})();
