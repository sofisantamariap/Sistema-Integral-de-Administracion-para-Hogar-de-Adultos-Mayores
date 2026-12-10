'use strict';

/*
 * Utilidades compartidas por las pantallas de horas extra:
 * comunicación con /api/horas-extra, formatos y cálculo previo en el navegador.
 * El cálculo definitivo siempre lo hace el servidor; aquí solo se muestra una
 * vista previa para que la persona sepa qué va a registrar.
 */
window.HorasExtra = (() => {
  let csrf = '';

  const ESTADOS = {
    PENDIENTE: { texto: 'Pendiente', clase: 'pendiente' },
    APROBADO: { texto: 'Aprobada', clase: 'aprobada' },
    RECHAZADO: { texto: 'Rechazada', clase: 'rechazada' },
    INACTIVO: { texto: 'Inactiva', clase: 'rechazada' }
  };

  const TIPOS = { DIURNA: 'Diurna', MIXTA: 'Mixta', NOCTURNA: 'Nocturna' };

  const colones = new Intl.NumberFormat('es-CR', {
    style: 'currency',
    currency: 'CRC',
    maximumFractionDigits: 2
  });

  const fechaLarga = new Intl.DateTimeFormat('es-CR', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC'
  });

  const mesLargo = new Intl.DateTimeFormat('es-CR', { month: 'long', year: 'numeric', timeZone: 'UTC' });
  const mesCorto = new Intl.DateTimeFormat('es-CR', { month: 'short', timeZone: 'UTC' });

  async function api(ruta, metodo = 'GET', datos) {
    const respuesta = await fetch('/api/horas-extra' + ruta, {
      method: metodo,
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: datos === undefined ? undefined : JSON.stringify(datos)
    });
    if (!respuesta.headers.get('content-type')?.includes('application/json')) {
      throw new Error('Su sesión terminó. Inicie sesión nuevamente.');
    }
    const json = await respuesta.json();
    if (!respuesta.ok) throw new Error(json.error || 'No se pudo completar la operación.');
    return json;
  }

  async function iniciarSesion() {
    const sesion = await api('/sesion');
    csrf = sesion.csrf;
    sesion.puede = codigo => sesion.permisos.includes(codigo);
    return sesion;
  }

  // ---------------------------------------------------------------- formatos

  function hoy() {
    return new Intl.DateTimeFormat('en-CA', {
      timeZone: 'America/Costa_Rica', year: 'numeric', month: '2-digit', day: '2-digit'
    }).format(new Date());
  }

  function sumarDias(fechaIso, dias) {
    const fecha = new Date(fechaIso + 'T00:00:00Z');
    fecha.setUTCDate(fecha.getUTCDate() + dias);
    return fecha.toISOString().slice(0, 10);
  }

  function rangoDeMes(mes) {
    const [anio, numero] = mes.split('-').map(Number);
    const ultimo = new Date(Date.UTC(anio, numero, 0)).getUTCDate();
    return { desde: `${mes}-01`, hasta: `${mes}-${String(ultimo).padStart(2, '0')}` };
  }

  function mesAnterior(mes) {
    const [anio, numero] = mes.split('-').map(Number);
    const fecha = new Date(Date.UTC(anio, numero - 2, 1));
    return fecha.toISOString().slice(0, 7);
  }

  const formato = {
    fecha: iso => (iso ? fechaLarga.format(new Date(iso.slice(0, 10) + 'T00:00:00Z')) : '—'),
    fechaHora: iso => (iso ? `${formato.fecha(iso)} ${iso.slice(11, 16)}` : '—'),
    mes: mes => mesLargo.format(new Date(mes + '-01T00:00:00Z')),
    mesCorto: mes => mesCorto.format(new Date(mes + '-01T00:00:00Z')).replace('.', ''),
    horas: valor => (valor === null || valor === undefined ? '—' : `${Number(valor).toLocaleString('es-CR', { maximumFractionDigits: 2 })} h`),
    dinero: valor => (valor === null || valor === undefined ? '—' : colones.format(valor)),
    estado: codigo => ESTADOS[codigo]?.texto || codigo,
    tipo: (codigo, feriado) => [TIPOS[codigo] || codigo || '—', feriado ? 'feriado' : ''].filter(Boolean).join(' · ')
  };

  // ---------------------------------------------------------------- cálculo

  function minutosDe(hora) {
    const [h, m] = hora.split(':').map(Number);
    return h * 60 + m;
  }

  /** Duración en minutos y tipo de jornada de un intervalo; el fin puede pasar la medianoche. */
  function analizarIntervalo(inicio, fin) {
    if (!inicio || !fin) return null;
    const desde = minutosDe(inicio);
    let hasta = minutosDe(fin);
    if (hasta <= desde) hasta += 24 * 60;
    let nocturnos = 0;
    for (let minuto = desde; minuto < hasta; minuto += 1) {
      const delDia = minuto % (24 * 60);
      if (delDia < 5 * 60 || delDia >= 19 * 60) nocturnos += 1;
    }
    const total = hasta - desde;
    let tipo = 'MIXTA';
    if (nocturnos === 0) tipo = 'DIURNA';
    else if (nocturnos === total || nocturnos > 210) tipo = 'NOCTURNA';
    return { minutos: total, horas: Math.round((total / 60) * 100) / 100, tipo, cruzaMedianoche: hasta > 24 * 60 };
  }

  // --------------------------------------------------------------- feriados

  const feriadosPorAnio = new Map();

  /**
   * Devuelve el feriado de pago obligatorio registrado por Administración para una
   * fecha, o null. Es solo informativo: el servidor vuelve a consultarlo al guardar.
   */
  async function feriadoDe(fecha) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(fecha || '')) return null;
    const anio = fecha.slice(0, 4);
    if (!feriadosPorAnio.has(anio)) {
      feriadosPorAnio.set(anio, fetch(`/api/calculo-salarial/feriados?anio=${anio}`, { headers: { Accept: 'application/json' } })
        .then(r => (r.ok ? r.json() : Promise.reject(new Error('sin feriados'))))
        .then(d => d.items || [])
        .catch(() => {
          feriadosPorAnio.delete(anio);
          return [];
        }));
    }
    const items = await feriadosPorAnio.get(anio);
    return items.find(f => f.fecha === fecha && f.pago_obligatorio) || null;
  }

  function textoFeriado(fecha, feriado) {
    if (!fecha) return 'Seleccione la fecha para saber si es feriado.';
    if (feriado) return `Feriado de pago obligatorio (${feriado.descripcion}): las horas extra se pagan triple.`;
    return 'La fecha no está registrada como feriado de pago obligatorio.';
  }

  // -------------------------------------------------------------- interfaz

  function crear(etiqueta, opciones = {}, ...hijos) {
    const nodo = document.createElement(etiqueta);
    Object.entries(opciones).forEach(([clave, valor]) => {
      if (valor === undefined || valor === null || valor === false) return;
      if (clave === 'clase') nodo.className = valor;
      else if (clave === 'texto') nodo.textContent = valor;
      else if (clave.startsWith('data')) nodo.dataset[clave.slice(4).replace(/^./, c => c.toLowerCase())] = valor;
      else nodo.setAttribute(clave, valor === true ? '' : valor);
    });
    hijos.flat().forEach(hijo => {
      if (hijo !== null && hijo !== undefined) nodo.append(hijo);
    });
    return nodo;
  }

  function insignia(estado) {
    return crear('span', { clase: `badge ${ESTADOS[estado]?.clase || ''}`, texto: formato.estado(estado) });
  }

  function aviso(contenedor, mensaje, tipo = 'error') {
    contenedor.replaceChildren();
    contenedor.hidden = !mensaje;
    if (!mensaje) return;
    contenedor.className = `aviso aviso-${tipo}`;
    const cerrar = crear('button', { type: 'button', clase: 'aviso-cerrar', 'aria-label': 'Cerrar aviso', texto: '×' });
    cerrar.addEventListener('click', () => aviso(contenedor, ''));
    contenedor.append(crear('span', { texto: mensaje }), cerrar);
    // El aviso siempre queda a la vista, aunque el botón esté más abajo.
    contenedor.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }

  function filaVacia(tbody, columnas, mensaje) {
    tbody.replaceChildren(crear('tr', {}, crear('td', { colspan: columnas, clase: 'celda-vacia', texto: mensaje })));
  }

  function abrirModal(modal) {
    modal.classList.add('show');
    modal.querySelector('input:not([type=hidden]), select, textarea, button')?.focus();
  }

  function cerrarModal(modal) {
    modal.classList.remove('show');
  }

  function paginar(contenedor, total, porPagina, actual, alCambiar) {
    contenedor.replaceChildren();
    const paginas = Math.ceil(total / porPagina);
    contenedor.hidden = paginas <= 1;
    for (let numero = 1; numero <= paginas; numero += 1) {
      const boton = crear('button', {
        type: 'button',
        clase: `page${numero === actual ? ' active' : ''}`,
        'aria-current': numero === actual ? 'page' : null,
        texto: String(numero)
      });
      boton.addEventListener('click', () => alCambiar(numero));
      contenedor.append(boton);
    }
  }

  /** Descarga un CSV con separador ";" para que Excel en español lo abra por columnas. */
  function descargarCsv(nombre, encabezados, filas) {
    const celda = valor => {
      const texto = valor === null || valor === undefined ? '' : String(valor);
      return /[";\n]/.test(texto) ? `"${texto.replace(/"/g, '""')}"` : texto;
    };
    const contenido = [encabezados, ...filas].map(fila => fila.map(celda).join(';')).join('\r\n');
    const archivo = new Blob(['﻿' + contenido], { type: 'text/csv;charset=utf-8' });
    const enlace = crear('a', { href: URL.createObjectURL(archivo), download: nombre });
    document.body.append(enlace);
    enlace.click();
    URL.revokeObjectURL(enlace.href);
    enlace.remove();
  }

  /** Muestra en la campana de la barra superior las resoluciones aún no leídas. */
  function llenarCampana(avisos) {
    const panel = document.querySelector('.panel-notificaciones');
    if (!panel) return;
    panel.querySelectorAll('.noti-item').forEach(item => item.remove());
    if (!avisos.length) {
      panel.append(crear('div', { clase: 'noti-item' }, crear('div', { clase: 'noti-text', texto: 'No tiene notificaciones pendientes.' })));
      return;
    }
    avisos.forEach(item => {
      const texto = `Sus horas extra del ${formato.fecha(item.fecha)} (${formato.horas(item.horas)}) fueron ${formato.estado(item.estado).toLowerCase()}s.`;
      panel.append(crear('div', { clase: 'noti-item' }, crear('span', { clase: 'noti-dot' }), crear('div', { clase: 'noti-text', texto })));
    });
  }

  return {
    api,
    iniciarSesion,
    hoy,
    sumarDias,
    rangoDeMes,
    mesAnterior,
    formato,
    analizarIntervalo,
    feriadoDe,
    textoFeriado,
    crear,
    insignia,
    aviso,
    filaVacia,
    abrirModal,
    cerrarModal,
    paginar,
    descargarCsv,
    llenarCampana,
    TIPOS,
    ESTADOS
  };
})();
