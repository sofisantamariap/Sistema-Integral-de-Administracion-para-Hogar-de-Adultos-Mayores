(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const POR_PAGINA = 10;
  let csrf = '', permisos = new Set(), catalogo = null, editando = null, editandoDonante = null;
  let registros = [], donantes = [], vePrivados = false, pagina = 1, periodo = 'anio';
  const form = $('form-donacion');
  const formDonante = $('form-donante');
  const filtros = $('filtros');
  const moneda = n => new Intl.NumberFormat('es-CR', { style: 'currency', currency: 'CRC' }).format(Number(n) || 0);
  const hoy = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Costa_Rica', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
  const fechaCorta = f => f ? f.slice(0, 10).split('-').reverse().join('/') : '—';
  const fechaHora = f => {
    if (!f) return '—';
    const d = new Date(f.length <= 10 ? f + 'T00:00' : f);
    return Number.isNaN(d.getTime()) ? f : d.toLocaleString('es-CR', { dateStyle: 'medium', timeStyle: 'short' });
  };
  const puede = (...codigos) => codigos.some(c => permisos.has(c));

  function aviso(mensaje, tipo = 'info') {
    const caja = $('aviso');
    caja.textContent = mensaje;
    caja.hidden = !mensaje;
    caja.dataset.tipo = tipo;
    if (mensaje) caja.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }

  function errorEn(caja, mensaje) {
    $(caja).textContent = mensaje;
    $(caja).hidden = !mensaje;
  }

  async function api(ruta = '', method = 'GET', data) {
    const response = await fetch('/api/donaciones' + ruta, {
      method,
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, Accept: 'application/json' },
      body: data === undefined ? undefined : JSON.stringify(data)
    });
    if (!response.headers.get('content-type')?.includes('application/json')) throw Error('No se pudo consultar el módulo. Revise su sesión.');
    const json = await response.json();
    if (!response.ok) throw Error(json.error || 'No se pudo completar la operación.');
    return json;
  }

  function el(etiqueta, clase, texto) {
    const nodo = document.createElement(etiqueta);
    if (clase) nodo.className = clase;
    if (texto !== undefined && texto !== null) nodo.textContent = texto;
    return nodo;
  }

  function boton(texto, fn, clase = 'btn-tabla', etiqueta) {
    const b = el('button', clase, texto);
    b.type = 'button';
    if (etiqueta) b.setAttribute('aria-label', etiqueta);
    b.addEventListener('click', () => Promise.resolve().then(fn).catch(e => aviso(e.message, 'error')));
    return b;
  }

  const insignia = (texto, clase) => el('span', 'badge ' + clase, texto);
  const opciones = (select, lista, primera) => select.replaceChildren(
    ...(primera ? [new Option(primera[1], primera[0])] : []), ...lista.map(t => new Option(t, t)));

  // ------------------------------------------------------------ período

  function rangoPeriodo(tipo) {
    const [a, m] = hoy.split('-').map(Number);
    const iso = (y, mes, d) => `${y}-${String(mes).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
    if (tipo === 'mes') return [iso(a, m, 1), hoy];
    if (tipo === 'anterior') {
      const y = m === 1 ? a - 1 : a, mes = m === 1 ? 12 : m - 1;
      return [iso(y, mes, 1), iso(y, mes, new Date(y, mes, 0).getDate())];
    }
    if (tipo === 'anio') return [iso(a, 1, 1), hoy];
    if (tipo === 'todo') return ['', ''];
    return null;
  }

  function elegirPeriodo(tipo) {
    periodo = tipo;
    $('periodo').value = tipo;
    document.querySelectorAll('.fechas-propias').forEach(l => { l.hidden = tipo !== 'otro'; });
    const rango = rangoPeriodo(tipo);
    if (rango) [filtros.elements.desde.value, filtros.elements.hasta.value] = rango;
    contarFiltros();
  }

  // "Limpiar filtros" solo aparece cuando hay alguno puesto.
  function contarFiltros() {
    const e = filtros.elements;
    $('limpiar').hidden = ![e.q.value.trim(), e.tipo.value, e.categoria.value, e.destino.value,
      e.estado.value !== 'ACTIVA', e.id_donante.value, periodo !== 'anio'].some(Boolean);
  }

  function textoPeriodo() {
    const d = filtros.elements.desde.value, h = filtros.elements.hasta.value;
    if (!d && !h) return 'Todo el historial';
    if (d && h) return `${fechaCorta(d)} al ${fechaCorta(h)}`;
    return d ? `Desde el ${fechaCorta(d)}` : `Hasta el ${fechaCorta(h)}`;
  }

  // ------------------------------------------------------------ donaciones

  function tiposFormulario() {
    const material = form.elements.tipo.value === 'MATERIAL';
    $('campo-monto').hidden = material;
    form.elements.monto.required = !material;
    $('campo-categoria').hidden = !material;
    form.elements.descripcion.required = material;
    $('etiqueta-descripcion').textContent = material ? 'Descripción de los artículos' : 'Descripción (opcional)';
    const metodos = material ? [catalogo.metodo_especie] : catalogo.metodos_dinero;
    const actual = form.elements.metodo.value;
    opciones(form.elements.metodo, metodos);
    if (metodos.includes(actual)) form.elements.metodo.value = actual;
  }

  function limpiarFormulario() {
    errorEn('error-registro', '');
    editando = null;
    form.reset();
    form.elements.fecha.value = hoy;
    form.elements.destino.value = 'Uso general';
    tiposFormulario();
    $('ayuda-donante').textContent = '';
    $('titulo-registro').textContent = 'Registrar donación';
    $('guardar-d').textContent = 'Guardar donación';
  }

  const abrirRegistro = () => { $('dialogo-registro').showModal(); form.elements.donante.focus(); };
  const cerrarRegistro = () => { $('dialogo-registro').close(); limpiarFormulario(); };

  function editar(item) {
    limpiarFormulario();
    editando = item.id_donacion;
    form.elements.tipo.value = item.tipo;
    tiposFormulario();
    form.elements.donante.value = item.donante || '';
    form.elements.monto.value = item.monto ?? '';
    form.elements.descripcion.value = item.descripcion || '';
    form.elements.metodo.value = item.metodo;
    if (item.categoria && item.tipo === 'MATERIAL') form.elements.categoria.value = item.categoria;
    form.elements.destino.value = item.destino || 'Uso general';
    form.elements.fecha.value = item.fecha.slice(0, 10);
    $('titulo-registro').textContent = 'Editar donación';
    $('guardar-d').textContent = 'Guardar cambios';
    revisarDonante();
    abrirRegistro();
  }

  async function anular(item) {
    const motivo = await fmPedirMotivo(`¿Anular la donación de ${item.donante}? Se conserva en el historial.`,
      { titulo: 'Anular donación', etiqueta: 'Motivo de la anulación', aceptar: 'Sí, anular' });
    if (motivo === null) return;
    await api(`/${item.id_donacion}/anular`, 'POST', { motivo });
    $('detalle-d').open && $('detalle-d').close();
    await cargar();
    aviso('Donación anulada. Se conserva en el historial.');
  }

  const comprobante = item => window.open(`donacion-comprobante.html?id=${item.id_donacion}`, '_blank', 'noopener');

  async function verDetalle(item) {
    const { items } = await api(`/${item.id_donacion}/historial`);
    const material = item.tipo === 'MATERIAL';
    const datos = [
      ['Número', `DON-${String(item.id_donacion).padStart(5, '0')}`], ['Estado', item.estado === 'ACTIVA' ? 'Activa' : 'Anulada'],
      ['Donante', item.donante], ['Tipo', material ? 'En especie' : 'Dinero'],
      [material ? 'Clasificación' : 'Monto', material ? (item.categoria || 'Sin clasificar') : moneda(item.monto)],
      ['Destino', item.destino || 'Sin destino'], ['Fecha', fechaCorta(item.fecha)], ['Método', item.metodo],
      ['Registrado por', item.responsable || '—'], ['Registrado el', fechaHora(item.fecha_registro)],
      ['Descripción', item.descripcion || 'Sin descripción', true]
    ];
    $('detalle-datos').replaceChildren(...datos.map(([dt, dd, completo]) => {
      const div = el('div', completo ? 'completo' : '');
      div.append(el('dt', '', dt), el('dd', '', dd));
      return div;
    }));
    $('detalle-historial').replaceChildren(...(items.length ? items.map(h => {
      const li = el('li');
      li.append(el('small', '', `${fechaHora(h.fecha)} · ${h.usuario || 'Usuario ' + h.id_usuario}`), document.createTextNode(h.resumen));
      return li;
    }) : [el('li', '', 'Sin movimientos registrados.')]));
    const acciones = $('detalle-acciones');
    acciones.replaceChildren();
    if (item.estado === 'ACTIVA' && puede('donaciones.desactivar')) acciones.append(boton('Anular', () => anular(item), 'btn-tabla peligro'));
    if (puede('donaciones.comprobantes', 'donaciones.consultar') && item.estado === 'ACTIVA') acciones.append(boton('Imprimir comprobante', () => comprobante(item), 'btn-secundario'));
    if (item.estado === 'ACTIVA' && puede('donaciones.modificar')) acciones.append(boton('Editar', () => { $('detalle-d').close(); editar(item); }, 'btn-primary'));
    $('detalle-titulo').textContent = `Donación de ${item.donante}`;
    $('detalle-d').showModal();
  }

  function pintar() {
    const tbody = $('donaciones');
    tbody.replaceChildren();
    const paginas = Math.max(1, Math.ceil(registros.length / POR_PAGINA));
    pagina = Math.min(pagina, paginas);
    for (const item of registros.slice((pagina - 1) * POR_PAGINA, pagina * POR_PAGINA)) {
      const material = item.tipo === 'MATERIAL';
      const tr = el('tr');
      const donante = el('td', 'celda-donante');
      donante.append(el('strong', '', item.donante), el('span', '', item.metodo || ''));
      const donacion = el('td', 'celda-donacion');
      donacion.append(insignia(material ? 'En especie' : 'Dinero', material ? 'material' : 'monetaria'));
      if (material) {
        const articulos = el('span', 'articulos', item.descripcion || 'Sin descripción');
        articulos.title = item.descripcion || '';
        donacion.append(articulos);
      } else {
        donacion.append(el('span', 'monto', moneda(item.monto)));
      }
      const destino = el('td', 'celda-destino');
      destino.append(el('strong', '', item.destino || 'Sin destino'), el('span', '', material ? (item.categoria || 'Sin clasificar') : 'Dinero'));
      const fecha = el('td', 'celda-fecha', fechaCorta(item.fecha));
      if (item.responsable) fecha.append(el('span', '', 'por ' + item.responsable));
      const estado = el('td');
      estado.append(insignia(item.estado === 'ACTIVA' ? 'Activa' : 'Anulada', item.estado === 'ACTIVA' ? 'activa' : 'anulada'));
      const acciones = el('td', 'acciones-celda');
      acciones.append(boton('Ver', () => verDetalle(item), 'btn-tabla', `Ver donación de ${item.donante}`));
      if (item.estado === 'ACTIVA') {
        if (puede('donaciones.modificar')) acciones.append(boton('Editar', () => editar(item), 'btn-tabla', `Editar donación de ${item.donante}`));
      }
      tr.append(donante, donacion, destino, fecha, estado, acciones);
      tbody.append(tr);
    }
    if (!registros.length) {
      const td = el('td', 'vacio', 'No hay donaciones con estos filtros. Pruebe con otro período o limpie los filtros.');
      td.colSpan = 6;
      const tr = el('tr');
      tr.append(td);
      tbody.append(tr);
    }
    $('conteo').textContent = `${registros.length} ${registros.length === 1 ? 'donación' : 'donaciones'}`;
    $('pagina-texto').textContent = `Página ${pagina} de ${paginas}`;
    $('anterior').disabled = pagina <= 1;
    $('siguiente').disabled = pagina >= paginas;
  }

  const consulta = () => {
    const datos = new URLSearchParams();
    for (const [k, v] of new FormData(filtros)) if (v) datos.set(k, v);
    return datos;
  };

  async function cargar() {
    const params = consulta();
    const resumenParams = new URLSearchParams(params);
    resumenParams.delete('estado');
    if (!resumenParams.get('desde') && !resumenParams.get('hasta')) resumenParams.set('desde', '1900-01-01');
    const [lista, res] = await Promise.all([api('?' + params), api('/resumen?' + resumenParams)]);
    registros = lista.items;
    pintar();
    $('total').textContent = moneda(res.total_monetario);
    $('cantidad').textContent = res.cantidad;
    $('cantidad-detalle').textContent = `${res.monetarias} en dinero · ${res.materiales} en especie`;
    contarFiltros();
    $('promedio').textContent = moneda(res.promedio);
    $('donantes-cantidad').textContent = res.donantes;
    $('periodo-texto').textContent = textoPeriodo();
  }

  let espera;
  const recargar = (inmediato) => {
    clearTimeout(espera);
    espera = setTimeout(() => { pagina = 1; cargar().catch(e => aviso(e.message, 'error')); }, inmediato ? 0 : 300);
  };

  function quitarFiltroDonante() {
    filtros.elements.id_donante.value = '';
    $('filtro-donante').hidden = true;
  }

  function limpiarFiltros() {
    filtros.reset();
    quitarFiltroDonante();
    elegirPeriodo('anio');
    recargar(true);
  }

  async function exportar() {
    const b = $('exportar');
    b.disabled = true;
    try {
      const r = await fetch('/api/donaciones/exportar?' + consulta(), { credentials: 'same-origin' });
      if (!r.ok) {
        const j = await r.json().catch(() => ({}));
        throw Error(j.error || 'No se pudo exportar.');
      }
      const archivo = await r.blob();
      const nombre = (r.headers.get('content-disposition') || '').match(/filename="([^"]+)"/)?.[1] || 'donaciones.xlsx';
      const enlace = el('a');
      enlace.href = URL.createObjectURL(archivo);
      enlace.download = nombre;
      document.body.append(enlace);
      enlace.click();
      URL.revokeObjectURL(enlace.href);
      enlace.remove();
      aviso('Se descargó el archivo de Excel con las donaciones filtradas.');
    } finally {
      b.disabled = false;
    }
  }

  // ------------------------------------------------------------ donantes

  function revisarDonante() {
    const nombre = form.elements.donante.value.trim().toLowerCase();
    const existe = donantes.find(d => d.nombre.toLowerCase() === nombre);
    $('ayuda-donante').textContent = !nombre ? '' : existe
      ? `Donante registrado${existe.donaciones ? ` · ${existe.donaciones} ${existe.donaciones === 1 ? 'donación anterior' : 'donaciones anteriores'}` : ''}.`
      : 'Donante nuevo: se registrará con esta donación.';
  }

  async function cargarDonantes() {
    const data = await api('/donantes');
    donantes = data.items;
    vePrivados = data.ve_privados;
    $('lista-donantes').replaceChildren(...donantes.filter(d => d.estado === 'ACTIVO').map(d => new Option(d.nombre)));
    pintarDonantes();
  }

  function pintarDonantes() {
    const q = $('buscar-donante').value.trim().toLowerCase();
    const lista = donantes.filter(d => !q || d.nombre.toLowerCase().includes(q));
    $('th-contacto').hidden = !vePrivados;
    const tbody = $('donantes');
    tbody.replaceChildren(...lista.map(d => {
      const tr = el('tr');
      const nombre = el('td', 'celda-donante');
      nombre.append(el('strong', '', d.nombre));
      if (vePrivados && d.identificacion) nombre.append(el('span', '', d.identificacion));
      const celdas = [nombre, el('td', '', d.tipo_donante === 'EMPRESA' ? 'Empresa' : 'Persona')];
      if (vePrivados) celdas.push(el('td', 'celda-responsable', [d.telefono, d.correo].filter(Boolean).join(' · ') || '—'));
      const estado = el('td');
      estado.append(insignia(d.estado === 'ACTIVO' ? 'Activo' : 'Inactivo', d.estado === 'ACTIVO' ? 'activa' : 'anulada'));
      const acciones = el('td', 'acciones-celda');
      acciones.append(boton('Ver donaciones', () => verDonacionesDe(d), 'btn-tabla', `Ver donaciones de ${d.nombre}`));
      if (puede('donantes.gestionar')) acciones.append(boton('Editar', () => abrirDonante(d), 'btn-tabla', `Editar a ${d.nombre}`));
      celdas.push(el('td', '', String(d.donaciones || 0)), el('td', '', moneda(d.total_monetario)), el('td', '', fechaCorta(d.ultima)), estado, acciones);
      tr.append(...celdas);
      return tr;
    }));
    if (!lista.length) {
      const td = el('td', 'vacio', q ? 'Ningún donante coincide con la búsqueda.' : 'Todavía no hay donantes registrados.');
      td.colSpan = vePrivados ? 8 : 7;
      const tr = el('tr');
      tr.append(td);
      tbody.append(tr);
    }
  }

  function verDonacionesDe(d) {
    cambiarPestana('donaciones');
    filtros.reset();
    elegirPeriodo('todo');
    filtros.elements.estado.value = '';
    filtros.elements.id_donante.value = d.id_donante;
    const caja = $('filtro-donante');
    caja.replaceChildren(el('span', '', `Mostrando solo las donaciones de ${d.nombre}.`), boton('Quitar', () => { quitarFiltroDonante(); recargar(true); }, 'btn-tabla'));
    caja.hidden = false;
    recargar(true);
  }

  function abrirDonante(d) {
    formDonante.reset();
    errorEn('error-donante', '');
    editandoDonante = d ? d.id_donante : null;
    $('titulo-donante').textContent = d ? 'Editar donante' : 'Registrar donante';
    $('campo-estado-donante').hidden = !d;
    if (d) for (const k of ['nombre', 'tipo_donante', 'identificacion', 'telefono', 'correo', 'direccion', 'notas', 'estado']) {
      if (formDonante.elements[k]) formDonante.elements[k].value = d[k] ?? '';
    }
    $('dialogo-donante').showModal();
    formDonante.elements.nombre.focus();
  }

  // ------------------------------------------------------------ pestañas

  function cambiarPestana(cual) {
    for (const nombre of ['donaciones', 'donantes']) {
      $('tab-' + nombre).setAttribute('aria-selected', String(nombre === cual));
      $('panel-' + nombre).hidden = nombre !== cual;
    }
    if (cual === 'donantes') cargarDonantes().catch(e => aviso(e.message, 'error'));
  }

  // ------------------------------------------------------------ eventos

  form.addEventListener('submit', async event => {
    event.preventDefault();
    errorEn('error-registro', '');
    const datos = Object.fromEntries(new FormData(form));
    if (!datos.donante.trim()) return errorEn('error-registro', 'Escriba el nombre del donante.');
    if (datos.tipo === 'MONETARIA' && !String(datos.monto || '').trim()) return errorEn('error-registro', 'Escriba el monto donado.');
    if (datos.tipo === 'MONETARIA' && !(Number(datos.monto) > 0)) return errorEn('error-registro', 'El monto debe ser un número mayor que cero.');
    if (datos.tipo === 'MATERIAL' && !datos.descripcion.trim()) return errorEn('error-registro', 'Describa los artículos donados.');
    $('guardar-d').disabled = true;
    try {
      await api(editando ? '/' + editando : '', editando ? 'PUT' : 'POST', datos);
      const eraEdicion = Boolean(editando);
      cerrarRegistro();
      await Promise.all([cargar(), cargarDonantes()]);
      aviso(eraEdicion ? 'Cambios guardados.' : 'Donación registrada correctamente.');
    } catch (e) {
      errorEn('error-registro', e.message);
    } finally {
      $('guardar-d').disabled = false;
    }
  });

  formDonante.addEventListener('submit', async event => {
    event.preventDefault();
    errorEn('error-donante', '');
    const datos = Object.fromEntries(new FormData(formDonante));
    if (!datos.nombre.trim()) return errorEn('error-donante', 'Escriba el nombre del donante.');
    $('guardar-donante').disabled = true;
    try {
      await api(editandoDonante ? '/donantes/' + editandoDonante : '/donantes', editandoDonante ? 'PUT' : 'POST', datos);
      $('dialogo-donante').close();
      await cargarDonantes();
      if (editandoDonante) await cargar();
      aviso('Donante guardado.');
    } catch (e) {
      errorEn('error-donante', e.message);
    } finally {
      $('guardar-donante').disabled = false;
    }
  });

  form.querySelectorAll('input[name="tipo"]').forEach(r => r.addEventListener('change', tiposFormulario));
  form.elements.donante.addEventListener('input', revisarDonante);
  $('cancelar-d').onclick = cerrarRegistro;
  $('cerrar-registro').onclick = cerrarRegistro;
  $('cancelar-donante').onclick = () => $('dialogo-donante').close();
  $('cerrar-donante').onclick = () => $('dialogo-donante').close();
  $('cerrar-detalle').onclick = () => $('detalle-d').close();
  filtros.addEventListener('submit', e => { e.preventDefault(); recargar(true); });
  filtros.addEventListener('input', e => { if (e.target.name === 'q') { contarFiltros(); recargar(false); } });
  filtros.addEventListener('change', e => {
    const { desde, hasta } = filtros.elements;
    if (e.target.id === 'periodo') elegirPeriodo(e.target.value);
    // Si las fechas quedan al revés, la otra se ajusta a la que se acaba de elegir.
    if (desde.value && hasta.value && desde.value > hasta.value) {
      if (e.target === desde) hasta.value = hoy > desde.value ? hoy : desde.value;
      else desde.value = hasta.value;
    }
    contarFiltros();
    recargar(true);
  });
  $('limpiar').onclick = limpiarFiltros;
  $('anterior').onclick = () => { pagina--; pintar(); };
  $('siguiente').onclick = () => { pagina++; pintar(); };
  $('nuevo-d').onclick = () => { limpiarFormulario(); abrirRegistro(); };
  $('nuevo-donante').onclick = () => abrirDonante(null);
  $('exportar').onclick = () => exportar().catch(e => aviso(e.message, 'error'));
  $('buscar-donante').addEventListener('input', pintarDonantes);
  $('tab-donaciones').onclick = () => cambiarPestana('donaciones');
  $('tab-donantes').onclick = () => cambiarPestana('donantes');

  async function iniciar() {
    try {
      const [sesion, cat] = await Promise.all([api('/sesion'), api('/catalogo')]);
      csrf = sesion.csrf;
      permisos = new Set(sesion.permisos);
      catalogo = cat;
      opciones(form.elements.categoria, cat.categorias);
      opciones(form.elements.destino, cat.destinos);
      opciones($('filtro-categoria'), ['Dinero', ...cat.categorias], ['', 'Todas']);
      opciones($('filtro-destino'), cat.destinos, ['', 'Todos']);
      $('filtro-categoria').append(new Option('Sin clasificar', 'SIN'));
      $('filtro-destino').append(new Option('Sin destino', 'SIN'));
      form.elements.fecha.max = hoy;
      $('nuevo-d').hidden = !puede('donaciones.crear');
      $('nuevo-donante').hidden = !puede('donantes.gestionar', 'donaciones.crear');
      $('exportar').hidden = !puede('reportes.exportar', 'reportes.donaciones');
      limpiarFormulario();
      elegirPeriodo('anio');
      await Promise.all([cargar(), cargarDonantes()]);
      if (new URLSearchParams(location.search).get('nueva') === '1' && puede('donaciones.crear')) abrirRegistro();
    } catch (e) {
      aviso(e.message, 'error');
    }
  }
  iniciar();
})();
