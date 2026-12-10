(() => {
  'use strict';
  const BASE = '/paginas/';
  const PERSONAL = '/paginas/gestion-personal.html';
  const ROLE_PAGE = location.pathname.startsWith('/roles/');
  const ICONS={visitas:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3.5" y="5" width="17" height="15" rx="2.5"/><path d="M8 3v4M16 3v4M3.5 10h17"/><path d="M12 17.2s-2.8-1.6-2.8-3.4a1.5 1.5 0 0 1 2.8-.8 1.5 1.5 0 0 1 2.8.8c0 1.8-2.8 3.4-2.8 3.4z"/></svg>',inicio:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/></svg>',reloj:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/></svg>',residentes:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 20v-7.5L12 6l8 6.5V20"/><path d="M9.5 20v-5h5v5"/></svg>',personal:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="9" cy="8" r="3"/><path d="M3.5 19c.6-3 2.8-4.8 5.5-4.8s4.9 1.8 5.5 4.8"/><circle cx="17" cy="9" r="2.4"/><path d="M15.6 14.4c2.4-.3 4.3 1.2 4.9 4"/></svg>',horas:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 3.5h10M7 20.5h10"/><path d="M8 3.5c0 4 4 4.8 4 8.5s-4 4.5-4 8.5M16 3.5c0 4-4 4.8-4 8.5s4 4.5 4 8.5"/></svg>',admin:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.6 1.6 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.6 1.6 0 0 0-1.8-.3 1.6 1.6 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.6 1.6 0 0 0-1-1.5 1.6 1.6 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.6 1.6 0 0 0 .3-1.8 1.6 1.6 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.6 1.6 0 0 0 1.5-1 1.6 1.6 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.6 1.6 0 0 0 1.8.3H9a1.6 1.6 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.6 1.6 0 0 0 1 1.5 1.6 1.6 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.6 1.6 0 0 0-.3 1.8V9a1.6 1.6 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.6 1.6 0 0 0-1.5 1z"/></svg>',reportes:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 20h16"/><rect x="6" y="11" width="3" height="6" rx="1"/><rect x="11" y="7" width="3" height="10" rx="1"/><rect x="16" y="13" width="3" height="4" rx="1"/></svg>',donaciones:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z"/></svg>',web:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.3 2.4 3.5 5.3 3.5 8.5s-1.2 6.1-3.5 8.5c-2.3-2.4-3.5-5.3-3.5-8.5S9.7 5.9 12 3.5z"/></svg>',salir:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3"/><path d="M10 16l4-4-4-4M14 12H4"/></svg>'};
  const entries = [
{name:'Adultos mayores',icon:'residentes',children:[['Registrar residente','adultos-mayores/index.html'],['Listado y expedientes','adultos-mayores/listado.html']]},
    {name:'Gestión del personal',icon:'personal',children:[['Colaboradores','personal:equipo'],['Asistencia del equipo','personal:asistencia'],['Solicitudes del equipo','personal:solicitudes'],['Mis solicitudes','personal:mi-personal']]},
    {name:'Horas extra',icon:'horas',children:[['Mis horas extra','horas-extra-registro.html'],['Aprobar horas extra','horas-extra.html'],['Cálculo salarial','calculo-salarial.html']]},
    {name:'Administración',icon:'admin',children:[['Gestión de usuarios','gestion-usuarios.html'],['Roles y permisos','/roles/'],['Asignación de roles','role:users'],['Historial de cambios','role:history']]}
  ];
  const personalOwn=['asistencia.propia.marcar','permisos.propios.solicitar','vacaciones.propias.solicitar','ausencias.propias.consultar'];
  function init() {
    if (ROLE_PAGE || !location.pathname.startsWith('/paginas/')) return;
    const old=document.querySelector('aside.sidebar, aside.fm-sidebar, body > aside, .vista-dashboard > aside');
    if(!old) return;
    const oldRoleButtons=ROLE_PAGE?Object.fromEntries([...old.querySelectorAll('button[data-view]')].map(b=>[b.dataset.view,b])):{};
    const sidebar=document.createElement('aside');
    sidebar.className='fm-sidebar sidebar';
    sidebar.innerHTML=`<div class="fm-brand"><div class="fm-logo">FM</div><div><div class="fm-eyebrow">SISTEMA INTEGRAL</div><strong>Fundación María</strong></div></div><nav class="fm-nav menu-navegacion" aria-label="Menú principal"></nav><div class="fm-bottom"><div class="fm-account"><div class="fm-avatar avatar-sesion">FM</div><div class="fm-user-info"><strong class="nombre-sesion">Usuario autenticado</strong><span class="rol-sesion">Cargando rol…</span></div></div><a class="fm-logout" href="/logout">${ICONS.salir}<span>Cerrar sesión</span></a></div>`;
    const nav=sidebar.querySelector('nav');
    nav.classList.add('fm-espera');
    // En celular el menú empieza cerrado y se abre con este botón (en computadora no se muestra).
    const plegar=document.createElement('button');
    plegar.type='button';plegar.className='fm-menu-boton';plegar.setAttribute('aria-expanded','false');
    plegar.setAttribute('aria-label','Abrir menú');plegar.textContent='☰ Menú';
    plegar.addEventListener('click',()=>{const abierto=sidebar.classList.toggle('fm-abierto');plegar.setAttribute('aria-expanded',String(abierto));plegar.setAttribute('aria-label',abierto?'Cerrar menú':'Abrir menú');});
    sidebar.querySelector('.fm-brand').append(plegar);
    sidebar.classList.add('fm-plegable');
    const full=href=>href.startsWith('/')?href:BASE+href;
    function link(label,href,icon='',child=false) {
      const a=document.createElement('a'); a.href=full(href); a.className='fm-link'+(child?' fm-sub':'');
      const sym=document.createElement('span'); sym.className=icon?'fm-icon':'fm-dot';if(ICONS[icon])sym.innerHTML=ICONS[icon];else sym.textContent=icon||'•';sym.setAttribute('aria-hidden','true');
      const text=document.createElement('span');text.textContent=label;a.append(sym,text);
      if(new URL(a.href).pathname===location.pathname && (!new URL(a.href).hash||new URL(a.href).hash===location.hash)) a.classList.add('fm-active');
      return a;
    }
    nav.append(link('Panel principal','dashboard.html','inicio'));
    nav.append(link('Mi asistencia','mi-asistencia.html','reloj'));
    nav.append(link('Visitas y donaciones','visitas-donaciones.html','visitas'));
    for(const group of entries) {
      const details=document.createElement('details');details.className='fm-group';
      const summary=document.createElement('summary');summary.innerHTML=`<span class="fm-icon">${ICONS[group.icon]||''}</span><span>${group.name}</span><span class="fm-arrow">⌄</span>`;
      const list=document.createElement('div');list.className='fm-sublist';
      for(const [label,target] of group.children) {
        let item;
        if(target.startsWith('personal:')) {
          // Cada opción abre una pestaña distinta de Gestión del personal (mismos nombres que las pestañas).
          item=link(label,PERSONAL+'#'+target.slice(9),'',true);
          item.classList.remove('fm-active');
          item.dataset.personal=target.slice(9);
        } else if(target.startsWith('role:')) {
          const view=target.slice(5);
          if(ROLE_PAGE && oldRoleButtons[view]) {
            item=oldRoleButtons[view];item.className='fm-link fm-sub nav';item.textContent='';
            const dot=document.createElement('span');dot.className='fm-dot';dot.textContent='•';
            const txt=document.createElement('span');txt.textContent=label;item.append(dot,txt);
            item.hidden=true; // roles.js enables this only when authorized
          } else {
            item=link(label,'/roles/#'+view,'',true);item.dataset.roleView=view;
          }
        } else item=link(label,target,'',true);
        list.append(item);
      }
      details.append(summary,list);nav.append(details);
      if(group.name==='Administración' && ROLE_PAGE)details.open=true;
      if([...list.querySelectorAll('a')].some(a=>new URL(a.href).pathname===location.pathname))details.open=true;
    }
    for(const [label,target,icon] of [['Reportes y estadísticas','reportes-estadisticas.html','reportes'],['Donaciones','control-donaciones.html','donaciones'],['Página institucional','contenido-institucional.html','web']])nav.append(link(label,target,icon));
    old.replaceWith(sidebar);
    // The role module needs its original data-view buttons to remain in the DOM.
    if(ROLE_PAGE && oldRoleButtons.roles) {
      const rolesLink=[...nav.querySelectorAll('a')].find(a=>new URL(a.href).pathname==='/roles/');
      if(rolesLink) { const button=oldRoleButtons.roles;button.className='fm-link fm-sub nav';button.innerHTML='<span class="fm-dot">•</span><span>Roles y permisos</span>';rolesLink.replaceWith(button); }
    }
    if(ROLE_PAGE) {
      const roleView=location.hash.slice(1);
      if(['users','history'].includes(roleView)) {
        setTimeout(()=>{const btn=nav.querySelector(`[data-view="${roleView}"]`);if(btn&&!btn.hidden)btn.click();},0);
      }
    }
    const menuToggle=document.getElementById('abrir-menu');
    if(menuToggle) menuToggle.addEventListener('click',()=>sidebar.classList.toggle('menu-visible'));
    function aplicar(s) {
      const perms=new Set(s.permisos||[]),pages=Array.isArray(s.paginas)?new Set(s.paginas):null;
      const name=s.nombre_completo||s.nombre_usuario||'Usuario';
      sidebar.querySelector('.nombre-sesion').textContent=name;
      sidebar.querySelector('.rol-sesion').textContent=s.rol||'Usuario';
      sidebar.querySelector('.fm-avatar').textContent=name.trim().split(/\s+/).slice(0,2).map(w=>w[0]).join('').toUpperCase();
      const owns=personalOwn.some(p=>perms.has(p));
      const manages=perms.has('permisos.gestionar')||perms.has('vacaciones.gestionar');
      const attendance=perms.has('asistencia.gestionar')||perms.has('reportes.asistencia');
      const team=perms.has('personal.consultar');
      for(const a of sidebar.querySelectorAll('a.fm-link')) {
        const url=new URL(a.href);
        if(pages && (url.pathname.startsWith('/paginas/')||url.pathname==='/roles/')) a.hidden=!pages.has(url.pathname);
        const p=a.dataset.personal;
        if(p) {
          const permitido={equipo:team,asistencia:attendance,solicitudes:manages||Boolean(s.es_administrador),'mi-personal':owns}[p];
          a.hidden=!permitido || (pages && !pages.has(PERSONAL));
        }
        if(a.dataset.roleView) {
          const p=a.dataset.roleView==='users'?'usuarios.roles':'auditoria.consultar';
          a.hidden=!perms.has(p);
        }
      }
      for(const g of nav.querySelectorAll('.fm-group')) {
        g.hidden=![...g.querySelectorAll('a,button[data-view]')].some(a=>!a.hidden);
      }
      marcarPestana();
    }
    // Resalta en el menú la pestaña de Gestión del personal que está abierta.
    function marcarPestana(tab) {
      if(location.pathname!==PERSONAL) return;
      tab=tab||location.hash.slice(1)||document.querySelector('#tabs-personal [aria-current="page"]')?.dataset.tab||'';
      for(const a of nav.querySelectorAll('a[data-personal]')) a.classList.toggle('fm-active',a.dataset.personal===tab);
    }
    window.addEventListener('hashchange',()=>marcarPestana());
    document.addEventListener('fm:pestana',e=>marcarPestana(e.detail));
    // El menú se muestra ya filtrado: primero con la sesión guardada de la página anterior
    // (así no aparecen y desaparecen opciones) y luego se confirma con el servidor.
    const listo=()=>{nav.classList.remove('fm-espera');const activa=nav.querySelector('.fm-active');if(activa&&nav.scrollHeight>nav.clientHeight)nav.scrollTop=Math.max(0,activa.getBoundingClientRect().bottom-nav.getBoundingClientRect().bottom+12);};
    sidebar.querySelector('.fm-logout').addEventListener('click',()=>{try{sessionStorage.removeItem('fm-sesion');}catch(e){}});
    try { const guardada=JSON.parse(sessionStorage.getItem('fm-sesion')||'null'); if(guardada&&guardada.ok){aplicar(guardada);listo();} } catch(e) {}
    setTimeout(listo,1500);
    (window.fmSesion = window.fmSesion || fetch('/api/sesion', { headers: { Accept: 'application/json' } }).then(r => (r.ok ? r.json() : null))).then(s=>{
      if(s&&s.ok){
        aplicar(s);
        // Solo lo necesario para dibujar el menú (sin el token de la sesión).
        const resumen={ok:true,nombre_completo:s.nombre_completo,nombre_usuario:s.nombre_usuario,rol:s.rol,permisos:s.permisos,paginas:s.paginas};
        try { sessionStorage.setItem('fm-sesion',JSON.stringify(resumen)); } catch(e) {}
      }
      listo();
    }).catch(listo);
  }
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();

// ---------------------------------------------------------------------------
// Ayudas comunes para todas las páginas
// ---------------------------------------------------------------------------
(() => {
  'use strict';
  if (window.fmConfirmar) return;

  // 1) Sesión vencida: en vez de errores raros, se avisa y se vuelve al inicio de sesión.
  const fetchOriginal = window.fetch.bind(window);
  let redirigiendo = false;
  function sesionVencida() {
    if (redirigiendo) return;
    redirigiendo = true;
    try { sessionStorage.removeItem('fm-sesion'); } catch (e) {}
    const aviso = document.createElement('div');
    aviso.className = 'fm-aviso-sesion';
    aviso.setAttribute('role', 'alert');
    aviso.textContent = 'Su sesión terminó por inactividad. Lo llevamos a iniciar sesión…';
    document.body.append(aviso);
    setTimeout(() => {
      location.href = '/login?next=' + encodeURIComponent(location.pathname + location.search + location.hash);
    }, 1800);
  }
  window.fetch = async (...args) => {
    const respuesta = await fetchOriginal(...args);
    try {
      const destino = new URL(respuesta.url, location.href);
      const esApi = /\/api\//.test(String(args[0] && args[0].url || args[0]));
      if ((esApi && respuesta.status === 401) || (respuesta.redirected && destino.pathname === '/login')) {
        sesionVencida();
      }
    } catch (e) {}
    return respuesta;
  };

  // 2) Confirmación clara antes de acciones que no se pueden deshacer.
  //    Uso: if (!(await fmConfirmar('¿Cancelar la visita?', { aceptar: 'Sí, cancelar' }))) return;
  //    Con motivo: const motivo = await fmPedirMotivo('¿Anular la donación?', { etiqueta: 'Motivo' });
  function ventanaConfirmar(mensaje, opciones, conCampo) {
    return new Promise(resolve => {
      const ventana = document.createElement('dialog');
      ventana.className = 'fm-confirmar';
      const titulo = document.createElement('h2');
      titulo.textContent = opciones.titulo || 'Confirmar';
      const texto = document.createElement('p');
      texto.textContent = mensaje;
      ventana.append(titulo, texto);
      let campo = null;
      let error = null;
      const minimo = opciones.minimo ?? 5;
      if (conCampo) {
        const etiqueta = document.createElement('label');
        etiqueta.className = 'fm-confirmar-campo';
        etiqueta.textContent = opciones.etiqueta || 'Motivo';
        campo = document.createElement('textarea');
        campo.rows = 3;
        campo.maxLength = opciones.maximo || 500;
        etiqueta.append(campo);
        error = document.createElement('p');
        error.className = 'fm-confirmar-error';
        error.setAttribute('role', 'alert');
        ventana.append(etiqueta, error);
        campo.addEventListener('input', () => { error.textContent = ''; });
      }
      const acciones = document.createElement('div');
      acciones.className = 'fm-confirmar-acciones';
      const no = document.createElement('button');
      no.type = 'button';
      no.className = 'fm-confirmar-no';
      no.textContent = opciones.cancelar || 'No, volver';
      const si = document.createElement('button');
      si.type = 'button';
      si.className = opciones.peligro === false ? 'fm-confirmar-si' : 'fm-confirmar-si peligro';
      si.textContent = opciones.aceptar || 'Sí, continuar';
      acciones.append(no, si);
      ventana.append(acciones);
      document.body.append(ventana);
      const cerrar = valor => {
        ventana.close();
        ventana.remove();
        resolve(valor);
      };
      no.addEventListener('click', () => cerrar(conCampo ? null : false));
      si.addEventListener('click', () => {
        if (!conCampo) return cerrar(true);
        const valor = campo.value.trim();
        if (valor.length < minimo) {
          error.textContent = `Escriba el motivo (mínimo ${minimo} caracteres).`;
          campo.focus();
          return;
        }
        cerrar(valor);
      });
      ventana.addEventListener('cancel', evento => { evento.preventDefault(); cerrar(conCampo ? null : false); });
      ventana.showModal();
      (campo || no).focus();
    });
  }
  window.fmConfirmar = (mensaje, opciones = {}) => ventanaConfirmar(mensaje, opciones, false);
  window.fmPedirMotivo = (mensaje, opciones = {}) => ventanaConfirmar(mensaje, opciones, true);
})();

// ---------------------------------------------------------------------------
// Campanita de notificaciones (arriba a la derecha, en todas las páginas)
// ---------------------------------------------------------------------------
(() => {
  'use strict';
  if (window.fmNotificaciones) return;
  window.fmNotificaciones = true;
  const DIAS_AVISO = 7;
  const CLAVE_VISTAS = 'fm-notificaciones-vistas';

  const leerJson = url => fetch(url, { headers: { Accept: 'application/json' } })
    .then(r => (r.ok ? r.json() : null)).catch(() => null);
  const fecha = valor => {
    const d = new Date(String(valor).slice(0, 10) + 'T12:00:00');
    return isNaN(d) ? '' : d.toLocaleDateString('es-CR', { day: 'numeric', month: 'short' });
  };
  const vistas = () => { try { return JSON.parse(localStorage.getItem(CLAVE_VISTAS) || '[]'); } catch (e) { return []; } };
  const guardarVistas = lista => { try { localStorage.setItem(CLAVE_VISTAS, JSON.stringify(lista.slice(-200))); } catch (e) {} };

  async function recolectar() {
    const items = [];
    // Solo se piden las notificaciones que la cuenta puede ver (evita errores 403 en la consola).
    const sesion = await (window.fmSesion = window.fmSesion || fetch('/api/sesion', { headers: { Accept: 'application/json' } }).then(r => (r.ok ? r.json() : null))).catch(() => null);
    const tiene = permiso => !sesion || (sesion.permisos || []).includes(permiso);
    const [cuenta, permisos, horas] = await Promise.all([
      leerJson('/api/usuarios/mi-solicitud'),
      tiene('ausencias.propias.consultar') ? leerJson('/api/personal/notificaciones') : null,
      tiene('horas.propias.consultar') ? leerJson('/api/horas-extra/notificaciones') : null
    ]);
    const s = cuenta && cuenta.solicitud;
    if (s) {
      const clave = `cuenta-${s.id_solicitud || s.rol}-${s.estado}`;
      const dias = s.fecha_resolucion ? (Date.now() - new Date(s.fecha_resolucion)) / 86400000 : 0;
      const sinPuesto = !s.rol || s.rol.toUpperCase() === 'POR ASIGNAR';
      if (s.estado === 'APROBADA' && dias <= DIAS_AVISO) {
        items.push({ clave, tipo: 'ok', titulo: `Administración le asignó el puesto ${s.rol}`,
          texto: 'Ya tiene las opciones de su puesto en el menú.' });
      } else if (s.estado === 'PENDIENTE') {
        items.push({ clave, tipo: 'info', titulo: sinPuesto ? 'Su cuenta está en revisión' : `Su solicitud para el puesto ${s.rol} está en revisión`,
          texto: 'Cuando Administración le asigne su puesto, verá aquí las opciones que le corresponden.' });
      } else if (s.estado === 'RECHAZADA' && dias <= DIAS_AVISO) {
        items.push({ clave, tipo: 'error', titulo: sinPuesto ? 'Su cuenta no fue aprobada' : `Su solicitud para el puesto ${s.rol} no fue aprobada`,
          texto: s.observacion ? `Motivo: ${s.observacion}` : 'Si cree que es un error, comuníquese con Administración.' });
      }
    }
    ((permisos && permisos.items) || []).forEach(p => {
      const aprobado = p.estado_aprobacion === 'APROBADO';
      const clase = p.clase_solicitud === 'VACACIONES' ? 'vacaciones' : 'permiso';
      items.push({ clave: `permiso-${p.id_permiso}`, tipo: aprobado ? 'ok' : 'error', marcarEn: ['/api/personal/notificaciones/leidas', p.id_permiso],
        titulo: `Su solicitud de ${clase} fue ${aprobado ? 'aprobada' : 'rechazada'}`,
        texto: `Del ${fecha(p.fecha_inicio)} al ${fecha(p.fecha_fin)}.`, enlace: '/paginas/gestion-personal.html#mi-personal' });
    });
    ((horas && horas.items) || []).forEach(h => {
      const aprobado = h.estado === 'APROBADO';
      items.push({ clave: `horas-${h.id}`, tipo: aprobado ? 'ok' : 'error', marcarEn: ['/api/horas-extra/notificaciones/leidas', h.id],
        titulo: `Sus horas extra del ${fecha(h.fecha)} fueron ${aprobado ? 'aprobadas' : 'rechazadas'}`,
        texto: h.observacion || `${h.horas} h registradas.`, enlace: '/paginas/horas-extra-registro.html' });
    });
    return items;
  }

  function crearBoton() {
    const barra = document.querySelector('.topbar-acciones, .acciones-topbar, .topbar');
    const envoltura = document.createElement('div');
    envoltura.className = 'fm-campana';
    if (!barra) envoltura.classList.add('flotante');
    envoltura.innerHTML = `
      <button type="button" class="fm-campana-boton" aria-label="Notificaciones" aria-expanded="false">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9a6 6 0 1 1 12 0c0 6 2.5 7.5 2.5 7.5h-17S6 15 6 9"/><path d="M10 20a2.2 2.2 0 0 0 4 0"/></svg>
        <span class="fm-campana-numero" hidden></span>
      </button>
      <div class="fm-campana-panel" hidden>
        <div class="fm-campana-cabecera"><strong>Notificaciones</strong><button type="button" class="fm-campana-leer">Marcar todas como leídas</button></div>
        <div class="fm-campana-lista"></div>
      </div>`;
    (barra || document.body).append(envoltura);
    return envoltura;
  }

  async function iniciar() {
    if (!document.querySelector('.fm-sidebar, .topbar')) return;
    const caja = crearBoton();
    const boton = caja.querySelector('.fm-campana-boton');
    const panel = caja.querySelector('.fm-campana-panel');
    const numero = caja.querySelector('.fm-campana-numero');
    const lista = caja.querySelector('.fm-campana-lista');
    let items = [];

    function pintar() {
      const leidas = new Set(vistas());
      // Una notificación leída desaparece de la lista.
      const nuevas = items.filter(i => !leidas.has(i.clave));
      caja.querySelector('.fm-campana-leer').hidden = !nuevas.length;
      numero.hidden = !nuevas.length;
      numero.textContent = nuevas.length > 9 ? '9+' : String(nuevas.length);
      lista.replaceChildren();
      if (!nuevas.length) {
        const vacio = document.createElement('p');
        vacio.className = 'fm-campana-vacio';
        vacio.textContent = 'No tiene notificaciones.';
        lista.append(vacio);
        return;
      }
      nuevas.forEach(i => {
        const fila = document.createElement(i.enlace ? 'a' : 'div');
        fila.className = `fm-campana-item ${i.tipo}`;
        if (i.enlace) fila.href = i.enlace;
        const t = document.createElement('strong'); t.textContent = i.titulo;
        const d = document.createElement('span'); d.textContent = i.texto || '';
        fila.append(t, d);
        const quitar = document.createElement('button');
        quitar.type = 'button'; quitar.className = 'fm-campana-quitar'; quitar.textContent = '✓';
        quitar.title = 'Marcar como leída'; quitar.setAttribute('aria-label', `Marcar como leída: ${i.titulo}`);
        quitar.addEventListener('click', evento => { evento.stopPropagation(); marcarLeidas([i]); });
        const caja2 = document.createElement('div'); caja2.className = 'fm-campana-fila';
        caja2.append(fila, quitar);
        lista.append(caja2);
      });
    }

    async function marcarLeidas(elegidas) {
      guardarVistas([...new Set([...vistas(), ...elegidas.map(i => i.clave)])]);
      pintar();
      const porRuta = {};
      elegidas.filter(i => i.marcarEn).forEach(i => { (porRuta[i.marcarEn[0]] = porRuta[i.marcarEn[0]] || []).push(i.marcarEn[1]); });
      let token = '';
      try { token = (await leerJson('/roles/api/sesion') || {}).csrf || ''; } catch (e) {}
      await Promise.all(Object.entries(porRuta).map(([ruta, ids]) => fetch(ruta, {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': token }, body: JSON.stringify({ ids })
      }).catch(() => {})));
    }

    boton.addEventListener('click', evento => {
      evento.stopPropagation();
      panel.hidden = !panel.hidden;
      boton.setAttribute('aria-expanded', String(!panel.hidden));
    });
    caja.querySelector('.fm-campana-leer').addEventListener('click', evento => { evento.stopPropagation(); marcarLeidas(items); });
    document.addEventListener('click', evento => {
      if (!caja.contains(evento.target)) { panel.hidden = true; boton.setAttribute('aria-expanded', 'false'); }
    });
    items = await recolectar();
    pintar();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', iniciar);
  else iniciar();
})();

// ---------------------------------------------------------------------------
// Menús "Más opciones" (<details class="fm-mas">): se cierran al tocar fuera,
// con Esc o al elegir una opción. Solo uno abierto a la vez.
// ---------------------------------------------------------------------------
(() => {
  'use strict';
  if (window.fmMenusOpciones) return;
  window.fmMenusOpciones = true;
  const cerrar = (excepto) => document.querySelectorAll('details.fm-mas[open]').forEach(d => { if (d !== excepto) d.open = false; });
  document.addEventListener('click', e => {
    const menu = e.target.closest('details.fm-mas');
    if (menu && e.target.closest('.fm-mas-menu > :is(button, a)')) { menu.open = false; return; }
    cerrar(menu);
  });
  document.addEventListener('keydown', e => { if (e.key === 'Escape') cerrar(null); });
})();
