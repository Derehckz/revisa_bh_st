"""Log por sesión de etapa: no toca los handlers ajenos ni mezcla hilos."""
from __future__ import annotations

import logging
import threading

from stages.session_log import log_de_etapa, silenciar_hilo_actual


def test_no_quita_handlers_existentes_y_limpia_los_propios(tmp_path):
    raiz = logging.getLogger()
    ajeno = logging.NullHandler()
    raiz.addHandler(ajeno)
    try:
        antes = list(raiz.handlers)
        with log_de_etapa(str(tmp_path / "logs" / "etapa.log")):
            assert ajeno in raiz.handlers
            assert len(raiz.handlers) == len(antes) + 2
            logging.info("mensaje de la etapa")
        assert raiz.handlers == antes
    finally:
        raiz.removeHandler(ajeno)
    assert "mensaje de la etapa" in (tmp_path / "logs" / "etapa.log").read_text(encoding="utf-8")
    assert (tmp_path / "logs" / "etapa.jsonl").read_text(encoding="utf-8").strip()


def test_silenciar_hilo_actual_no_apaga_los_otros_hilos(tmp_path):
    ruta = tmp_path / "logs" / "otro.log"
    en_silencio = threading.Event()
    listo = threading.Event()

    def otra_etapa() -> None:
        with log_de_etapa(str(ruta)):
            en_silencio.wait(5)
            logging.warning("el otro hilo sigue registrando")
        listo.set()

    hilo = threading.Thread(target=otra_etapa)
    hilo.start()
    capturados: list[str] = []
    captura = logging.Handler()
    captura.emit = lambda record: capturados.append(record.getMessage())
    raiz = logging.getLogger()
    raiz.addHandler(captura)
    try:
        with silenciar_hilo_actual():
            logging.warning("vista previa silenciada")
            logging.getLogger("modulo.hijo").warning("hijo silenciado")
            en_silencio.set()
            assert listo.wait(5)
        logging.warning("de vuelta")
    finally:
        raiz.removeHandler(captura)
        hilo.join()
    assert logging.root.manager.disable == 0
    assert "el otro hilo sigue registrando" in ruta.read_text(encoding="utf-8")
    assert "vista previa silenciada" not in capturados
    assert "hijo silenciado" not in capturados
    assert "de vuelta" in capturados


def test_sesiones_simultaneas_no_se_mezclan(tmp_path):
    listos = threading.Barrier(2)

    def etapa(nombre: str) -> None:
        with log_de_etapa(str(tmp_path / f"{nombre}.log")):
            listos.wait()
            logging.info("soy %s", nombre)
            listos.wait()

    hilos = [threading.Thread(target=etapa, args=(n,)) for n in ("a", "b")]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert "soy a" in (tmp_path / "a.log").read_text(encoding="utf-8")
    assert "soy b" not in (tmp_path / "a.log").read_text(encoding="utf-8")
    assert "soy a" not in (tmp_path / "b.log").read_text(encoding="utf-8")


def test_runner_despacha_todas_las_etapas_a_su_servicio():
    from api.interactive import runner

    for n in range(11):
        ctx_cls, svc_cls = runner._servicio_de_etapa(n)
        assert ctx_cls.__name__ == f"Stage{n}Context"
        assert callable(getattr(svc_cls(), "run", None))
