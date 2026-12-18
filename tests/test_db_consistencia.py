"""La base queda alineada con archivos, Excel, correos y corridas (SQLite en memoria)."""
from __future__ import annotations

import os
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pandas as pd
from helpers import sesiones_sqlite_en_memoria
from sqlalchemy import func, select

from db import (
    boleta_repository,
    consistency,
    email_repository,
    file_repository,
    pipeline_repository,
    xml_repository,
)
from db import payment_repository as pagos
from db.key_builder import build_boleta_key
from db.models import (
    Archivo,
    Boleta,
    BoletaXmlData,
    Docente,
    EnvioEmail,
    Institucion,
    PipelineRun,
)
from db.period_label import etiqueta_periodo, leer_etiqueta, normalizar_mes
from db.solicitud_row import merge_solicitud_row

_MODULOS = (
    boleta_repository,
    consistency,
    email_repository,
    file_repository,
    pipeline_repository,
    xml_repository,
    pagos,
)


def _fila(**extra):
    base = {
        "EMPLID": "11111111-1",
        "RUT_SIN_DV": "11111111",
        "LOCATION": 114,
        "RUT RAZON": "65175242-6",
        "NOMBRE RAZON": "CFT DE PRUEBA",
        "DireccionRazon": "Calle 1",
        "GLOSA": "Honorarios",
        "CUS_TOT_HON": 100000,
        "Email_Docente": "docente@ejemplo.cl",
        "Estado_Recepcion": "RECIBIDO",
        "archivo_xml": "bhe_11111111-10.xml",
        "numeroBoleta_XML": 10.0,
        "rutEmisorCompleto_XML": "11111111-1",
        "rutReceptorCompleto_XML": "65175242-6",
        "fechaBoleta_XML": 20261201.0,
        "totalHonorarios_XML": 100000.0,
        "liquidoHonorarios_XML": 84750.0,
        "impuestoHonorarios_XML": 15250.0,
        "porcentajeImpuesto_XML": 15.25,
        "descripcionLinea_XML": "Honorarios",
        "Observaciones_XML": "OK",
    }
    base.update(extra)
    return base


class BaseDeDatosTest(unittest.TestCase):
    def setUp(self):
        self.Session = sesiones_sqlite_en_memoria()
        self._parches = [patch.object(m, "SessionLocal", self.Session) for m in _MODULOS]
        for p in self._parches:
            p.start()
        self.tmp = tempfile.TemporaryDirectory()
        self.raiz = self.tmp.name
        self.carpeta = os.path.join(self.raiz, "2026", "Diciembre")
        os.makedirs(self.carpeta)
        p = patch.object(file_repository, "raiz_datos", return_value=self.raiz)
        p.start()
        self._parches.append(p)
        self.periodo_id = file_repository.get_or_create_periodo(2026, 12, "Diciembre")
        with self.Session() as s:
            s.add(Docente(rut="11111111-1", nombre_completo="Docente Prueba"))
            s.commit()

    def tearDown(self):
        for p in self._parches:
            p.stop()
        self.tmp.cleanup()

    def _archivo(self, nombre: str, contenido: bytes = b"<xml/>") -> str:
        ruta = os.path.join(self.carpeta, nombre)
        with open(ruta, "wb") as f:
            f.write(contenido)
        return ruta

    def _guardar_boleta(self, fila: dict):
        return boleta_repository.upsert_boleta_recepcion(
            periodo_id=self.periodo_id,
            boleta_key=build_boleta_key(fila),
            recepcion_status="RECIBIDO_OK" if fila.get("numeroBoleta_XML") else "NO_RECIBIDO",
            emplid=fila.get("EMPLID"),
            rut_sin_dv=fila.get("RUT_SIN_DV"),
            rut_razon=fila.get("RUT RAZON"),
            estado_recepcion=fila.get("Estado_Recepcion"),
            observaciones_recepcion=None,
            glosa=fila.get("GLOSA"),
            monto_bruto=fila.get("CUS_TOT_HON"),
            archivo_xml=fila.get("archivo_xml") or None,
            solicitud_row=fila,
        )

    def _contar(self, modelo, *condiciones) -> int:
        with self.Session() as s:
            return s.execute(select(func.count()).select_from(modelo).where(*condiciones)).scalar_one()


class EtiquetaPeriodoTest(unittest.TestCase):
    def test_formatos_antiguos_se_unifican(self):
        self.assertEqual(leer_etiqueta("2026-DICIEMBRE"), (2026, "Diciembre"))
        self.assertEqual(leer_etiqueta("Diciembre-2026"), (2026, "Diciembre"))
        self.assertEqual(leer_etiqueta("Diciembre 2026"), (2026, "Diciembre"))
        self.assertEqual(etiqueta_periodo("2026", "DICIEMBRE"), "2026-Diciembre")
        self.assertEqual(normalizar_mes("setiembre"), "Septiembre")
        self.assertIsNone(leer_etiqueta("sin fecha"))


class MergeSolicitudTest(unittest.TestCase):
    def test_columna_operativa_vacia_en_excel_se_limpia(self):
        antes = {"DESCR": "A", "numeroBoleta_XML": 10, "Observaciones": "OK"}
        despues = merge_solicitud_row(antes, {"DESCR": "", "numeroBoleta_XML": None, "Observaciones": ""})
        self.assertEqual(despues["DESCR"], "A")
        self.assertIsNone(despues["numeroBoleta_XML"])
        self.assertIsNone(despues["Observaciones"])

    def test_columna_ausente_no_se_toca(self):
        despues = merge_solicitud_row({"numeroBoleta_XML": 10}, {"DESCR": "B"})
        self.assertEqual(despues["numeroBoleta_XML"], 10)


class ArchivosTest(BaseDeDatosTest):
    def test_guardar_dos_veces_deja_una_fila_relativa_con_hash(self):
        ruta = self._archivo("bhe_11111111-10.xml")
        for _ in range(3):
            self.assertTrue(
                file_repository.save_archivo_event(
                    periodo_id=self.periodo_id,
                    tipo_archivo="XML",
                    nombre_original="bhe_11111111-10.xml",
                    ruta_relativa=ruta,
                )
            )
        with self.Session() as s:
            filas = list(s.execute(select(Archivo)).scalars())
        self.assertEqual(len(filas), 1)
        self.assertEqual(filas[0].ruta_relativa, "2026/Diciembre/bhe_11111111-10.xml")
        self.assertEqual(len(filas[0].hash_sha256), 64)
        self.assertEqual(filas[0].tamano_bytes, 6)

    def test_sincronizar_carpeta_registra_cada_archivo_una_vez(self):
        self._archivo("bhe_1-1.xml")
        self._archivo("bhe_1-1.pdf", b"%PDF")
        self._archivo("notas.txt", b"x")
        primera = file_repository.sincronizar_archivos_del_mes(self.periodo_id, self.carpeta, raiz=self.raiz)
        segunda = file_repository.sincronizar_archivos_del_mes(self.periodo_id, self.carpeta, raiz=self.raiz)
        self.assertEqual(primera["nuevos"], 2)
        self.assertEqual(segunda["nuevos"], 0)
        self.assertEqual(self._contar(Archivo), 2)


class BoletaTest(BaseDeDatosTest):
    def test_boleta_queda_con_institucion_archivos_y_xml(self):
        self._archivo("bhe_11111111-10.xml")
        self._archivo("bhe_11111111-10.pdf", b"%PDF")
        file_repository.sincronizar_archivos_del_mes(self.periodo_id, self.carpeta, raiz=self.raiz)

        boleta_id = self._guardar_boleta(_fila())
        self.assertIsInstance(boleta_id, int)
        with self.Session() as s:
            boleta = s.get(Boleta, boleta_id)
            inst = s.get(Institucion, boleta.institucion_id)
            self.assertEqual((inst.codigo_location, inst.tipo), ("114", "CFT"))
            ligados = {a.tipo_archivo for a in s.execute(select(Archivo).where(Archivo.boleta_id == boleta_id)).scalars()}
            self.assertEqual(ligados, {"XML", "PDF"})
            xml = s.execute(select(BoletaXmlData).where(BoletaXmlData.boleta_id == boleta_id)).scalar_one()
            self.assertEqual(xml.numero_boleta, "10")
            self.assertEqual(xml.fecha_boleta, "20261201")
            self.assertEqual(xml.rut_emisor, "111111111")
            self.assertIsNotNone(xml.archivo_id)

    def test_location_508_es_ip_y_no_duplica_institucion(self):
        self._guardar_boleta(_fila(LOCATION="508.0", EMPLID="2-2", RUT_SIN_DV="2"))
        self._guardar_boleta(_fila(LOCATION=508, EMPLID="3-3", RUT_SIN_DV="3"))
        with self.Session() as s:
            insts = list(s.execute(select(Institucion)).scalars())
        self.assertEqual([(i.codigo_location, i.tipo) for i in insts], [("508", "IP")])

    def test_si_el_excel_limpia_el_xml_la_base_tambien(self):
        self._archivo("bhe_11111111-10.xml")
        file_repository.sincronizar_archivos_del_mes(self.periodo_id, self.carpeta, raiz=self.raiz)
        boleta_id = self._guardar_boleta(_fila())
        self.assertEqual(self._contar(BoletaXmlData), 1)

        limpia = _fila(archivo_xml="", numeroBoleta_XML=None, Estado_Recepcion="NO RECIBIDO")
        self.assertEqual(self._guardar_boleta(limpia), boleta_id)
        self.assertEqual(self._contar(BoletaXmlData), 0)
        self.assertEqual(self._contar(Archivo, Archivo.boleta_id == boleta_id), 0)


class CorreosTest(BaseDeDatosTest):
    def test_correo_queda_ligado_a_periodo_boleta_y_docente(self):
        boleta_id = self._guardar_boleta(_fila())
        self.assertTrue(
            email_repository.save_email_event(
                tipo_envio="recepcion_ok",
                to_email="docente@ejemplo.cl",
                subject="x",
                estado="ENVIADO",
                year="2026",
                month="DICIEMBRE",
                fila=_fila(),
            )
        )
        with self.Session() as s:
            envio = s.execute(select(EnvioEmail)).scalar_one()
        self.assertEqual(envio.periodo_label, "2026-Diciembre")
        self.assertEqual(envio.periodo_id, self.periodo_id)
        self.assertEqual(envio.boleta_id, boleta_id)
        self.assertIsNotNone(envio.docente_id)
        self.assertIsNotNone(envio.sent_at)

    def test_etiqueta_antigua_tambien_liga_el_periodo(self):
        email_repository.save_email_event(
            tipo_envio="pago", to_email="a@b.cl", estado="ERROR", periodo_label="Diciembre 2026"
        )
        with self.Session() as s:
            envio = s.execute(select(EnvioEmail)).scalar_one()
        self.assertEqual((envio.periodo_label, envio.periodo_id), ("2026-Diciembre", self.periodo_id))
        self.assertIsNone(envio.boleta_id)


class CorridasTest(BaseDeDatosTest):
    def test_paso_web_queda_registrado_y_cerrado(self):
        run_id, stage_id = pipeline_repository.iniciar_ejecucion_paso(
            run_id="web-abc", year=2026, month="Diciembre", stage_num=5,
            stage_name="Recepción", mode="WEB",
        )
        pipeline_repository.terminar_ejecucion_paso(
            run_id, stage_id, status="OK", result={"ok": True, "stats": {"sent": 3, "failed": 1}}
        )
        with self.Session() as s:
            run = s.get(PipelineRun, run_id)
            self.assertEqual((run.status, run.period_label, run.mode), ("OK", "2026-Diciembre", "WEB"))
            etapa = run.stages[0]
            self.assertEqual((etapa.stage_num, etapa.status, etapa.rows_ok, etapa.rows_error), (5, "OK", 3, 1))

    def test_paso_0_no_se_registra_dos_veces(self):
        self.assertEqual(
            pipeline_repository.iniciar_ejecucion_paso(
                run_id="web-0", year=2026, month="Diciembre", stage_num=0, stage_name="x", mode="WEB"
            ),
            (None, None),
        )

    def test_cierra_colgadas_del_servidor_y_viejas_de_consola(self):
        with self.Session() as s:
            s.add_all(
                [
                    PipelineRun(run_id="web-1", mode="WEB", status="RUNNING"),
                    PipelineRun(
                        run_id="cli-viejo", mode="SCRIPT_0", status="RUNNING",
                        started_at=datetime.now(UTC) - timedelta(days=3),
                    ),
                    PipelineRun(run_id="cli-nuevo", mode="INTERACTIVO", status="RUNNING", started_at=datetime.now(UTC)),
                ]
            )
            s.commit()
        self.assertEqual(pipeline_repository.cerrar_corridas_colgadas(), 2)
        with self.Session() as s:
            estados = {r.run_id: r.status for r in s.execute(select(PipelineRun)).scalars()}
        self.assertEqual(estados, {"web-1": "INTERRUMPIDO", "cli-viejo": "INTERRUMPIDO", "cli-nuevo": "RUNNING"})


class EstadoPagoTest(BaseDeDatosTest):
    def _dos_boletas(self):
        a = self._guardar_boleta(_fila(archivo_xml="bhe_11111111-10.xml", numeroBoleta_XML=10))
        b = self._guardar_boleta(
            _fila(archivo_xml="bhe_11111111-11.xml", numeroBoleta_XML=11, CUS_TOT_HON=50000)
        )
        return a, b

    def _estados(self):
        with self.Session() as s:
            return {
                b.id: (b.estado_pago, b.observaciones_pago)
                for b in s.execute(select(Boleta)).scalars()
            }

    def test_rut_y_folio_se_normalizan(self):
        self.assertEqual(pagos.rut_cuerpo("11.111.111-1"), "11111111")
        self.assertEqual(pagos.rut_cuerpo("111111111"), "11111111")
        self.assertEqual(pagos.rut_cuerpo("7654321-K"), "7654321")
        self.assertEqual(pagos.folio(11.0), "11")
        self.assertEqual(pagos.estado_desde_correo("⏭ Omitido por idempotencia"), pagos.PAGADO_AVISADO)
        self.assertEqual(pagos.estado_desde_correo("❌ Error: x"), pagos.PAGADO_AVISO_ERROR)
        self.assertEqual(pagos.estado_desde_correo(""), pagos.PAGADO_SIN_AVISO)

    def test_marca_solo_la_boleta_pagada_y_limpia_si_sale_de_pagos(self):
        a, b = self._dos_boletas()
        hoja = pd.DataFrame(
            [
                {"ID": "11111111-1", "Número Boleta": 11.0, "LÍQUIDO": 42375, "Correo Enviado": ""},
                {"ID": "22222222-2", "Número Boleta": 5, "LÍQUIDO": 1000, "Correo Enviado": ""},
            ]
        )
        stats = pagos.project_pagos_dataframe(year=2026, month="Diciembre", df=hoja)
        self.assertEqual((stats["updated"], stats["sin_boleta"]), (1, 1))
        estados = self._estados()
        self.assertEqual(estados[a], (None, None))
        self.assertEqual(estados[b][0], pagos.PAGADO_SIN_AVISO)
        self.assertIn("$42.375", estados[b][1])

        hoja.loc[0, "Correo Enviado"] = "✅ Enviado"
        pagos.project_pagos_dataframe(year=2026, month="Diciembre", df=hoja, fecha_pago="05/01/2027")
        pagos.project_pagos_dataframe(year=2026, month="Diciembre", df=hoja)
        estado, obs = self._estados()[b]
        self.assertEqual(estado, pagos.PAGADO_AVISADO)
        self.assertIn("fecha 05/01/2027", obs)

        stats = pagos.project_pagos_dataframe(year=2026, month="Diciembre", df=hoja.iloc[1:])
        self.assertEqual(stats["limpiadas"], 1)
        self.assertEqual(self._estados()[b], (None, None))

    def test_sin_numero_usa_la_unica_boleta_recibida(self):
        boleta_id = self._guardar_boleta(_fila())
        hoja = pd.DataFrame([{"ID": "111111111", "Número Boleta": "", "LÍQUIDO": 1}])
        pagos.project_pagos_dataframe(year=2026, month="Diciembre", df=hoja)
        self.assertEqual(self._estados()[boleta_id][0], pagos.PAGADO_SIN_AVISO)
        self.assertEqual(pagos.buscar_boleta_pagada(2026, "Diciembre", "11111111-1", None)[0], boleta_id)

    def test_numero_distinto_no_marca_otra_boleta(self):
        self._dos_boletas()
        hoja = pd.DataFrame([{"ID": "11111111-1", "Número Boleta": 99, "LÍQUIDO": 1}])
        stats = pagos.project_pagos_dataframe(year=2026, month="Diciembre", df=hoja)
        self.assertEqual((stats["updated"], stats["sin_boleta"]), (0, 1))


class ConsistenciaTest(BaseDeDatosTest):
    def test_reparar_alinea_y_avisa_boletas_que_sobran(self):
        self._archivo("bhe_11111111-10.xml")
        self._archivo("bhe_11111111-10.pdf", b"%PDF")
        pd.DataFrame([_fila()]).to_excel(os.path.join(self.carpeta, "Solicitud.xlsx"), index=False)
        self._guardar_boleta(_fila(EMPLID="9-9", RUT_SIN_DV="9", archivo_xml="", numeroBoleta_XML=None))

        reporte = consistency.reparar_y_revisar(2026, "Diciembre", raiz=self.raiz)
        self.assertEqual(reporte["reparado"]["archivos"]["en_carpeta"], 2)
        self.assertEqual(reporte["reparado"]["boletas"], {"projected": 1, "failed": 0})
        self.assertEqual(reporte["avisos"], ["La base tiene 1 boleta(s) que ya no están en la Solicitud."])

        again = consistency.reparar_y_revisar(2026, "diciembre", raiz=self.raiz)
        self.assertEqual(again["reparado"]["archivos"]["nuevos"], 0)
        self.assertEqual(self._contar(Archivo), 2)
        self.assertEqual(self._contar(BoletaXmlData), 1)


    def test_sin_desvios_no_reproyecta_y_con_desvio_si(self):
        self._archivo("bhe_11111111-10.xml")
        ruta = os.path.join(self.carpeta, "Solicitud.xlsx")
        pd.DataFrame([_fila()]).to_excel(ruta, index=False)
        primera = consistency.reparar_y_revisar(2026, "Diciembre", raiz=self.raiz)
        self.assertIn("boletas", primera["reparado"])

        segunda = consistency.reparar_y_revisar(2026, "Diciembre", raiz=self.raiz)
        self.assertNotIn("boletas", segunda["reparado"])
        self.assertEqual(segunda["avisos"], [])

        pd.DataFrame([_fila(Observaciones="corregida")]).to_excel(ruta, index=False)
        tercera = consistency.reparar_y_revisar(2026, "Diciembre", raiz=self.raiz)
        self.assertEqual(tercera["reparado"]["boletas"], {"projected": 1, "failed": 0})
        with self.Session() as s:
            self.assertEqual(s.execute(select(Boleta.observaciones_recepcion)).scalar_one(), "corregida")


class ProyeccionLoteTest(BaseDeDatosTest):
    def test_una_fila_que_falla_no_tumba_las_demas(self):
        from sqlalchemy.exc import SQLAlchemyError

        from db import institucion_repository, period_projector

        original = institucion_repository.asegurar_institucion

        def _falla_508(session, fila, cache=None):
            if str((fila or {}).get("LOCATION")) == "508":
                raise SQLAlchemyError("falla simulada")
            return original(session, fila, cache=cache)

        filas = [
            _fila(),
            _fila(EMPLID="2-2", RUT_SIN_DV="2", LOCATION=508),
            _fila(EMPLID="3-3", RUT_SIN_DV="3", archivo_xml="", numeroBoleta_XML=None),
        ]
        ids: list[int] = []
        with patch.object(period_projector.file_repository, "SessionLocal", self.Session), patch.object(
            institucion_repository, "asegurar_institucion", _falla_508
        ):
            stats = period_projector.project_solicitud_rows(
                year=2026, month_num=12, month_name="Diciembre", rows=filas, ids_out=ids
            )
        self.assertEqual(stats, {"projected": 2, "failed": 1})
        self.assertEqual(self._contar(Boleta), 2)
        self.assertEqual(len(set(ids)), 2)


class HashIncrementalTest(BaseDeDatosTest):
    def test_solo_recalcula_si_cambia_el_archivo(self):
        ruta = self._archivo("bhe_1-1.xml")
        llamadas = []
        original = file_repository.hash_y_tamano

        def _contar(r):
            llamadas.append(r)
            return original(r)

        with patch.object(file_repository, "hash_y_tamano", _contar):
            file_repository.sincronizar_archivos_del_mes(self.periodo_id, self.carpeta, raiz=self.raiz)
            file_repository.sincronizar_archivos_del_mes(self.periodo_id, self.carpeta, raiz=self.raiz)
            self.assertEqual(len(llamadas), 1)
            with open(ruta, "wb") as f:
                f.write(b"<xml>otro</xml>")
            file_repository.sincronizar_archivos_del_mes(self.periodo_id, self.carpeta, raiz=self.raiz)
        self.assertEqual(len(llamadas), 2)
        with self.Session() as s:
            self.assertEqual(s.execute(select(Archivo.tamano_bytes)).scalar_one(), 15)


class ConcurrenciaTest(BaseDeDatosTest):
    def test_periodo_creado_por_otro_proceso_se_reutiliza(self):
        from db.models import Periodo

        fabrica = self.Session
        estado = {"primera": True}

        def _sesion_con_carrera():
            s = fabrica()
            commit_original = s.commit

            def _commit():
                if estado.pop("primera", False):
                    with fabrica() as otra:
                        otra.add(Periodo(anio=2027, mes_num=1, mes_nombre="Enero", estado="abierto"))
                        otra.commit()
                commit_original()

            s.commit = _commit
            return s

        with patch.object(file_repository, "SessionLocal", _sesion_con_carrera):
            periodo_id = file_repository.get_or_create_periodo(2027, 1, "Enero")
        with self.Session() as s:
            ids = [p.id for p in s.execute(select(Periodo).where(Periodo.anio == 2027)).scalars()]
        self.assertEqual(ids, [periodo_id])


if __name__ == "__main__":
    unittest.main()
