/* Fuente de datos: API Flask /api/usuarios -> Oracle (ya no localStorage) */

const API_USUARIOS = "/api/usuarios";


/* Usuarios cargados desde Oracle */

let usuarios = [];


/* Usuario seleccionado para activar/desactivar */

let usuarioPendiente = null;


/* ELEMENTOS HTML*/

const tabla = document.getElementById("tabla-usuarios");

const tbody = tabla
    ? tabla.querySelector("tbody")
    : null;

const buscar = document.getElementById(
    "buscar-usuario"
);

const filtroEstado = document.getElementById(
    "estado-usuario"
);

const modal = document.getElementById(
    "modal-usuario"
);

const modalConfirmacion = document.getElementById(
    "modal-confirmacion"
);

const form = document.getElementById(
    "form-usuario"
);

const sinResultados = document.getElementById(
    "sin-resultados"
);


/*PROTEGER HTML */

function escapeHtml(valor) {

    return String(valor ?? "")
        .replace(/[&<>'"]/g, caracter => {

            return {

                "&": "&amp;",
                "<": "&lt;",
                ">": "&gt;",
                "'": "&#39;",
                '"': "&quot;"

            }[caracter];

        });

}


/*LLAMADA GENERICA A LA API DE USUARIOS (Flask -> Oracle)*/

async function apiUsuarios(ruta, opciones = {}) {

    const sesion = await fetch('/roles/api/sesion');
    if (!sesion.ok) throw new Error('Inicie sesión nuevamente.');
    const identidad = await sesion.json();
    const respuesta = await fetch(
        `${API_USUARIOS}${ruta}`,
        {
            headers: { "Content-Type": "application/json", "X-CSRF-Token": identidad.csrf },
            ...opciones
        }
    );

    let cuerpo = null;

    try {
        cuerpo = await respuesta.json();
    } catch (error) {
        cuerpo = null;
    }

    if (!respuesta.ok || !cuerpo || cuerpo.ok === false) {

        const mensaje =
            (cuerpo && cuerpo.error) ||
            "No se pudo completar la operación.";

        throw new Error(mensaje);

    }

    return cuerpo;

}


/*CARGAR USUARIOS DESDE ORACLE*/

async function cargarUsuarios() {

    try {

        const resultado = await apiUsuarios("");

        usuarios = resultado.usuarios || [];

        renderUsuarios();

    } catch (error) {

        console.error("No se pudieron cargar los usuarios:", error);

        if (tbody) {
            tbody.innerHTML = "";
        }

        if (sinResultados) {

            sinResultados.textContent =
                "No se pudieron cargar los usuarios desde el servidor.";

            sinResultados.classList.remove("hidden");

        }

    }

}


/*MOSTRAR USUARIOS*/

function renderUsuarios() {

    if (!tbody) {
        return;
    }


    const texto = (
        buscar?.value || ""
    ).toLowerCase().trim();


    const estadoSeleccionado =
        filtroEstado?.value || "Todos";


    const usuariosFiltrados =
        usuarios.filter(usuario => {


            const coincideTexto =
                !texto ||
                `${usuario.nombre_completo}
                ${usuario.identificacion}
                ${usuario.correo}`
                .toLowerCase()
                .includes(texto);


            const coincideEstado =
                estadoSeleccionado === "Todos" ||
                usuario.estado === estadoSeleccionado;


            return coincideTexto && coincideEstado;

        });


    tbody.innerHTML = usuariosFiltrados
        .map(usuario => {


            const iniciales =
                obtenerIniciales(usuario.nombre_completo);


            return `

                <tr>

                    <td>

                        <div class="persona-cell">

                            <div class="avatar-mini">

                                ${iniciales}

                            </div>

                            <div>

                                <div class="nombre-usuario">

                                    ${escapeHtml(
                                        usuario.nombre_completo
                                    )}

                                </div>

                                <div class="correo-usuario">

                                    ${escapeHtml(
                                        usuario.correo
                                    )}

                                </div>

                            </div>

                        </div>

                    </td>


                    <td>

                        ${escapeHtml(
                            usuario.identificacion
                        )}

                    </td>


                    <td>

                        ${escapeHtml(
                            usuario.telefono || "-"
                        )}

                    </td>


                    <td>

                        ${escapeHtml(
                            usuario.rol
                        )}

                    </td>


                    <td>

                        <span class="badge ${
                            usuario.estado === "Activo"
                                ? "activo"
                                : "inactivo"
                        }">

                            ${usuario.estado}

                        </span>

                    </td>


                    <td>

                        <div class="acciones">


                            <!-- MODIFICAR -->

                            <button
                                class="accion"
                                type="button"
                                data-editar="${usuario.id}"
                                title="Modificar usuario">

                                ✎

                            </button>


                            <!-- DESACTIVAR / ACTIVAR -->

                            ${
                                usuario.estado === "Activo"

                                ?

                                `
                                <button
                                    class="accion desactivar"
                                    type="button"
                                    data-cambiar-estado="${usuario.id}"
                                    title="Desactivar usuario">

                                    ⏻

                                </button>
                                `

                                :

                                `
                                <button
                                    class="accion activar"
                                    type="button"
                                    data-cambiar-estado="${usuario.id}"
                                    title="Activar usuario">

                                    ↻

                                </button>
                                `
                            }


                        </div>

                    </td>

                </tr>

            `;

        })
        .join("");


    if (sinResultados) {

        sinResultados.textContent =
            "No se encontraron usuarios.";

        sinResultados.classList.toggle(
            "hidden",
            usuariosFiltrados.length !== 0
        );

    }


    /*BOTONES MODIFICAR*/

    tbody
        .querySelectorAll("[data-editar]")
        .forEach(boton => {

            boton.addEventListener(
                "click",
                () => {

                    const id =
                        Number(
                            boton.dataset.editar
                        );

                    abrirFormulario(id);

                }
            );

        });


    /*BOTONES ESTADO*/

    tbody
        .querySelectorAll("[data-cambiar-estado]")
        .forEach(boton => {

            boton.addEventListener(
                "click",
                () => {

                    const id =
                        Number(
                            boton.dataset.cambiarEstado
                        );

                    prepararCambioEstado(id);

                }
            );

        });

}


/*OBTENER INICIALES*/

function obtenerIniciales(nombre) {

    const partes =
        (nombre || "")
            .trim()
            .split(" ")
            .filter(Boolean);


    if (partes.length === 0) {
        return "--";
    }


    if (partes.length === 1) {

        return partes[0]
            .substring(0, 2)
            .toUpperCase();

    }


    return (
        partes[0][0] +
        partes[partes.length - 1][0]
    ).toUpperCase();

}


/*ABRIR MODAL*/

function abrirModal() {

    if (!modal) {
        return;
    }


    modal.classList.add("show");

    modal.setAttribute(
        "aria-hidden",
        "false"
    );


    document
        .getElementById("nombre-completo")
        ?.focus();

}


/*CERRAR MODAL*/

function cerrarModal() {

    if (!modal) {
        return;
    }


    modal.classList.remove("show");

    modal.setAttribute(
        "aria-hidden",
        "true"
    );


    form?.reset();


    document.getElementById(
        "id-usuario"
    ).value = "";


    document
        .getElementById("campo-contrasena")
        ?.classList.remove("hidden");

}


/*ABRIR FORMULARIO*/

function abrirFormulario(id = null) {

    if (!form) {
        return;
    }


    form.reset();


    document.getElementById(
        "id-usuario"
    ).value = id || "";


    const titulo =
        document.getElementById(
            "titulo-modal"
        );


    const descripcion =
        document.getElementById(
            "descripcion-modal"
        );


    const campoContrasena =
        document.getElementById(
            "campo-contrasena"
        );


    if (id) {

        titulo.textContent =
            "Modificar usuario";


        descripcion.textContent =
            "Modifique los datos del usuario seleccionado.";


        const usuario =
            usuarios.find(
                item => item.id === id
            );


        if (!usuario) {
            return;
        }


        document.getElementById(
            "nombre-completo"
        ).value = usuario.nombre_completo;


        document.getElementById(
            "identificacion"
        ).value = usuario.identificacion;


        document.getElementById(
            "correo"
        ).value = usuario.correo;


        document.getElementById(
            "telefono"
        ).value = usuario.telefono || "";


        document.getElementById(
            "nombre-usuario"
        ).value = usuario.nombre_usuario || "";


        document.getElementById(
            "rol"
        ).value = usuario.rol;


        document.getElementById(
            "estado"
        ).value = usuario.estado;


        /*No mostramos la contraseña al modificar.*/

        campoContrasena.classList.add(
            "hidden"
        );

    } else {

        titulo.textContent =
            "Registrar usuario";


        descripcion.textContent =
            "Complete la información del nuevo usuario.";


        campoContrasena.classList.remove(
            "hidden"
        );

    }


    abrirModal();

}


/* PREPARAR CAMBIO DE ESTADO*/

function prepararCambioEstado(id) {

    const usuario =
        usuarios.find(
            item => item.id === id
        );


    if (!usuario) {
        return;
    }


    usuarioPendiente = usuario;


    const activar =
        usuario.estado === "Inactivo";


    const titulo =
        document.getElementById(
            "titulo-confirmacion"
        );


    const texto =
        document.getElementById(
            "texto-confirmacion"
        );


    const boton =
        document.getElementById(
            "btn-confirmar-estado"
        );


    if (activar) {

        titulo.textContent =
            "Activar usuario";


        texto.textContent =
            `¿Desea activar a ${usuario.nombre_completo}?`;


        boton.textContent =
            "Activar";

    } else {

        titulo.textContent =
            "Desactivar usuario";


        texto.textContent =
            `¿Desea desactivar a ${usuario.nombre_completo}? El usuario no será eliminado del sistema.`;


        boton.textContent =
            "Desactivar";

    }


    modalConfirmacion?.classList.add(
        "show"
    );

}


/*REGISTRAR / MODIFICAR*/

form?.addEventListener(
    "submit",
    async event => {

        event.preventDefault();


        const id =
            Number(
                document.getElementById(
                    "id-usuario"
                ).value
            ) || null;


        const datos = {

            nombre_completo:
                document.getElementById(
                    "nombre-completo"
                ).value.trim(),

            identificacion:
                document.getElementById(
                    "identificacion"
                ).value.trim(),

            correo:
                document.getElementById(
                    "correo"
                ).value.trim(),

            telefono:
                document.getElementById(
                    "telefono"
                ).value.trim(),

            nombre_usuario:
                document.getElementById(
                    "nombre-usuario"
                ).value.trim(),

            rol:
                document.getElementById(
                    "rol"
                ).value,

            estado:
                document.getElementById(
                    "estado"
                ).value

        };


        /*VALIDACIÓN*/

        if (
            !datos.nombre_completo ||
            !datos.identificacion ||
            !datos.correo ||
            !datos.nombre_usuario
        ) {

            alert(
                "Complete los campos obligatorios (incluyendo nombre de usuario)."
            );

            return;

        }


        if (!id) {

            const contrasena =
                document.getElementById(
                    "contrasena"
                ).value;


            if (!contrasena || contrasena.length < 6) {

                alert(
                    "La contraseña debe tener al menos 6 caracteres."
                );

                return;

            }


            datos.contrasena = contrasena;

        }


        const botonGuardar =
            form.querySelector('button[type="submit"]');

        if (botonGuardar) {
            botonGuardar.disabled = true;
        }


        try {

            if (id) {

                await apiUsuarios(
                    `/${id}`,
                    {
                        method: "PUT",
                        body: JSON.stringify(datos)
                    }
                );

            } else {

                await apiUsuarios(
                    "",
                    {
                        method: "POST",
                        body: JSON.stringify(datos)
                    }
                );

            }


            await cargarUsuarios();

            cerrarModal();

        } catch (error) {

            alert(error.message);

        } finally {

            if (botonGuardar) {
                botonGuardar.disabled = false;
            }

        }

    }
);


/*NUEVO USUARIO*/

document
    .getElementById("btn-nuevo-usuario")
    ?.addEventListener(
        "click",
        () => {

            abrirFormulario();

        }
    );


/*CANCELAR FORMULARIO*/

document
    .getElementById("btn-cancelar")
    ?.addEventListener(
        "click",
        cerrarModal
    );


/*CANCELAR CONFIRMACIÓN*/

document
    .getElementById(
        "btn-cancelar-confirmacion"
    )
    ?.addEventListener(
        "click",
        () => {

            modalConfirmacion
                ?.classList.remove("show");

            usuarioPendiente = null;

        }
    );


/*CONFIRMAR ACTIVAR / DESACTIVAR*/

document
    .getElementById(
        "btn-confirmar-estado"
    )
    ?.addEventListener(
        "click",
        async () => {

            if (!usuarioPendiente) {
                return;
            }


            const activar =
                usuarioPendiente.estado === "Inactivo";

            const boton =
                document.getElementById(
                    "btn-confirmar-estado"
                );

            if (boton) {
                boton.disabled = true;
            }


            try {

                await apiUsuarios(
                    `/${usuarioPendiente.id}/estado`,
                    {
                        method: "PATCH",
                        body: JSON.stringify({ activo: activar })
                    }
                );


                await cargarUsuarios();

            } catch (error) {

                alert(error.message);

            } finally {

                if (boton) {
                    boton.disabled = false;
                }

                usuarioPendiente = null;

                modalConfirmacion
                    ?.classList.remove("show");

            }

        }
    );


/*BUSCAR*/

buscar?.addEventListener(
    "input",
    renderUsuarios
);


/*FILTRAR ESTADO*/

filtroEstado?.addEventListener(
    "change",
    renderUsuarios
);


/*CERRAR MODAL AL HACER CLICK AFUERA*/

modal?.addEventListener(
    "click",
    event => {

        if (
            event.target === modal
        ) {

            cerrarModal();

        }

    }
);


modalConfirmacion?.addEventListener(
    "click",
    event => {

        if (
            event.target ===
            modalConfirmacion
        ) {

            modalConfirmacion
                .classList.remove("show");

            usuarioPendiente = null;

        }

    }
);


cargarUsuarios();
