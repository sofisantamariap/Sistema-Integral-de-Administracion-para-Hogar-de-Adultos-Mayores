(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  let csrf='', permisos=new Set(), editando=null, registros=[], pagina=1;
  const form=$('form-donacion');
  const moneda=n=>new Intl.NumberFormat('es-CR',{style:'currency',currency:'CRC'}).format(n);
  const hoy=new Intl.DateTimeFormat('en-CA',{timeZone:'America/Costa_Rica',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
  const aviso=mensaje=>{ $('aviso').textContent=mensaje; $('aviso').hidden=!mensaje; };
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
    editando=null;form.reset();tipos();form.elements.fecha.value=hoy;
    $('titulo-registro').textContent='Registrar donación';$('cancelar-d').hidden=true;
    $('tarjeta-registro').hidden=!permisos.has('donaciones.crear');
  }
  function boton(texto,fn){const b=document.createElement('button');b.type='button';b.textContent=texto;b.onclick=()=>Promise.resolve().then(fn).catch(e=>aviso(e.message));return b;}
  function pintar(){
    const tbody=$('donaciones');tbody.replaceChildren();
    const cantidad=Math.max(1,Math.ceil(registros.length/10));pagina=Math.min(pagina,cantidad);
    for(const item of registros.slice((pagina-1)*10,pagina*10)){
      const tr=document.createElement('tr');
      for(const value of [item.donante,item.tipo==='MATERIAL'?'Material':'Monetaria',item.tipo==='MATERIAL'?item.descripcion:moneda(item.monto),item.fecha.slice(0,10),item.metodo]){const td=document.createElement('td');td.textContent=value;tr.append(td);}
      const td=document.createElement('td');td.append(item.estado,document.createElement('br'));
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
          form.elements.fecha.value=item.fecha.slice(0,10);$('titulo-registro').textContent='Editar donación';$('cancelar-d').hidden=false;
          $('tarjeta-registro').scrollIntoView({behavior:'smooth'});
        }));
        if(permisos.has('donaciones.desactivar'))td.append(boton('Anular',async()=>{
          const motivo=prompt('Motivo de la anulación (mínimo 5 caracteres):');if(motivo===null)return;
          await api('/'+item.id_donacion+'/anular','POST',{motivo});await cargar();aviso('Donación anulada. Se conserva su historial.');
        }));
      }
      tr.append(td);tbody.append(tr);
    }
    if(!registros.length){const td=document.createElement('td');td.colSpan=6;td.textContent='No hay donaciones con estos filtros.';const tr=document.createElement('tr');tr.append(td);tbody.append(tr);}
    $('conteo').textContent=`${registros.length} registro(s) · Página ${pagina} de ${cantidad}`;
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
    try{const data=Object.fromEntries(new FormData(form));await api(editando?'/'+editando:'',editando?'PUT':'POST',data);limpiar();await cargar();aviso('Donación guardada correctamente.');}
    catch(e){aviso(e.message);}finally{$('guardar-d').disabled=false;}
  };
  form.elements.tipo.onchange=tipos;
  $('cancelar-d').onclick=limpiar;
  $('filtros').onsubmit=e=>{e.preventDefault();pagina=1;cargar().catch(e=>aviso(e.message));};
  $('anterior').onclick=()=>{pagina--;pintar();};$('siguiente').onclick=()=>{pagina++;pintar();};
  $('cerrar-detalle').onclick=()=>$('detalle-d').close();
  $('nuevo-d').onclick=()=>{limpiar();$('tarjeta-registro').scrollIntoView({behavior:'smooth'});form.elements.donante.focus();};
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
