"""Interfaz web del prototipo de gestión de becas (datos simulados).

Alumno: formulario de solicitud y consulta de estatus por folio.
Responsable de becas (acceso con contraseña, RNF1): bandeja de expedientes,
cierre, aprobación de la lista, bitácora y reporte final.
Ejecutar:  python app.py   ->  http://127.0.0.1:5000
"""
import os
from datetime import datetime, timedelta

from flask import Flask, abort, redirect, render_template_string, request, session, url_for

import becas

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-solo-para-demo")
RESPONSABLE_PASSWORD = os.environ.get("BECAS_PASSWORD", "responsable-demo")

db = becas.conectar(os.environ.get("BECAS_DB", ":memory:"))
db.conv = None


def iniciar_demo():
    """Convocatoria tipo y 30 alumnos inventados."""
    ahora = datetime.now()
    becas.sembrar_alumnos(db, 30)
    db.conv = becas.crear_convocatoria(
        db, "Beca institucional (simulada) 2026-2", ahora - timedelta(days=1),
        ahora + timedelta(days=9), cupo=5)
    becas.difundir(db, db.conv, ahora)


BASE = """<!doctype html><html lang="es"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Gestión de becas · Cauce Digital Consultores</title>
<style>
:root{--azul:#12355B;--turq:#1BA3A3;--arena:#F4EFE6;--texto:#2B2F36}
body{font-family:'Open Sans',Arial,sans-serif;color:var(--texto);margin:0;background:#fff}
header{background:var(--azul);color:#fff;padding:14px 24px;display:flex;gap:24px;align-items:center}
header a{color:#fff;text-decoration:none;font-weight:600} header b{font-family:Montserrat,Arial;font-size:18px}
main{max-width:860px;margin:24px auto;padding:0 16px}
h1,h2{color:var(--azul);font-family:Montserrat,Arial}
table{border-collapse:collapse;width:100%;margin:12px 0} th{background:var(--azul);color:#fff;text-align:left}
th,td{padding:8px;border-bottom:1px solid #ddd} tr:nth-child(even) td{background:var(--arena)}
label{display:block;margin:10px 0 4px;font-weight:600} input,select{padding:8px;width:100%;max-width:420px;font-size:16px}
button{background:var(--turq);color:#fff;border:0;padding:10px 18px;font-size:16px;border-radius:6px;cursor:pointer}
.aviso{background:var(--arena);border-left:5px solid var(--turq);padding:12px;margin:12px 0}
.ok{color:#0b6b3a;font-weight:700}.mal{color:#a12020;font-weight:700}
</style>
<header><b>Cauce Digital Consultores</b><a href="/">Solicitar beca</a>
<a href="/estatus">Consultar estatus</a><a href="/resultados">Resultados</a>
<a href="/panel">Responsable</a></header><main>{{ body|safe }}</main></html>"""


def pagina(cuerpo, **ctx):
    return render_template_string(BASE, body=render_template_string(cuerpo, **ctx))


def requiere_responsable():
    if not session.get("responsable"):
        abort(redirect(url_for("login")))


@app.get("/")
def inicio():
    conv = becas._conv(db, db.conv)
    return pagina("""
<h1>Solicitud de beca</h1>
<p><b>{{c.nombre}}</b> · cierra el {{c.fecha_cierre}} · promedio mínimo {{c.promedio_minimo}}</p>
<div class="aviso"><b>Aviso de privacidad.</b> Tus datos (CURP, domicilio e ingresos) se usan solo
para evaluar esta beca y solo los consulta el responsable de becas. Esta es una demostración con
datos inventados: no captures información real.</div>
<form method="post" action="/solicitar" enctype="multipart/form-data">
<label>Número de control (8 dígitos)</label><input name="num_control" required pattern="\\d{8}" placeholder="26000001">
<label>CURP</label><input name="curp" required maxlength="18">
{% for t,n in docs %}<label>{{n}} (PDF, máx. {{c.max_mb|int}} MB)</label>
<input type="file" name="doc_{{t}}" accept="application/pdf">{% endfor %}
<p><button>Enviar solicitud</button></p></form>""", c=conv,
        docs=[("curp", "Documento CURP"), ("identificacion", "Identificación"),
              ("comprobante_domicilio", "Comprobante de domicilio"),
              ("ingresos", "Comprobante de ingresos o carta bajo protesta")])


@app.post("/solicitar")
def solicitar():
    nc, curp = request.form["num_control"].strip(), request.form["curp"].strip().upper()
    if not db.execute("SELECT 1 FROM alumno WHERE num_control=?", (nc,)).fetchone():
        return pagina("<h1>No encontrado</h1><p class='mal'>Ese número de control no existe "
                      "en los datos de la demostración.</p>"), 404
    docs = []
    for tipo in becas.DOCS_OBLIGATORIOS:
        f = request.files.get("doc_" + tipo)
        if f and f.filename:
            tam = len(f.read())
            docs.append({"tipo": tipo, "archivo": f.filename, "tamano": tam})
    folio, est, det = becas.recibir_solicitud(db, db.conv, nc, curp, docs, datetime.now())
    return redirect(url_for("estatus", folio=folio))


@app.route("/estatus", methods=["GET", "POST"])
def estatus():
    folio = request.values.get("folio", "").strip().upper()
    s = db.execute("SELECT * FROM solicitud WHERE folio=?", (folio,)).fetchone() if folio else None
    avisos = db.execute("SELECT tipo,fecha_envio,detalle FROM aviso WHERE folio=? ORDER BY id_aviso",
                        (folio,)).fetchall() if s else []
    return pagina("""
<h1>Consulta de estatus</h1>
<form method="get"><label>Folio</label><input name="folio" value="{{folio}}" placeholder="BEC-2026-0001">
<p><button>Consultar</button></p></form>
{% if s %}<h2>{{s.folio}}: <span class="{{ 'ok' if s.estatus in ('Cumple','Aprobada') else '' }}">{{s.estatus}}</span></h2>
{% if s.motivo_no_cumple %}<p class="mal">{{s.motivo_no_cumple}}</p>{% endif %}
<table><tr><th>Aviso</th><th>Fecha</th><th>Detalle</th></tr>
{% for a in avisos %}<tr><td>{{a.tipo}}</td><td>{{a.fecha_envio}}</td><td>{{a.detalle}}</td></tr>{% endfor %}</table>
{% elif folio %}<p class="mal">No existe ese folio.</p>{% endif %}""", s=s, avisos=avisos, folio=folio)


@app.get("/resultados")
def resultados():
    return pagina("""<h1>Resultados</h1><p>Se publican por folio, nunca con nombre (RN11).</p>
{% if filas %}<table><tr><th>Posición</th><th>Folio</th><th>Resultado</th></tr>
{% for f in filas %}<tr><td>{{f.posicion}}</td><td>{{f.folio}}</td><td>{{f.estatus}}</td></tr>{% endfor %}</table>
{% else %}<p>Aún no hay resultados: el comité todavía no aprueba la lista.</p>{% endif %}""",
                  filas=becas.resultados_publicos(db, db.conv))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST" and request.form.get("password") == RESPONSABLE_PASSWORD:
        session["responsable"] = True
        return redirect(url_for("panel"))
    return pagina("""<h1>Acceso del responsable de becas</h1><form method="post">
<label>Contraseña</label><input type="password" name="password"><p><button>Entrar</button></p></form>""")


@app.get("/panel")
def panel():
    requiere_responsable()
    sol = db.execute("SELECT s.folio,s.num_control,s.estatus,s.puntaje,s.posicion,s.motivo_no_cumple,"
                     "a.nombre FROM solicitud s JOIN alumno a USING(num_control) ORDER BY s.folio").fetchall()
    return pagina("""<h1>Panel del responsable</h1>
<form method="post" action="/panel/cerrar" style="display:inline"><button>Cerrar convocatoria y calcular prelación</button></form>
<form method="post" action="/panel/aprobar" style="display:inline"><button>Aprobar lista y notificar</button></form>
<form method="post" action="/panel/recordatorios" style="display:inline"><button>Enviar recordatorios</button></form>
<p><a href="/panel/reporte">Reporte final</a> · <a href="/panel/bitacora">Bitácora de avisos</a></p>
<table><tr><th>Folio</th><th>Alumno (simulado)</th><th>Estatus</th><th>Puntaje</th><th>Pos.</th><th>Motivo</th></tr>
{% for s in sol %}<tr><td>{{s.folio}}</td><td>{{s.nombre}}</td><td>{{s.estatus}}</td><td>{{s.puntaje or ''}}</td>
<td>{{s.posicion or ''}}</td><td>{{s.motivo_no_cumple or ''}}</td></tr>{% endfor %}</table>""", sol=sol)


@app.post("/panel/cerrar")
def cerrar():
    requiere_responsable()
    becas.cerrar_convocatoria(db, db.conv, datetime.now())
    return redirect(url_for("panel"))


@app.post("/panel/aprobar")
def aprobar():
    requiere_responsable()
    becas.aprobar_y_notificar(db, db.conv, datetime.now())
    return redirect(url_for("resultados"))


@app.post("/panel/recordatorios")
def recordatorios():
    requiere_responsable()
    becas.enviar_recordatorios(db, datetime.now())
    return redirect(url_for("panel"))


@app.get("/panel/reporte")
def reporte():
    requiere_responsable()
    r = becas.reporte_final(db, db.conv)
    return pagina("""<h1>Reporte final</h1><p>{{r.convocatoria}}</p>
<table><tr><th>Indicador</th><th>Valor</th></tr><tr><td>Solicitudes recibidas</td><td>{{r.recibidas}}</td></tr>
{% for e,n in r.por_estatus.items() %}<tr><td>{{e}}</td><td>{{n}}</td></tr>{% endfor %}
<tr><td>Días del cierre a los resultados</td><td>{{r.dias_cierre_a_resultados if r.dias_cierre_a_resultados is not none else 'pendiente'}}</td></tr></table>
<h2>Avisos enviados por tipo</h2><table>{% for t,n in r.avisos_en_bitacora.items() %}<tr><td>{{t}}</td><td>{{n}}</td></tr>{% endfor %}</table>""", r=r)


@app.get("/panel/bitacora")
def bitacora():
    requiere_responsable()
    filas = db.execute("SELECT * FROM aviso ORDER BY id_aviso DESC LIMIT 200").fetchall()
    return pagina("""<h1>Bitácora de avisos (D6)</h1><table><tr><th>Fecha</th><th>Tipo</th><th>Folio</th><th>Control</th><th>Detalle</th></tr>
{% for a in filas %}<tr><td>{{a.fecha_envio}}</td><td>{{a.tipo}}</td><td>{{a.folio or ''}}</td><td>{{a.num_control}}</td><td>{{a.detalle}}</td></tr>{% endfor %}</table>""", filas=filas)


iniciar_demo()

if __name__ == "__main__":
    app.run(debug=False)
