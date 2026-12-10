// Fecha fácil: cambia un <input type="date" data-fecha-facil> por tres listas (día, mes y año),
// más simples que el calendario del navegador para fechas de nacimiento.
// El input original queda oculto y siempre tiene la fecha en formato AAAA-MM-DD.
(() => {
  'use strict';
  const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto',
    'septiembre', 'octubre', 'noviembre', 'diciembre'];

  function crearLista(etiqueta, opciones) {
    const select = document.createElement('select');
    select.setAttribute('aria-label', etiqueta);
    select.append(new Option(etiqueta, ''));
    opciones.forEach(([valor, texto]) => select.append(new Option(texto, valor)));
    return select;
  }

  function convertir(input) {
    if (input.dataset.fechaFacilLista) return;
    input.dataset.fechaFacilLista = '1';
    const hoy = new Date();
    const desde = Number(input.dataset.anioDesde || hoy.getFullYear() - 110);
    const hasta = Number(input.dataset.anioHasta || hoy.getFullYear() - Number(input.dataset.edadMinima || 0));
    const anios = [];
    for (let a = hasta; a >= desde; a -= 1) anios.push([String(a), String(a)]);
    const dia = crearLista('Día', Array.from({ length: 31 }, (_, i) => [String(i + 1).padStart(2, '0'), String(i + 1)]));
    const mes = crearLista('Mes', MESES.map((m, i) => [String(i + 1).padStart(2, '0'), m.charAt(0).toUpperCase() + m.slice(1)]));
    const anio = crearLista('Año', anios);
    const caja = document.createElement('div');
    caja.className = 'fecha-facil';
    caja.append(dia, mes, anio);
    input.type = 'hidden';
    input.after(caja);

    const pintar = () => {
      const [a, m, d] = (input.value || '').split('-');
      anio.value = a || ''; mes.value = m || ''; dia.value = d || '';
    };
    const descriptor = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value');
    const escribir = valor => descriptor.set.call(input, valor);
    const guardar = () => {
      if (dia.value && mes.value && anio.value) {
        const ultimo = new Date(Number(anio.value), Number(mes.value), 0).getDate();
        if (Number(dia.value) > ultimo) dia.value = String(ultimo).padStart(2, '0');
        escribir(`${anio.value}-${mes.value}-${dia.value}`);
      } else {
        escribir('');
      }
      input.dispatchEvent(new Event('change', { bubbles: true }));
    };
    [dia, mes, anio].forEach(s => s.addEventListener('change', guardar));
    pintar();
    // Si el sistema cambia la fecha (por ejemplo, al abrir el editor), se actualizan las listas.
    Object.defineProperty(input, 'value', {
      get() { return descriptor.get.call(this); },
      set(valor) { descriptor.set.call(this, valor); pintar(); }
    });
    // Al quedar oculto, el navegador ya no lo limpia con el formulario: se restaura aquí su valor inicial.
    const inicial = input.defaultValue;
    input.form?.addEventListener('reset', () => { escribir(inicial); setTimeout(pintar); });
  }

  window.fechaFacil = () => document.querySelectorAll('input[data-fecha-facil]').forEach(convertir);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', window.fechaFacil);
  else window.fechaFacil();
})();
