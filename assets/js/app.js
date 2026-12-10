document.addEventListener('DOMContentLoaded', () => {
  const styleId = 'app-ui-styles';
  if (!document.getElementById(styleId)) {
    const style = document.createElement('style');
    style.id = styleId;
    style.textContent = `
      .modal-overlay { position: fixed; inset: 0; background: rgba(12, 24, 35, 0.68); display: none; align-items: center; justify-content: center; padding: 20px; z-index: 1200; }
      .modal-overlay.show { display: flex; }
      .modal-card { width: min(700px, 100%); background: #ffffff; border-radius: 20px; box-shadow: 0 24px 48px rgba(0, 0, 0, 0.2); padding: 24px; }
      .modal-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 16px; }
      .modal-head h3 { margin: 0; font-family: 'Work Sans', sans-serif; color: #2F4156; }
      .modal-close { border: none; background: transparent; font-size: 1.4rem; cursor: pointer; color: #567C8D; }
      .form-grid-modal { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
      .form-grid-modal label { display: flex; flex-direction: column; gap: 6px; font-size: 0.84rem; color: #567C8D; font-weight: 700; }
      .form-grid-modal input, .form-grid-modal select, .form-grid-modal textarea { width: 100%; border: 1px solid #C8D9E6; border-radius: 12px; padding: 10px 12px; font: inherit; color: #2F4156; background: #fbfdff; }
      .form-grid-modal .full { grid-column: 1 / -1; }
      .modal-actions { display: flex; justify-content: flex-end; gap: 12px; margin-top: 18px; }
      .btn-cancelar { background: transparent; color: #2F4156; border: 1px solid rgba(86, 124, 141, 0.26); border-radius: 14px; padding: 10px 16px; font-weight: 700; cursor: pointer; }
      .btn-guardar { background: #2F4156; color: #ffffff; border: none; border-radius: 14px; padding: 10px 16px; font-weight: 700; cursor: pointer; }
      .notificaciones-wrapper { position: relative; }
      .panel-notificaciones { position: absolute; right: 0; top: calc(100% + 8px); width: 320px; background: #ffffff; border: 1px solid rgba(86, 124, 141, 0.18); border-radius: 18px; box-shadow: 0 20px 40px rgba(47, 65, 86, 0.16); padding: 12px; display: none; z-index: 1100; }
      .panel-notificaciones.show { display: block; }
      .panel-head { display: flex; justify-content: space-between; align-items: center; padding: 4px 4px 10px; border-bottom: 1px solid rgba(86, 124, 141, 0.14); margin-bottom: 10px; color: #2F4156; font-weight: 700; }
      .panel-close { border: none; background: transparent; font-size: 1.1rem; cursor: pointer; color: #567C8D; }
      .noti-item { display: flex; gap: 10px; align-items: flex-start; padding: 10px 6px; border-bottom: 1px solid rgba(86, 124, 141, 0.1); }
      .noti-item:last-child { border-bottom: none; }
      .noti-icon { width: 32px; height: 32px; border-radius: 50%; background: #FFEDD6; display: grid; place-items: center; flex-shrink: 0; }
      .noti-text { font-size: 0.86rem; color: #2F4156; line-height: 1.4; }
      .noti-dot { width: 8px; height: 8px; border-radius: 50%; background: #f56c5d; margin-top: 6px; flex-shrink: 0; }
      .boton-notificaciones.active { box-shadow: 0 0 0 3px rgba(47, 65, 86, 0.12); }
      @media (max-width: 700px) { .form-grid-modal { grid-template-columns: 1fr; } .panel-notificaciones { width: min(90vw, 320px); } }
    `;
    document.head.appendChild(style);
  }

  const menuStyle = document.createElement('style');
  menuStyle.textContent = `
    [hidden] { display: none !important; }
    .sidebar { overflow-y: auto; }
    .sidebar .grupo-menu { flex-shrink: 0; }
    .sidebar .grupo-menu.abierto .subitems { max-height: none; }
    .sidebar .menu-navegacion { min-height: 0; overflow-y: auto; flex-shrink: 0; }
    .aviso-datos { padding: 16px; margin: 16px 0; border: 1px solid #C8D9E6; border-radius: 12px; background: #FFEDD6; color: #2F4156; }
    .menu-mobile { display: none; }
    @media (max-width: 980px) {
      .menu-mobile { display: block; padding: 12px; font: inherit; border-radius: 12px; border: 1px solid #C8D9E6; background: #C8D9E6; color: #2F4156; }
      .sidebar .menu-navegacion { display: none; }
      .sidebar.menu-visible .menu-navegacion { display: flex; }
      .sidebar .chip-permisos { display: none; }
    }
  `;
  document.head.appendChild(menuStyle);
  const navigation = document.querySelector('.sidebar .menu-navegacion');
  if (navigation) {
    navigation.id = navigation.id || 'menu-principal';
    const toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.className = 'menu-mobile';
    toggle.textContent = 'Mostrar menú principal';
    toggle.setAttribute('aria-controls', navigation.id);
    toggle.setAttribute('aria-expanded', 'false');
    toggle.addEventListener('click', () => {
      const open = navigation.closest('.sidebar').classList.toggle('menu-visible');
      toggle.setAttribute('aria-expanded', String(open));
      toggle.textContent = open ? 'Ocultar menú principal' : 'Mostrar menú principal';
    });
    navigation.before(toggle);
  }
  const groups = document.querySelectorAll('.grupo-menu');
  groups.forEach((group) => {
    const button = group.querySelector('.boton-grupo');
    if (!button) return;
    button.addEventListener('click', () => {
      const open = group.classList.contains('abierto');
      groups.forEach((item) => item.classList.remove('abierto'));
      if (!open) group.classList.add('abierto');
      groups.forEach(item => item.querySelector('.boton-grupo')?.setAttribute('aria-expanded', String(item.classList.contains('abierto'))));
    });
  });

  document.querySelectorAll('.boton-notificaciones').forEach((button) => {
    if (button.dataset.notificationsBound === 'true') return;
    button.dataset.notificationsBound = 'true';

    const wrapper = document.createElement('div');
    wrapper.className = 'notificaciones-wrapper';
    button.parentNode.insertBefore(wrapper, button);
    wrapper.appendChild(button);

    const panel = document.createElement('div');
    panel.className = 'panel-notificaciones';
    panel.innerHTML = `
      <div class="panel-head">
        <span>Notificaciones</span>
        <button class="panel-close" type="button" aria-label="Cerrar">×</button>
      </div>
      <div class="noti-item">
        <div class="noti-text">No hay notificaciones disponibles desde el sistema.</div>
      </div>
    `;    wrapper.appendChild(panel);

    button.addEventListener('click', (event) => {
      event.stopPropagation();
      const isOpen = panel.classList.toggle('show');
      button.classList.toggle('active', isOpen);
      document.querySelectorAll('.panel-notificaciones.show').forEach((other) => {
        if (other !== panel) other.classList.remove('show');
      });
      document.querySelectorAll('.boton-notificaciones.active').forEach((other) => {
        if (other !== button) other.classList.remove('active');
      });
    });

    panel.querySelector('.panel-close')?.addEventListener('click', () => {
      panel.classList.remove('show');
      button.classList.remove('active');
    });

    document.addEventListener('click', (event) => {
      if (!wrapper.contains(event.target)) {
        panel.classList.remove('show');
        button.classList.remove('active');
      }
    });
  });

  document.querySelectorAll('[data-open-modal]').forEach((button) => {
    button.addEventListener('click', () => {
      const modalId = button.getAttribute('data-open-modal');
      const modal = document.getElementById(modalId);
      if (modal) modal.classList.add('show');
    });
  });

  document.querySelectorAll('.modal-overlay').forEach((modal) => {
    modal.addEventListener('click', (event) => {
      if (event.target === modal) modal.classList.remove('show');
    });
  });

  document.querySelectorAll('[data-close-modal]').forEach((button) => {
    button.addEventListener('click', () => {
      const modal = button.closest('.modal-overlay');
      if (modal) modal.classList.remove('show');
    });
  });

  document.querySelectorAll('[data-table-id]').forEach((table) => {
    const tbody = table.querySelector('tbody');
    const searchInput = document.querySelector(table.getAttribute('data-search-input'));
    const statusSelect = document.querySelector(table.getAttribute('data-status-input'));
    const roleSelect = document.querySelector(table.getAttribute('data-role-input'));

    const applyFilters = () => {
      const text = (searchInput?.value || '').toLowerCase().trim();
      const status = (statusSelect?.value || 'Todos').toLowerCase();
      const role = (roleSelect?.value || 'Todos').toLowerCase();
      const rows = tbody ? tbody.querySelectorAll('tr') : [];
      rows.forEach((row) => {
        const rowText = row.textContent.toLowerCase();
        const rowRole = row.getAttribute('data-role') || '';
        const rowStatus = row.getAttribute('data-status') || '';
        const matchesText = !text || rowText.includes(text);
        const matchesStatus = status === 'todos' || rowStatus.toLowerCase() === status;
        const matchesRole = role === 'todos' || rowRole.toLowerCase() === role;
        row.classList.toggle('hidden', !(matchesText && matchesStatus && matchesRole));
      });
    };

    searchInput?.addEventListener('input', applyFilters);
    statusSelect?.addEventListener('change', applyFilters);
    roleSelect?.addEventListener('change', applyFilters);


  });

  document.querySelectorAll('[data-add-row-form]').forEach((form) => {
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      const tableId = form.getAttribute('data-table-target');
      const table = document.getElementById(tableId);
      if (!table) return;

      const tbody = table.querySelector('tbody');
      if (!tbody) return;

      const row = document.createElement('tr');
      const fields = Array.from(form.querySelectorAll('input, select, textarea'));
      const content = fields.map((field) => {
        const value = field.value.trim();
        if (field.tagName === 'SELECT') return field.options[field.selectedIndex]?.text || value;
        return value;
      });

      const role = content[1] || 'General';
      const status = content[3] || 'Activo';

      row.setAttribute('data-role', role.toLowerCase());
      row.setAttribute('data-status', status.toLowerCase());
      row.innerHTML = `
        <td>${content[0] || 'Nuevo registro'}</td>
        <td>${role}</td>
        <td>${content[2] || '-'}</td>
        <td><span class="badge ${status === 'Inactivo' ? 'inactivo' : 'activo'}">${status}</span></td>
        <td>${content[4] || '-'}</td>
        <td>
          <div class="row-actions">
            <button class="table-action-btn view-btn" type="button">Ver</button>
            <button class="table-action-btn edit-btn" type="button">Editar</button>
            <button class="table-action-btn delete-btn" type="button" data-delete-row="true">Eliminar</button>
          </div>
        </td>`;

      tbody.appendChild(row);
      row.querySelector('[data-delete-row]').addEventListener('click', () => {
        if (window.confirm('¿Desea eliminar este registro?')) row.remove();
      });
      form.reset();
      if (form.classList.contains('modal-form')) {
        form.closest('.modal-overlay')?.classList.remove('show');
      }
    });
  });

  document.querySelectorAll('[data-show-form]').forEach((button) => {
    button.addEventListener('click', () => {
      const target = document.getElementById(button.getAttribute('data-show-form'));
      if (target) {
        target.classList.remove('hidden');
        target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    });
  });

  const knownRoutes = [
    'dashboard.html',
    'index.html',
    'dashboard/index.html',
    'adultos-mayores/index.html',
    'horas-extra.html',
    'horas-extra-registro.html',
    'gestion-personal.html',
    'reportes-estadisticas.html',
    'contenido-institucional.html',
    'control-donaciones.html'
  ];

  const pagesRoot = '/paginas/';

  document.querySelectorAll('a[href]').forEach((link) => {
    const href = link.getAttribute('href') || '';
    if (!href || href.startsWith('#') || /^https?:\/\//i.test(href) || href.startsWith('mailto:') || href.startsWith('tel:')) return;
    if (!knownRoutes.includes(href)) return;
    const resolved = new URL(`${pagesRoot}${href}`, window.location.origin);
    link.setAttribute('href', resolved.pathname);
  });

  document.querySelectorAll('[data-nav]').forEach((link) => {
    link.addEventListener('click', (event) => {
      const target = link.getAttribute('data-nav');
      if (!target || target === '#') return;
      event.preventDefault();
      const resolved = new URL(`${pagesRoot}${target}`, window.location.origin);
      window.location.href = resolved.pathname;
    });
  });

  const seccionUsuario = document.querySelector('.seccion-usuario');
  const menuPrincipal = document.querySelector('.menu-navegacion, aside nav');
  const menuUnificado = !!document.querySelector('.fm-nav');
  if (seccionUsuario || menuPrincipal) {
    const calcularIniciales = (nombre) => {
      const partes = (nombre || '').trim().split(' ').filter(Boolean);
      if (partes.length === 0) return '--';
      if (partes.length === 1) return partes[0].substring(0, 2).toUpperCase();
      return (partes[0][0] + partes[partes.length - 1][0]).toUpperCase();
    };

    // Una sola consulta de la sesión por página: la comparten el menú, la campanita y cada pantalla.
    (window.fmSesion = window.fmSesion || fetch('/api/sesion', { headers: { Accept: 'application/json' } }).then(r => (r.ok ? r.json() : null)))
      .then((datos) => {
        if (!datos || !datos.ok) return;
        document.querySelectorAll('.nombre-sesion').forEach(el => el.textContent = datos.nombre_completo || datos.nombre_usuario || 'Usuario');
        document.querySelectorAll('.rol-sesion').forEach(el => el.textContent = datos.rol || 'Usuario');
        document.querySelectorAll('.avatar-sesion').forEach(el => {
          const nombre = datos.nombre_completo || datos.nombre_usuario || 'Usuario';
          el.textContent = nombre.split(/\s+/).filter(Boolean).slice(0, 2).map(p => p[0]).join('').toUpperCase();
        });
        document.querySelectorAll('.rol-usuario strong, .chip-rol').forEach(el => {
          if (el.classList.contains('chip-rol')) el.textContent = datos.rol || 'Usuario';
          else el.textContent = datos.rol || 'Usuario';
        });
        if (!menuUnificado && (datos.permisos || []).includes('roles.consultar')) {
          const menu = menuPrincipal;
          if (menu && !menu.querySelector('a[href="/roles/"]')) {
            const enlace = document.createElement('a');
            enlace.className = menu.querySelector('.item-nav') ? 'item-nav' : 'item-menu';
            enlace.href = '/roles/';
            enlace.textContent = 'Roles y permisos';
            // Mantiene el acceso visible fuera de los submenús.
            menu.prepend(enlace);
          }
        }
        const permissions = datos.permisos || [];
        if (!menuUnificado && menuPrincipal && permissions.includes('usuarios.consultar') && !menuPrincipal.querySelector('a[href="/paginas/gestion-usuarios.html"]')) {
          const link = document.createElement('a');
          link.className = menuPrincipal.querySelector('.item-nav') ? 'item-nav' : 'item-menu';
          link.href = '/paginas/gestion-usuarios.html';
          link.textContent = 'Gestión de usuarios';
          menuPrincipal.prepend(link);
        }
        const personalAccess = permissions.some(code => code.startsWith('personal.') || code.startsWith('asistencia.') || code.startsWith('permisos.') || code.startsWith('ausencias.') || code.startsWith('vacaciones.') || code === 'reportes.asistencia');
        if (!menuUnificado && menuPrincipal && personalAccess) {
          let link = menuPrincipal.querySelector('a[href="/paginas/gestion-personal.html"]');
          if (!link) link = document.createElement('a');
          link.className = menuPrincipal.querySelector('.item-nav') ? 'item-nav' : 'item-menu';
          link.href = '/paginas/gestion-personal.html';
          link.textContent = 'Gestión del personal';
          menuPrincipal.prepend(link);
        }
        const pages = Array.isArray(datos.paginas) ? new Set(datos.paginas) : null;
        document.querySelectorAll('aside a[href], main .tarjeta a[href]').forEach(link => {
          const url = new URL(link.getAttribute('href'), location.href);
          if (url.origin !== location.origin) return;
          if (pages && (url.pathname.startsWith('/paginas/') || url.pathname === '/roles/')) {
            const own = url.hash === '#mi-personal';
            const allowed = pages.has(url.pathname) && (!own || permissions.some(code => ['asistencia.propia.marcar', 'permisos.propios.solicitar', 'ausencias.propias.consultar', 'vacaciones.propias.solicitar'].includes(code)));
            (link.closest('main .tarjeta') || link).hidden = !allowed;
          }
          if (url.pathname === '/login') link.hidden = true;
        });
        document.querySelectorAll('.chip-permisos').forEach(node => { node.textContent = 'Sesión con permisos de ' + datos.rol; });
        if (!seccionUsuario) return;
        const nombreEl = seccionUsuario.querySelector('.datos-usuario .nombre');
        const rolEl = seccionUsuario.querySelector('.datos-usuario .rol');
        const avatarEl = seccionUsuario.querySelector('.avatar-usuario');
        if (nombreEl) nombreEl.textContent = datos.nombre_completo;
        if (rolEl) rolEl.textContent = datos.rol;
        if (avatarEl) avatarEl.textContent = calcularIniciales(datos.nombre_completo);
      })
      .catch(() => {});
  }
});
