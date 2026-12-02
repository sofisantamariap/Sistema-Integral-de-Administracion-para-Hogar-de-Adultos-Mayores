import pytest
from roles.service import DomainError
from test_roles import setup, snapshot


def test_deactivate_revokes_and_reactivate_restores(setup):
    service, _ = setup
    old = service.identity(2)['permisos']
    role = snapshot(service, 2)
    off = service.change_state(1, 2, {'estado':'INACTIVO','revision':role['revision'],'motivo':'Suspensión de funciones'})
    assert service.identity(2)['permisos'] == []
    service.change_state(1, 2, {'estado':'ACTIVO','revision':off['revision'],'motivo':'Restitución de funciones'})
    assert service.identity(2)['permisos'] == old


def test_cannot_deactivate_last_admin(setup):
    service, _ = setup
    with pytest.raises(DomainError):
        service.change_state(1, 1, {'estado':'INACTIVO','revision':snapshot(service)['revision'],'motivo':'Cambio de estado'})
    assert snapshot(service)['estado'] == 'ACTIVO'


def test_cannot_assign_inactive_role(setup):
    service, _ = setup
    service.change_state(1, 2, {'estado':'INACTIVO','revision':snapshot(service,2)['revision'],'motivo':'Cambio de estado'})
    target = next(u for u in service.users(1)['items'] if u['id_usuario']==1)
    with pytest.raises(DomainError,match='inactivo'):
        service.assign(1,1,{'roles':[1,2],'revision':target['revision'],'motivo':'Asignación de rol'})


def test_delegation_does_not_grant_medical_access(setup):
    service, _ = setup
    catalog = service.overview(1)['permisos']
    medical = next(p['id_permiso'] for p in catalog if p['nombre_permiso']=='residentes.medico.modificar')
    service.create_role(1,{'nombre':'Equipo médico','permisos':[medical],'motivo':'Acceso clínico autorizado'})
    assert 'residentes.medico.modificar' not in service.identity(1)['permisos']


def test_inactive_roles_stay_listed_to_reactivate(setup):
    service, _ = setup
    service.change_state(1, 2, {'estado':'INACTIVO','revision':snapshot(service,2)['revision'],'motivo':'Suspensión temporal'})
    role = snapshot(service, 2)
    assert role['estado'] == 'INACTIVO' and role['usuarios'] == 1


def test_delete_role_removes_assignments_and_audits(setup):
    service, factory = setup
    service.delete_role(1, 2, {'revision':snapshot(service,2)['revision'],'motivo':'Rol ya no se usa'})
    assert all(r['id_rol'] != 2 for r in service.overview(1)['roles'])
    assert service.identity(2)['permisos'] == []
    with factory() as c, c.cursor() as cur:
        cur.execute("SELECT campo_modificado FROM historial_cambios WHERE tabla_afectada='ROLES' AND id_registro=2")
        assert ('ELIMINAR',) in cur.fetchall()


def test_cannot_delete_last_admin_role(setup):
    service, _ = setup
    with pytest.raises(DomainError):
        service.delete_role(1, 1, {'revision':snapshot(service)['revision'],'motivo':'Prueba de borrado'})
    assert snapshot(service)['estado'] == 'ACTIVO'


def test_visitante_cannot_be_deactivated_or_deleted(setup):
    service, factory = setup
    with factory() as c:
        c.raw.execute("INSERT INTO roles(id_rol,nombre_rol,descripcion) VALUES(3,'Visitante','Básico')"); c.commit()
    role = snapshot(service, 3)
    assert role['protegido']
    with pytest.raises(DomainError, match='Visitante'):
        service.change_state(1, 3, {'estado':'INACTIVO','revision':role['revision'],'motivo':'Cambio de estado'})
    with pytest.raises(DomainError, match='Visitante'):
        service.delete_role(1, 3, {'revision':role['revision'],'motivo':'Prueba de borrado'})
