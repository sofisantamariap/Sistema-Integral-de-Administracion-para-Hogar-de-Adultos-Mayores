'use strict';
const $ = s => document.querySelector(s);
const state = {catalog: null, selected: null, view: 'roles', usersPage: 1, historyPage: 1, busy: false};
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const can = permission => state.catalog?.actor.permisos.includes(permission);
const canDelegate = permission => can('roles.delegar') || can(permission);
function notice(message, error = false) {
  const box = $('#notice'); box.textContent = message; box.classList.toggle('error', error); box.hidden = false;
  clearTimeout(notice.espera);
  if (!error) notice.espera = setTimeout(() => { box.hidden = true; }, 4000);
}
async function api(path, method = 'GET', data) {
  let response;
  try { response = await fetch('/roles/api/' + path, {method, credentials:'same-origin', headers:{'Content-Type':'application/json','X-CSRF-Token':state.catalog?.csrf || ''}, body: data === undefined ? undefined : JSON.stringify(data)}); }
  catch { throw new Error('Sin conexión con el servidor. Intente de nuevo.'); }
  const result = await response.json();
  if (!response.ok) {
    if (response.status === 401) { $('#login-link').hidden = false; }
    throw new Error(result.error || 'No se pudo completar la operación.');
  }
  return result;
}
async function reload() {
  try {
    const identity = await api('sesion');
    state.catalog = {...state.catalog, ...identity};
    $('#actor-name').textContent = identity.actor.nombre_completo;
    if ($('#team-users-link')) $('#team-users-link').hidden = !identity.actor.permisos.includes('usuarios.consultar');
    $('#logout').hidden = false;
    state.catalog = await api('catalogo');
    $('#actor-name').textContent = state.catalog.actor.nombre_completo;
    $('#new-role').hidden = state.view !== 'roles' || !can('roles.crear');
    $('[data-view="users"]').hidden = !can('usuarios.roles');
    $('[data-view="history"]').hidden = !can('auditoria.consultar');
    $('#login-link').hidden = true;
    menuSegunSesion();
    if (!state.catalog.roles.some(r => r.id_rol === state.selected)) state.selected = (state.catalog.roles.find(r => r.estado === 'ACTIVO') || state.catalog.roles[0])?.id_rol;
    const filtro = $('#user-role-filter');
    if (filtro) {
      const elegido = filtro.value;
      filtro.innerHTML = '<option value="">Todos los roles</option>' + state.catalog.roles.map(r => `<option value="${r.id_rol}">${esc(r.nombre_rol)}${r.estado !== 'ACTIVO' ? ' (inactivo)' : ''}</option>`).join('');
      filtro.value = elegido;
    }
    renderRoles();
  } catch (error) {
    notice(error.message, true); $('#roles-list').innerHTML = '<p class="fm-vacio">No se pudieron cargar los roles.</p>';
    $('#role-details').innerHTML = '<p class="fm-vacio">Actualice la página o consulte a un administrador.</p>';
    $('#new-role').hidden = true;
    $('[data-view="users"]').hidden = true;
    $('[data-view="history"]').hidden = true;
    state.catalog = state.catalog ? {actor: state.catalog.actor, csrf: state.catalog.csrf} : null;
  }
}
const plural = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;
function roleButton(r) {
  const sel = r.id_rol === state.selected;
  return `<button type="button" class="role-item${sel ? ' selected' : ''}${r.estado !== 'ACTIVO' ? ' inactive' : ''}" data-role="${r.id_rol}" aria-pressed="${sel}">
    <strong>${esc(r.nombre_rol)}</strong><small>${plural(r.permisos.length, 'permiso', 'permisos')} · ${plural(r.usuarios ?? 0, 'usuario', 'usuarios')}</small></button>`;
}
// Permisos agrupados por área; cada área es plegable y muestra su resumen ("Donaciones · 4 de 6").
function grupos() {
  const mapa = new Map();
  for (const p of state.catalog.permisos) {
    const m = p.modulo || 'Otros';
    if (!mapa.has(m)) mapa.set(m, []);
    mapa.get(m).push(p);
  }
  return [...mapa].sort((a, b) => a[0].localeCompare(b[0], 'es'));
}
function permissionGroups(selected, editable) {
  return '<div class="fm-plegables">' + grupos().map(([modulo, lista]) => {
    const marcados = lista.filter(p => selected.includes(p.id_permiso)).length;
    const filas = lista.map(p => {
      const checked = selected.includes(p.id_permiso);
      const sensible = state.catalog.sensibles.includes(p.nombre_permiso) ? ' <span class="pill sensible">Sensible</span>' : '';
      const nombre = esc(p.descripcion || p.nombre_permiso);
      if (!editable) return `<div class="fm-item-lista${checked ? '' : ' apagado'}"><span class="${checked ? 'si' : 'no'}" aria-hidden="true">${checked ? '✓' : '—'}</span><span>${nombre}${sensible}<span class="sr-only">${checked ? ' (sí)' : ' (no)'}</span></span></div>`;
      const bloqueado = !checked && !canDelegate(p.nombre_permiso);
      return `<label class="fm-item-lista check-row"${bloqueado ? ' title="Solo un administrador con este permiso puede darlo"' : ''}><input type="checkbox" name="permission" value="${p.id_permiso}" ${checked ? 'checked' : ''} ${bloqueado ? 'disabled' : ''}><span>${nombre}${sensible}</span></label>`;
    }).join('');
    return `<details class="fm-plegable"><summary><span>${esc(modulo)}</span><span class="fm-resumen">${marcados} de ${lista.length}</span></summary><div class="fm-plegable-cuerpo">${filas}</div></details>`;
  }).join('') + '</div>';
}
function renderRoles() {
  if (!state.catalog?.roles) return;
  const query = $('#role-search').value.trim().toLocaleLowerCase();
  const coincide = r => (r.nombre_rol + ' ' + r.descripcion).toLocaleLowerCase().includes(query);
  const activos = state.catalog.roles.filter(r => r.estado === 'ACTIVO');
  const inactivos = state.catalog.roles.filter(r => r.estado !== 'ACTIVO');
  $('#role-count').textContent = plural(activos.length, 'rol activo', 'roles activos') + (inactivos.length ? ' · ' + plural(inactivos.length, 'inactivo', 'inactivos') : '');
  const a = activos.filter(coincide), b = inactivos.filter(coincide);
  $('#roles-list').innerHTML = (a.map(roleButton).join('') || (b.length ? '' : '<p class="fm-vacio">Ningún rol coincide.</p>'))
    + (b.length ? `<h3 class="roles-inactivos">Roles inactivos</h3>${b.map(roleButton).join('')}` : '');
  const role = state.catalog.roles.find(r => r.id_rol === state.selected);
  if (!role) { $('#role-details').innerHTML = '<p class="fm-vacio">Todavía no hay roles.</p>'; return; }
  const activo = role.estado === 'ACTIVO';
  const n = role.usuarios ?? 0;
  const opciones = [
    can('roles.estado') && !activo ? '<button type="button" data-accion="status">Activar rol</button>' : '',
    can('roles.estado') && activo && !role.protegido ? '<button type="button" data-accion="status" class="fm-peligro">Desactivar rol</button>' : '',
    can('roles.estado') && !role.protegido ? '<button type="button" data-accion="delete" class="fm-peligro">Eliminar rol</button>' : '',
  ].join('');
  const botones = [
    can('roles.permisos') ? '<button type="button" data-accion="permissions" class="fm-btn-principal">Modificar permisos</button>' : '',
    can('roles.modificar') ? '<button type="button" data-accion="role" class="fm-btn">Editar datos</button>' : '',
    opciones ? `<details class="fm-mas"><summary>Más opciones</summary><div class="fm-mas-menu">${opciones}</div></details>` : '',
  ].join('');
  $('#role-details').innerHTML = `<div class="details-head">
      <h2>${esc(role.nombre_rol)} <span class="pill ${activo ? 'on' : 'off'}">${activo ? 'Activo' : 'Inactivo'}</span></h2>
      ${role.descripcion ? `<p class="role-desc">${esc(role.descripcion)}</p>` : ''}
      <p class="role-meta">${plural(n, 'usuario', 'usuarios')} · ${role.permisos.length} de ${state.catalog.permisos.length} permisos${activo ? '' : ' · No da accesos mientras esté inactivo'}${role.protegido ? ' · Rol de las cuentas nuevas' : ''}</p>
    </div>
    ${botones ? `<div class="role-actions">${botones}</div>` : ''}
    <h3 class="perm-titulo">Permisos por área</h3>
    ${permissionGroups(role.permisos, false)}`;
  $('#role-details').querySelectorAll('[data-accion]').forEach(b => b.addEventListener('click', () => openEditor(b.dataset.accion, role)));
}
function contarSeleccion() {
  document.querySelectorAll('#editor-fields .fm-plegable').forEach(g => {
    const cajas = g.querySelectorAll('input[name="permission"]');
    g.querySelector('.fm-resumen').textContent = `${[...cajas].filter(c => c.checked).length} de ${cajas.length}`;
  });
}
function errorCampo(id, mensaje) {
  const caja = document.getElementById(id);
  if (!caja) return;
  caja.textContent = mensaje || '';
  const campo = document.querySelector(`[aria-describedby~="${id}"]`);
  if (campo) campo.setAttribute('aria-invalid', mensaje ? 'true' : 'false');
}
function openEditor(kind, record = null) {
  state.edit = {kind, record};
  $('#editor-form').reset(); $('#editor-error').hidden = true; errorCampo('reason-error', '');
  const titles = {new: 'Crear rol', role: 'Editar datos', permissions: 'Modificar permisos', assign: 'Cambiar roles',
    status: record?.estado === 'ACTIVO' ? 'Desactivar rol' : 'Activar rol', delete: 'Eliminar rol'};
  $('#editor-title').textContent = titles[kind] + (record ? ' · ' + (record.nombre_rol || record.nombre_completo) : '');
  const f = $('#editor-fields');
  if (kind === 'new' || kind === 'role') {
    f.innerHTML = `<label class="fm-campo" for="role-name">Nombre<input id="role-name" maxlength="100" autocomplete="off" aria-describedby="name-error" value="${esc(record?.nombre_rol || '')}"><span id="name-error" class="fm-error-campo"></span></label>
      <label class="fm-campo" for="role-description">Descripción <span class="fm-ayuda">(opcional)</span><textarea id="role-description" maxlength="500" rows="3">${esc(record?.descripcion || '')}</textarea></label>
      ${kind === 'new' ? '<p class="fm-ayuda">Empieza sin permisos.</p>' : ''}`;
  } else if (kind === 'permissions') {
    f.innerHTML = permissionGroups(record.permisos, true);
    f.querySelectorAll('input[name="permission"]').forEach(c => c.addEventListener('change', contarSeleccion));
  } else if (kind === 'delete') {
    const n = record.usuarios || 0;
    f.innerHTML = `<p class="fm-aviso error">Se borra para siempre${n ? ` y ${plural(n, 'usuario pierde', 'usuarios pierden')} estos permisos` : ''}. Para pausarlo, use “Desactivar rol”.</p>`;
  } else if (kind === 'status') {
    f.innerHTML = `<p class="fm-ayuda">${record.estado === 'ACTIVO' ? 'Sus usuarios pierden estos permisos hasta que lo active de nuevo.' : 'Sus usuarios recuperan estos permisos.'}</p>`;
  } else {
    f.innerHTML = '<div class="lista-roles">' + state.catalog.roles.map(r => {
      const checked = record.roles.includes(r.id_rol);
      const grantable = r.estado === 'ACTIVO' && r.permisos.every(id => canDelegate(state.catalog.permisos.find(p => p.id_permiso === id)?.nombre_permiso));
      const bloqueado = !checked && !grantable;
      return `<label class="fm-item-lista check-row"${bloqueado ? ' title="No puede dar este rol"' : ''}><input type="checkbox" name="assigned-role" value="${r.id_rol}" ${checked ? 'checked' : ''} ${bloqueado ? 'disabled' : ''}><span>${esc(r.nombre_rol)} <small class="fm-ayuda">${plural(r.permisos.length, 'permiso', 'permisos')}${r.estado !== 'ACTIVO' ? ' · inactivo' : ''}</small></span></label>`;
    }).join('') + '</div><p class="fm-ayuda">Sin roles, la persona no tiene accesos.</p>';
  }
  const peligro = kind === 'delete' || (kind === 'status' && record?.estado === 'ACTIVO');
  $('#save-edit').textContent = kind === 'delete' ? 'Eliminar' : kind === 'status' ? titles.status : 'Guardar';
  $('#save-edit').className = peligro ? 'fm-btn-peligro' : 'fm-btn-principal';
  $('#editor').showModal();
  (f.querySelector('input:not([disabled]):not([type="checkbox"]), textarea') || $('#change-reason')).focus();
}
function validar(kind) {
  let ok = true;
  if (kind === 'new' || kind === 'role') {
    const msj = $('#role-name').value.trim().length < 2 ? 'Escriba un nombre de al menos 2 letras.' : '';
    errorCampo('name-error', msj); if (msj) ok = false;
  }
  const msj = $('#change-reason').value.trim().length < 5 ? 'Escriba el motivo (mínimo 5 letras).' : '';
  errorCampo('reason-error', msj); if (msj) ok = false;
  if (!ok) document.querySelector('#editor [aria-invalid="true"]')?.focus();
  return ok;
}
async function save(event) {
  event.preventDefault(); if (state.busy) return;
  const {kind, record} = state.edit;
  if (!validar(kind)) return;
  const data = {motivo: $('#change-reason').value.trim(), revision: record?.revision};
  let path, method = 'PUT';
  if (kind === 'new' || kind === 'role') {
    data.nombre = $('#role-name').value.trim(); data.descripcion = $('#role-description').value.trim();
    path = 'roles' + (record ? '/' + record.id_rol : ''); method = record ? 'PUT' : 'POST';
  } else if (kind === 'permissions') {
    data.permisos = [...document.querySelectorAll('[name="permission"]:checked')].map(el => Number(el.value));
    path = `roles/${record.id_rol}/permisos`;
  } else if (kind === 'delete') {
    path = `roles/${record.id_rol}`; method = 'DELETE';
  } else if (kind === 'status') {
    data.estado = record.estado === 'ACTIVO' ? 'INACTIVO' : 'ACTIVO';
    path = `roles/${record.id_rol}/estado`;
  } else {
    data.roles = [...document.querySelectorAll('[name="assigned-role"]:checked')].map(el => Number(el.value));
    path = `usuarios/${record.id_usuario}/roles`;
  }
  const texto = $('#save-edit').textContent;
  state.busy = true; $('#save-edit').disabled = true; $('#cancel-edit').disabled = true; $('#save-edit').textContent = 'Guardando…';
  try {
    const result = await api(path, method, data);
    $('#editor').close();
    if (kind === 'delete') state.selected = null; else if (result.id_rol) state.selected = result.id_rol;
    notice(kind === 'delete' ? `Rol ${record.nombre_rol} eliminado.` : 'Cambios guardados.');
    await reload(); if (state.view === 'users') await loadUsers();
  } catch (error) { $('#editor-error').textContent = error.message; $('#editor-error').hidden = false; }
  finally { state.busy = false; $('#save-edit').disabled = false; $('#cancel-edit').disabled = false; $('#save-edit').textContent = texto; }
}
function pager(name, result) {
  const size = result.size || 30;
  const pages = Math.max(1, Math.ceil(result.total / size));
  $(`#${name}-prev`).disabled = result.page <= 1;
  $(`#${name}-next`).disabled = result.page >= pages;
  $(`#${name}-page`).textContent = `Página ${result.page} de ${pages} · ${result.total} ${name === 'users' ? 'usuarios' : 'cambios'}`;
}
// Asignación e historial necesitan la lista de roles: si todavía no llegó, se pide antes.
async function asegurarCatalogo() {
  if (!state.catalog?.roles) await reload();
  if (!state.catalog?.roles) throw new Error('No se pudo cargar la lista de roles. Presione Actualizar.');
}
async function loadUsers() {
  try {
    await asegurarCatalogo();
    const role = $('#user-role-filter').value;
    const result = await api(`usuarios?page=${state.usersPage}&q=${encodeURIComponent($('#user-search').value)}${role ? '&rol=' + role : ''}`);
    state.users = result.items;
    $('#users-body').innerHTML = result.items.map(u => `<tr>
      <td><strong class="u-nombre">${esc(u.nombre_completo)}</strong><small>${esc(u.nombre_usuario)}</small></td>
      <td><span class="pill ${u.estado === 'ACTIVO' ? 'on' : 'off'}">${u.estado === 'ACTIVO' ? 'Activa' : 'Inactiva'}</span></td>
      <td class="u-roles">${u.roles.length ? esc(u.roles.map(nombreRol).join(', ')) : '<span class="fm-ayuda">Sin roles</span>'}</td>
      <td class="acciones-celda"><button type="button" class="fm-btn" data-user="${u.id_usuario}" ${u.estado !== 'ACTIVO' ? 'disabled title="La cuenta está inactiva"' : ''}>Cambiar roles</button></td></tr>`).join('');
    $('#users-empty').hidden = result.items.length !== 0; pager('users', result);
  } catch(error) { notice(error.message, true); }
}
const ACCIONES = {ASIGNAR: 'Asignó un rol', QUITAR: 'Quitó un rol', CREAR: 'Creó', MODIFICAR: 'Modificó', ACTIVAR: 'Activó', DESACTIVAR: 'Desactivó', PERSONAL_PRUEBA: 'Creó personal de prueba', APROBAR_SOLICITUD_CUENTA: 'Aprobó una solicitud de puesto', RECHAZAR_SOLICITUD_CUENTA: 'Rechazó una solicitud de puesto', CORREGIR_ASISTENCIA: 'Corrigió una asistencia', MODIFICAR_RESIDENTE: 'Actualizó datos de un residente', REGISTRAR_RESIDENTE: 'Registró un residente', JUSTIFICAR_ASISTENCIA: 'Justificó una asistencia', CAMBIAR_PERMISOS: 'Cambió permisos', CREAR_ROL: 'Creó un rol', MODIFICAR_ROL: 'Modificó un rol'};
const TABLAS = {USUARIOS_ROLES: 'Roles de usuario', USUARIOS: 'Cuenta de usuario', ROLES: 'Rol', ROLES_PERMISOS: 'Permisos de un rol', ASISTENCIA: 'Asistencia', ADULTOS_MAYORES: 'Residente', COLABORADORES: 'Colaborador', HORAS_EXTRA: 'Horas extra'};
const CAMPOS = {usuario: 'Usuario', rol: 'Rol', roles: 'Roles', nombre: 'Nombre', estado: 'Estado', id_colaborador: 'Colaborador', permisos: 'Permisos', descripcion: 'Descripción', habitacion: 'Habitación'};
function leerJson(valor) { if (valor == null) return null; if (typeof valor === 'object') return valor; try { return JSON.parse(valor); } catch { return valor; } }
function accionLegible(codigo) { const c = String(codigo || ''); return ACCIONES[c] || c.charAt(0) + c.slice(1).toLowerCase().replaceAll('_', ' '); }
function tablaLegible(tabla) { return TABLAS[tabla] || ''; }
function valorLegible(v) { if (Array.isArray(v)) return v.map(x => typeof x === 'object' ? (x.nombre || x.nombre_rol || JSON.stringify(x)) : x).join(', ') || 'Ninguno'; if (v && typeof v === 'object') return Object.values(v).join(', '); return v === null || v === '' ? '—' : String(v); }
function resumenCambio(datos) {
  if (datos == null || datos === '') return '<span class="hist-sobre">Sin detalle</span>';
  if (typeof datos !== 'object' || Array.isArray(datos)) return `<span>${esc(valorLegible(datos))}</span>`;
  const filas = Object.entries(datos).filter(([k]) => k !== 'motivo').map(([k, v]) => `<li><span>${esc(CAMPOS[k] || k.replaceAll('_', ' '))}</span>${esc(valorLegible(v))}</li>`);
  return filas.length ? `<ul class="hist-datos">${filas.join('')}</ul>` : '<span class="hist-sobre">Sin detalle</span>';
}
function nombreRol(id) {
  if (typeof id === 'string' && !/^\d+$/.test(id)) return id; // algunos registros guardan el nombre del rol
  return state.catalog?.roles?.find(r => r.id_rol === Number(id))?.nombre_rol || `un rol ya eliminado (n.º ${id})`;
}
function frase(h) {
  const nuevo = leerJson(h.valor_nuevo) || {};
  const antes = leerJson(h.valor_anterior) || {};
  const datos = nuevo && typeof nuevo === 'object' && 'datos' in nuevo ? nuevo.datos : nuevo;
  const previo = antes && typeof antes === 'object' && 'datos' in antes ? antes.datos : antes;
  const motivo = nuevo && typeof nuevo === 'object' ? nuevo.motivo : '';
  const quien = h.nombre_completo || h.nombre_usuario || 'El sistema';
  const accion = String(h.campo_modificado || '');
  let texto;
  if (h.tabla_afectada === 'USUARIOS_ROLES') {
    const persona = datos?.nombre_completo || previo?.nombre_completo || h.persona || datos?.usuario
      || datos?.nombre_usuario || `el usuario n.º ${h.id_registro}`;
    if (Array.isArray(datos?.roles) || Array.isArray(previo?.roles)) {
      const ahora = new Set(datos?.roles || []);
      const tenia = new Set(previo?.roles || []);
      const agregados = [...ahora].filter(x => !tenia.has(x)).map(nombreRol);
      const quitados = [...tenia].filter(x => !ahora.has(x)).map(nombreRol);
      const partes = [];
      if (agregados.length) partes.push(`le dio ${agregados.length === 1 ? 'el rol' : 'los roles'} ${agregados.join(', ')}`);
      if (quitados.length) partes.push(`le quitó ${quitados.length === 1 ? 'el rol' : 'los roles'} ${quitados.join(', ')}`);
      texto = partes.length ? `${partes.join(' y ')} a ${persona}` : `revisó los roles de ${persona} (sin cambios)`;
    } else if (datos?.rol) {
      // Cuentas creadas por los programas de preparación: guardan el nombre del rol.
      texto = `le dio el rol ${datos.rol} a ${persona}`;
    } else {
      texto = `cambió los roles de ${persona}`;
    }
    if (accion === 'INICIALIZAR_ADMIN') texto = `creó la primera cuenta de administración (${persona})`;
  } else {
    const rol = datos?.nombre_rol || datos?.nombre || previo?.nombre_rol || previo?.nombre || nombreRol(h.id_registro);
    const verbos = {CREAR: `creó el rol ${rol}`, INICIALIZAR: `creó el rol ${rol} en la configuración inicial`,
      MODIFICAR: `cambió el nombre o la descripción del rol ${rol}`,
      ACTIVAR: `activó el rol ${rol}`, DESACTIVAR: `desactivó el rol ${rol}`, CAMBIAR_PERMISOS: `cambió los permisos del rol ${rol}`,
      PERMISOS: `cambió los permisos del rol ${rol}`, ELIMINAR: `eliminó el rol ${rol}`,
      ESTADO: datos?.estado === 'INACTIVO' ? `desactivó el rol ${rol}` : `activó el rol ${rol}`};
    texto = verbos[accion] || (accion.startsWith('MIGRACION') ? `actualizó los permisos del rol ${rol}` : `${accionLegible(accion).toLowerCase()} el rol ${rol}`);
    if (accion === 'INICIALIZAR' && Array.isArray(datos?.permisos)) texto += ` (${datos.permisos.length} ${datos.permisos.length === 1 ? 'permiso' : 'permisos'})`;
    if (Array.isArray(datos?.permisos) && Array.isArray(previo?.permisos) && /PERMISO|MIGRACION/.test(accion)) {
      const mas = datos.permisos.filter(x => !previo.permisos.includes(x)).length;
      const menos = previo.permisos.filter(x => !datos.permisos.includes(x)).length;
      if (mas || menos) texto += ` (${[mas ? `+${mas}` : '', menos ? `−${menos}` : ''].filter(Boolean).join(' / ')} ${mas + menos === 1 ? 'permiso' : 'permisos'})`;
    }
  }
  return {quien, texto, motivo};
}
async function loadHistory() {
  try {
    await asegurarCatalogo();
    const result = await api('historial?page=' + state.historyPage);
    $('#history-body').innerHTML = result.items.map(h => {
      const {quien, texto, motivo} = frase(h);
      const fecha = new Date(h.fecha_modificacion);
      const inicial = esc((quien || '?').trim().charAt(0).toUpperCase());
      return `<li class="hist-item">
        <span class="hist-avatar" aria-hidden="true">${inicial}</span>
        <div class="hist-cuerpo">
          <p class="hist-frase"><strong>${esc(quien)}</strong> ${esc(texto)}.</p>
          ${motivo ? `<p class="hist-motivo">${esc(motivo)}</p>` : ''}
        </div>
        <time class="hist-cuando" datetime="${esc(h.fecha_modificacion)}">${esc(fecha.toLocaleDateString('es-CR', {day: 'numeric', month: 'short'}))}<span>${esc(fecha.toLocaleTimeString('es-CR', {hour: '2-digit', minute: '2-digit'}))}</span></time>
      </li>`;
    }).join('');
    $('#history-empty').hidden = result.items.length !== 0; pager('history', result);
  } catch(error) { notice(error.message, true); }
}
async function switchView(view) {
  state.view = view;
  // La dirección refleja la vista abierta (#users, #history) para que los enlaces del menú funcionen.
  const hash = view === 'roles' ? '' : '#' + view;
  if (location.hash !== hash) history.replaceState(null, '', location.pathname + location.search + hash);
  $('#notice').hidden = true;
  for (const name of ['roles','users','history']) $(`#${name}-view`).hidden = name !== view;
  document.querySelectorAll('[data-view]').forEach(el => el.classList.toggle('active', el.dataset.view === view));
  const content = {roles:['Roles y permisos','Qué puede hacer cada rol.'], users:['Asignación de roles','Qué roles tiene cada persona.'], history:['Historial de cambios','Quién cambió los accesos, cuándo y por qué.']};
  $('#reload').hidden = view !== 'roles'; $('#new-role').hidden = view !== 'roles' || !can('roles.crear');
  $('#page-title').textContent = content[view][0]; $('#page-description').textContent = content[view][1];
  if (view === 'users') await loadUsers(); if (view === 'history') await loadHistory();
}
$('#roles-list').addEventListener('click', event => { const button=event.target.closest('[data-role]'); if(button){state.selected=Number(button.dataset.role);renderRoles();} });
$('#users-body').addEventListener('click', event => {
  const button = event.target.closest('[data-user]'); if (!button) return;
  const usuario = (state.users || []).find(u => u.id_usuario === Number(button.dataset.user));
  if (!usuario || !state.catalog?.roles) { notice('La lista cambió. Presione Actualizar e intente de nuevo.', true); return; }
  openEditor('assign', usuario);
});
document.querySelectorAll('[data-view]').forEach(button=>button.addEventListener('click',()=>switchView(button.dataset.view)));
$('#new-role').addEventListener('click',()=>openEditor('new'));
$('#role-search').addEventListener('input',()=>{if(state.catalog)renderRoles();});
$('#reload').addEventListener('click',async()=>{await reload();if(state.catalog?.roles)notice('Lista de roles actualizada.');});
$('#logout').addEventListener('click',async()=>{try{await api('logout','POST',{});window.location.assign('/login');}catch(error){notice(error.message,true);}});
$('#cancel-edit').addEventListener('click',()=>$('#editor').close());
// Menús "Más opciones": se cierran al tocar fuera, con Esc o al elegir una opción.
document.addEventListener('click', e => { const m = e.target.closest('details.fm-mas'); document.querySelectorAll('details.fm-mas[open]').forEach(d => { if (d !== m || e.target.closest('.fm-mas-menu > button')) d.open = false; }); });
document.addEventListener('keydown', e => { if (e.key === 'Escape') document.querySelectorAll('details.fm-mas[open]').forEach(d => { d.open = false; }); });
$('#change-reason').addEventListener('input', () => errorCampo('reason-error', ''));
$('#editor-fields').addEventListener('input', e => { if (e.target.id === 'role-name') errorCampo('name-error', ''); });
$('#editor').addEventListener('cancel',event=>{if(state.busy)event.preventDefault();});
$('#editor-form').addEventListener('submit',save);
$('#search-users').addEventListener('submit',event=>{event.preventDefault();state.usersPage=1;loadUsers();});
let esperaBusqueda;
$('#user-search').addEventListener('input',()=>{clearTimeout(esperaBusqueda);esperaBusqueda=setTimeout(()=>{state.usersPage=1;loadUsers();},300);});
$('#user-role-filter').addEventListener('change',()=>{state.usersPage=1;loadUsers();});
for(const name of ['users','history'])for(const [direction,delta]of [['prev',-1],['next',1]])$(`#${name}-${direction}`).addEventListener('click',()=>{state[name+'Page']+=delta;name==='users'?loadUsers():loadHistory();});
// Menú lateral y pie de cuenta iguales al resto del sistema (rol real y solo las páginas permitidas).
async function menuSegunSesion() {
  try {
    const r = await fetch('/api/sesion', {headers: {Accept: 'application/json'}});
    if (!r.ok) return;
    const s = await r.json();
    const nombre = s.nombre_completo || s.nombre_usuario || 'Usuario';
    if ($('#actor-role')) $('#actor-role').textContent = s.rol || 'Usuario';
    const avatar = document.querySelector('.fm-sidebar .fm-avatar');
    if (avatar) avatar.textContent = nombre.trim().split(/\s+/).slice(0, 2).map(p => p[0]).join('').toUpperCase();
    const paginas = new Set(s.paginas || []);
    document.querySelectorAll('.fm-sidebar a.fm-link').forEach(a => {
      const ruta = new URL(a.href).pathname;
      if (ruta.startsWith('/paginas/')) a.hidden = !paginas.has(ruta);
    });
    document.querySelectorAll('.fm-sidebar details.fm-group').forEach(d => {
      d.hidden = ![...d.querySelectorAll('a, button')].some(el => !el.hidden);
    });
  } catch (error) { /* el menú queda completo; el servidor igual valida cada página */ }
}
// Abre la vista indicada en la dirección: /roles/#users o /roles/#history.
function vistaDesdeDireccion() {
  const vista = location.hash.slice(1);
  const boton = document.querySelector(`[data-view="${vista}"]`);
  if (['users', 'history'].includes(vista) && boton && !boton.hidden) switchView(vista);
  else if (!vista && state.view !== 'roles') switchView('roles');
}
window.addEventListener('hashchange', vistaDesdeDireccion);
reload().then(vistaDesdeDireccion);

// En celular el menú empieza cerrado y se abre con un botón, igual que en las demás páginas.
(() => {
  const menu = document.querySelector('.fm-sidebar');
  const marca = menu?.querySelector('.fm-brand');
  if (!marca) return;
  const boton = document.createElement('button');
  boton.type = 'button';
  boton.className = 'fm-menu-boton';
  boton.textContent = '☰ Menú';
  boton.setAttribute('aria-label', 'Abrir menú');
  boton.setAttribute('aria-expanded', 'false');
  boton.addEventListener('click', () => {
    const abierto = menu.classList.toggle('fm-abierto');
    boton.setAttribute('aria-expanded', String(abierto));
    boton.setAttribute('aria-label', abierto ? 'Cerrar menú' : 'Abrir menú');
  });
  marca.append(boton);
  menu.classList.add('fm-plegable');
})();
