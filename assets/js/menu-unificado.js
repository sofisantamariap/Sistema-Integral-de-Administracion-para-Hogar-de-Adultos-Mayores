(() => {
  'use strict';
  const BASE = '/paginas/';
  const PERSONAL = '/paginas/gestion-personal.html';
  const ROLE_PAGE = location.pathname.startsWith('/roles/');
  const entries = [
{name:'Adultos mayores',icon:'♙',children:[['Registrar residente','adultos-mayores/index.html'],['Listado y expedientes','adultos-mayores/listado.html']]},
    {name:'Gestión del personal',icon:'♧',children:[['Asistencia','personal:asistencia'],['Permisos laborales','personal:permisos'],['Vacaciones','personal:vacaciones'],['Horarios','personal:horarios']]},
    {name:'Horas extra',icon:'◷',children:[['Registro y consulta','horas-extra-registro.html'],['Aprobación','horas-extra.html'],['Historial y reportes','horas-extra-registro.html#historial']]},
    {name:'Administración',icon:'⚙',children:[['Gestión de usuarios','gestion-usuarios.html'],['Roles y permisos','/roles/'],['Asignación de roles','role:users'],['Historial de cambios','role:history']]}
  ];
  const personalOwn=['asistencia.propia.marcar','permisos.propios.solicitar','vacaciones.propias.solicitar','ausencias.propias.consultar'];
  function init() {
    if (ROLE_PAGE || !location.pathname.startsWith('/paginas/')) return;
    const old=document.querySelector('aside.sidebar, aside.fm-sidebar, body > aside, .vista-dashboard > aside');
    if(!old) return;
    const oldRoleButtons=ROLE_PAGE?Object.fromEntries([...old.querySelectorAll('button[data-view]')].map(b=>[b.dataset.view,b])):{};
    const sidebar=document.createElement('aside');
    sidebar.className='fm-sidebar sidebar';
    sidebar.innerHTML=`<div class="fm-brand"><div class="fm-logo">FM</div><div><div class="fm-eyebrow">SISTEMA INTEGRAL</div><strong>Fundación María</strong></div></div><nav class="fm-nav menu-navegacion" aria-label="Menú principal"></nav><div class="fm-bottom"><div class="fm-account"><div class="fm-avatar avatar-sesion">FM</div><div class="fm-user-info"><strong class="nombre-sesion">Usuario autenticado</strong><span class="rol-sesion">Cargando rol…</span></div></div><a class="fm-logout" href="/logout">⇥ Cerrar sesión</a></div>`;
    const nav=sidebar.querySelector('nav');
    const full=href=>href.startsWith('/')?href:BASE+href;
    function link(label,href,icon='',child=false) {
      const a=document.createElement('a'); a.href=full(href); a.className='fm-link'+(child?' fm-sub':'');
      const sym=document.createElement('span'); sym.className=icon?'fm-icon':'fm-dot';sym.textContent=icon||'•';sym.setAttribute('aria-hidden','true');
      const text=document.createElement('span');text.textContent=label;a.append(sym,text);
      if(new URL(a.href).pathname===location.pathname && (!new URL(a.href).hash||new URL(a.href).hash===location.hash)) a.classList.add('fm-active');
      return a;
    }
    nav.append(link('Panel principal','dashboard.html','▦'));
    for(const group of entries) {
      const details=document.createElement('details');details.className='fm-group';
      const summary=document.createElement('summary');summary.innerHTML=`<span class="fm-icon">${group.icon}</span><span>${group.name}</span><span class="fm-arrow">⌄</span>`;
      const list=document.createElement('div');list.className='fm-sublist';
      for(const [label,target] of group.children) {
        let item;
        if(target.startsWith('personal:')) {
          item=link(label,PERSONAL+'?accion='+target.slice(9)+'#'+target.slice(9),'',true);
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
    for(const [label,target,icon] of [['Reportes y estadísticas','reportes-estadisticas.html','▥'],['Donaciones','control-donaciones.html','♡'],['Página institucional','contenido-institucional.html','◎']])nav.append(link(label,target,icon));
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
    fetch('/api/sesion',{headers:{Accept:'application/json'}}).then(r=>r.ok?r.json():null).then(s=>{
      if(!s||!s.ok)return;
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
          let tab='';
          if(p==='asistencia')tab=attendance?'asistencia':(owns?'mi-personal':'');
          if(p==='permisos'||p==='vacaciones')tab=manages?'solicitudes':(owns?'mi-personal':'');
          if(p==='horarios')tab=team&&perms.has('personal.horarios')?'equipo':'';
          if(!tab) a.hidden=true;
          else {a.href=PERSONAL+'?accion='+p+'#'+tab;if(location.pathname===PERSONAL && new URLSearchParams(location.search).get('accion')===p)a.classList.add('fm-active');}
        }
        if(a.dataset.roleView) {
          const p=a.dataset.roleView==='users'?'usuarios.roles':'auditoria.consultar';
          a.hidden=!perms.has(p);
        }
      }
      for(const g of nav.querySelectorAll('.fm-group')) {
        g.hidden=![...g.querySelectorAll('a,button[data-view]')].some(a=>!a.hidden);
      }
    }).catch(()=>{});
  }
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
