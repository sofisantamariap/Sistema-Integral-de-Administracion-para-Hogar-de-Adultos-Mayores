'use strict';
const $ = s => document.querySelector(s);
const state = {catalog: null, selected: null, view: 'roles', usersPage: 1, historyPage: 1, busy: false};
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const can = permission => state.catalog?.actor.permisos.includes(permission);
const canDelegate = permission => can('roles.delegar') || can(permission);
function notice(message, error = false) {
  const box = $('#notice'); box.textContent = message; box.classList.toggle('error', error); box.hidden = false;
}
async function api(path, method = 'GET', data) {
  let response;
  try { response = await fetch('/roles/api/' + path, {method, credentials:'same-origin', headers:{'Content-Type':'application/json','X-CSRF-Token':state.catalog?.csrf || ''}, body: data === undefined ? undefined : JSON.stringify(data)}); }
  catch { throw new Error('No se pudo conectar con el servidor. Intente nuevamente.'); }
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
    $('#new-role').hidden = !can('roles.crear');
    $('[data-view="users"]').hidden = !can('usuarios.roles');
    $('[data-view="history"]').hidden = !can('auditoria.consultar');
    $('#login-link').hidden = true;
    if (!state.catalog.roles.some(r => r.id_rol === state.selected)) state.selected = state.catalog.roles[0]?.id_rol;
    const filtro = $('#user-role-filter');
    if (filtro) {
      const elegido = filtro.value;
      filtro.innerHTML = '<option value="">Todos los roles</option>' + state.catalog.roles.map(r => `<option value="${r.id_rol}">${esc(r.nombre_rol)}${r.estado !== 'ACTIVO' ? ' (inactivo)' : ''}</option>`).join('');
      filtro.value = elegido;
    }
    renderRoles();
  } catch (error) {
    notice(error.message, true); $('#roles-list').textContent = 'No se pudieron cargar los roles.';
    $('#role-details').textContent = 'Sus accesos pudieron cambiar. Actualice la página o consulte con un administrador.';
    $('#new-role').hidden = true;
    $('[data-view="users"]').hidden = true;
    $('[data-view="history"]').hidden = true;
    state.catalog = state.catalog ? {actor: state.catalog.actor, csrf: state.catalog.csrf} : null;
  }
}
function renderRoles() {
  if (!state.catalog?.roles) return;
  const query = $('#role-search').value.toLocaleLowerCase();
  const roles = state.catalog.roles.filter(r => (r.nombre_rol + ' ' + r.descripcion).toLocaleLowerCase().includes(query));
  const activos = state.catalog.roles.filter(r => r.estado === 'ACTIVO').length;
  const inactivos = state.catalog.roles.length - activos;
  $('#role-count').textContent = `(${activos} activos${inactivos ? ' · ' + inactivos + ' inactivos' : ''})`;
  $('#roles-list').innerHTML = roles.map(r => `<button class="role-item ${r.id_rol === state.selected ? 'selected' : ''} ${r.estado !== 'ACTIVO' ? 'inactive' : ''}" data-role="${r.id_rol}" aria-pressed="${r.id_rol === state.selected}"><strong>${esc(r.nombre_rol)}${r.estado !== 'ACTIVO' ? ' <span class="pill off">Inactivo</span>' : ''}</strong><small>${r.permisos.length} permisos · ${r.usuarios ?? 0} ${r.usuarios === 1 ? 'usuario' : 'usuarios'}</small></button>`).join('') || '<p class="empty">No hay roles que coincidan.</p>';
  const role = state.catalog.roles.find(r => r.id_rol === state.selected);
  if (!role) { $('#role-details').innerHTML = '<p>No hay roles. Cree el primero para comenzar.</p>'; return; }
  const activo = role.estado === 'ACTIVO';
  const botones = [
    can('roles.modificar') ? '<button type="button" id="edit-role">Editar datos</button>' : '',
    can('roles.permisos') ? '<button type="button" id="edit-permissions" class="primary">Modificar permisos</button>' : '',
    can('roles.estado') && !(activo && role.protegido) ? `<button type="button" id="toggle-role" class="${activo ? 'warn' : 'ok'}">${activo ? 'Desactivar rol' : 'Activar rol'}</button>` : '',
    can('roles.estado') && !role.protegido ? '<button type="button" id="delete-role" class="danger">Eliminar rol</button>' : '',
  ].join('');
  // Solo se muestran los permisos asignados; la lista completa se abre en una ventana.
  const asignados = state.catalog.permisos.filter(p => role.permisos.includes(p.id_permiso));
  const grupos = new Map();
  for (const p of asignados) { const m = p.modulo || 'Otros'; if (!grupos.has(m)) grupos.set(m, []); grupos.get(m).push(p); }
  const resumen = [...grupos].map(([m, lista]) => `<div class="perm-summary"><strong>${esc(m)}</strong><div>${lista.map(p => `<span class="pill">${esc(p.descripcion || p.nombre_permiso)}</span>`).join('')}</div></div>`).join('');
  const n = role.usuarios ?? 0;
  $('#role-details').innerHTML = `<div class="details-head"><div><h2>${esc(role.nombre_rol)} <span class="pill ${activo ? 'on' : 'off'}">${activo ? 'Activo' : 'Inactivo'}</span></h2><p>${esc(role.descripcion || 'Sin descripción')}</p><p class="muted small">${n} ${n === 1 ? 'usuario tiene' : 'usuarios tienen'} este rol${activo ? '' : ' · Mientras esté inactivo no concede accesos.'}${role.protegido ? ' · Es el rol de las cuentas nuevas: no se puede desactivar ni eliminar.' : ''}</p></div></div>
    ${botones ? `<div class="role-actions">${botones}</div>` : ''}
    <div class="perm-head"><h3>Permisos del rol (${asignados.length} de ${state.catalog.permisos.length})</h3><button type="button" id="view-permissions" class="link">Ver todos los permisos</button></div>
    ${resumen || '<p class="hint">Este rol todavía no tiene permisos.</p>'}`;
  $('#edit-role')?.addEventListener('click', () => openEditor('role', role));
  $('#edit-permissions')?.addEventListener('click', () => openEditor('permissions', role));
  $('#toggle-role')?.addEventListener('click', () => openEditor('status', role));
  $('#delete-role')?.addEventListener('click', () => openEditor('delete', role));
  $('#view-permissions').addEventListener('click', () => {
    $('#viewer-title').textContent = 'Permisos · ' + role.nombre_rol;
    $('#viewer-body').innerHTML = '<p class="hint">✓ asignado · — no asignado. Los permisos no asignados se deniegan.</p>' + permissionGroups(role.permisos, false);
    $('#viewer').showModal();
  });
}
function permissionGroups(selected, editable) {
  const groups = new Map();
  for (const permission of state.catalog.permisos) {
    const module = permission.modulo || 'Otros';
    if (!groups.has(module)) groups.set(module, []);
    groups.get(module).push(permission);
  }
  return [...groups].map(([module, permissions]) => `<section class="permission-group"><h3>${esc(module)}</h3>${permissions.map(p => {
    const checked = selected.includes(p.id_permiso), sensitive = state.catalog.sensibles.includes(p.nombre_permiso);
    const disabled = !checked && !canDelegate(p.nombre_permiso);
    return `<label class="check-row">${editable ? `<input type="checkbox" name="permission" value="${p.id_permiso}" ${checked ? 'checked' : ''} ${disabled ? 'disabled' : ''}>` : `<b class="${checked ? 'permission-state' : 'permission-off'}">${checked ? '✓' : '—'}</b>`}<span>${esc(p.descripcion || p.nombre_permiso)}${sensitive ? ' <small class="pill sensitive">Sensible</small>' : ''}${editable && disabled ? ' <small class="muted">Requiere un administrador que posea este permiso</small>' : ''}</span></label>`;
  }).join('')}</section>`).join('');
}
function openEditor(kind, record = null) {
  state.edit = {kind, record};
  $('#editor-form').reset(); $('#editor-error').hidden = true;
  const titles = {new:'Crear rol', role:'Modificar rol', permissions:'Modificar permisos', assign:'Asignar roles', status:'Cambiar estado del rol', delete:'Eliminar rol'};
  $('#editor-title').textContent = titles[kind] + (record ? ' · ' + (record.nombre_rol || record.nombre_completo) : '');
  if (kind === 'new' || kind === 'role') {
    $('#editor-fields').innerHTML = `<label>Nombre del rol<input id="role-name" required minlength="2" maxlength="100" value="${esc(record?.nombre_rol || '')}"></label><label>Descripción<textarea id="role-description" maxlength="500" rows="3">${esc(record?.descripcion || '')}</textarea></label>${kind === 'new' ? '<p class="hint">El nuevo rol empieza sin permisos. Luego podrá asignarlos desde “Modificar permisos”.</p>' : ''}`;
  } else if (kind === 'permissions') {
    $('#editor-fields').innerHTML = '<p class="hint">Marque los accesos autorizados para este rol. Administrar su asignación no concede esos accesos a su propia cuenta.</p>' + permissionGroups(record.permisos, true);
  } else if (kind === 'delete') {
    const n = record.usuarios || 0;
    $('#editor-fields').innerHTML = `<p class="hint danger-hint">El rol se elimina de forma definitiva${n ? ` y se quita a ${n} ${n === 1 ? 'usuario' : 'usuarios'}, que perderán esos permisos` : ''}. No se puede deshacer; si solo quiere suspenderlo, use “Desactivar rol”. El cambio queda en el historial.</p>`;
  } else if (kind === 'status') {
    $('#editor-fields').textContent = record.estado === 'ACTIVO'
      ? 'Al desactivar el rol, deja de conceder accesos a todos sus usuarios. Se conservan las asignaciones y el historial. Confirme el cambio indicando el motivo.'
      : 'Al activar el rol, sus usuarios recuperan los permisos configurados. Confirme el cambio indicando el motivo.';
  } else {
    $('#editor-fields').innerHTML = '<p class="hint">Los permisos efectivos son la unión de los roles seleccionados. Sin roles, el usuario queda sin accesos.</p>' + state.catalog.roles.map(r => {
      const checked = record.roles.includes(r.id_rol);
      const grantable = r.estado === 'ACTIVO' && r.permisos.every(id => canDelegate(state.catalog.permisos.find(p => p.id_permiso === id)?.nombre_permiso));
      return `<label class="check-row"><input type="checkbox" name="assigned-role" value="${r.id_rol}" ${checked ? 'checked' : ''} ${!checked && !grantable ? 'disabled' : ''}><span>${esc(r.nombre_rol)} <small class="muted">${r.permisos.length} permisos${!checked && !grantable ? ' · Requiere otro administrador autorizado' : ''}</small></span></label>`;
    }).join('');
  }
  $('#save-edit').textContent = kind === 'delete' ? 'Eliminar definitivamente' : 'Guardar cambios';
  $('#save-edit').classList.toggle('danger', kind === 'delete');
  $('#editor').showModal();
}
async function save(event) {
  event.preventDefault(); if (state.busy) return;
  const {kind, record} = state.edit;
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
  state.busy = true; $('#save-edit').disabled = true; $('#cancel-edit').disabled = true; $('#save-edit').textContent = 'Guardando…';
  try {
    const result = await api(path, method, data);
    $('#editor').close();
    if (kind === 'delete') state.selected = null; else if (result.id_rol) state.selected = result.id_rol;
    notice(kind === 'delete' ? `Rol ${record.nombre_rol} eliminado. Quedó registrado en el historial.` : 'Cambios guardados en Oracle y registrados en el historial.');
    await reload(); if (state.view === 'users') await loadUsers();
  } catch (error) { $('#editor-error').textContent = error.message; $('#editor-error').hidden = false; }
  finally { state.busy = false; $('#save-edit').disabled = false; $('#cancel-edit').disabled = false; $('#save-edit').textContent = kind === 'delete' ? 'Eliminar definitivamente' : 'Guardar cambios'; }
}
function pager(name, result) {
  const size = result.size || 30;
  const pages = Math.max(1, Math.ceil(result.total / size));
  $(`#${name}-prev`).disabled = result.page <= 1;
  $(`#${name}-next`).disabled = result.page >= pages;
  $(`#${name}-page`).textContent = `Página ${result.page} de ${pages} · ${result.total} ${name === 'users' ? 'usuarios' : 'cambios'}`;
}
async function loadUsers() {
  try {
    const role = $('#user-role-filter').value;
    const result = await api(`usuarios?page=${state.usersPage}&q=${encodeURIComponent($('#user-search').value)}${role ? '&rol=' + role : ''}`);
    state.users = result.items;
    $('#users-body').innerHTML = result.items.map(u => `<tr><td>${esc(u.nombre_completo)}<small>${esc(u.nombre_usuario)}</small></td><td><span class="pill">${esc(u.estado)}</span></td><td>${u.roles.map(id => '<span class="pill">' + esc(state.catalog.roles.find(r => r.id_rol === id)?.nombre_rol || id) + '</span>').join('') || 'Sin roles'}</td><td><button data-user="${u.id_usuario}" ${u.estado !== 'ACTIVO' ? 'disabled title="La cuenta está inactiva"' : ''}>Cambiar roles</button></td></tr>`).join('');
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
function nombreRol(id) { return state.catalog?.roles.find(r => r.id_rol === id)?.nombre_rol || `rol ${id}`; }
function frase(h) {
  const nuevo = leerJson(h.valor_nuevo) || {};
  const antes = leerJson(h.valor_anterior) || {};
  const datos = nuevo && typeof nuevo === 'object' && 'datos' in nuevo ? nuevo.datos : nuevo;
  const previo = antes && typeof antes === 'object' && 'datos' in antes ? antes.datos : antes;
  const motivo = nuevo && typeof nuevo === 'object' ? nuevo.motivo : '';
  const quien = h.nombre_usuario || 'El sistema';
  const accion = String(h.campo_modificado || '');
  let texto;
  if (h.tabla_afectada === 'USUARIOS_ROLES') {
    const persona = datos?.nombre_completo || datos?.nombre_usuario || 'un usuario';
    const ahora = new Set(datos?.roles || []);
    const tenia = new Set(previo?.roles || []);
    const agregados = [...ahora].filter(x => !tenia.has(x)).map(nombreRol);
    const quitados = [...tenia].filter(x => !ahora.has(x)).map(nombreRol);
    const partes = [];
    if (agregados.length) partes.push(`le dio ${agregados.length === 1 ? 'el rol' : 'los roles'} ${agregados.join(', ')}`);
    if (quitados.length) partes.push(`le quitó ${quitados.length === 1 ? 'el rol' : 'los roles'} ${quitados.join(', ')}`);
    texto = partes.length ? `${partes.join(' y ')} a ${persona}` : `revisó los roles de ${persona} (sin cambios)`;
  } else {
    const rol = datos?.nombre_rol || previo?.nombre_rol || 'un rol';
    const verbos = {CREAR: `creó el rol ${rol}`, MODIFICAR: `cambió el nombre o la descripción del rol ${rol}`,
      ACTIVAR: `activó el rol ${rol}`, DESACTIVAR: `desactivó el rol ${rol}`, CAMBIAR_PERMISOS: `cambió los permisos del rol ${rol}`,
      PERMISOS: `cambió los permisos del rol ${rol}`, ELIMINAR: `eliminó el rol ${rol}`,
      ESTADO: datos?.estado === 'INACTIVO' ? `desactivó el rol ${rol}` : `activó el rol ${rol}`};
    texto = verbos[accion] || (accion.startsWith('MIGRACION') ? `actualizó los permisos del rol ${rol}` : `${accionLegible(accion).toLowerCase()} el rol ${rol}`);
    if (Array.isArray(datos?.permisos) && Array.isArray(previo?.permisos) && /PERMISO|MIGRACION/.test(accion)) {
      const mas = datos.permisos.filter(x => !previo.permisos.includes(x)).length;
      const menos = previo.permisos.filter(x => !datos.permisos.includes(x)).length;
      if (mas || menos) texto += ` (${[mas ? `+${mas}` : '', menos ? `−${menos}` : ''].filter(Boolean).join(' / ')} permisos)`;
    }
  }
  return {quien, texto, motivo};
}
async function loadHistory() {
  try {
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
function pretty(text) { try { return JSON.stringify(JSON.parse(text), null, 2); } catch { return text; } }
async function switchView(view) {
  state.view = view;
  $('#notice').hidden = true;
  for (const name of ['roles','users','history']) $(`#${name}-view`).hidden = name !== view;
  document.querySelectorAll('[data-view]').forEach(el => el.classList.toggle('active', el.dataset.view === view));
  const content = {roles:['Roles y permisos','Organice responsabilidades y controle las acciones disponibles para cada rol.'], users:['Asignación de roles','Asigne responsabilidades a los usuarios activos de la Fundación.'], history:['Historial de cambios','Revise quién modificó los accesos, cuándo y por qué.']};
  $('#page-title').textContent = content[view][0]; $('#page-description').textContent = content[view][1];
  if (view === 'users') await loadUsers(); if (view === 'history') await loadHistory();
}
$('#roles-list').addEventListener('click', event => { const button=event.target.closest('[data-role]'); if(button){state.selected=Number(button.dataset.role);renderRoles();} });
$('#users-body').addEventListener('click', event => {const button=event.target.closest('[data-user]');if(button)openEditor('assign',state.users.find(u=>u.id_usuario===Number(button.dataset.user)));});
document.querySelectorAll('[data-view]').forEach(button=>button.addEventListener('click',()=>switchView(button.dataset.view)));
$('#new-role').addEventListener('click',()=>openEditor('new'));
$('#role-search').addEventListener('input',()=>{if(state.catalog)renderRoles();});
$('#reload').addEventListener('click',async()=>{await reload();if(state.catalog?.roles)notice('Lista de roles actualizada.');});
$('#logout').addEventListener('click',async()=>{try{await api('logout','POST',{});window.location.assign('/login');}catch(error){notice(error.message,true);}});
$('#cancel-edit').addEventListener('click',()=>$('#editor').close());
$('#close-viewer').addEventListener('click',()=>$('#viewer').close());
$('#editor').addEventListener('cancel',event=>{if(state.busy)event.preventDefault();});
$('#editor-form').addEventListener('submit',save);
$('#search-users').addEventListener('submit',event=>{event.preventDefault();state.usersPage=1;loadUsers();});
let esperaBusqueda;
$('#user-search').addEventListener('input',()=>{clearTimeout(esperaBusqueda);esperaBusqueda=setTimeout(()=>{state.usersPage=1;loadUsers();},300);});
$('#user-role-filter').addEventListener('change',()=>{state.usersPage=1;loadUsers();});
for(const name of ['users','history'])for(const [direction,delta]of [['prev',-1],['next',1]])$(`#${name}-${direction}`).addEventListener('click',()=>{state[name+'Page']+=delta;name==='users'?loadUsers():loadHistory();});
reload();
