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
