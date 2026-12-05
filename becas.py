"""Núcleo del sistema de gestión de becas (prototipo con datos simulados).

Implementa el procedimiento automatizado de la guía (pasos 1 a 7) y las reglas
de negocio RN1 a RN11. Los avisos por correo se simulan: quedan registrados en
la bitácora (D6) con fecha y tipo, como pide RNF3.
Los valores entre corchetes de la guía (8.0, 2 MB, 3 días, 50/40/10) son los
predeterminados y deben confirmarse con la convocatoria real.
"""
import json
import random
import re
import sqlite3
from datetime import datetime, timedelta

# Formato oficial de CURP (18 caracteres)
CURP_RE = re.compile(r"^[A-Z]{4}\d{6}[HM][A-Z]{2}[B-DF-HJ-NP-TV-Z]{3}[A-Z0-9]\d$")
DOCS_OBLIGATORIOS = ["curp", "identificacion", "comprobante_domicilio", "ingresos"]
ESTATUS = ["Recibida", "Incompleta", "No cumple", "Cumple", "Aprobada",
           "Lista de espera", "Rechazada"]
TIPOS_AVISO = ["Difusión", "Acuse", "Faltantes", "Recordatorio", "No cumple",
               "Reemplazo", "Resultado"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS alumno(
  num_control TEXT PRIMARY KEY, nombre TEXT, curp TEXT,
  correo_institucional TEXT, carrera TEXT, semestre INTEGER);
CREATE TABLE IF NOT EXISTS dato_escolar(
  num_control TEXT, periodo TEXT, inscrito INTEGER, promedio REAL,
  adeudo INTEGER, beca_incompatible INTEGER DEFAULT 0,
  condicion_socioeconomica REAL DEFAULT 0, otros_criterios REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS convocatoria(
  id_convocatoria INTEGER PRIMARY KEY, nombre TEXT, tipo TEXT,
  fecha_apertura TEXT, fecha_cierre TEXT, promedio_minimo REAL, cupo INTEGER,
  documentos_requeridos TEXT, ponderacion TEXT, max_mb REAL,
  dias_correccion INTEGER, prohibe_acumular INTEGER DEFAULT 1,
  fecha_aprobacion TEXT);
CREATE TABLE IF NOT EXISTS solicitud(
  folio TEXT PRIMARY KEY, num_control TEXT, id_convocatoria INTEGER,
  fecha_envio TEXT, estatus TEXT, puntaje REAL, posicion INTEGER,
  motivo_no_cumple TEXT, curp_capturada TEXT, fecha_primer_faltante TEXT);
CREATE TABLE IF NOT EXISTS documento(
  id_documento INTEGER PRIMARY KEY AUTOINCREMENT, folio TEXT, tipo TEXT,
  archivo TEXT, tamano INTEGER, valido INTEGER, motivo_rechazo TEXT);
CREATE TABLE IF NOT EXISTS aviso(
  id_aviso INTEGER PRIMARY KEY AUTOINCREMENT, folio TEXT, num_control TEXT,
  tipo TEXT, canal TEXT, fecha_envio TEXT, detalle TEXT);
"""


def fmt(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def parse(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M:%S")


class BD(sqlite3.Connection):
    """Conexión que admite atributos extra (p. ej. la convocatoria activa)."""


def conectar(ruta=":memory:"):
    db = sqlite3.connect(ruta, check_same_thread=False, factory=BD)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


# ---------------------------------------------------------------- datos
def crear_convocatoria(db, nombre, apertura, cierre, promedio_minimo=8.0,
                       cupo=10, max_mb=2.0, dias_correccion=3,
                       ponderacion=(50, 40, 10), tipo="Beca institucional (simulada)"):
    cur = db.execute(
        "INSERT INTO convocatoria(nombre,tipo,fecha_apertura,fecha_cierre,"
        "promedio_minimo,cupo,documentos_requeridos,ponderacion,max_mb,"
        "dias_correccion) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (nombre, tipo, fmt(apertura), fmt(cierre), promedio_minimo, cupo,
         json.dumps(DOCS_OBLIGATORIOS), json.dumps(list(ponderacion)), max_mb,
         dias_correccion))
    db.commit()
    return cur.lastrowid


def agregar_alumno(db, num_control, nombre, curp, carrera="ISC", semestre=5,
                   inscrito=True, promedio=9.0, adeudo=False,
                   beca_incompatible=False, socio=60.0, otros=50.0,
                   periodo="2026-2"):
    db.execute("INSERT OR REPLACE INTO alumno VALUES(?,?,?,?,?,?)",
               (num_control, nombre, curp, f"l{num_control}@matehuala.example",
                carrera, semestre))
    db.execute("DELETE FROM dato_escolar WHERE num_control=?", (num_control,))
    db.execute("INSERT INTO dato_escolar VALUES(?,?,?,?,?,?,?,?)",
               (num_control, periodo, int(inscrito), promedio, int(adeudo),
                int(beca_incompatible), socio, otros))
    db.commit()


def generar_curp(rng):
    L = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    cons = "BCDFGHJKLMNPQRSTVWXYZ"
    return (rng.choice(L) + rng.choice("AEIOU") + rng.choice(L) + rng.choice(L)
            + f"{rng.randint(0, 99):02d}{rng.randint(1, 12):02d}{rng.randint(1, 28):02d}"
            + rng.choice("HM") + "SP" + "".join(rng.choice(cons) for _ in range(3))
            + rng.choice("0123456789") + str(rng.randint(0, 9)))


def sembrar_alumnos(db, n=30, semilla=7):
    """Crea n alumnos INVENTADOS (sin datos reales de personas)."""
    rng = random.Random(semilla)
    for i in range(n):
        nc = f"2600{i + 1:04d}"
        agregar_alumno(
            db, nc, f"Alumno Prueba {i + 1:02d}", generar_curp(rng),
            semestre=rng.randint(2, 9), inscrito=rng.random() > 0.12,
            promedio=round(rng.uniform(7.0, 10.0), 1),
            adeudo=rng.random() < 0.1, socio=round(rng.uniform(20, 95), 1),
            otros=round(rng.uniform(0, 100), 1))


# ------------------------------------------------------------- utilidades
def _conv(db, id_conv):
    return db.execute("SELECT * FROM convocatoria WHERE id_convocatoria=?",
                      (id_conv,)).fetchone()


def registrar_aviso(db, tipo, ahora, num_control, folio=None, detalle=""):
    assert tipo in TIPOS_AVISO
    db.execute("INSERT INTO aviso(folio,num_control,tipo,canal,fecha_envio,detalle)"
               " VALUES(?,?,?,?,?,?)",
               (folio, num_control, tipo, "correo (simulado)", fmt(ahora), detalle))


def _nuevo_folio(db, anio):
    n = db.execute("SELECT COUNT(*) FROM solicitud WHERE folio LIKE ?",
                   (f"BEC-{anio}-%",)).fetchone()[0] + 1
    return f"BEC-{anio}-{n:04d}"


def _dato(db, num_control):
    return db.execute("SELECT * FROM dato_escolar WHERE num_control=?",
                      (num_control,)).fetchone()


def cumple_perfil(conv, dato):
    """RN1 y RN2: perfil que recibe la difusión."""
    return bool(dato["inscrito"]) and dato["promedio"] >= conv["promedio_minimo"]


# ------------------------------------------------------ paso 1: difundir
def difundir(db, id_conv, ahora):
    conv = _conv(db, id_conv)
    enviados = []
    for a in db.execute("SELECT * FROM alumno").fetchall():
        d = _dato(db, a["num_control"])
        if d and cumple_perfil(conv, d):
            registrar_aviso(db, "Difusión", ahora, a["num_control"],
                            detalle=f"Convocatoria: {conv['nombre']}")
            enviados.append(a["num_control"])
    db.commit()
    return enviados


# ------------------------------------------------ pasos 2, 3 y 4: solicitud
def validar_documentos(conv, docs, curp):
    """RN5 y RF3. Devuelve lista de (tipo, motivo) con lo que falta o es inválido."""
    max_bytes = int(conv["max_mb"] * 1024 * 1024)
    problemas, presentes = [], {}
    for d in docs:
        tipo = "ingresos" if d["tipo"] == "carta_bajo_protesta" else d["tipo"]
        presentes[tipo] = d
        if not str(d["archivo"]).lower().endswith(".pdf"):
            problemas.append((tipo, "solo se aceptan archivos PDF"))
        elif d["tamano"] > max_bytes:
            problemas.append((tipo, f"supera el máximo de {conv['max_mb']:g} MB"))
        elif tipo == "curp" and not CURP_RE.match((curp or "").upper()):
            problemas.append((tipo, "la CURP no tiene el formato oficial"))
    problemas_tipos = {t for t, _ in problemas}
    for req in json.loads(conv["documentos_requeridos"]):
        if req not in presentes and req not in problemas_tipos:
            problemas.append((req, "documento faltante"))
    return problemas


def recibir_solicitud(db, id_conv, num_control, curp, docs, ahora):
    """Recibe, valida y verifica una solicitud. Devuelve (folio, estatus, detalle)."""
    conv = _conv(db, id_conv)
    anio = parse(conv["fecha_apertura"]).year
    previa = db.execute("SELECT * FROM solicitud WHERE num_control=? AND "
                        "id_convocatoria=?", (num_control, id_conv)).fetchone()
    # RN7: fuera de plazo se rechaza sola
    if ahora > parse(conv["fecha_cierre"]) or ahora < parse(conv["fecha_apertura"]):
        folio = previa["folio"] if previa else _nuevo_folio(db, anio)
        if not previa:
            db.execute("INSERT INTO solicitud(folio,num_control,id_convocatoria,"
                       "fecha_envio,estatus,motivo_no_cumple,curp_capturada) "
                       "VALUES(?,?,?,?,?,?,?)",
                       (folio, num_control, id_conv, fmt(ahora), "Rechazada",
                        "fuera de plazo", curp))
            registrar_aviso(db, "No cumple", ahora, num_control, folio,
                            "Solicitud rechazada: fuera de plazo")
        db.commit()
        return folio, "Rechazada", "fuera de plazo"

    if previa:  # RN4: se conserva la última dentro del plazo
        if (previa["estatus"] == "Incompleta" and previa["fecha_primer_faltante"]
                and ahora > parse(previa["fecha_primer_faltante"])
                + timedelta(days=conv["dias_correccion"])):  # RN6
            db.execute("UPDATE solicitud SET estatus='Rechazada', motivo_no_cumple="
                       "'plazo de corrección vencido' WHERE folio=?", (previa["folio"],))
            registrar_aviso(db, "No cumple", ahora, num_control, previa["folio"],
                            "Plazo de corrección vencido")
            db.commit()
            return previa["folio"], "Rechazada", "plazo de corrección vencido"
        folio = previa["folio"]
        db.execute("DELETE FROM documento WHERE folio=?", (folio,))
        db.execute("UPDATE solicitud SET fecha_envio=?, curp_capturada=?, estatus="
                   "'Recibida', motivo_no_cumple=NULL WHERE folio=?",
                   (fmt(ahora), curp, folio))
        registrar_aviso(db, "Reemplazo", ahora, num_control, folio,
                        "Se conservó la última solicitud enviada (RN4)")
    else:
        folio = _nuevo_folio(db, anio)
        db.execute("INSERT INTO solicitud(folio,num_control,id_convocatoria,"
                   "fecha_envio,estatus,curp_capturada) VALUES(?,?,?,?,?,?)",
                   (folio, num_control, id_conv, fmt(ahora), "Recibida", curp))
        registrar_aviso(db, "Acuse", ahora, num_control, folio,
                        f"Solicitud recibida con folio {folio}")

    problemas = validar_documentos(conv, docs, curp)
    malos = {t for t, _ in problemas}
    for d in docs:
        tipo = "ingresos" if d["tipo"] == "carta_bajo_protesta" else d["tipo"]
        motivo = next((m for t, m in problemas if t == tipo), None)
        db.execute("INSERT INTO documento(folio,tipo,archivo,tamano,valido,"
                   "motivo_rechazo) VALUES(?,?,?,?,?,?)",
                   (folio, tipo, d["archivo"], d["tamano"],
                    0 if tipo in malos else 1, motivo))

    if problemas:  # paso 3a: pedir correcciones
        det = "; ".join(f"{t}: {m}" for t, m in problemas)
        db.execute("UPDATE solicitud SET estatus='Incompleta', "
                   "fecha_primer_faltante=COALESCE(fecha_primer_faltante,?) "
                   "WHERE folio=?", (fmt(ahora), folio))
        registrar_aviso(db, "Faltantes", ahora, num_control, folio, det)
        db.commit()
        return folio, "Incompleta", det

    return _verificar_requisitos(db, conv, folio, num_control, ahora)


def _verificar_requisitos(db, conv, folio, num_control, ahora):
    """Paso 4: RN1, RN2, RN3 y RN9 contra los datos escolares (D4)."""
    d = _dato(db, num_control)
    motivo = None
    if not d or not d["inscrito"]:
        motivo = "RN1: no está inscrito en el periodo vigente"
    elif d["promedio"] < conv["promedio_minimo"]:
        motivo = (f"RN2: promedio {d['promedio']:g} menor al mínimo "
                  f"{conv['promedio_minimo']:g}")
    elif d["adeudo"]:
        motivo = "RN3: tiene adeudos con el Tec"
    elif conv["prohibe_acumular"] and d["beca_incompatible"]:
        motivo = "RN9: cuenta con una beca incompatible"
    if motivo:
        db.execute("UPDATE solicitud SET estatus='No cumple', motivo_no_cumple=?"
                   " WHERE folio=?", (motivo, folio))
        registrar_aviso(db, "No cumple", ahora, num_control, folio, motivo)
        db.commit()
        return folio, "No cumple", motivo
    db.execute("UPDATE solicitud SET estatus='Cumple', motivo_no_cumple=NULL "
               "WHERE folio=?", (folio,))
    db.commit()
    return folio, "Cumple", ""


def enviar_recordatorios(db, ahora):
    """RN6: recordatorio a las 48 h para expedientes incompletos."""
    enviados = []
    for s in db.execute("SELECT * FROM solicitud WHERE estatus='Incompleta'").fetchall():
        limite = parse(s["fecha_primer_faltante"]) + timedelta(hours=48)
        ya = db.execute("SELECT 1 FROM aviso WHERE folio=? AND tipo='Recordatorio'",
                        (s["folio"],)).fetchone()
        if ahora >= limite and not ya:
            registrar_aviso(db, "Recordatorio", ahora, s["num_control"], s["folio"],
                            "Recuerda completar tu expediente")
            enviados.append(s["folio"])
    db.commit()
    return enviados


# ------------------------------------------------ paso 5: prelación al cierre
def calcular_puntaje(conv, dato):
    ps, pp, po = json.loads(conv["ponderacion"])  # RN8
    return round((ps * dato["condicion_socioeconomica"]
                  + pp * dato["promedio"] * 10 + po * dato["otros_criterios"]) / 100, 2)


def cerrar_convocatoria(db, id_conv, ahora):
    conv = _conv(db, id_conv)
    db.execute("UPDATE solicitud SET estatus='Rechazada', motivo_no_cumple="
               "'expediente incompleto al cierre' WHERE id_convocatoria=? AND "
               "estatus='Incompleta'", (id_conv,))
    filas = []
    for s in db.execute("SELECT * FROM solicitud WHERE id_convocatoria=? AND "
                        "estatus='Cumple'", (id_conv,)).fetchall():
        d = _dato(db, s["num_control"])
        filas.append((calcular_puntaje(conv, d), d["promedio"], s["fecha_envio"],
                      s["folio"]))
    # Desempate RN8: mayor promedio; si persiste, quien envió primero
    filas.sort(key=lambda f: (-f[0], -f[1], f[2]))
    for pos, (p, _, _, folio) in enumerate(filas, start=1):
        db.execute("UPDATE solicitud SET puntaje=?, posicion=? WHERE folio=?",
                   (p, pos, folio))
    db.commit()
    return [f[3] for f in filas]


def lista_prelacion(db, id_conv):
    return [dict(r) for r in db.execute(
        "SELECT folio,num_control,puntaje,posicion FROM solicitud WHERE "
        "id_convocatoria=? AND posicion IS NOT NULL ORDER BY posicion", (id_conv,))]


# ----------------------------------------- paso 6: aprobar, publicar y notificar
def aprobar_y_notificar(db, id_conv, ahora):
    """Única decisión humana: el comité aprueba la lista. RN10 y RN11."""
    conv = _conv(db, id_conv)
    db.execute("UPDATE convocatoria SET fecha_aprobacion=? WHERE id_convocatoria=?",
               (fmt(ahora), id_conv))
    for s in db.execute("SELECT * FROM solicitud WHERE id_convocatoria=? AND "
                        "posicion IS NOT NULL", (id_conv,)).fetchall():
        est = "Aprobada" if s["posicion"] <= conv["cupo"] else "Lista de espera"
        db.execute("UPDATE solicitud SET estatus=? WHERE folio=?", (est, s["folio"]))
        registrar_aviso(db, "Resultado", ahora, s["num_control"], s["folio"],
                        f"Resultado: {est}")
    db.commit()


def resultados_publicos(db, id_conv):
    """RN11: solo folio y estatus, nunca nombre ni datos personales."""
    return [dict(r) for r in db.execute(
        "SELECT folio, estatus, posicion FROM solicitud WHERE id_convocatoria=? "
        "AND estatus IN ('Aprobada','Lista de espera') ORDER BY posicion",
        (id_conv,))]


# ------------------------------------------------------ paso 7: reportes
def reporte_final(db, id_conv):
    conv = _conv(db, id_conv)
    cuenta = {e: db.execute("SELECT COUNT(*) FROM solicitud WHERE id_convocatoria=?"
                            " AND estatus=?", (id_conv, e)).fetchone()[0]
              for e in ESTATUS}
    total = db.execute("SELECT COUNT(*) FROM solicitud WHERE id_convocatoria=?",
                       (id_conv,)).fetchone()[0]
    dias = None
    if conv["fecha_aprobacion"]:
        dias = round((parse(conv["fecha_aprobacion"]) -
                      parse(conv["fecha_cierre"])).total_seconds() / 86400, 1)
    avisos = {t: db.execute("SELECT COUNT(*) FROM aviso WHERE tipo=?",
                            (t,)).fetchone()[0] for t in TIPOS_AVISO}
    return {"convocatoria": conv["nombre"], "recibidas": total, "por_estatus": cuenta,
            "dias_cierre_a_resultados": dias, "avisos_en_bitacora": avisos}
