"""Huso horario local del condominio (America/La_Paz, UTC-4 sin horario de verano). Respaldo fijo si falta tzdata."""
import datetime

try:
    import zoneinfo
    LA_PAZ = zoneinfo.ZoneInfo("America/La_Paz")
except Exception:  # noqa: BLE001
    LA_PAZ = datetime.timezone(datetime.timedelta(hours=-4), "America/La_Paz")


def zona(nombre=None):
    if not nombre or nombre == "America/La_Paz":
        return LA_PAZ
    import zoneinfo as z
    return z.ZoneInfo(nombre)


def local_a_epoch(fecha, hora, tz=LA_PAZ):
    """fecha 'AAAA-MM-DD' y hora 'HH:MM:SS' locales -> epoch (float)."""
    y, m, d = (int(x) for x in fecha.split("-"))
    hh, mm, ss = (int(x) for x in hora.split(":"))
    return datetime.datetime(y, m, d, hh, mm, ss, tzinfo=tz).timestamp()


def epoch_a_local(epoch, tz=LA_PAZ):
    return datetime.datetime.fromtimestamp(epoch, tz)
