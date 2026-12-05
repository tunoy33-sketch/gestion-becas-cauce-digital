# Sistema de gestión de becas (prototipo con datos simulados)

Cauce Digital Consultores · Práctica «Automatiza tu Tec» (SCC-1007), Instituto Tecnológico de Matehuala.
Solución 100 % Python: Flask en el servidor y SQLite para los datos.

- `becas.py`: procedimiento automatizado (pasos 1 a 7) y reglas RN1 a RN11.
- `app.py`: interfaz web (alumno y responsable de becas). La contraseña se valida en el servidor (RNF1).
- `test_becas.py`: los 9 casos de prueba de la guía y los criterios RF/RNF (19 pruebas).
- `wsgi.py`: punto de entrada para hospedaje en línea.

## Ejecutar en local
    pip install -r requirements.txt
    python -m pytest -q
    python app.py            # http://127.0.0.1:5000

Contraseña del responsable (demo): `responsable-demo`. Cámbiala con la variable `BECAS_PASSWORD`
y define también `SECRET_KEY`. Números de control de prueba: 26000001 a 26000030 (inventados).

## Demo en línea
Enlace: _(pega aquí el enlace de PythonAnywhere)_

## Importante
Todos los datos son inventados; no captures datos reales. Los correos se simulan y quedan en la bitácora de avisos.
La base está en memoria: se reinicia al recargar el servidor.
