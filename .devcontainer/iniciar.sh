#!/usr/bin/env bash
# Instala lo necesario, prepara la base y deja el sistema corriendo en el puerto 5000.
cd /workspace
pip install --quiet --disable-pip-version-check -r Backend/requirements.txt
python .devcontainer/preparar_ambiente.py 2>&1 | tee /tmp/sistema.log
# Si el sistema se detiene, el contenedor sigue abierto para poder revisar /tmp/sistema.log.
sleep infinity
