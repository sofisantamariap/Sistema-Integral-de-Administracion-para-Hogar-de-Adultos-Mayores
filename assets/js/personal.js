'use strict';

(() => {
  const $ = id => document.getElementById(id);

  let session;
  let people = [];
  let editing = null;
  let selected = null;
  let unread = [];
  let requests = [];
  let ownRequests = [];
  let policyVersion;
  const leaveLabels = { PERMISO: 'Permiso', VACACIONES: 'Vacaciones', MEDICO: 'Médico', PERSONAL: 'Personal', OTRO: 'Otro', PENDIENTE: 'Pendiente', APROBADO: 'Aprobado', RECHAZADO: 'Rechazado' };

  const has = permiso => session.permisos.includes(permiso);

  const msg = texto => {
    const ficha = $('detalle-personal');
    if (ficha?.open) {
      resultadoFicha(texto, 'error');
      return;
    }
    const box = $('mensaje-personal');
    if (!box) {
      if (texto) console.warn('[Gestión del personal]', texto);
      return;
    }
    box.replaceChildren();
    if (!texto) return;
    const close = element('button', 'Cerrar aviso');
    close.type = 'button';
    close.className = 'accion';
    close.addEventListener('click', () => box.replaceChildren());
    box.append(close, document.createTextNode(texto));
  };

  function resultadoFicha(texto, tipo = '') {
    const caja = $('ficha-resultado');
    if (!caja) return;
    caja.textContent = texto || '';
    caja.className = texto ? tipo : '';
  }

  const formData = id => {
    return Object.fromEntries(new FormData($(id)));
  };

  const today = () => {
    return new Intl.DateTimeFormat('en-CA', {
      timeZone: 'America/Costa_Rica',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit'
    }).format(new Date());
  };

  async function api(path, method = 'GET', data) {
    const response = await fetch('/api/personal' + path, {
      method,
      headers: {
        'Content-Type': 'application/json',
        'X-CSRF-Token': session?.csrf || ''
      },
      body: data === undefined ? undefined : JSON.stringify(data)
    });

    if (!response.headers.get('content-type')?.includes('application/json')) {
      throw new Error('Su sesión terminó. Inicie sesión nuevamente.');
    }
    const json = await response.json();

    if (!response.ok) {
      throw new Error(
        json.error || 'No se pudo completar la operación.'
      );
    }

    return json;
  }

  function bind(id, event, action) {
    const control = $(id);
    // El menú unificado puede reemplazar controles del menú antiguo.
    // Su ausencia no debe impedir que se inicialicen los formularios.
    if (!control) {
      console.warn('[Gestión del personal] Control no presente:', id);
      return;
    }
    control.addEventListener(event, async e => {
      e.preventDefault();

      const button = e.submitter || (
        e.currentTarget.tagName === 'BUTTON'
          ? e.currentTarget
          : null
      );

      if (button) {
        button.disabled = true;
      }

      try {
        await action(e);
      } catch (error) {
        msg(error.message);
      } finally {
        if (button) {
          button.disabled = button.dataset.unavailable === 'true';
        }
      }
    });
  }

  function element(tag, text) {
    const node = document.createElement(tag);

    if (text !== undefined) {
      node.textContent = text ?? '—';
    }

    return node;
  }

  function table(id, items, fields, extra) {
    const tbody = $(id);
    tbody.replaceChildren();

    if (!items.length) {
      const row = element('tr');
      const cell = element('td', 'No hay registros disponibles.');

      cell.colSpan = fields.length + (extra ? 1 : 0);
      row.append(cell);
      tbody.append(row);
      return;
    }

    items.forEach(item => {
      const row = element('tr');

      const labels = [...tbody.closest('table').querySelectorAll('thead th')].map(node => node.textContent.trim());
      fields.forEach((field, index) => {
        const value = typeof field === 'function'
          ? field(item)
          : item[field];

        const cell = value instanceof Node ? element('td') : element('td', value);
        if (value instanceof Node) cell.append(value);
        cell.dataset.label = labels[index] || '';
        row.append(cell);
      });

      if (extra) {
        const cell = element('td');
        cell.dataset.label = labels[fields.length] || 'Acciones';
        extra(cell, item);
        row.append(cell);
      }

      tbody.append(row);
    });
  }

  function button(parent, label, action) {
    const btn = element('button', label);

    btn.type = 'button';
    btn.className = 'accion';
    parent.append(btn);

    btn.addEventListener('click', async () => {
      btn.disabled = true;

      try {
        await action();
      } catch (error) {
        msg(error.message);
      } finally {
        btn.disabled = false;
      }
    });
    return btn;
  }

  const day = value => value ? value.slice(0, 10) : '—';
  const hour = value => value ? value.slice(11, 19) : '—';
  const dateLabel = value => value ? day(value).split('-').reverse().join('/') : '—';

  // Vacaciones según el Código de Trabajo: 1 día por mes trabajado (art. 153), sin acumular (art. 159).
  function textoVacaciones(saldo) {
    const pendientes = saldo.reservados ? ` · ${saldo.reservados} por aprobar` : '';
    return `Vacaciones: ${saldo.acumulados} días ganados en el último año (1 por mes trabajado) · ` +
      `${saldo.utilizados} tomados${pendientes} · le quedan ${saldo.disponibles} por disfrutar.`;
  }

  // ---- Navegación por semanas (lunes a domingo) con flechas ‹ ›
  const MESES_CORTOS = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto',
    'septiembre', 'octubre', 'noviembre', 'diciembre'];
  const isoLocal = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  function lunesDe(fechaIso) {
    const d = new Date(fechaIso + 'T12:00:00');
    d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
    return d;
  }
  function textoSemana(desde, hasta, numero) {
    const a = new Date(desde + 'T12:00:00'), b = new Date(hasta + 'T12:00:00');
    const rango = a.getMonth() === b.getMonth()
      ? (a.getDate() === b.getDate() ? `${a.getDate()} de ${MESES_CORTOS[b.getMonth()]}` : `del ${a.getDate()} al ${b.getDate()} de ${MESES_CORTOS[b.getMonth()]}`)
      : `del ${a.getDate()} de ${MESES_CORTOS[a.getMonth()]} al ${b.getDate()} de ${MESES_CORTOS[b.getMonth()]}`;
    return `Semana ${numero}: ${rango}`;
  }
  // Pinta las flechas en el contenedor y llama a cargar(desde, hasta) cada vez que cambia la semana.
  // Solo se recorren las semanas del mes actual (el mes de la planilla), empezando por la semana de hoy.
  function navegadorSemanas(contenedorId, cargar) {
    const caja = $(contenedorId);
    const hoy = today();
    const inicioMes = hoy.slice(0, 8) + '01';
    const primerLunes = lunesDe(inicioMes);
    const lunesActual = lunesDe(hoy);
    let lunes = lunesActual;
    const anterior = element('button', '‹'), siguiente = element('button', '›'), rotulo = element('strong');
    anterior.type = siguiente.type = 'button';
    anterior.className = siguiente.className = 'semana-flecha';
    anterior.setAttribute('aria-label', 'Semana anterior');
    siguiente.setAttribute('aria-label', 'Semana siguiente');
    const hoyBtn = element('button', 'Esta semana'); hoyBtn.type = 'button'; hoyBtn.className = 'semana-hoy';
    caja.replaceChildren(anterior, rotulo, siguiente, hoyBtn);
    const pintar = () => {
      const domingo = new Date(lunes); domingo.setDate(domingo.getDate() + 6);
      const desde = isoLocal(lunes) < inicioMes ? inicioMes : isoLocal(lunes);
      const hasta = isoLocal(domingo) > hoy ? hoy : isoLocal(domingo);
      const numero = Math.round((lunes - primerLunes) / (7 * 86400000)) + 1;
      rotulo.textContent = textoSemana(desde, isoLocal(domingo) > hoy && lunes >= lunesActual ? isoLocal(domingo) : hasta, numero);
      anterior.disabled = lunes <= primerLunes;
      siguiente.disabled = lunes >= lunesActual;
      hoyBtn.hidden = lunes >= lunesActual;
      return cargar(desde, hasta);
    };
    const mover = dias => { lunes = new Date(lunes); lunes.setDate(lunes.getDate() + dias); pintar(); };
    anterior.onclick = () => mover(-7);
    siguiente.onclick = () => mover(7);
    hoyBtn.onclick = () => { lunes = lunesActual; pintar(); };
    return pintar();
  }

  function options(id, items, key, label, blank = 'Seleccione') {
    const select = $(id);
    select.replaceChildren();

    const emptyOption = element('option', blank);
    emptyOption.value = '';
    select.append(emptyOption);

    items.forEach(item => {
      const option = element('option', item[label]);
      option.value = item[key];
      select.append(option);
    });
  }

  let cuentasCatalogo = [];
  async function catalog() {
    const data = await api('/catalogo');
    cuentasCatalogo = data.usuarios;
    // Registrar: solo cuentas que todavía no son colaboradores.
    options('f-usuario', data.usuarios.filter(u => !u.id_colaborador)
      .map(u => ({ ...u, etiqueta: `${u.nombre_completo || u.nombre_usuario} (${u.nombre_usuario})` })),
      'id_usuario', 'etiqueta', 'Seleccione la cuenta');
    options('r-usuario', data.usuarios, 'id_usuario', 'nombre_usuario');

    ['f-rol', 'r-rol'].forEach(id => {
      options(
        id,
        data.roles,
        'id_rol',
        'nombre_rol'
      );
    });
  }

  const DIAS = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom'];
  const colones = new Intl.NumberFormat('es-CR', { style: 'currency', currency: 'CRC', maximumFractionDigits: 0 });
  const puedeSalario = () => has('horas.aprobar') && has('personal.sensible');

  function diasTexto(valor) {
    const dias = (valor || '').split(',').filter(Boolean).map(Number).sort((x, y) => x - y);
    if (!dias.length) return '';
    const seguidos = dias.every((d, i) => i === 0 || d === dias[i - 1] + 1);
    return seguidos && dias.length > 2 ? `${DIAS[dias[0]]} a ${DIAS[dias[dias.length - 1]]}` : dias.map(d => DIAS[d]).join(', ');
  }

  function etiqueta(texto) {
    const span = element('span', texto ? texto.charAt(0) + texto.slice(1).toLowerCase() : '—');
    span.className = 'etiqueta ' + (texto || '').toLowerCase();
    return span;
  }

  function celdaDoble(principal, secundario) {
    const td = element('td');
    td.append(document.createTextNode(principal || '—'));
    if (secundario) {
      const sub = element('span', secundario);
      sub.className = 'celda-sub';
      td.append(sub);
    }
    return td;
  }

  async function loadPeople() {
    const params = new URLSearchParams({
      q: $('buscar-personal').value,
      estado: $('estado-personal').value
    });

    const data = await api('/colaboradores?' + params);
    people = data.items;
    const conSalario = puedeSalario();
    document.querySelectorAll('.col-salario').forEach(th => th.classList.toggle('hidden', !conSalario));

    const tbody = $('personal-rows');
    tbody.replaceChildren();
    if (!people.length) {
      const row = element('tr');
      const cell = element('td', 'No hay colaboradores con esos filtros.');
      cell.colSpan = conSalario ? 5 : 4;
      row.append(cell);
      tbody.append(row);
      return;
    }

    people.forEach(colaborador => {
      const row = element('tr');
      row.append(celdaDoble(colaborador.nombre_completo, colaborador.puesto));

      const horario = colaborador.horario ? celdaDoble(colaborador.horario, diasTexto(colaborador.dias_laborales)) : element('td');
      if (!colaborador.horario) {
        if (has('personal.horarios') && colaborador.estado === 'ACTIVO') {
          button(horario, 'Asignar horario', () => detail(colaborador.id_colaborador, 'ficha-horario'));
        } else {
          horario.textContent = 'Sin horario';
        }
      }
      row.append(horario);

      if (conSalario) {
        const salario = element('td');
        if (colaborador.salario_mensual) {
          salario.append(document.createTextNode(colones.format(colaborador.salario_mensual)));
        } else if (colaborador.estado === 'ACTIVO') {
          button(salario, 'Registrar salario', () => detail(colaborador.id_colaborador, 'ficha-salario'));
        }
        row.append(salario);
      }

      const estado = element('td');
      estado.append(etiqueta(colaborador.estado));
      row.append(estado);

      // Pocas acciones a la vista: la ficha reúne horario, salario, rol, asistencia y activar/desactivar.
      const acciones = element('td');
      acciones.className = 'acciones-fila';
      button(acciones, 'Ver ficha', () => detail(colaborador.id_colaborador)).classList.add('principal');
      if (has('personal.modificar') && has('personal.sensible') && colaborador.estado === 'ACTIVO') {
        button(acciones, 'Editar datos', () => editor(colaborador));
      }
      row.append(acciones);
      row.classList.add('fila-clic');
      row.title = 'Clic para ver la ficha';
      row.addEventListener('click', evento => {
        if (evento.target.closest('button, a, input, select')) return;
        detail(colaborador.id_colaborador).catch(error => msg(error.message));
      });
      [...row.children].forEach((td, i) => { td.dataset.label = tbody.closest('table').querySelectorAll('thead th:not(.hidden)')[i]?.textContent.trim() || ''; });
      tbody.append(row);
    });
  }

  // Puestos ya registrados: se sugieren al escribir para que todos queden escritos igual.
  async function loadPositions() {
    const lista = $('lista-puestos');
    if (!lista) return;
    try {
      const data = await api('/puestos');
      lista.replaceChildren(...data.items.map(puesto => new Option(puesto)));
    } catch (error) {
      lista.replaceChildren();
    }
  }

  async function editor(colaborador = null) {
    editing = colaborador?.id_colaborador || null;

    $('persona-form').reset();

    $('editor-titulo').textContent = editing
      ? 'Modificar colaborador'
      : 'Registrar colaborador';

    $('editor-personal').classList.remove('hidden');
    loadPositions();

    document.querySelectorAll('.cuenta-nueva').forEach(node => {
      node.classList.toggle('hidden', Boolean(editing));
    });
    // Al registrar, los datos personales salen de la cuenta: esos campos solo se ven al modificar.
    document.querySelectorAll('.solo-edicion').forEach(node => {
      node.classList.toggle('hidden', !editing);
      node.querySelectorAll('input').forEach(input => { input.required = Boolean(editing); });
    });
    $('cuenta-resumen').classList.add('hidden');

    ['f-usuario', 'f-rol'].forEach(id => {
      $(id).required = !editing;
      $(id).disabled = Boolean(editing);
    });

    if (colaborador) {
      Object.keys(colaborador).forEach(key => {
        const input = $('f-' + key);

        if (input) {
          input.value = key.startsWith('fecha_')
            ? day(colaborador[key])
            : colaborador[key] || '';
        }
      });
    }

    $('editor-personal').scrollIntoView({
      behavior: 'smooth'
    });
  }

  let fichaOriginal = null;

  function valoresFicha() {
    const dias = [...document.querySelectorAll('#h-dias input:checked')].map(input => Number(input.value));
    return {
      horario: [$('h-entrada').value, $('h-salida').value, dias.join(',')].join('|'),
      salario: $('s-salario').value,
      rol: [$('r-usuario').value, $('r-rol').value].join('|')
    };
  }

  async function guardarFicha() {
    if (!fichaOriginal || !selected) return;
    const actual = valoresFicha();
    const visible = id => !$(id).classList.contains('hidden');
    const tareas = [];

    if (visible('ficha-horario') && actual.horario !== fichaOriginal.horario) {
      tareas.push(['horario', async () => {
        const dias = [...document.querySelectorAll('#h-dias input:checked')].map(input => Number(input.value));
        if (!$('h-entrada').value || !$('h-salida').value) throw new Error('indique la hora de entrada y de salida.');
        if (!dias.length) throw new Error('marque al menos un día laboral.');
        await api(`/colaboradores/${selected}/horario`, 'PUT', {
          entrada: $('h-entrada').value, salida: $('h-salida').value, dias
        });
      }]);
    }
    if (visible('ficha-salario') && actual.salario !== fichaOriginal.salario) {
      tareas.push(['salario', async () => {
        const monto = Number($('s-salario').value);
        if (!monto || monto <= 0) throw new Error('escriba un monto mayor que cero.');
        const response = await fetch(`/api/horas-extra/colaboradores/${selected}/salario`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': session?.csrf || '' },
          body: JSON.stringify({ salario_mensual: monto })
        });
        const json = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(json.error || 'no se pudo guardar.');
      }]);
    }
    if (visible('ficha-rol') && actual.rol !== fichaOriginal.rol) {
      tareas.push(['cuenta y rol', async () => {
        if (!$('r-usuario').value || !$('r-rol').value) throw new Error('seleccione la cuenta y el rol.');
        await api(`/colaboradores/${selected}/rol`, 'PUT', {
          id_usuario: Number($('r-usuario').value), id_rol: Number($('r-rol').value)
        });
      }]);
    }

    if (!tareas.length) {
      resultadoFicha('No hay cambios para guardar.');
      return;
    }

    resultadoFicha('Guardando…');
    const guardados = [];
    const errores = [];
    for (const [nombre, tarea] of tareas) {
      try {
        await tarea();
        guardados.push(nombre);
      } catch (error) {
        errores.push(`No se guardó ${nombre}: ${error.message}`);
      }
    }

    if (guardados.length) {
      if (guardados.includes('cuenta y rol')) await catalog().catch(() => {});
      await detail(selected);
      loadPeople().catch(() => {});
    }
    const texto = [
      guardados.length ? `Guardado: ${guardados.join(', ')}.` : '',
      ...errores
    ].filter(Boolean).join(' ');
    resultadoFicha(texto, errores.length ? 'error' : 'ok');
  }

  async function detail(cid, seccion) {
    selected = cid;
    $('editor-personal').classList.add('hidden');
    if (!$('detalle-personal').open) resultadoFicha('');

    const colaborador = await api(`/colaboradores/${cid}`);
    $('ficha-nombre').textContent = colaborador.nombre_completo;
    const activo = colaborador.estado === 'ACTIVO';
    const pill = element('span', activo ? 'Activo' : 'Inactivo');
    pill.className = 'estado-pill ' + (activo ? 'activo' : 'inactivo');
    $('ficha-subtitulo').replaceChildren(colaborador.puesto || '', pill);
    // Inactivo: se ven sus datos personales, pero no horario, salario, asistencia ni cambios.
    $('ficha-inactivo').classList.toggle('hidden', activo);
    $('ficha-activar').classList.toggle('hidden', activo || !has('personal.desactivar'));
    $('ficha-activar').onclick = async () => {
      if (!(await fmConfirmar(`¿Activar de nuevo a ${colaborador.nombre_completo}?`, { titulo: 'Activar colaborador', aceptar: 'Sí, activar', peligro: false }))) return;
      await api(`/colaboradores/${cid}/estado`, 'PUT', { estado: 'ACTIVO' });
      msg(`${colaborador.nombre_completo} está activo de nuevo.`);
      await loadPeople();
      await detail(cid);
    };
    $('guardar-ficha').classList.toggle('hidden', !activo);
    // Desactivar ahora se hace desde la ficha (antes era un botón más en cada fila).
    const desactivar = $('ficha-desactivar');
    if (desactivar) {
      desactivar.classList.toggle('hidden', !activo || !has('personal.desactivar'));
      desactivar.onclick = async () => {
        if (!(await fmConfirmar(`¿Desactivar a ${colaborador.nombre_completo}? Deja de marcar asistencia, pero sus datos e historial se conservan.`,
          { titulo: 'Desactivar colaborador', aceptar: 'Sí, desactivar', peligro: true }))) return;
        try {
          await api(`/colaboradores/${cid}/estado`, 'PUT', { estado: 'INACTIVO' });
          msg(`${colaborador.nombre_completo} quedó inactivo.`);
          await loadPeople();
          await detail(cid);
        } catch (error) {
          msg(error.message);
        }
      };
    }

    const detalle = $('detalle-datos');
    detalle.replaceChildren();
    const campos = [
      ['identificacion', 'Cédula'],
      ['fecha_nacimiento', 'Fecha de nacimiento', dateLabel],
      ['telefono', 'Teléfono'],
      ['correo', 'Correo'],
      ['direccion', 'Dirección'],
      ['fecha_ingreso', 'Fecha de ingreso', dateLabel],
    ];
    campos.forEach(([clave, etiquetaCampo, formato]) => {
      if (!(clave in colaborador)) return;
      const grupo = element('div');
      grupo.append(element('dt', etiquetaCampo), element('dd', formato ? formato(colaborador[clave]) : (colaborador[clave] || '—')));
      detalle.append(grupo);
    });
    const grupoCuenta = element('div');
    grupoCuenta.append(element('dt', 'Cuenta'), element('dd', colaborador.cuenta.map(c => c.nombre_usuario).join(', ') || 'Sin cuenta vinculada'));
    detalle.append(grupoCuenta);

    $('ficha-horario').classList.toggle('hidden', !activo || !has('personal.horarios'));
    $('ficha-rol').classList.toggle('hidden', !activo || !(has('personal.modificar') && has('usuarios.roles')));
    $('ficha-salario').classList.toggle('hidden', !activo || !puedeSalario());
    $('s-salario').value = colaborador.salario_mensual || '';

    const partesHorario = (colaborador.horario || '').split(' - ');
    $('h-entrada').value = partesHorario[0] || '';
    $('h-salida').value = partesHorario[1] || '';
    const dias = (colaborador.dias_laborales || '').split(',');
    document.querySelectorAll('#h-dias input').forEach(input => {
      input.checked = dias.includes(input.value);
    });

    $('r-usuario').value = colaborador.cuenta.length ? colaborador.cuenta[0].id_usuario : '';
    const rolActual = colaborador.cuenta.length ? (colaborador.cuenta[0].roles || [])[0] : null;
    $('r-rol').value = rolActual ? String(rolActual) : '';
    fichaOriginal = valoresFicha();

    $('saldo-equipo').textContent = '';
    if (activo && has('vacaciones.gestionar')) {
      try {
        const saldo = await api('/vacaciones/saldo?id_colaborador=' + cid);
        $('saldo-equipo').textContent = textoVacaciones(saldo);
      } catch (error) {
        $('saldo-equipo').textContent = '';
      }
    }

    const verAsistencia = activo && (has('reportes.asistencia') || has('asistencia.gestionar'));
    $('ficha-asistencia').classList.toggle('hidden', !verAsistencia);
    if (verAsistencia) {
      const filas = $('ficha-asistencia-filas');
      await navegadorSemanas('ficha-semana', async (desde, hasta) => {
        filas.replaceChildren();
        try {
          const data = await api(`/asistencia?desde=${desde}&hasta=${hasta}&id_colaborador=${cid}`);
          if (!data.items.length) {
            const tr = element('tr');
            const td = element('td', 'Sin registros en esta semana.');
            td.colSpan = 4;
            tr.append(td);
            filas.append(tr);
          }
          data.items.forEach(item => {
            const tr = element('tr');
            const estado = element('td');
            estado.append(etiqueta(item.estado_asistencia));
            tr.append(element('td', dateLabel(item.fecha)), element('td', hour(item.hora_entrada).slice(0, 5)),
                      element('td', hour(item.hora_salida).slice(0, 5)), estado);
            filas.append(tr);
          });
        } catch (error) {
          $('ficha-asistencia').classList.add('hidden');
        }
      });
    }

    const ficha = $('detalle-personal');
    if (!ficha.open) ficha.showModal();
    const destino = seccion ? $(seccion) : null;
    if (destino && !destino.classList.contains('hidden')) {
      destino.scrollIntoView({ block: 'start' });
      destino.querySelector('input')?.focus();
    } else {
      ficha.querySelector('.ficha-cuerpo').scrollTop = 0;
      ficha.scrollTop = 0;
    }
  }

  const DIA_CORTO = new Intl.DateTimeFormat('es-CR', { weekday: 'short', day: 'numeric', month: 'short' });
  const attendanceFields = [
    'nombre_completo',
    item => item.fecha ? DIA_CORTO.format(new Date(day(item.fecha) + 'T12:00:00')) : '—',
    item => item.hora_entrada ? hour(item.hora_entrada).slice(0, 5) : '—',
    item => item.hora_salida ? hour(item.hora_salida).slice(0, 5) : '—',
    item => etiqueta(item.estado_asistencia)
  ];

  const ESTADOS_ASISTENCIA = {
    PUNTUAL: 'Puntual',
    TARDANZA: 'Tardanza',
    AUSENCIA: 'Ausencia',
    JUSTIFICADA: 'Justificada'
  };

  function accionAsistencia(cell, item) {
    button(cell, 'Cambiar estado', () => openCorrection(item));
  }

  // Motivo del día en su propia columna; Administración lo puede eliminar.
  function celdaMotivo(item) {
    if (!item.observaciones) {
      const nada = element('span', '—');
      nada.className = 'sin-motivo';
      return nada;
    }
    const caja = element('div');
    caja.className = 'motivo-caja';
    const nota = element('span', item.observaciones);
    nota.className = 'asistencia-motivo';
    nota.title = item.observaciones;
    nota.addEventListener('click', () => caja.classList.toggle('abierto'));
    caja.append(nota);
    if (has('asistencia.gestionar')) {
      const quitar = button(caja, '×', async () => {
        if (!(await fmConfirmar(`¿Eliminar el motivo "${item.observaciones}" de ${item.nombre_completo}? El estado del día no cambia.`,
          { titulo: 'Eliminar motivo', aceptar: 'Sí, eliminar', peligro: true }))) return;
        await api(`/asistencia/${item.id_asistencia}/motivo`, 'DELETE');
        msg('Motivo eliminado.');
        await loadAttendance(mostrarTodos);
      });
      quitar.className = 'motivo-quitar';
      quitar.title = 'Eliminar motivo';
      quitar.setAttribute('aria-label', 'Eliminar motivo');
    }
    return caja;
  }

  let verRango = false;          // true = semana completa
  let mostrarTodos = false;
  let filtroEstado = '';
  let registrosAsistencia = [];
  const FILAS_VISIBLES = 10;
  const FECHA_LARGA = new Intl.DateTimeFormat('es-CR', { weekday: 'long', day: 'numeric', month: 'long' });

  function rangoAsistencia() {
    const dia = $('a-dia').value || today();
    if (!verRango) return [dia, dia];
    const lunes = lunesDe(dia);
    const domingo = new Date(lunes); domingo.setDate(domingo.getDate() + 6);
    const hasta = isoLocal(domingo) > today() ? today() : isoLocal(domingo);
    return [isoLocal(lunes), hasta];
  }

  function moverDia(dias) {
    const actual = new Date(($('a-dia').value || today()) + 'T12:00:00');
    actual.setDate(actual.getDate() + (verRango ? dias * 7 : dias));
    const nuevo = isoLocal(actual);
    $('a-dia').value = nuevo > today() ? today() : nuevo;
    loadAttendance().catch(error => msg(error.message));
  }

  function cambiarModo(semana) {
    verRango = semana;
    $('modo-dia').classList.toggle('activo', !semana); $('modo-dia').setAttribute('aria-pressed', String(!semana));
    $('modo-semana').classList.toggle('activo', semana); $('modo-semana').setAttribute('aria-pressed', String(semana));
    loadAttendance().catch(error => msg(error.message));
  }

  async function loadAttendance(todos) {
    mostrarTodos = todos === true;
    if (!$('a-dia').value) $('a-dia').value = today();
    const [desde, hasta] = rangoAsistencia();
    $('a-desde').value = desde; $('a-hasta').value = hasta;
    $('dia-titulo').textContent = verRango
      ? textoSemana(desde, hasta, Math.round((lunesDe(desde) - lunesDe(desde.slice(0, 8) + '01')) / 604800000) + 1).replace(/^Semana \d+: /, 'Semana ')
      : (desde === today() ? 'Hoy, ' : '') + FECHA_LARGA.format(new Date(desde + 'T12:00:00'));
    $('dia-siguiente').disabled = hasta >= today();
    $('dia-hoy').hidden = !verRango && desde === today();
    const params = { desde, hasta };
    if ($('a-colaborador').value) params.id_colaborador = $('a-colaborador').value;
    const filas = $('asistencia-rows');
    try {
      const data = await api('/asistencia?' + new URLSearchParams(params));
      registrosAsistencia = data.items;
    } catch (error) {
      filas.replaceChildren(filaVacia('No se pudo cargar la asistencia: ' + error.message));
      throw error;
    }
    pintarChips();
    pintarAsistencia();
  }

  function pintarChips() {
    const cuenta = estado => registrosAsistencia.filter(r => r.estado_asistencia === estado).length;
    const opciones = [['', 'Todos', registrosAsistencia.length],
      ...['PUNTUAL', 'TARDANZA', 'AUSENCIA', 'JUSTIFICADA'].map(e => [e, ESTADOS_ASISTENCIA[e] || e, cuenta(e)])];
    $('chips-estado').replaceChildren(...opciones.map(([valor, texto, n]) => {
      const chip = element('button', texto);
      chip.type = 'button';
      chip.append(element('b', String(n)));
      chip.classList.toggle('activo', filtroEstado === valor);
      chip.setAttribute('aria-pressed', String(filtroEstado === valor));
      chip.addEventListener('click', () => { filtroEstado = valor; mostrarTodos = false; pintarChips(); pintarAsistencia(); });
      return chip;
    }));
  }

  function filaVacia(texto, boton) {
    const tr = element('tr'), td = element('td');
    td.colSpan = 7;
    td.className = 'vacio-asistencia';
    td.append(element('div', texto));
    if (boton) td.append(boton);
    tr.append(td);
    return tr;
  }

  function pintarAsistencia() {
    const corrige = has('asistencia.gestionar');
    $('asistencia-col-acciones').classList.toggle('hidden', !corrige);
    const items = filtroEstado ? registrosAsistencia.filter(r => r.estado_asistencia === filtroEstado) : registrosAsistencia;
    const envoltura = $('asistencia-rows').closest('.tabla-wrap');
    envoltura.querySelector('.ver-todos')?.remove();
    if (!items.length) {
      const persona = $('a-colaborador').selectedOptions[0];
      const quien = $('a-colaborador').value ? persona.textContent : 'Nadie del equipo';
      const cuando = verRango ? 'esta semana' : ($('a-desde').value === today() ? 'hoy' : 'ese día');
      let texto, boton = null;
      if (filtroEstado) {
        texto = `${quien} tiene "${ESTADOS_ASISTENCIA[filtroEstado]}" ${cuando}.`.replace(/^Nadie del equipo tiene/, 'Nadie tiene');
        if ($('a-colaborador').value) texto = `${quien} no tiene "${ESTADOS_ASISTENCIA[filtroEstado]}" ${cuando}.`;
        boton = element('button', 'Ver todos los estados');
        boton.type = 'button'; boton.className = 'accion';
        boton.addEventListener('click', () => { filtroEstado = ''; pintarChips(); pintarAsistencia(); });
      } else {
        texto = $('a-colaborador').value ? `${quien} no tiene marcas ${cuando}.` : `No hay marcas ${cuando}.`;
      }
      $('asistencia-rows').replaceChildren(filaVacia(texto, boton));
      return;
    }
    const visibles = mostrarTodos ? items : items.slice(0, FILAS_VISIBLES);
    table('asistencia-rows', visibles, [...attendanceFields, celdaMotivo], corrige ? (cell, item) => accionAsistencia(cell, item) : undefined);
    if (items.length > visibles.length) {
      const botonTodos = element('button', `Ver todos (${items.length})`);
      botonTodos.type = 'button';
      botonTodos.className = 'accion ver-todos';
      botonTodos.addEventListener('click', () => { mostrarTodos = true; pintarAsistencia(); });
      envoltura.append(botonTodos);
    }
  }


  // Corrección de un día de asistencia: horas de entrada/salida o justificación, siempre con motivo.
  let correcting = null;

  function openCorrection(item) {
    correcting = item;
    $('corregir-subtitulo').textContent = `${item.nombre_completo} · ${dateLabel(item.fecha)}`;
    const marcas = [
      item.hora_entrada ? `Entrada ${hour(item.hora_entrada).slice(0, 5)}` : 'Sin entrada',
      item.hora_salida ? `salida ${hour(item.hora_salida).slice(0, 5)}` : 'sin salida'
    ].join(' · ');
    const estado = ESTADOS_ASISTENCIA[item.estado_asistencia] || item.estado_asistencia;
    $('corregir-detalle').textContent = `${marcas} · Ahora está como: ${estado}. Las horas marcadas no cambian.`;
    document.querySelectorAll('input[name="nuevo_estado"]').forEach(r => { r.checked = r.value === item.estado_asistencia; });
    $('corregir-motivo').value = '';
    $('corregir-mensaje').textContent = '';
    $('corregir-asistencia').showModal();
  }

  async function saveCorrection(event) {
    event.preventDefault();
    try {
      const motivo = $('corregir-motivo').value.trim();
      if (motivo.length < 5) {
        $('corregir-mensaje').textContent = 'Escriba el motivo (mínimo 5 caracteres).';
        return;
      }
      const elegido = document.querySelector('input[name="nuevo_estado"]:checked')?.value;
      if (!elegido) {
        $('corregir-mensaje').textContent = 'Elija cómo queda el día.';
        return;
      }
      await api(`/asistencia/${correcting.id_asistencia}`, 'PUT', {
        estado: elegido,
        observacion: motivo
      });
      $('corregir-asistencia').close();
      msg(`Listo: ${correcting.nombre_completo} quedó como ${ESTADOS_ASISTENCIA[elegido]}.`);
      await loadAttendance();
    } catch (error) {
      $('corregir-mensaje').textContent = error.message;
    }
  }

  async function loadRequests() {
    const gestiona = has('permisos.gestionar') || has('vacaciones.gestionar');
    $('registrar-permiso-caja')?.classList.toggle('hidden', !gestiona);
    if (!gestiona) {
      requests = [];
      renderRequests();
      return;
    }
    const data = await api('/solicitudes');
    requests = data.items;
    renderRequests();
    try {
      const activos = await api('/colaboradores?estado=ACTIVO');
      const select = $('pe-colaborador');
      const elegido = select.value;
      select.replaceChildren(new Option('Seleccione', ''),
        ...activos.items.map(c => new Option(c.nombre_completo, c.id_colaborador)));
      select.value = elegido;
    } catch (error) { /* la lista se intenta de nuevo al volver a la pestaña */ }
  }

  async function guardarPermisoEquipo() {
    const clase = $('pe-clase').value;
    const datos = {
      id_colaborador: Number($('pe-colaborador').value), clase_solicitud: clase,
      tipo_permiso: clase === 'PERMISO' ? $('pe-tipo').value : 'VACACIONES',
      fecha_inicio: $('pe-desde').value, fecha_fin: $('pe-hasta').value || $('pe-desde').value,
      estado: $('pe-estado').value, motivo: $('pe-motivo').value.trim()
    };
    const resultado = $('pe-resultado');
    try {
      const r = await api('/solicitudes/equipo', 'POST', datos);
      resultado.textContent = `Guardado: ${r.dias_solicitados} día(s), ${r.estado === 'APROBADO' ? 'aprobado' : 'pendiente'}.`;
      resultado.className = 'texto-exito';
      $('permiso-equipo-form').reset();
      $('pe-tipo-campo').classList.remove('hidden');
      await loadRequests();
    } catch (error) {
      resultado.textContent = error.message;
      resultado.className = 'texto-error';
    }
  }

  function mostrarFormPolitica(mostrar) {
    $('politica-form').hidden = !mostrar;
    $('politica-editar').setAttribute('aria-expanded', String(mostrar));
    if (mostrar) $('politica-dias').focus();
  }

  async function loadPolicy() {
    // Las vacaciones siguen el Código de Trabajo: ya no hay política editable.
    if (!session.es_administrador || !$('politica-form')) return;
    const data = await api('/vacaciones/politica');
    policyVersion = data.politica.id_politica;
    $('politica-dias').value = data.politica.dias_por_periodo;
    $('politica-actual').textContent = `Política vigente: ${data.politica.dias_por_periodo} días por cada ${data.semanas_periodo} semanas completas.`;
    $('politica-numero').textContent = data.politica.dias_por_periodo;
    $('politica-semanas').textContent = data.semanas_periodo;
    table('politica-historial', [...data.historial].reverse(), [
      item => item.creado_por === null ? 'Inicio del sistema' : dateLabel(item.vigente_desde),
      item => `${item.dias_por_periodo} días`,
      item => item.creado_por === null ? 'Sistema' : 'Administración',
      'motivo'
    ]);
  }

  const ESTADOS_SOLICITUD = { PENDIENTE: 'Pendiente', APROBADO: 'Aprobada', RECHAZADO: 'Rechazada' };

  function renderRequests() {
    const state = $('solicitudes-estado').value;
    const kind = $('solicitudes-clase').value;
    const delTipo = requests.filter(item => !kind || item.clase_solicitud === kind);
    const items = delTipo.filter(item => !state || item.estado_aprobacion === state);
    document.querySelectorAll('#solicitudes-estados button').forEach(boton => {
      const estado = boton.dataset.estado;
      boton.setAttribute('aria-pressed', String(estado === state));
      const n = delTipo.filter(item => !estado || item.estado_aprobacion === estado).length;
      boton.querySelector('.conteo').textContent = n ? String(n) : '';
    });
    const list = $('solicitudes-lista');
    list.replaceChildren();
    const vacio = { PENDIENTE: 'No hay solicitudes pendientes. ¡Todo al día!', APROBADO: 'No hay solicitudes aprobadas.', RECHAZADO: 'No hay solicitudes rechazadas.' };
    $('solicitudes-total').textContent = items.length ? '' : (vacio[state] || 'No hay solicitudes.');
    if (!items.length) return;

    const tabla = element('table');
    tabla.className = 'tabla-solicitudes';
    const cabeza = element('thead');
    const filaCabeza = element('tr');
    ['Colaborador', 'Solicitud', 'Fechas', 'Motivo', 'Estado', 'Acciones'].forEach(t => filaCabeza.append(element('th', t)));
    cabeza.append(filaCabeza);
    const cuerpo = element('tbody');
    tabla.append(cabeza, cuerpo);
    const envoltura = element('div');
    envoltura.className = 'tabla-wrap';
    envoltura.append(tabla);
    list.append(envoltura);

    items.forEach(solicitud => {
      const fila = element('tr');
      const pendiente = solicitud.estado_aprobacion === 'PENDIENTE';
      const esPermiso = solicitud.clase_solicitud === 'PERMISO';
      const dias = `${solicitud.dias_solicitados} ${solicitud.dias_solicitados === 1 ? 'día' : 'días'}`;

      const celdaTipo = element('td');
      let select;
      if (esPermiso && pendiente) {
        // Tipo editable: Administración puede corregir el tipo antes de aprobar.
        select = element('select');
        select.className = 'select-compacto';
        select.setAttribute('aria-label', `Tipo de permiso de ${solicitud.nombre_completo}`);
        [['MEDICO', 'Permiso médico'], ['PERSONAL', 'Permiso personal'], ['OTRO', 'Otro permiso']]
          .forEach(([valor, texto]) => { const o = element('option', texto); o.value = valor; select.append(o); });
        // Sin tipo definido se asume "Otro permiso".
        select.value = ['MEDICO', 'PERSONAL', 'OTRO'].includes(solicitud.tipo_permiso) ? solicitud.tipo_permiso : 'OTRO';
        celdaTipo.append(select);
      } else {
        celdaTipo.textContent = esPermiso
          ? `Permiso ${(leaveLabels[solicitud.tipo_permiso] || '').toLowerCase()}`.trim()
          : 'Vacaciones';
      }

      const celdaEstado = element('td');
      const insignia = element('span', ESTADOS_SOLICITUD[solicitud.estado_aprobacion] || solicitud.estado_aprobacion);
      insignia.className = `estado-solicitud ${solicitud.estado_aprobacion.toLowerCase()}`;
      celdaEstado.append(insignia);

      const celdaAcciones = element('td');
      celdaAcciones.className = 'acciones';
      if (pendiente) {
        ['APROBADO', 'RECHAZADO'].forEach(estado => {
          const label = estado === 'APROBADO' ? 'Aprobar' : 'Rechazar';
          const boton = button(celdaAcciones, label, async () => {
            if (estado === 'APROBADO' && select && !select.value) {
              select.focus();
              throw new Error('Elija el tipo de permiso antes de aprobar.');
            }
            if (!(await fmConfirmar(`¿${label} la solicitud de ${solicitud.nombre_completo} del ${day(solicitud.fecha_inicio)} al ${day(solicitud.fecha_fin)}?`,
              { titulo: `${label} solicitud`, aceptar: `Sí, ${label.toLowerCase()}`, peligro: estado !== 'APROBADO' }))) {
              return;
            }
            await api(`/solicitudes/${solicitud.id_permiso}/resolver`, 'PUT', { estado, tipo_permiso: select?.value });
            msg('Solicitud resuelta. El colaborador verá la decisión en su campanita de notificaciones.');
            await loadRequests();
          });
          boton.classList.add(estado === 'APROBADO' ? 'aprobar' : 'rechazar');
        });
      } else {
        celdaAcciones.textContent = '—';
      }

      fila.append(
        element('td', solicitud.nombre_completo),
        celdaTipo,
        element('td', `${dateLabel(solicitud.fecha_inicio)} – ${dateLabel(solicitud.fecha_fin)} · ${dias}`),
        element('td', solicitud.motivo || '—'),
        celdaEstado,
        celdaAcciones
      );
      [...fila.children].forEach((celda, n) => { celda.dataset.label = ['Colaborador', 'Solicitud', 'Fechas', 'Motivo', 'Estado', 'Acciones'][n]; });
      cuerpo.append(fila);
    });
  }


  function renderOwnRequests() {
    const kind = $('historial-clase').value;
    const state = $('historial-estado').value;
    table('mi-solicitudes', ownRequests.filter(item =>
      (!kind || item.clase_solicitud === kind) && (!state || item.estado_aprobacion === state)), [
      item => item.clase_solicitud === 'PERMISO'
        ? `Permiso ${(leaveLabels[item.tipo_permiso] || '').toLowerCase()}`.trim()
        : 'Vacaciones',
      item => item.fecha_inicio && day(item.fecha_inicio) === day(item.fecha_fin)
        ? dateLabel(item.fecha_inicio)
        : `${dateLabel(item.fecha_inicio)} – ${dateLabel(item.fecha_fin)}`,
      'dias_solicitados',
      item => {
        const insignia = element('span', ESTADOS_SOLICITUD[item.estado_aprobacion] || item.estado_aprobacion);
        insignia.className = `estado-solicitud ${String(item.estado_aprobacion).toLowerCase()}`;
        return insignia;
      }
    ]);
    const pendientes = ownRequests.filter(item => item.estado_aprobacion === 'PENDIENTE').length;
    $('mi-pendientes').textContent = String(pendientes);
    $('mi-pendientes-texto').textContent = pendientes === 1 ? 'solicitud' : 'solicitudes';
  }

  async function loadMine() {
    if (!session.id_colaborador) {
      $('cuenta-aviso').textContent =
        'Su cuenta todavía no está vinculada a un colaborador. ' +
        'Solicite la vinculación al administrador.';
      document.querySelectorAll('#solicitud-form input, #solicitud-form select, #solicitud-form button')
        .forEach(node => { node.disabled = true; });
      $('mi-resumen').classList.add('hidden');

      return;
    }

    if (has('ausencias.propias.consultar')) {
      const notices = await api('/notificaciones');
      unread = notices.items.slice(0, 100).map(item => item.id_permiso);
      $('notificaciones-lista').replaceChildren();
      notices.items.forEach(item => {
        const rango = day(item.fecha_inicio) === day(item.fecha_fin)
          ? `del ${dateLabel(item.fecha_inicio)}`
          : `del ${dateLabel(item.fecha_inicio)} al ${dateLabel(item.fecha_fin)}`;
        const esPermiso = item.clase_solicitud === 'PERMISO';
        const estado = { APROBADO: 'aprobad', RECHAZADO: 'rechazad', PENDIENTE: 'recibid' }[item.estado_aprobacion];
        const texto = estado ? `fue ${estado}${esPermiso ? 'o' : 'a'}` : `está ${String(item.estado_aprobacion).toLowerCase()}`;
        $('notificaciones-lista').append(element('li',
          `Su ${esPermiso ? 'permiso' : 'solicitud de vacaciones'} ${rango} ${texto}.`
        ));
      });
      $('notificaciones-personal').classList.toggle('hidden', !notices.items.length);
      const data = await api('/solicitudes?propias=1');

      ownRequests = data.items;
      renderOwnRequests();

      $('mi-saldo-tarjeta').classList.toggle('hidden', !has('vacaciones.propias.solicitar'));
      if (has('vacaciones.propias.solicitar')) try {
        const saldo = await api('/vacaciones/saldo');
        const pendientes = saldo.reservados ? ` · ${saldo.reservados} por aprobar` : '';
        $('mi-saldo-dias').textContent = String(saldo.disponibles);
        $('mi-saldo').textContent = `${saldo.acumulados} ganados en el último año · ${saldo.utilizados} tomados${pendientes}`;
        $('mi-saldo').title = 'Código de Trabajo: 1 día por mes trabajado (art. 153); no se acumulan (art. 159).';
      } catch (error) {
        $('mi-saldo-dias').textContent = '—';
        $('mi-saldo').textContent = `No se pudo consultar el saldo: ${error.message}`;
      }
    } else {
      $('mi-resumen').classList.add('hidden');
    }
  }

  async function showTab(id) {
    document.querySelectorAll('[data-tab]').forEach(button => {
      if (button.dataset.tab === id) button.setAttribute('aria-current', 'page');
      else button.removeAttribute('aria-current');
    });
    document.dispatchEvent(new CustomEvent('fm:pestana', { detail: id }));
    msg('');
    document.querySelectorAll('.personal-tab').forEach(node => {
      node.classList.toggle('hidden', node.id !== id);
    });

    if (id === 'equipo') {
      await loadPeople();
    }

    if (id === 'solicitudes') {
      await loadRequests();
      await loadPolicy();
    }
    if (id === 'asistencia') {
      await loadAttendance();
    }

    if (id === 'mi-personal') {
      await loadMine();
    }
  }

  async function init() {
    // Las ventanas emergentes van directo en el cuerpo de la página: si quedan dentro de una
    // pestaña oculta no se ven y bloquean los demás botones.
    ['corregir-asistencia', 'detalle-personal'].forEach(id => {
      const ventana = $(id);
      if (ventana) document.body.append(ventana);
    });
    session = await api('/sesion');
    const pages = Array.isArray(session.paginas) ? new Set(session.paginas) : null;
    document.querySelectorAll('.menu-navegacion a[href]').forEach(link => {
      const path = new URL(link.getAttribute('href'), location.href).pathname;
      if (pages && (path.startsWith('/paginas/') || path === '/roles/')) {
        link.classList.toggle('hidden', !pages.has(path));
      }
    });
    // Compatible con el menú original y con el menú unificado.
    if ($('abrir-menu') && document.querySelector('.sidebar')) {
      bind('abrir-menu', 'click', () => {
        const sidebar = document.querySelector('.sidebar');
        if (!sidebar) return;
        const open = sidebar.classList.toggle('menu-visible');
        const control = $('abrir-menu');
        if (control) {
          control.setAttribute('aria-expanded', String(open));
          control.textContent = open ? 'Ocultar menú principal' : 'Mostrar menú principal';
        }
      });
    }

    document.querySelectorAll('.datos-usuario .nombre').forEach(node => {
      node.textContent = session.nombre;
    });
    document.querySelectorAll('.avatar-usuario').forEach(node => {
      node.textContent = session.nombre.trim().split(/\s+/).slice(0, 2).map(part => part[0]).join('').toUpperCase();
    });

    // La etiqueta muestra el rol real, igual que en las demás pantallas.
    (window.fmSesion = window.fmSesion || fetch('/api/sesion', { headers: { Accept: 'application/json' } }).then(r => (r.ok ? r.json() : null)))
      .then(datos => {
        document.querySelectorAll('.chip-rol, .datos-usuario .rol').forEach(node => {
          node.textContent = (datos && datos.rol) || 'Sesión activa';
        });
      })
      .catch(() => {});

    document.querySelectorAll('.boton-grupo').forEach(btn => {
      btn.addEventListener('click', () => {
        btn.closest('.grupo-menu').classList.toggle('abierto');
      });
    });

    const tabs = {
      equipo: has('personal.consultar'),

      asistencia:
        has('asistencia.gestionar') ||
        has('reportes.asistencia'),

      solicitudes:
        has('permisos.gestionar') ||
        has('vacaciones.gestionar') || session.es_administrador,

      'mi-personal': [
        'asistencia.propia.marcar',
        'ausencias.propias.consultar',
        'permisos.propios.solicitar',
        'vacaciones.propias.solicitar'
      ].some(has)
    };

    document.querySelectorAll('[data-tab]').forEach(btn => {
      btn.classList.toggle(
        'hidden',
        !tabs[btn.dataset.tab]
      );

      btn.addEventListener('click', () => {
        if (location.hash === '#' + btn.dataset.tab) {
          showTab(btn.dataset.tab).catch(error => msg(error.message));
        } else {
          location.hash = btn.dataset.tab;
        }
      });
    });

    // Mantener visible el botón original; el backend sigue validando permisos.
    // Si faltan permisos, informar cuáles sin intentar guardar datos.
    const registrar = $('nuevo-personal');
    if (registrar) {
      registrar.classList.remove('hidden');
      registrar.hidden = false;
      registrar.removeAttribute('aria-hidden');
    }

    $('asistencia-manual').classList.toggle(
      'hidden',
      !has('asistencia.gestionar')
    );
    $('abrir-asistencia-manual').classList.toggle('hidden', !has('asistencia.gestionar'));
    $('abrir-asistencia-manual').addEventListener('click', () => {
      const form = $('asistencia-manual');
      form.hidden = !form.hidden;
      $('abrir-asistencia-manual').textContent = form.hidden ? '+ Registrar asistencia' : 'Cerrar';
      $('abrir-asistencia-manual').setAttribute('aria-expanded', String(!form.hidden));
      if (!form.hidden) $('m-colaborador')?.focus();
    });
    $('politica-vacaciones').classList.toggle('hidden', !session.es_administrador);
    $('cerrar-asistencia').classList.toggle('hidden', !has('asistencia.gestionar'));

    // Marcar entrada/salida vive en "Mi asistencia"; aquí solo se deja el acceso directo.
    $('ir-mi-asistencia').classList.toggle(
      'hidden',
      !has('asistencia.propia.marcar')
    );

    if (has('usuarios.roles')) {
      await catalog();
    }

    if (tabs.asistencia) {
      const data = await api('/asistencia/colaboradores');

      options(
        'a-colaborador',
        data.items,
        'id_colaborador',
        'nombre_completo',
        'Todo el equipo'
      );

      options(
        'm-colaborador',
        data.items.filter(item => item.estado === 'ACTIVO'),
        'id_colaborador',
        'nombre_completo'
      );
    }

    [
      'a-desde',
      'a-hasta',
      'm-fecha',
      's-inicio',
      's-fin'
    ].forEach(id => {
      $(id).value = today();
    });

    $('a-dia').value = today();

    [
      'f-fecha_ingreso',
      'f-fecha_nacimiento'
    ].forEach(id => {
      $(id).max = today();
    });

    const clases = [];

    if (has('permisos.propios.solicitar')) {
      clases.push({
        key: 'PERMISO',
        label: 'Permiso'
      });
    }

    if (has('vacaciones.propias.solicitar')) {
      clases.push({
        key: 'VACACIONES',
        label: 'Vacaciones'
      });
    }

    options(
      's-clase',
      clases,
      'key',
      'label'
    );

    $('solicitud-form').classList.toggle(
      'hidden',
      !clases.length
    );

    // El tipo de permiso solo aplica a permisos; en vacaciones se oculta y no se envía.
    const syncLeaveType = () => {
      const esPermiso = $('s-clase').value === 'PERMISO';
      $('campo-tipo-permiso').classList.toggle('hidden', !esPermiso);
      $('s-tipo').disabled = !esPermiso;
      $('s-tipo').required = esPermiso;
    };
    syncLeaveType();
    bind('s-clase', 'change', syncLeaveType);

    bind('buscar-btn', 'click', loadPeople);
    // Filtra mientras escribe y al cambiar el estado, sin tener que tocar "Buscar".
    let esperaBusqueda;
    bind('buscar-personal', 'input', () => {
      clearTimeout(esperaBusqueda);
      esperaBusqueda = setTimeout(() => loadPeople().catch(error => msg(error.message, true)), 300);
    });
    bind('estado-personal', 'change', () => loadPeople().catch(error => msg(error.message, true)));

    bind('nuevo-personal', 'click', async () => {
      const necesarios = ['personal.crear', 'personal.sensible', 'usuarios.roles'];
      const faltantes = necesarios.filter(permiso => !has(permiso));
      if (faltantes.length) {
        msg('No se puede registrar un colaborador porque a esta sesión le faltan los permisos: ' +
            faltantes.join(', ') + '. Revise los permisos del rol Administrador en Roles y permisos.');
        return;
      }
      // El registro original requiere listas de cuentas y roles.
      await catalog();
      editor();
    });

    $('f-usuario').addEventListener('change', () => {
      const cuenta = cuentasCatalogo.find(u => String(u.id_usuario) === $('f-usuario').value);
      $('cuenta-resumen').classList.toggle('hidden', !cuenta);
      if (!cuenta) return;
      $('cr-nombre').textContent = cuenta.nombre_completo || '—';
      $('cr-cedula').textContent = cuenta.identificacion || '—';
      $('cr-correo').textContent = cuenta.correo || '—';
      $('cr-telefono').textContent = cuenta.telefono || '—';
      if (cuenta.fecha_creacion) $('f-fecha_ingreso').value = day(cuenta.fecha_creacion);
    });

    bind('cancelar-editor', 'click', () => {
      $('editor-personal').classList.add('hidden');
    });

    bind('persona-form', 'submit', async () => {
      const data = formData('persona-form');

      if (!editing) {
        data.id_usuario = Number(data.id_usuario);
        data.id_rol = Number(data.id_rol);
      }

      await api(
        '/colaboradores' + (editing ? '/' + editing : ''),
        editing ? 'PUT' : 'POST',
        data
      );

      $('editor-personal').classList.add('hidden');

      msg('Colaborador guardado.');
      await loadPeople();
    });

    ['horario-form', 'salario-form', 'rol-form'].forEach(id => bind(id, 'submit', guardarFicha));
    bind('guardar-ficha', 'click', guardarFicha);
    bind('cerrar-ficha-pie', 'click', () => $('detalle-personal').close());

    bind('cerrar-ficha', 'click', () => $('detalle-personal').close());
    bind('corregir-form', 'submit', saveCorrection);
    $('corregir-motivo').addEventListener('input', () => { $('corregir-mensaje').textContent = ''; });
    bind('corregir-cerrar', 'click', () => $('corregir-asistencia').close());
    bind('corregir-cancelar', 'click', () => $('corregir-asistencia').close());

    bind(
      'asistencia-filtros',
      'submit',
      () => loadAttendance()
    );
    bind('dia-anterior', 'click', () => moverDia(-1));
    bind('dia-siguiente', 'click', () => moverDia(1));
    bind('dia-hoy', 'click', () => { $('a-dia').value = today(); loadAttendance().catch(error => msg(error.message)); });
    bind('modo-dia', 'click', () => cambiarModo(false));
    bind('modo-semana', 'click', () => cambiarModo(true));
    $('a-dia').addEventListener('change', () => loadAttendance().catch(error => msg(error.message)));
    $('a-colaborador').addEventListener('change', () => loadAttendance().catch(error => msg(error.message)));
    $('m-justificar').addEventListener('change', () => {
      const justificar = $('m-justificar').checked;
      $('campo-m-motivo').classList.toggle('hidden', !justificar);
      $('m-entrada').required = !justificar;
    });
    $('historial-propio').classList.toggle('hidden', !has('ausencias.propias.consultar'));
    bind('cerrar-asistencia', 'click', async () => {
      if (!(await fmConfirmar('Se pondrá "Ausencia" a quien no marcó en los días laborales que ya pasaron. ¿Continuar?',
        { titulo: 'Marcar ausencias', aceptar: 'Sí, marcar', peligro: false }))) return;
      const data = await api('/asistencia/cerrar', 'POST', {});
      msg(data.registros_nuevos ? `Listo: se marcaron ${data.registros_nuevos} ausencias.` : 'Listo: no había ausencias por marcar.');
      await loadAttendance();
    });
    bind('leer-notificaciones', 'click', async () => {
      await api('/notificaciones/leidas', 'POST', { ids: unread });
      await loadMine();
    });
    bind('solicitudes-estado', 'change', renderRequests);
    $('solicitudes-estados')?.addEventListener('click', e => {
      const boton = e.target.closest('button[data-estado]');
      if (!boton) return;
      $('solicitudes-estado').value = boton.dataset.estado;
      renderRequests();
    });
    const cajaRegistro = $('registrar-permiso-caja');
    const abrirRegistro = $('abrir-registro-permiso');
    if (cajaRegistro && abrirRegistro) {
      const sincronizar = () => {
        abrirRegistro.textContent = cajaRegistro.open ? 'Cerrar' : '+ Registrar permiso';
        abrirRegistro.setAttribute('aria-expanded', String(cajaRegistro.open));
      };
      abrirRegistro.addEventListener('click', () => {
        cajaRegistro.open = !cajaRegistro.open;
        if (cajaRegistro.open) $('pe-colaborador')?.focus();
      });
      cajaRegistro.addEventListener('toggle', sincronizar);
    }
    bind('permiso-equipo-form', 'submit', guardarPermisoEquipo);
    bind('pe-clase', 'change', () => $('pe-tipo-campo').classList.toggle('hidden', $('pe-clase').value !== 'PERMISO'));
    // La política de vacaciones ya no se edita: sus controles solo se enlazan si la página los tiene.
    if ($('politica-form')) bind('politica-form', 'submit', async () => {
      if (!(await fmConfirmar('¿Guardar esta política? Se aplicará a los próximos períodos.', { titulo: 'Guardar política', aceptar: 'Sí, guardar', peligro: false }))) return;
      await api('/vacaciones/politica', 'PUT', {
        dias_por_periodo: Number($('politica-dias').value),
        motivo: $('politica-motivo').value,
        version: policyVersion
      });
      $('politica-motivo').value = '';
      mostrarFormPolitica(false);
      await loadPolicy();
      msg('Política guardada. Se conservan los días ya acumulados.');
    });
    bind('solicitudes-clase', 'change', renderRequests);
    if ($('politica-editar')) bind('politica-editar', 'click', () => mostrarFormPolitica($('politica-form').hidden));
    if ($('politica-cancelar')) bind('politica-cancelar', 'click', () => mostrarFormPolitica(false));
    if ($('politica-ver-historial')) bind('politica-ver-historial', 'click', () => {
      const caja = $('politica-historial-caja');
      caja.hidden = !caja.hidden;
      $('politica-ver-historial').setAttribute('aria-expanded', String(!caja.hidden));
      $('politica-ver-historial').textContent = caja.hidden ? 'Ver historial' : 'Ocultar historial';
    });
    bind('historial-clase', 'change', renderOwnRequests);
    bind('historial-estado', 'change', renderOwnRequests);
    ['s-clase', 's-inicio', 's-fin'].forEach(id => bind(id, 'change', () => {
      $('solicitud-resumen').textContent = '';
    }));
    bind('calcular-solicitud', 'click', async () => {
      $('solicitud-resumen').textContent = '';
      const result = await api('/solicitudes/previsualizar', 'POST', formData('solicitud-form'));
      const days = `${result.dias_solicitados} ${result.dias_solicitados === 1 ? 'día' : 'días'}`;
      $('solicitud-resumen').textContent = result.clase_solicitud === 'VACACIONES'
        ? `${days} de vacaciones según su horario laboral. Saldo disponible: ${result.disponibles}; quedarían ${result.disponibles_despues} días. El saldo se reserva al enviar.`
        : `${days} de permiso. La solicitud se enviará pendiente de aprobación.`;
    });

    bind('asistencia-manual', 'submit', async () => {
      const data = formData('asistencia-manual');

      data.id_colaborador = Number(data.id_colaborador);
      data.justificar = $('m-justificar').checked;
      if (data.justificar && (data.observacion || '').trim().length < 5) {
        msg('Escriba el motivo de la justificación (mínimo 5 caracteres).');
        $('m-motivo').focus();
        return;
      }
      if (!data.justificar && !data.entrada) {
        msg('Indique la hora de entrada o marque el día como justificado.');
        return;
      }

      await api(
        '/asistencia',
        'POST',
        data
      );

      msg(data.justificar ? 'Día justificado guardado.' : 'Asistencia guardada.');
      $('m-justificar').checked = false;
      $('m-motivo').value = '';
      $('campo-m-motivo').classList.add('hidden');
      $('m-entrada').required = true;
      $('a-dia').value = data.fecha;
      await loadAttendance();
    });

    bind(
      'refresh-solicitudes',
      'click',
      loadRequests
    );

    bind('solicitud-form', 'submit', async () => {
      if ($('s-fin').value < $('s-inicio').value) {
        throw new Error('La fecha final no puede ser anterior a la inicial.');
      }
      if ($('s-clase').value === 'PERMISO' && !$('s-tipo').value) {
        throw new Error('Seleccione el tipo de permiso.');
      }
      const data = await api(
        '/solicitudes',
        'POST',
        formData('solicitud-form')
      );

      msg(
        `Solicitud enviada (${data.dias_solicitados} ${data.dias_solicitados === 1 ? 'día' : 'días'}). Queda pendiente de aprobación.`
      );
      $('s-motivo').value = '';
      $('s-tipo').value = '';
      $('solicitud-resumen').textContent = '';
      await loadMine();
    });

    const abrirDesdeEnlace = () => {
      const destino = location.hash.slice(1);

      if (Object.hasOwn(tabs, destino) && tabs[destino]) {
        showTab(destino).catch(error => msg(error.message));
      }
    };

    window.addEventListener('hashchange', abrirDesdeEnlace);

    const solicitada = location.hash.slice(1);

    const primera = Object.hasOwn(tabs, solicitada) && tabs[solicitada]
      ? solicitada
      : Object.keys(tabs).find(key => tabs[key]);

    if (primera) {
      await showTab(primera);
    } else {
      msg(
        'Su rol no tiene funciones habilitadas en este módulo.'
      );
    }
  }

  init().catch(error => {
    msg(error.message);
  });
})();
