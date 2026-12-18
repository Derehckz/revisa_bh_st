"""Catálogo de instituciones (razón social a la que se emite la boleta) por LOCATION.

Regla de negocio: LOCATION 114 = CFT y 508 = IP. El informe final a Contabilidad
rotula el IP como "IPS"; el resto de los contextos usa "IP".
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from domain.cells import texto_celda


@dataclass(frozen=True)
class Institucion:
    location: int
    tipo: str
    rut_razon: str
    nombre_razon: str
    direccion_razon: str
    glosa_base: str
    etiqueta_informe: str

    @property
    def rut_cuerpo(self) -> str:
        return self.rut_razon.split("-", 1)[0]

    def glosa(self, mes: str) -> str:
        return self.glosa_base.format(MES=str(mes).upper())


CFT = Institucion(
    location=114,
    tipo="CFT",
    rut_razon="65175242-6",
    nombre_razon="Corporación Centro de Formación Técnica Santo Tomás",
    direccion_razon="Andres Bello #2711, Las condes, RM",
    glosa_base="CFTST Convenio los Lagos Código FDI CST2588-{MES}",
    etiqueta_informe="CFT",
)

IP = Institucion(
    location=508,
    tipo="IP",
    rut_razon="65175239-6",
    nombre_razon="Corporación Instituto Profesional Santo Tomás",
    direccion_razon="Andres Bello #2711, Las condes, RM",
    glosa_base="IPST Convenio los lagos Código FDI IST2588-{MES}",
    etiqueta_informe="IPS",
)

POR_LOCATION: dict[int, Institucion] = {CFT.location: CFT, IP.location: IP}
SEDE_INFORME = "Matriz LL"


def codigo_location(valor: Any) -> str:
    """'508', '508.0' o 508.0 → '508'; texto no numérico se devuelve tal cual."""
    texto = texto_celda(valor)
    if not texto:
        return ""
    try:
        numero = float(texto)
    except ValueError:
        return texto
    return str(int(numero)) if numero.is_integer() else texto


def por_location(valor: Any) -> Institucion | None:
    codigo = codigo_location(valor)
    return POR_LOCATION.get(int(codigo)) if codigo.isdigit() else None


def tipo_por_location(valor: Any) -> str | None:
    """'CFT' (114), 'IP' (508) o None."""
    inst = por_location(valor)
    return inst.tipo if inst else None


def etiqueta_informe(valor: Any) -> str:
    """Etiqueta del informe final: 'CFT', 'IPS' o ''."""
    inst = por_location(valor)
    return inst.etiqueta_informe if inst else ""


def tipo_por_rut_razon(rut_razon: Any) -> str | None:
    """Tipo según el RUT de la razón social en cualquier formato."""
    compacto = str(rut_razon or "").replace(".", "").replace("-", "")
    for inst in POR_LOCATION.values():
        if inst.rut_cuerpo in compacto:
            return inst.tipo
    return None
