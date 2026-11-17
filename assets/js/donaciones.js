(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  let csrf='', permisos=new Set(), editando=null, registros=[], pagina=1;
  const form=$('form-donacion');
  const moneda=n=>new Intl.NumberFormat('es-CR',{style:'currency',currency:'CRC'}).format(n);
  const hoy=new Intl.DateTimeFormat('en-CA',{timeZone:'America/Costa_Rica',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
  const aviso=mensaje=>{
    const caja=$('dialogo-registro')?.open?$('error-registro'):$('aviso');
    caja.textContent=mensaje;caja.hidden=!mensaje;
  };
  async function api(ruta='',method='GET',data){
    const response=await fetch('/api/donaciones'+ruta,{method,headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:data===undefined?undefined:JSON.stringify(data)});
    if(!response.headers.get('content-type')?.includes('application/json')) throw Error('No se pudo consultar el módulo. Revise su sesión.');
    const json=await response.json(); if(!response.ok) throw Error(json.error||'No se pudo completar la operación.'); return json;
  }
  function tipos(){
    const material=form.elements.tipo.value==='MATERIAL';
    $('campo-monto').hidden=material;form.elements.monto.required=!material;
    form.elements.descripcion.required=material;
    $('metodo-d').replaceChildren(...(material?['Entrega física']:['Transferencia','Efectivo','SINPE Móvil','MercadoPago']).map(t=>new Option(t,t)));
  }
  function limpiar(){
    $('error-registro').hidden=true;
    editando=null;form.reset();tipos();form.elements.fecha.value=hoy;
    $('titulo-registro').textContent='Registrar donación';
  }
  function boton(texto,fn,clase='btn-tabla'){const b=document.createElement('button');b.type='button';b.className=clase;b.textContent=texto;b.onclick=()=>Promise.resolve().then(fn).catch(e=>aviso(e.message));return b;}
  const fechaCorta=f=>f?f.slice(0,10).split('-').reverse().join('/'):'—';
  function insignia(texto,clase){const s=document.createElement('span');s.className='badge '+clase;s.textContent=texto;return s;}
  const abrirRegistro=()=>{$('dialogo-registro').showModal();form.elements.donante.focus();};
  const cerrarRegistro=()=>{$('dialogo-registro').close();limpiar();};
  function pintar(){
    const tbody=$('donaciones');tbody.replaceChildren();
    const cantidad=Math.max(1,Math.ceil(registros.length/10));pagina=Math.min(pagina,cantidad);
    for(const item of registros.slice((pagina-1)*10,pagina*10)){
      const tr=document.createElement('tr');
      const material=item.tipo==='MATERIAL';
      const donante=document.createElement('td');donante.className='celda-donante';
      const nombre=document.createElement('strong');nombre.textContent=item.donante;donante.append(nombre);
      const tipo=document.createElement('td');tipo.append(insignia(material?'Material':'Monetaria',material?'material':'monetaria'));
      const detalle=document.createElement('td');detalle.textContent=material?(item.descripcion||'—'):moneda(item.monto);if(material)detalle.className='celda-detalle';
      const fecha=document.createElement('td');fecha.textContent=fechaCorta(item.fecha);
      const metodo=document.createElement('td');metodo.textContent=item.metodo||'—';
      const estado=document.createElement('td');estado.append(insignia(item.estado==='ACTIVA'?'Activa':'Anulada',item.estado==='ACTIVA'?'activa':'anulada'));
      tr.append(donante,tipo,detalle,fecha,metodo,estado);
      const td=document.createElement('td');td.className='acciones-celda';
      td.append(boton('Detalle',async()=>{
        const history=await api('/'+item.id_donacion+'/historial');
        $('texto-detalle').textContent=[item.donante,item.descripcion||'Sin descripción',item.fecha.slice(0,10),item.estado,'','Historial:',...history.items.map(h=>`${h.fecha} · ${h.accion} · Usuario ${h.id_usuario}\n${h.detalle}`)].join('\n');
        $('detalle-d').showModal();
      }));
      if(item.estado==='ACTIVA'){
        if(permisos.has('donaciones.modificar'))td.append(boton('Editar',()=>{
          limpiar();editando=item.id_donacion;$('tarjeta-registro').hidden=false;
          form.elements.tipo.value=item.tipo;tipos();
          for(const key of ['donante','descripcion','monto','metodo'])form.elements[key].value=item[key]??'';
          form.elements.fecha.value=item.fecha.slice(0,10);$('titulo-registro').textContent='Editar donación';
          abrirRegistro();
        }));
        if(permisos.has('donaciones.desactivar'))td.append(boton('Anular',async()=>{
          const motivo=await fmPedirMotivo(`¿Anular la donación de ${item.donante||'este donante'}? Se conserva en el historial.`,{titulo:'Anular donación',etiqueta:'Motivo de la anulación',aceptar:'Sí, anular'});if(motivo===null)return;
          await api('/'+item.id_donacion+'/anular','POST',{motivo});await cargar();aviso('Donación anulada. Se conserva su historial.');
        },'btn-tabla peligro'));
      }
      tr.append(td);tbody.append(tr);
    }
    if(!registros.length){const td=document.createElement('td');td.colSpan=7;td.textContent='No hay donaciones con estos filtros.';const tr=document.createElement('tr');tr.append(td);tbody.append(tr);}
    $('conteo').textContent=`${registros.length} ${registros.length===1?'donación':'donaciones'} · Página ${pagina} de ${cantidad}`;
    $('anterior').disabled=pagina<=1;$('siguiente').disabled=pagina>=cantidad;
  }
  async function cargar(){
    const filtros=new URLSearchParams(new FormData($('filtros')));
    const [lista,mes]=await Promise.all([api('?'+filtros),api('?desde='+hoy.slice(0,7)+'-01&hasta='+hoy+'&estado=ACTIVA')]);
    registros=lista.items;pintar();const monetarias=mes.items.filter(i=>i.tipo==='MONETARIA');
    const total=monetarias.reduce((n,i)=>n+Number(i.monto),0);
    $('total').textContent=moneda(total);$('cantidad').textContent=mes.items.length;$('promedio').textContent=moneda(monetarias.length?total/monetarias.length:0);
  }
  form.onsubmit=async event=>{
    event.preventDefault();$('guardar-d').disabled=true;
    try{const data=Object.fromEntries(new FormData(form));await api(editando?'/'+editando:'',editando?'PUT':'POST',data);cerrarRegistro();await cargar();aviso('Donación guardada correctamente.');}
    catch(e){aviso(e.message);}finally{$('guardar-d').disabled=false;}
  };
  form.elements.tipo.onchange=tipos;
  $('cancelar-d').onclick=cerrarRegistro;$('cerrar-registro').onclick=cerrarRegistro;
  $('filtros').onsubmit=e=>{e.preventDefault();pagina=1;cargar().catch(e=>aviso(e.message));};
  $('anterior').onclick=()=>{pagina--;pintar();};$('siguiente').onclick=()=>{pagina++;pintar();};
  $('cerrar-detalle').onclick=()=>$('detalle-d').close();
  $('nuevo-d').onclick=()=>{limpiar();abrirRegistro();};
  async function iniciar(){
    form.elements.fecha.max=hoy;
    form.querySelectorAll('input,select,textarea,button').forEach(c=>c.disabled=true);
    try{const sesion=await api('/sesion');csrf=sesion.csrf;permisos=new Set(sesion.permisos);
      form.querySelectorAll('input,select,textarea,button').forEach(c=>c.disabled=false);
      $('nuevo-d').hidden=!permisos.has('donaciones.crear');limpiar();await cargar();
    }catch(e){aviso(e.message);}
  }
  iniciar();
})();
