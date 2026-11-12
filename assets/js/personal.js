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
      $('ficha-mensaje').textContent = texto || '';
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

        const cell = element('td', value);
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
  }

  const day = value => value ? value.slice(0, 10) : '—';
  const hour = value => value ? value.slice(11, 19) : '—';
  const dateLabel = value => value ? day(value).split('-').reverse().join('/') : '—';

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

  async function catalog() {
    const data = await api('/catalogo');

    ['f-usuario', 'r-usuario'].forEach(id => {
      options(
        id,
        data.usuarios,
        'id_usuario',
        'nombre_usuario'
      );
    });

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
          salario.append(document.createTextNode(colones.format(colaborador.salario_mensual) + ' '));
          button(salario, 'Editar', () => detail(colaborador.id_colaborador, 'ficha-salario'));
        } else {
          button(salario, 'Registrar salario', () => detail(colaborador.id_colaborador, 'ficha-salario'));
        }
        row.append(salario);
      }

      const estado = element('td');
      estado.append(etiqueta(colaborador.estado));
      row.append(estado);

      const acciones = element('td');
      button(acciones, 'Ver ficha', () => detail(colaborador.id_colaborador));
      if (has('personal.horarios')) {
        button(acciones, 'Horario', () => detail(colaborador.id_colaborador, 'ficha-horario'));
      }
      if (has('personal.modificar') && has('personal.sensible')) {
        button(acciones, 'Editar', () => editor(colaborador));
      }
      if (has('personal.desactivar')) {
        const activo = colaborador.estado === 'ACTIVO';
        button(acciones, activo ? 'Desactivar' : 'Activar', async () => {
          if (!confirm(`¿Desea ${activo ? 'desactivar' : 'activar'} a ${colaborador.nombre_completo}?`)) return;
          await api(`/colaboradores/${colaborador.id_colaborador}/estado`, 'PUT', { estado: activo ? 'INACTIVO' : 'ACTIVO' });
          msg('Estado actualizado.');
          await loadPeople();
        });
      }
      row.append(acciones);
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

  async function detail(cid, seccion) {
    selected = cid;
    $('editor-personal').classList.add('hidden');
    if (!$('detalle-personal').open) $('ficha-mensaje').textContent = '';

    const colaborador = await api(`/colaboradores/${cid}`);
    $('ficha-nombre').textContent = colaborador.nombre_completo;
    $('ficha-subtitulo').textContent = [colaborador.puesto, colaborador.estado === 'ACTIVO' ? 'Activo' : 'Inactivo'].filter(Boolean).join(' · ');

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

    $('ficha-horario').classList.toggle('hidden', !has('personal.horarios'));
    $('ficha-rol').classList.toggle('hidden', !(has('personal.modificar') && has('usuarios.roles')));
    $('ficha-salario').classList.toggle('hidden', !puedeSalario());
    $('s-salario').value = colaborador.salario_mensual || '';

    const partesHorario = (colaborador.horario || '').split(' - ');
    $('h-entrada').value = partesHorario[0] || '';
    $('h-salida').value = partesHorario[1] || '';
    const dias = (colaborador.dias_laborales || '').split(',');
    document.querySelectorAll('#h-dias input').forEach(input => {
      input.checked = dias.includes(input.value);
    });

    if (colaborador.cuenta.length) {
      $('r-usuario').value = colaborador.cuenta[0].id_usuario;
    }

    $('saldo-equipo').textContent = '';
    if (has('vacaciones.gestionar')) {
      try {
        const saldo = await api('/vacaciones/saldo?id_colaborador=' + cid);
        $('saldo-equipo').textContent = `Vacaciones disponibles: ${saldo.disponibles} días (reservados: ${saldo.reservados}).`;
      } catch (error) {
        $('saldo-equipo').textContent = '';
      }
    }

    const verAsistencia = has('reportes.asistencia') || has('asistencia.gestionar');
    $('ficha-asistencia').classList.toggle('hidden', !verAsistencia);
    if (verAsistencia) {
      const hasta = today();
      const inicio = new Date(hasta + 'T12:00:00');
      inicio.setDate(inicio.getDate() - 7);
      const desde = inicio.toISOString().slice(0, 10);
      const filas = $('ficha-asistencia-filas');
      filas.replaceChildren();
      try {
        const data = await api(`/asistencia?desde=${desde}&hasta=${hasta}&id_colaborador=${cid}`);
        if (!data.items.length) {
          const tr = element('tr');
          const td = element('td', 'Sin registros en los últimos 7 días.');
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

  const attendanceFields = [
    'nombre_completo',
    item => day(item.fecha),
    item => hour(item.hora_entrada),
    item => hour(item.hora_salida),
    'estado_asistencia'
  ];

  async function loadAttendance() {
    const params = new URLSearchParams(
      formData('asistencia-filtros')
    );

    const data = await api('/asistencia?' + params);
    const corrige = has('asistencia.gestionar');
    $('asistencia-col-acciones').classList.toggle('hidden', !corrige);

    table(
      'asistencia-rows',
      data.items,
      attendanceFields,
      corrige ? (cell, item) => button(cell, 'Corregir', () => openCorrection(item)) : undefined
    );

    $('asistencia-resumen').textContent = Object
      .entries(data.resumen)
      .map(([estado, cantidad]) => `${estado}: ${cantidad}`)
      .join(' · ');
    if (!data.items.length) {
      $('asistencia-resumen').textContent = 'No hay información para el colaborador o periodo seleccionado.';
    }
  }

  // Corrección de un día de asistencia: horas de entrada/salida o justificación, siempre con motivo.
  let correcting = null;

  function openCorrection(item) {
    correcting = item;
    $('corregir-subtitulo').textContent = `${item.nombre_completo} · ${dateLabel(item.fecha)}`;
    $('corregir-entrada').value = item.hora_entrada ? hour(item.hora_entrada).slice(0, 5) : '';
    $('corregir-salida').value = item.hora_salida ? hour(item.hora_salida).slice(0, 5) : '';
    $('corregir-justificar').checked = item.estado_asistencia === 'JUSTIFICADA';
    $('corregir-motivo').value = item.observaciones || '';
    $('corregir-mensaje').textContent = '';
    $('corregir-asistencia').showModal();
  }

  async function saveCorrection(event) {
    event.preventDefault();
    try {
      await api(`/asistencia/${correcting.id_asistencia}`, 'PUT', {
        entrada: $('corregir-entrada').value || null,
        salida: $('corregir-salida').value || null,
        justificar: $('corregir-justificar').checked,
        observacion: $('corregir-motivo').value
      });
      $('corregir-asistencia').close();
      msg('Asistencia actualizada.');
      await loadAttendance();
    } catch (error) {
      $('corregir-mensaje').textContent = error.message;
    }
  }

  async function loadRequests() {
    if (!has('permisos.gestionar') && !has('vacaciones.gestionar')) {
      requests = [];
      renderRequests();
      return;
    }
    const data = await api('/solicitudes');
    requests = data.items;
    renderRequests();
  }

  function mostrarFormPolitica(mostrar) {
    $('politica-form').hidden = !mostrar;
    $('politica-editar').setAttribute('aria-expanded', String(mostrar));
    if (mostrar) $('politica-dias').focus();
  }

  async function loadPolicy() {
    if (!session.es_administrador) return;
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

  function renderRequests() {
    const state = $('solicitudes-estado').value;
    const kind = $('solicitudes-clase').value;
    const items = requests.filter(item => (!state || item.estado_aprobacion === state) && (!kind || item.clase_solicitud === kind));
    const list = $('solicitudes-lista');
    list.replaceChildren();
    $('solicitudes-total').textContent = items.length
      ? `${items.length} ${items.length === 1 ? 'solicitud' : 'solicitudes'} en esta vista.`
      : 'No hay solicitudes con el estado seleccionado.';
    items.forEach(solicitud => {
        const card = element('article');
        card.className = 'solicitud-card';
        card.append(element('h3', solicitud.nombre_completo));
        card.append(element('p', `${solicitud.clase_solicitud === 'PERMISO' ? 'Permiso' : 'Vacaciones'} del ${dateLabel(solicitud.fecha_inicio)} al ${dateLabel(solicitud.fecha_fin)} (${solicitud.dias_solicitados} ${solicitud.dias_solicitados === 1 ? 'día' : 'días'}).`));
        card.append(element('p', `Estado: ${solicitud.estado_aprobacion.toLowerCase()}.`));
        if (solicitud.tipo_permiso) card.append(element('p', `Tipo: ${leaveLabels[solicitud.tipo_permiso] || solicitud.tipo_permiso}.`));
        if (solicitud.motivo) card.append(element('p', `Motivo: ${solicitud.motivo}`));
        list.append(card);
        if (solicitud.estado_aprobacion !== 'PENDIENTE') {
          return;
        }
        const cell = element('div');
        cell.className = 'acciones';
        card.append(cell);
        let select;

        if (solicitud.clase_solicitud === 'PERMISO') {
          select = element('select');
          select.id = `tipo-permiso-${solicitud.id_permiso}`;
          const field = element('div');
          field.className = 'campo';
          const label = element('label', 'Tipo de permiso para aprobar');
          label.htmlFor = select.id;

          ['', 'MEDICO', 'PERSONAL', 'OTRO'].forEach(tipo => {
            const option = element(
              'option',
              ({MEDICO: 'Médico', PERSONAL: 'Personal', OTRO: 'Otro'})[tipo] || 'Seleccione un tipo'
            );

            option.value = tipo;
            select.append(option);
          });

          // Se muestra el tipo que escogió el colaborador; Administración puede cambiarlo.
          if (['MEDICO', 'PERSONAL', 'OTRO'].includes(solicitud.tipo_permiso)) {
            select.value = solicitud.tipo_permiso;
          }

          field.append(label, select);
          cell.append(field);
        }

        ['APROBADO', 'RECHAZADO'].forEach(estado => {
          const label = estado === 'APROBADO'
            ? 'Aprobar'
            : 'Rechazar';

          button(cell, label, async () => {
            if (estado === 'APROBADO' && select && !select.value) {
              throw new Error('Seleccione el tipo de permiso antes de aprobar.');
            }
            if (!confirm(`¿${label} la solicitud de ${solicitud.nombre_completo} del ${day(solicitud.fecha_inicio)} al ${day(solicitud.fecha_fin)}?`)) {
              return;
            }

            await api(
              `/solicitudes/${solicitud.id_permiso}/resolver`,
              'PUT',
              {
                estado,
                tipo_permiso: select?.value
              }
            );

            msg(
              'Solicitud resuelta. El colaborador verá ' +
              'la decisión en su historial.'
            );

            await loadRequests();
          });
        });
    });
  }

  function renderOwnRequests() {
    const kind = $('historial-clase').value;
    const state = $('historial-estado').value;
    table('mi-solicitudes', ownRequests.filter(item =>
      (!kind || item.clase_solicitud === kind) && (!state || item.estado_aprobacion === state)), [
      item => leaveLabels[item.clase_solicitud] || item.clase_solicitud,
      item => leaveLabels[item.tipo_permiso] || item.tipo_permiso,
      item => dateLabel(item.fecha_inicio), item => dateLabel(item.fecha_fin),
      'dias_solicitados', item => leaveLabels[item.estado_aprobacion] || item.estado_aprobacion
    ]);
  }

  async function loadMine() {
    if (!session.id_colaborador) {
      $('cuenta-aviso').textContent =
        'Su cuenta todavía no está vinculada a un colaborador. ' +
        'Solicite la vinculación al administrador.';
      document.querySelectorAll('#mi-acciones button, #solicitud-form input, #solicitud-form select, #solicitud-form button')
        .forEach(node => { node.disabled = true; });

      return;
    }

    if (has('ausencias.propias.consultar')) {
      const notices = await api('/notificaciones');
      unread = notices.items.slice(0, 100).map(item => item.id_permiso);
      $('notificaciones-lista').replaceChildren();
      notices.items.forEach(item => {
        $('notificaciones-lista').append(element('li',
          `${item.clase_solicitud === 'PERMISO' ? 'Permiso' : 'Vacaciones'} del ` +
          `${day(item.fecha_inicio)} al ${day(item.fecha_fin)}: ${item.estado_aprobacion.toLowerCase()}.`
        ));
      });
      $('notificaciones-personal').classList.toggle('hidden', !notices.items.length);
      const data = await api('/solicitudes?propias=1');

      ownRequests = data.items;
      renderOwnRequests();

      if (has('vacaciones.propias.solicitar')) try {
        const saldo = await api('/vacaciones/saldo');

        $('mi-saldo').textContent =
          `Vacaciones: ${saldo.disponibles} días disponibles, ` +
          `${saldo.utilizados} utilizados, ` +
          `${saldo.reservados} reservados.`;
      } catch (error) {
        $('mi-saldo').textContent = `No se pudo consultar el saldo de vacaciones: ${error.message}`;
      }
    }

    if (has('asistencia.propia.marcar')) {
      const fecha = today();

      const params = new URLSearchParams({
        propia: '1',
        desde: fecha.slice(0, 8) + '01',
        hasta: fecha
      });

      const data = await api('/asistencia?' + params);
      const current = data.items.find(item => day(item.fecha) === fecha);
      const entered = Boolean(current?.hora_entrada);
      const exited = Boolean(current?.hora_salida);
      $('mi-marcacion').textContent = !entered ? 'Todavía no ha registrado su entrada de hoy.'
        : exited ? `Jornada registrada: ${hour(current.hora_entrada)} a ${hour(current.hora_salida)}.`
        : `Entrada registrada a las ${hour(current.hora_entrada)}. Falta marcar la salida.`;
      for (const [id, unavailable] of [['marcar-entrada', entered], ['marcar-salida', !entered || exited]]) {
        $(id).dataset.unavailable = String(unavailable);
        $(id).disabled = unavailable;
      }

      table(
        'mi-asistencia',
        data.items,
        attendanceFields
      );
    }
  }

  async function showTab(id) {
    document.querySelectorAll('[data-tab]').forEach(button => {
      if (button.dataset.tab === id) button.setAttribute('aria-current', 'page');
      else button.removeAttribute('aria-current');
    });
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

    document.querySelectorAll(
      '.chip-rol, .datos-usuario .rol'
    ).forEach(node => {
      node.textContent = 'Sesión activa';
    });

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
    $('politica-vacaciones').classList.toggle('hidden', !session.es_administrador);
    $('cerrar-asistencia').classList.toggle('hidden', !has('asistencia.gestionar'));

    $('mi-acciones').classList.toggle(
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
        'Todos'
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

    $('a-desde').value = today().slice(0, 8) + '01';

    [
      'f-fecha_ingreso',
      'f-fecha_nacimiento',
      'm-fecha'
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

    bind('horario-form', 'submit', async () => {
      const data = formData('horario-form');

      data.dias = [
        ...document.querySelectorAll('#h-dias input:checked')
      ].map(input => Number(input.value));

      await api(
        `/colaboradores/${selected}/horario`,
        'PUT',
        data
      );

      msg('Horario guardado.');
      await detail(selected);
      await loadPeople();
    });

    bind('cerrar-ficha', 'click', () => $('detalle-personal').close());
    bind('corregir-form', 'submit', saveCorrection);
    bind('corregir-cerrar', 'click', () => $('corregir-asistencia').close());
    bind('corregir-cancelar', 'click', () => $('corregir-asistencia').close());

    bind('salario-form', 'submit', async () => {
      const monto = Number($('s-salario').value);
      const response = await fetch(`/api/horas-extra/colaboradores/${selected}/salario`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': session?.csrf || '' },
        body: JSON.stringify({ salario_mensual: monto })
      });
      const json = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(json.error || 'No se pudo guardar el salario.');
      msg('Salario guardado.');
      await detail(selected, 'ficha-salario');
      await loadPeople();
    });

    bind('rol-form', 'submit', async () => {
      const data = formData('rol-form');

      data.id_usuario = Number(data.id_usuario);
      data.id_rol = Number(data.id_rol);

      await api(
        `/colaboradores/${selected}/rol`,
        'PUT',
        data
      );

      msg('Cuenta vinculada y rol agregado.');
      await catalog();
      await detail(selected);
    });

    bind(
      'asistencia-filtros',
      'submit',
      loadAttendance
    );
    $('historial-propio').classList.toggle('hidden', !has('ausencias.propias.consultar'));
    $('asistencia-propia').classList.toggle('hidden', !has('asistencia.propia.marcar'));
    bind('cerrar-asistencia', 'click', async () => {
      const data = await api('/asistencia/cerrar', 'POST', {});
      msg(`Cierre completado: ${data.registros_nuevos} registros nuevos.`);
      await loadAttendance();
    });
    bind('leer-notificaciones', 'click', async () => {
      await api('/notificaciones/leidas', 'POST', { ids: unread });
      await loadMine();
    });
    bind('solicitudes-estado', 'change', renderRequests);
    bind('politica-form', 'submit', async () => {
      if (!confirm('¿Guardar esta política para los próximos períodos?')) return;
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
    bind('politica-editar', 'click', () => mostrarFormPolitica($('politica-form').hidden));
    bind('politica-cancelar', 'click', () => mostrarFormPolitica(false));
    bind('politica-ver-historial', 'click', () => {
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

      await api(
        '/asistencia',
        'POST',
        data
      );

      msg('Asistencia guardada.');
      await loadAttendance();
    });

    bind(
      'refresh-solicitudes',
      'click',
      loadRequests
    );

    bind(
      'refresh-mi',
      'click',
      loadMine
    );

    ['entrada', 'salida'].forEach(accion => {
      bind('marcar-' + accion, 'click', async () => {
        const data = await api(
          '/asistencia/marcar',
          'POST',
          { accion }
        );

        msg(
          `Marcación registrada: ${hour(data.hora)}.`
        );

        await loadMine();
      });
    });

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
        `Solicitud enviada: ${data.dias_solicitados} días.`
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
