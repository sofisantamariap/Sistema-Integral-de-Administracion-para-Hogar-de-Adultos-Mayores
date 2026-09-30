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
  $('#role-count').textContent = '(' + state.catalog.roles.length + ')';
  $('#roles-list').innerHTML = roles.map(r => `<button class="role-item ${r.id_rol === state.selected ? 'selected' : ''}" data-role="${r.id_rol}" aria-pressed="${r.id_rol === state.selected}"><strong>${esc(r.nombre_rol)}</strong><small>${r.permisos.length} permisos asignados</small></button>`).join('') || '<p class="empty">No hay roles que coincidan.</p>';
  const role = state.catalog.roles.find(r => r.id_rol === state.selected);
  if (!role) { $('#role-details').innerHTML = '<p>No hay roles. Cree el primero para comenzar.</p>'; return; }
  $('#role-details').innerHTML = `<div class="details-head"><div><h2>${esc(role.nombre_rol)}</h2><p>${esc(role.descripcion || 'Sin descripción')}</p></div>${can('roles.modificar') ? '<button id="edit-role">Editar datos</button>' : ''}</div><h3>Permisos del rol</h3><p class="hint">Los permisos no asignados se deniegan. Los marcados como sensibles requieren autorización expresa.</p>${permissionGroups(role.permisos, false)}${can('roles.permisos') ? '<div class="actions"><button id="edit-permissions" class="primary">Modificar permisos</button></div>' : ''}`;
  $('#edit-role')?.addEventListener('click', () => openEditor('role', role));
  const status = document.createElement('p');
  status.textContent = 'Estado: ' + role.estado + (role.estado === 'INACTIVO' ? ' · Este rol no concede accesos.' : '');
  $('#role-details').prepend(status);
  if (can('roles.estado')) {
    const toggle = document.createElement('button');
    toggle.textContent = role.estado === 'ACTIVO' ? 'Desactivar rol' : 'Activar rol';
    toggle.addEventListener('click', () => openEditor('status', role));
    status.append(' ', toggle);
  }
  $('#edit-permissions')?.addEventListener('click', () => openEditor('permissions', role));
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
  const titles = {new:'Crear rol', role:'Modificar rol', permissions:'Modificar permisos', assign:'Asignar roles', status:'Cambiar estado del rol'};
  $('#editor-title').textContent = titles[kind] + (record ? ' · ' + (record.nombre_rol || record.nombre_completo) : '');
  if (kind === 'new' || kind === 'role') {
    $('#editor-fields').innerHTML = `<label>Nombre del rol<input id="role-name" required minlength="2" maxlength="100" value="${esc(record?.nombre_rol || '')}"></label><label>Descripción<textarea id="role-description" maxlength="500" rows="3">${esc(record?.descripcion || '')}</textarea></label>${kind === 'new' ? '<p class="hint">El nuevo rol empieza sin permisos. Luego podrá asignarlos desde “Modificar permisos”.</p>' : ''}`;
  } else if (kind === 'permissions') {
    $('#editor-fields').innerHTML = '<p class="hint">Marque los accesos autorizados para este rol. Administrar su asignación no concede esos accesos a su propia cuenta.</p>' + permissionGroups(record.permisos, true);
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
    $('#editor').close(); if (result.id_rol) state.selected = result.id_rol;
    notice('Cambios guardados en Oracle y registrados en el historial.');
    await reload(); if (state.view === 'users') await loadUsers();
  } catch (error) { $('#editor-error').textContent = error.message; $('#editor-error').hidden = false; }
  finally { state.busy = false; $('#save-edit').disabled = false; $('#cancel-edit').disabled = false; $('#save-edit').textContent = 'Guardar cambios'; }
}
function pager(name, result) {
  $(`#${name}-prev`).disabled = result.page <= 1;
  $(`#${name}-next`).disabled = result.page * 30 >= result.total;
  $(`#${name}-page`).textContent = `Página ${result.page} · ${result.total} registros`;
}
async function loadUsers() {
  try {
    const result = await api(`usuarios?page=${state.usersPage}&q=${encodeURIComponent($('#user-search').value)}`);
    state.users = result.items;
    $('#users-body').innerHTML = result.items.map(u => `<tr><td>${esc(u.nombre_completo)}<small>${esc(u.nombre_usuario)}</small></td><td><span class="pill">${esc(u.estado)}</span></td><td>${u.roles.map(id => '<span class="pill">' + esc(state.catalog.roles.find(r => r.id_rol === id)?.nombre_rol || id) + '</span>').join('') || 'Sin roles'}</td><td><button data-user="${u.id_usuario}" ${u.estado !== 'ACTIVO' ? 'disabled' : ''}>Asignar roles</button></td></tr>`).join('');
    $('#users-empty').hidden = result.items.length !== 0; pager('users', result);
  } catch(error) { notice(error.message, true); }
}
async function loadHistory() {
  try {
    const result = await api('historial?page=' + state.historyPage);
    $('#history-body').innerHTML = result.items.map(h => `<tr><td>${esc(new Date(h.fecha_modificacion).toLocaleString('es-CR'))}</td><td>${esc(h.nombre_usuario || 'Inicialización')}</td><td>${esc(h.campo_modificado)}</td><td>${esc(h.tabla_afectada)} #${h.id_registro}<details><summary>Ver antes, después y motivo</summary><h3>Antes</h3><pre>${esc(pretty(h.valor_anterior))}</pre><h3>Después</h3><pre>${esc(pretty(h.valor_nuevo))}</pre></details></td></tr>`).join('');
    $('#history-empty').hidden = result.items.length !== 0; pager('history', result);
  } catch(error) { notice(error.message, true); }
}
function pretty(text) { try { return JSON.stringify(JSON.parse(text), null, 2); } catch { return text; } }
async function switchView(view) {
  state.view = view;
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
$('#reload').addEventListener('click',reload);
$('#logout').addEventListener('click',async()=>{try{await api('logout','POST',{});window.location.assign('/login');}catch(error){notice(error.message,true);}});
$('#cancel-edit').addEventListener('click',()=>$('#editor').close());
$('#editor').addEventListener('cancel',event=>{if(state.busy)event.preventDefault();});
$('#editor-form').addEventListener('submit',save);
$('#search-users').addEventListener('submit',event=>{event.preventDefault();state.usersPage=1;loadUsers();});
for(const name of ['users','history'])for(const [direction,delta]of [['prev',-1],['next',1]])$(`#${name}-${direction}`).addEventListener('click',()=>{state[name+'Page']+=delta;name==='users'?loadUsers():loadHistory();});
reload();
