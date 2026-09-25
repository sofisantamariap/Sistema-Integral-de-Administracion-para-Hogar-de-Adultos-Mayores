const usuariosIniciales = [

    {
        id: 1,
        nombre: "Sofia Santamaria",
        identificacion: "1 2345 6789",
        correo: "sofia@fundacionmaria.org",
        telefono: "1111-1111",
        rol: "Administrador",
        estado: "Activo"
    },

   {
        id: 2,
        nombre: "Sofia Santamaria",
        identificacion: "1 2345 6789",
        correo: "sofia@fundacionmaria.org",
        telefono: "1111-1111",
        rol: "Administrador",
        estado: "Activo"
    },

    {
        id: 3,
        nombre: "Sofia Santamaria",
        identificacion: "1 2345 6789",
        correo: "sofia@fundacionmaria.org",
        telefono: "1111-1111",
        rol: "Administrador",
        estado: "Activo"
    }

];


/*CARGAR USUARIOS*/

let usuarios = JSON.parse(
    localStorage.getItem("fundacionMariaUsuarios")
) || usuariosIniciales;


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


/*GUARDAR USUARIOS*/

function guardarUsuarios() {

    localStorage.setItem(
        "fundacionMariaUsuarios",
        JSON.stringify(usuarios)
    );

}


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
                `${usuario.nombre}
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
                obtenerIniciales(usuario.nombre);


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
                                        usuario.nombre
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


    const sinResultados =
        document.getElementById(
            "sin-resultados"
        );


    if (sinResultados) {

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
        nombre
            .trim()
            .split(" ")
            .filter(Boolean);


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
        ).value = usuario.nombre;


        document.getElementById(
            "identificacion"
        ).value = usuario.identificacion;


        document.getElementById(
            "correo"
        ).value = usuario.correo;


        document.getElementById(
            "telefono"
        ).value = usuario.telefono;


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
            `¿Desea activar a ${usuario.nombre}?`;


        boton.textContent =
            "Activar";

    } else {

        titulo.textContent =
            "Desactivar usuario";


        texto.textContent =
            `¿Desea desactivar a ${usuario.nombre}? El usuario no será eliminado del sistema.`;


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
    event => {

        event.preventDefault();


        const id =
            Number(
                document.getElementById(
                    "id-usuario"
                ).value
            );


        const datos = {

            nombre:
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
            !datos.nombre ||
            !datos.identificacion ||
            !datos.correo
        ) {

            alert(
                "Complete los campos obligatorios."
            );

            return;

        }


        /*MODIFICAR*/

        if (id) {

            const indice =
                usuarios.findIndex(
                    usuario =>
                        usuario.id === id
                );


            if (indice >= 0) {

                usuarios[indice] = {

                    ...usuarios[indice],

                    ...datos

                };

            }

        }


        /*REGISTRAR*/

        else {

            const nuevoUsuario = {

                id: Date.now(),

                ...datos

            };


            usuarios.push(
                nuevoUsuario
            );

        }


        guardarUsuarios();

        renderUsuarios();

        cerrarModal();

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
        () => {

            if (!usuarioPendiente) {
                return;
            }


            if (
                usuarioPendiente.estado ===
                "Activo"
            ) {

                usuarioPendiente.estado =
                    "Inactivo";

            } else {

                usuarioPendiente.estado =
                    "Activo";

            }


            guardarUsuarios();

            renderUsuarios();


            usuarioPendiente = null;


            modalConfirmacion
                ?.classList.remove("show");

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
renderUsuarios();