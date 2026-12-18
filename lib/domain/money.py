"""Montos en pesos chilenos, folios de boleta y cuentas bancarias."""
from __future__ import annotations

import math
import re
from typing import Any

from domain.cells import es_vacia, texto_celda

# Contabilidad informa los líquidos en miles de pesos (108.000 → 108.0 en la hoja Pagos).
# Bajo este umbral el número se interpreta en miles; desde él, ya está en pesos.
UMBRAL_LIQUIDO_EN_MILES = 1000


def _miles_con_separador(partes: list[str]) -> bool:
    return len(partes) > 1 and all(p.isdigit() for p in partes) and all(len(p) == 3 for p in partes[1:])


def parse_monto_cl(valor: Any) -> float | None:
    """Número a partir de un monto chileno ('$206.000.-', '1.234,5', 206000.0); None si no se puede."""
    if es_vacia(valor) or isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    s = str(valor).strip().replace("$", "").replace(" ", "").replace("\u00a0", "").replace(".-", "")
    if s.endswith(".") and s.count(".") == 1:
        s = s[:-1]
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        partes = s.split(",")
        s = "".join(partes) if _miles_con_separador(partes) else s.replace(",", ".")
    elif "." in s:
        partes = s.split(".")
        if _miles_con_separador(partes):
            s = "".join(partes)
    try:
        n = float(s)
    except ValueError:
        return None
    return None if math.isnan(n) else n


def format_monto_cl(valor: Any, *, sufijo: bool = False, vacio: str = "") -> str:
    """'$206.000' (o '$206.000.-' con sufijo). Si no es un monto, devuelve el texto original."""
    n = parse_monto_cl(valor)
    if n is None:
        texto = texto_celda(valor)
        return texto if texto else vacio
    cuerpo = f"{int(n):,}".replace(",", ".")
    return f"${cuerpo}.-" if sufijo else f"${cuerpo}"


def liquido_a_pesos(valor: Any) -> int:
    """Líquido de la hoja Pagos (escala de Contabilidad) en pesos enteros.

    108.000 / 91.530 / 542.4 / 339 (miles) → 108000 / 91530 / 542400 / 339000.
    Bajo `UMBRAL_LIQUIDO_EN_MILES` se multiplica por 1000; desde ahí ya son pesos.
    """
    if valor is None:
        return 0
    try:
        import pandas as pd

        if pd.isna(valor):
            return 0
    except (TypeError, ValueError):
        pass
    if isinstance(valor, bool):
        return int(valor)
    if isinstance(valor, int):
        return int(valor * 1000) if abs(valor) < UMBRAL_LIQUIDO_EN_MILES else valor
    if isinstance(valor, float):
        return int(round(valor * 1000)) if abs(valor) < UMBRAL_LIQUIDO_EN_MILES else int(round(valor))

    texto = str(valor).strip()
    if not texto:
        return 0
    texto = texto.replace("$", "").replace(" ", "").replace("\u00a0", "")
    texto = re.sub(r"[^\d,.\-]", "", texto)
    if not texto or texto in {".", ",", "-", "-.", ".-"}:
        return 0

    if "." in texto and "," not in texto:
        partes = texto.split(".")
        if len(partes) > 1 and all(p.isdigit() or (i == 0 and p.lstrip("-").isdigit()) for i, p in enumerate(partes)):
            cuerpo0 = partes[0].lstrip("-")
            signo = -1 if partes[0].startswith("-") else 1
            if all(len(p) == 3 for p in partes[1:]) and cuerpo0.isdigit():
                return signo * int(cuerpo0 + "".join(partes[1:]))
    if "." in texto and "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    elif "," in texto:
        partes = texto.split(",")
        texto = "".join(partes) if _miles_con_separador(partes) else texto.replace(",", ".")

    try:
        num = float(texto)
    except (TypeError, ValueError):
        return 0
    if abs(num) < UMBRAL_LIQUIDO_EN_MILES:
        return int(round(num * 1000))
    return int(round(num))


def folio(valor: Any, *, conservar_texto: bool = False) -> str:
    """Número de boleta como texto entero ('330.0' → '330').

    Si no es numérico se dejan solo sus dígitos; con `conservar_texto`, sin dígitos
    se devuelve el texto tal cual.
    """
    texto = texto_celda(valor)
    if not texto:
        return ""
    try:
        return str(int(float(texto)))
    except (TypeError, ValueError, OverflowError):
        digitos = re.sub(r"\D", "", texto)
        return digitos or (texto if conservar_texto else "")


def folio_desde_archivo(nombre: str) -> str:
    """Folio al final del nombre SII (bhe_123-330.xml → '330'); sin folio, el nombre sin extensión."""
    base = str(nombre or "").rsplit(".", 1)[0]
    m = re.search(r"[-_](\d+)$", base)
    return m.group(1) if m else base


def cuenta_bancaria(valor: Any) -> str:
    """Cuenta al importar Pagos: sin notación científica, '.0' ni separadores."""
    if valor is None or (isinstance(valor, float) and math.isnan(valor)):
        return ""
    if isinstance(valor, int):
        return str(valor)
    if isinstance(valor, float):
        # Evita 5.51E+10 en texto; si ya perdió precisión no hay remedio.
        if valor.is_integer() or abs(valor - round(valor)) < 1e-6:
            return str(int(round(valor)))
        return f"{valor:.0f}"
    texto = str(valor).strip()
    if not texto or texto.lower() in {"nan", "none"}:
        return ""
    if re.fullmatch(r"\d+(\.0+)?", texto):
        return texto.split(".")[0]
    if re.search(r"[eE][+\-]?\d+", texto):
        try:
            return str(int(float(texto.replace(",", "."))))
        except ValueError:
            return texto
    return re.sub(r"\D", "", texto) or texto


def cuenta_para_clave(valor: Any) -> str:
    """Cuenta tal como entra en la clave de idempotencia del paso 7 (no cambiar: invalida claves)."""
    try:
        import pandas as pd

        if pd.isna(valor):
            return ""
    except (TypeError, ValueError):
        pass
    texto = str(valor).strip()
    if not texto:
        return ""
    if texto.isdigit():
        return texto
    try:
        numero = float(texto.replace(" ", "").replace(",", "."))
        if numero.is_integer():
            return str(int(numero))
    except (TypeError, ValueError):
        pass
    return texto
