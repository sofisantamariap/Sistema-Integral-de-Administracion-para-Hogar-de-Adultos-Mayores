(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  let csrf = '', permisos = new Set(), datos = null;
  let pestana = null, estadoItems = 'ACTIVO', estadoMensajes = 'NUEVA';
  let editando = null, fotoNueva = null, quitarFoto = false;

  const PESTANAS = [
    { id: 'institucional', titulo: 'Información', panel: 'panel-institucional', permiso: ['contenido.institucional'] },
    { id: 'contacto', titulo: 'Contacto', panel: 'panel-contacto', permiso: ['contenido.institucional'] },
    { id: 'donar', titulo: 'Donar', panel: 'panel-donar', permiso: ['contenido.donaciones'] },
    { id: 'SERVICIO', titulo: 'Servicios', panel: 'panel-items', prefijo: 'servicios',
      ayuda: 'Los servicios que ofrece la Fundación.', nuevo: 'Agregar servicio', singular: 'servicio' },
    { id: 'NOTICIA', titulo: 'Noticias', panel: 'panel-items', prefijo: 'noticias',
      ayuda: 'Las noticias se muestran desde su fecha de publicación, de la más reciente a la más antigua.', nuevo: 'Agregar noticia', singular: 'noticia' },
    { id: 'GALERIA', titulo: 'Galería', panel: 'panel-items', prefijo: 'galeria',
      ayuda: 'Fotos de actividades y del hogar. Evite fotos donde se reconozca a residentes sin su autorización.', nuevo: 'Agregar foto', singular: 'foto' },
    { id: 'mensajes', titulo: 'Mensajes', panel: 'panel-mensajes', permiso: ['consultas.consultar'] }
  ];
  // Fecha de hoy en Costa Rica (no en UTC, que de noche ya es "mañana").
  const HOY = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Costa_Rica', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
  const puede = codigos => codigos.some(c => permisos.has(c));
  const permisosDe = p => p.prefijo ? ['crear', 'modificar', 'desactivar'].map(a => `${p.prefijo}.${a}`) : p.permiso;
  const el = (tag, clase, texto) => {
    const n = document.createElement(tag);
    if (clase) n.className = clase;
    if (texto !== undefined && texto !== null) n.textContent = texto;
    return n;
  };
  const fecha = f => f ? new Date(f.slice(0, 10) + 'T00:00').toLocaleDateString('es-CR', { day: 'numeric', month: 'short', year: 'numeric' }) : '';
  const fechaHora = f => f ? new Date(f).toLocaleString('es-CR', { dateStyle: 'medium', timeStyle: 'short' }) : '';

  function aviso(texto, error = false) {
    const caja = $('aviso');
    caja.textContent = texto;
    caja.className = 'aviso' + (error ? ' error' : '');
    caja.hidden = !texto;
    if (texto) setTimeout(() => { if (caja.textContent === texto) caja.hidden = true; }, 6000);
  }

  async function api(ruta, method = 'GET', data) {
    const r = await fetch('/api/sitio' + ruta, {
      method, credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, Accept: 'application/json' },
      body: data === undefined ? undefined : JSON.stringify(data)
    });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error || 'No se pudo completar la operación.');
    return j;
  }

  // ------------------------------------------------------------ pestañas

  function pintarPestanas() {
    const visibles = PESTANAS.filter(p => puede(permisosDe(p)));
    $('pestanas').replaceChildren(...visibles.map(p => {
      const b = el('button', '', p.titulo);
      b.type = 'button';
      b.setAttribute('role', 'tab');
      b.setAttribute('aria-selected', String(p.id === pestana));
      if (p.id === 'mensajes') {
        const nuevos = datos.consultas.filter(c => c.estado === 'NUEVA').length;
        if (nuevos) b.append(el('span', 'contador', String(nuevos)));
      }
      b.addEventListener('click', () => abrir(p.id));
      return b;
    }));
    if (!visibles.length) aviso('Su rol no tiene secciones de la página web para administrar.', true);
    return visibles;
  }

  function abrir(id) {
    pestana = id;
    try { sessionStorage.setItem('fm-sitio-pestana', id); } catch (e) { /* sin almacenamiento */ }
    const p = PESTANAS.find(x => x.id === id);
    document.querySelectorAll('.panel').forEach(n => { n.hidden = n.id !== p.panel; });
    pintarPestanas();
    if (p.panel === 'panel-items') pintarItems();
    if (id === 'mensajes') pintarMensajes();
  }

  // ------------------------------------------------------------ secciones de texto

  function llenarSecciones() {
    document.querySelectorAll('.form-seccion').forEach(form => {
      const valores = datos[form.dataset.seccion] || {};
      for (const campo of form.elements) if (campo.name) campo.value = valores[campo.name] || '';
    });
    document.querySelectorAll('.form-seccion textarea[maxlength]').forEach(actualizarContador);
  }

  // Contador de letras debajo de cada texto largo (aparece al acercarse al máximo).
  function actualizarContador(campo) {
    let nota = campo.parentElement.querySelector('.contador-letras');
    if (!nota) {
      nota = el('span', 'contador-letras');
      nota.setAttribute('aria-live', 'polite');
      campo.after(nota);
      campo.addEventListener('input', () => actualizarContador(campo));
    }
    const max = Number(campo.maxLength), usado = campo.value.length;
    nota.textContent = usado > max * 0.6 ? `${usado} de ${max} caracteres` : '';
    nota.classList.toggle('cerca', usado > max * 0.9);
  }

  document.querySelectorAll('.form-seccion').forEach(form => form.addEventListener('submit', async e => {
    e.preventDefault();
    const boton = form.querySelector('button[type="submit"]');
    boton.disabled = true;
    try {
      const valores = Object.fromEntries(new FormData(form));
      await api('/seccion/' + form.dataset.seccion, 'PUT', valores);
      datos[form.dataset.seccion] = valores;
      aviso('Cambios guardados. Ya se ven en la página pública.');
    } catch (err) {
      aviso(err.message, true);
    } finally {
      boton.disabled = false;
    }
  }));

  // ------------------------------------------------------------ publicaciones

  function pintarItems() {
    const p = PESTANAS.find(x => x.id === pestana);
    $('items-titulo').textContent = p.titulo;
    $('items-ayuda').textContent = p.ayuda;
    $('nuevo-item').textContent = p.nuevo;
    $('nuevo-item').hidden = !permisos.has(p.prefijo + '.crear');
    document.querySelectorAll('[data-estado]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.estado === estadoItems)));
    const items = datos.items.filter(i => i.tipo === pestana && i.estado === estadoItems);
    const lista = $('lista-items');
    if (!items.length) {
      lista.replaceChildren(el('li', 'vacio', estadoItems === 'ACTIVO'
        ? `Todavía no hay ${p.titulo.toLowerCase()} publicadas en la página.` : 'No hay publicaciones ocultas.'));
      return;
    }
    lista.replaceChildren(...items.map(item => {
      const li = el('li', 'item');
      if (item.imagen) { const img = el('img'); img.src = item.imagen; img.alt = ''; img.loading = 'lazy'; li.append(img); }
      else li.append(el('div', 'sin-foto', 'Sin foto'));
      const info = el('div');
      info.append(el('strong', '', item.titulo || 'Sin título'),
        el('span', '', [pestana === 'NOTICIA' ? fecha(item.fecha_publicacion) : `Orden ${item.orden}`, item.autor ? 'por ' + item.autor : ''].filter(Boolean).join(' · ')));
      if (item.texto) info.append(el('span', 'texto-corto', item.texto));
      li.append(info);
      const acciones = el('div', 'item-acciones');
      if (permisos.has(p.prefijo + '.modificar')) acciones.append(boton('Editar', () => abrirItem(item)));
      if (item.estado === 'ACTIVO' && permisos.has(p.prefijo + '.desactivar')) {
        acciones.append(boton('Ocultar', () => cambiarEstado(item, 'INACTIVO'), 'btn-tabla peligro'));
      } else if (item.estado === 'INACTIVO' && permisos.has(p.prefijo + '.modificar')) {
        acciones.append(boton('Publicar de nuevo', () => cambiarEstado(item, 'ACTIVO')));
      }
      li.append(acciones);
      return li;
    }));
  }

  function boton(texto, fn, clase = 'btn-tabla') {
    const b = el('button', clase, texto);
    b.type = 'button';
    b.addEventListener('click', () => Promise.resolve().then(fn).catch(e => aviso(e.message, true)));
    return b;
  }

  async function cambiarEstado(item, estado) {
    if (estado === 'INACTIVO' && window.fmConfirmar && !(await fmConfirmar(
      `"${item.titulo || 'Esta publicación'}" dejará de verse en la página pública. Puede publicarla de nuevo cuando quiera.`,
      { titulo: 'Ocultar publicación', aceptar: 'Sí, ocultar' }))) return;
    await api(`/items/${item.id_item}/estado`, 'POST', { estado });
    await recargar();
    aviso(estado === 'ACTIVO' ? 'Publicación visible de nuevo.' : 'Publicación ocultada.');
  }

  function abrirItem(item) {
    const p = PESTANAS.find(x => x.id === pestana);
    editando = item ? item.id_item : null;
    fotoNueva = null;
    quitarFoto = false;
    const form = $('form-item');
    form.reset();
    $('error-item').hidden = true;
    const galeria = pestana === 'GALERIA';
    $('dialogo-item-titulo').textContent = (item ? 'Editar ' : 'Agregar ') + p.singular;
    $('it-titulo-label').textContent = galeria ? 'Descripción corta de la foto (opcional)' : 'Título';
    $('it-texto-label').textContent = pestana === 'NOTICIA' ? 'Texto de la noticia' : 'Descripción';
    $('campo-texto').hidden = galeria;
    $('campo-fecha').hidden = pestana !== 'NOTICIA';
    $('it-foto-label').textContent = galeria ? 'Foto' : 'Foto (opcional)';
    form.elements.titulo.value = item?.titulo || '';
    form.elements.texto.value = item?.texto || '';
    form.elements.fecha_publicacion.value = (item?.fecha_publicacion || HOY).slice(0, 10);
    form.elements.orden.value = item?.orden ?? 0;
    vistaPrevia(item?.imagen || null);
    $('dialogo-item').showModal();
    (galeria ? $('it-imagen') : form.elements.titulo).focus();
  }

  function vistaPrevia(src) {
    $('it-vista').hidden = !src;
    if (src) $('it-vista').src = src;
    $('it-quitar').hidden = !src || pestana === 'GALERIA';
  }

  // Reduce la foto en el navegador para que suba rápido (máximo 1600 px, JPG).
  function reducirFoto(archivo) {
    return new Promise((resolve, reject) => {
      if (!/^image\/(jpeg|png)$/.test(archivo.type)) return reject(new Error('Elija una foto JPG o PNG.'));
      const lector = new FileReader();
      lector.onerror = () => reject(new Error('No se pudo leer la foto.'));
      lector.onload = () => {
        const img = new Image();
        img.onerror = () => reject(new Error('No se pudo abrir la foto.'));
        img.onload = () => {
          const escala = Math.min(1, 1600 / Math.max(img.width, img.height));
          const lienzo = document.createElement('canvas');
          lienzo.width = Math.round(img.width * escala);
          lienzo.height = Math.round(img.height * escala);
          const ctx = lienzo.getContext('2d');
          ctx.fillStyle = '#ffffff';
          ctx.fillRect(0, 0, lienzo.width, lienzo.height);
          ctx.drawImage(img, 0, 0, lienzo.width, lienzo.height);
          let calidad = 0.85, dato = lienzo.toDataURL('image/jpeg', calidad);
          while (dato.length > 900000 && calidad > 0.4) { calidad -= 0.1; dato = lienzo.toDataURL('image/jpeg', calidad); }
          resolve(dato);
        };
        img.src = lector.result;
      };
      lector.readAsDataURL(archivo);
    });
  }

  $('it-imagen').addEventListener('change', async e => {
    const archivo = e.target.files[0];
    if (!archivo) return;
    try {
      fotoNueva = await reducirFoto(archivo);
      quitarFoto = false;
      vistaPrevia(fotoNueva);
      $('error-item').hidden = true;
    } catch (err) {
      $('error-item').textContent = err.message;
      $('error-item').hidden = false;
    }
  });
  $('it-quitar').addEventListener('click', () => { fotoNueva = null; quitarFoto = true; $('it-imagen').value = ''; vistaPrevia(null); });

  $('form-item').addEventListener('submit', async e => {
    e.preventDefault();
    const form = e.target;
    const error = msg => { $('error-item').textContent = msg; $('error-item').hidden = false; };
    const valores = Object.fromEntries(new FormData(form));
    if (pestana !== 'GALERIA' && valores.titulo.trim().length < 3) return error('Escriba un título.');
    if (pestana === 'NOTICIA' && !valores.texto.trim()) return error('Escriba el texto de la noticia.');
    if (pestana === 'GALERIA' && !editando && !fotoNueva) return error('Elija la foto.');
    const datosEnvio = { ...valores, tipo: pestana };
    if (fotoNueva) datosEnvio.imagen = fotoNueva;
    if (quitarFoto) datosEnvio.quitar_imagen = true;
    $('guardar-item').disabled = true;
    try {
      await api(editando ? `/items/${editando}` : '/items', editando ? 'PUT' : 'POST', datosEnvio);
      $('dialogo-item').close();
      estadoItems = 'ACTIVO';
      await recargar();
      aviso(editando ? 'Cambios guardados.' : 'Publicado en la página web.');
    } catch (err) {
      error(err.message);
    } finally {
      $('guardar-item').disabled = false;
    }
  });

  $('nuevo-item').addEventListener('click', () => abrirItem(null));
  $('cerrar-item').addEventListener('click', () => $('dialogo-item').close());
  $('cancelar-item').addEventListener('click', () => $('dialogo-item').close());
  document.querySelectorAll('[data-estado]').forEach(b => b.addEventListener('click', () => { estadoItems = b.dataset.estado; pintarItems(); }));

  // ------------------------------------------------------------ mensajes

  function pintarMensajes() {
    document.querySelectorAll('[data-mensajes]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.mensajes === estadoMensajes)));
    const lista = datos.consultas.filter(c => c.estado === estadoMensajes);
    if (!lista.length) {
      $('lista-mensajes').replaceChildren(el('li', 'vacio', estadoMensajes === 'NUEVA' ? 'No hay mensajes por atender.' : 'Todavía no hay mensajes atendidos.'));
      return;
    }
    $('lista-mensajes').replaceChildren(...lista.map(c => {
      const li = el('li', 'mensaje');
      const cab = el('div', 'mensaje-cabecera');
      const quien = el('div');
      quien.append(el('strong', '', c.nombre), el('span', '', ' · ' + (c.asunto || 'Consulta general')));
      cab.append(quien, el('span', '', fechaHora(c.fecha)));
      const contacto = el('div', 'datos');
      if (c.correo) { const a = el('a', '', c.correo); a.href = `mailto:${c.correo}?subject=${encodeURIComponent('Respuesta: ' + (c.asunto || 'su consulta'))}`; contacto.append(a); }
      if (c.telefono) { const a = el('a', '', c.telefono); a.href = 'tel:' + c.telefono.replace(/[^0-9+]/g, ''); contacto.append(a); }
      li.append(cab, el('p', '', c.mensaje), contacto);
      if (c.estado === 'NUEVA') li.append(boton('Marcar como atendido', async () => {
        await api(`/consultas/${c.id_consulta}/atendida`, 'POST', {});
        await recargar();
        aviso('Mensaje marcado como atendido.');
      }));
      else li.append(el('span', 'ayuda', `Atendido ${c.atendida_por_nombre ? 'por ' + c.atendida_por_nombre : ''} ${fechaHora(c.fecha_atencion)}`));
      return li;
    }));
  }
  document.querySelectorAll('[data-mensajes]').forEach(b => b.addEventListener('click', () => { estadoMensajes = b.dataset.mensajes; pintarMensajes(); }));

  // ------------------------------------------------------------ inicio

  async function recargar() {
    datos = await api('/gestion');
    csrf = datos.csrf;
    permisos = new Set(datos.permisos);
    llenarSecciones();
    if (pestana) abrir(pestana);
  }

  async function iniciar() {
    try {
      await recargar();
      const visibles = pintarPestanas();
      let guardada = null;
      try { guardada = sessionStorage.getItem('fm-sitio-pestana'); } catch (e) { /* sin almacenamiento */ }
      const inicial = visibles.find(p => p.id === guardada) || visibles[0];
      if (inicial) abrir(inicial.id);
    } catch (e) {
      aviso(e.message, true);
    }
  }
  iniciar();
})();
