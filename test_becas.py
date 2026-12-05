"""Pruebas de aceptación: los 9 casos de la guía (sección 10) y los criterios
«se cumple si…» de RF1, RF2, RF3, RF4, RF5, RF6, RF7, RF8, RF9 y RNF1 a RNF3."""
from datetime import datetime, timedelta

import pytest

import becas

APERTURA = datetime(2026, 12, 1, 8, 0)
CIERRE = datetime(2026, 12, 11, 15, 0)
ENVIO = datetime(2026, 12, 5, 10, 0)
CURP_OK = "GOMA900101HSPMRL09"
MB = 1024 * 1024


def docs_completos(**cambios):
    base = {"curp": ("curp.pdf", 200_000), "identificacion": ("ine.pdf", 300_000),
            "comprobante_domicilio": ("luz.pdf", 400_000),
            "ingresos": ("ingresos.pdf", 250_000)}
    base.update(cambios)
    return [{"tipo": t, "archivo": a, "tamano": s} for t, (a, s) in base.items()
            if a is not None]


@pytest.fixture()
def db():
    d = becas.conectar()
    d.conv = becas.crear_convocatoria(d, "Beca institucional (simulada) 2026-2",
                                      APERTURA, CIERRE, cupo=2)
    return d


def alta(db, nc, **kw):
    becas.agregar_alumno(db, nc, f"Alumno Prueba {nc[-2:]}", CURP_OK, **kw)


def enviar(db, nc, docs=None, curp=CURP_OK, cuando=ENVIO):
    return becas.recibir_solicitud(db, db.conv, nc, curp,
                                   docs if docs is not None else docs_completos(),
                                   cuando)


def avisos(db, folio, tipo):
    return db.execute("SELECT detalle FROM aviso WHERE folio=? AND tipo=?",
                      (folio, tipo)).fetchall()


# Caso 1
def test_caso1_cumple_y_entra_a_prelacion(db):
    alta(db, "26000001", promedio=9.1)
    folio, est, _ = enviar(db, "26000001")
    assert est == "Cumple"
    becas.cerrar_convocatoria(db, db.conv, CIERRE + timedelta(hours=1))
    assert [f["folio"] for f in becas.lista_prelacion(db, db.conv)] == [folio]


# Caso 2 (y RF4)
def test_caso2_sin_ingresos_avisa_y_recuerda_a_las_48h(db):
    alta(db, "26000002")
    folio, est, det = enviar(db, "26000002", docs_completos(ingresos=(None, 0)))
    assert est == "Incompleta" and "ingresos" in det
    assert len(avisos(db, folio, "Faltantes")) == 1
    assert becas.enviar_recordatorios(db, ENVIO + timedelta(hours=47)) == []
    assert becas.enviar_recordatorios(db, ENVIO + timedelta(hours=48)) == [folio]
    assert becas.enviar_recordatorios(db, ENVIO + timedelta(hours=60)) == []  # una vez


# Caso 3
def test_caso3_curp_con_un_caracter_de_menos(db):
    alta(db, "26000003")
    folio, est, det = enviar(db, "26000003", curp=CURP_OK[:-1])
    assert est == "Incompleta"
    fila = db.execute("SELECT valido, motivo_rechazo FROM documento WHERE folio=? "
                      "AND tipo='curp'", (folio,)).fetchone()
    assert fila["valido"] == 0 and "formato oficial" in fila["motivo_rechazo"]


# Caso 4
def test_caso4_promedio_74_no_cumple_rn2(db):
    alta(db, "26000004", promedio=7.4)
    folio, est, det = enviar(db, "26000004")
    assert est == "No cumple" and det.startswith("RN2")
    assert len(avisos(db, folio, "No cumple")) == 1


# Caso 5
def test_caso5_inscrito_con_adeudo_no_cumple_rn3(db):
    alta(db, "26000005", adeudo=True)
    folio, est, det = enviar(db, "26000005")
    assert est == "No cumple" and det.startswith("RN3")


# Caso 6
def test_caso6_dos_solicitudes_se_conserva_la_ultima_rn4(db):
    alta(db, "26000006")
    f1, _, _ = enviar(db, "26000006", docs_completos(ingresos=(None, 0)))
    f2, est, _ = enviar(db, "26000006", cuando=ENVIO + timedelta(hours=5))
    assert f1 == f2 and est == "Cumple"
    n = db.execute("SELECT COUNT(*) FROM solicitud WHERE num_control='26000006'"
                   ).fetchone()[0]
    assert n == 1
    assert len(avisos(db, f1, "Reemplazo")) == 1
    docs = db.execute("SELECT COUNT(*) FROM documento WHERE folio=?", (f1,)).fetchone()[0]
    assert docs == 4  # solo los de la última solicitud


# Caso 7
def test_caso7_despues_del_cierre_rechazo_automatico_rn7(db):
    alta(db, "26000007")
    folio, est, det = enviar(db, "26000007", cuando=CIERRE + timedelta(minutes=1))
    assert est == "Rechazada" and "fuera de plazo" in det
    assert len(avisos(db, folio, "No cumple")) == 1


# Caso 8
def test_caso8_empate_de_puntaje_gana_mayor_promedio_rn8(db):
    # Puntaje A = 0.5*70 + 0.4*90 + 0.1*50 = 76.0 ; B = 0.5*71.6 + 0.4*88 + 0.1*50 = 76.0
    alta(db, "26000008", promedio=9.0, socio=70.0, otros=50.0)
    alta(db, "26000018", promedio=8.8, socio=71.6, otros=50.0)
    fb, _, _ = enviar(db, "26000018", cuando=ENVIO)               # B envía primero
    fa, _, _ = enviar(db, "26000008", cuando=ENVIO + timedelta(hours=1))
    becas.cerrar_convocatoria(db, db.conv, CIERRE + timedelta(hours=1))
    lista = becas.lista_prelacion(db, db.conv)
    assert lista[0]["puntaje"] == lista[1]["puntaje"] == 76.0
    assert [f["folio"] for f in lista] == [fa, fb]  # A tiene mayor promedio


# Caso 9
def test_caso9_mas_solicitudes_que_cupo_lista_de_espera_rn10(db):
    for i, prom in enumerate([9.8, 9.5, 9.2, 8.9, 8.5], start=1):
        alta(db, f"2600010{i}", promedio=prom, socio=50.0, otros=50.0)
        enviar(db, f"2600010{i}")
    becas.cerrar_convocatoria(db, db.conv, CIERRE + timedelta(hours=1))
    becas.aprobar_y_notificar(db, db.conv, CIERRE + timedelta(days=1))
    est = [r["estatus"] for r in db.execute(
        "SELECT estatus FROM solicitud ORDER BY posicion").fetchall()]
    assert est == ["Aprobada", "Aprobada", "Lista de espera", "Lista de espera",
                   "Lista de espera"]


# RF1: con 30 alumnos de prueba, solo los que cumplen RN1 y RN2 reciben el correo
def test_rf1_difusion_solo_a_quienes_cumplen_perfil(db):
    becas.sembrar_alumnos(db, 30)
    enviados = becas.difundir(db, db.conv, APERTURA)
    esperados = [r["num_control"] for r in db.execute(
        "SELECT num_control FROM dato_escolar WHERE inscrito=1 AND promedio>=8.0")]
    assert sorted(enviados) == sorted(esperados)
    assert 0 < len(enviados) < 30
    assert db.execute("SELECT COUNT(*) FROM aviso WHERE tipo='Difusión'"
                      ).fetchone()[0] == len(enviados)


# RF2: folio distinto para cada solicitud y acuse
def test_rf2_folio_unico_y_acuse(db):
    for nc in ("26000201", "26000202", "26000203"):
        alta(db, nc)
    folios = [enviar(db, nc)[0] for nc in ("26000201", "26000202", "26000203")]
    assert len(set(folios)) == 3
    assert all(f.startswith("BEC-2026-") for f in folios)
    assert all(len(avisos(db, f, "Acuse")) == 1 for f in folios)


# RF3: un PDF de 5 MB o una CURP mal escrita se marcan como faltante con su motivo
def test_rf3_pdf_de_5mb_se_marca_con_motivo(db):
    alta(db, "26000301")
    folio, est, det = enviar(db, "26000301",
                             docs_completos(comprobante_domicilio=("luz.pdf", 5 * MB)))
    assert est == "Incompleta" and "supera el máximo de 2 MB" in det


def test_rf3_formato_distinto_de_pdf(db):
    alta(db, "26000302")
    _, est, det = enviar(db, "26000302",
                         docs_completos(identificacion=("ine.jpg", 100_000)))
    assert est == "Incompleta" and "PDF" in det


# RF5: los 3 casos que no cumplen (promedio, adeudo, no inscrito) con motivo correcto
def test_rf5_no_inscrito_no_cumple_rn1(db):
    alta(db, "26000501", inscrito=False)
    _, est, det = enviar(db, "26000501")
    assert est == "No cumple" and det.startswith("RN1")


# RF7: la lista coincide con el cálculo hecho a mano
def test_rf7_puntaje_igual_al_calculo_manual(db):
    alta(db, "26000701", promedio=9.0, socio=80.0, otros=40.0)
    enviar(db, "26000701")
    becas.cerrar_convocatoria(db, db.conv, CIERRE + timedelta(hours=1))
    # 0.5*80 + 0.4*90 + 0.1*40 = 40 + 36 + 4 = 80.0
    assert becas.lista_prelacion(db, db.conv)[0]["puntaje"] == 80.0


# RF8: nadie recibe resultado antes de que el comité apruebe
def test_rf8_resultado_solo_despues_de_aprobar(db):
    alta(db, "26000801")
    folio, _, _ = enviar(db, "26000801")
    becas.cerrar_convocatoria(db, db.conv, CIERRE + timedelta(hours=1))
    assert avisos(db, folio, "Resultado") == []
    assert becas.resultados_publicos(db, db.conv) == []
    becas.aprobar_y_notificar(db, db.conv, CIERRE + timedelta(days=1))
    assert len(avisos(db, folio, "Resultado")) == 1


# RN11 / RNF1: la lista pública no muestra nombres ni datos personales
def test_rn11_lista_publica_sin_datos_personales(db):
    alta(db, "26000901")
    enviar(db, "26000901")
    becas.cerrar_convocatoria(db, db.conv, CIERRE + timedelta(hours=1))
    becas.aprobar_y_notificar(db, db.conv, CIERRE + timedelta(days=1))
    publico = becas.resultados_publicos(db, db.conv)
    assert set(publico[0].keys()) == {"folio", "estatus", "posicion"}


# RF9: el reporte trae recibidas, incompletas, aprobadas, en espera y tiempos
def test_rf9_reporte_final_con_indicadores(db):
    alta(db, "26001001")
    alta(db, "26001002")
    enviar(db, "26001001")
    enviar(db, "26001002", docs_completos(ingresos=(None, 0)))
    becas.cerrar_convocatoria(db, db.conv, CIERRE)
    becas.aprobar_y_notificar(db, db.conv, CIERRE + timedelta(days=1))
    r = becas.reporte_final(db, db.conv)
    assert r["recibidas"] == 2
    assert r["por_estatus"]["Aprobada"] == 1
    assert r["por_estatus"]["Rechazada"] == 1  # incompleta al cierre
    assert r["dias_cierre_a_resultados"] == 1.0


# RNF3: cada aviso enviado queda en la bitácora con fecha y tipo
def test_rnf3_bitacora_con_fecha_y_tipo(db):
    alta(db, "26001101", promedio=7.0)
    enviar(db, "26001101")
    filas = db.execute("SELECT tipo, fecha_envio FROM aviso").fetchall()
    assert {f["tipo"] for f in filas} == {"Acuse", "No cumple"}
    assert all(f["fecha_envio"] for f in filas)
