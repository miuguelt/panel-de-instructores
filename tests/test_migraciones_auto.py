"""Pruebas del control idempotente de migraciones para despliegue Docker/Coolify."""

from __future__ import annotations

from scripts.asegurar_migraciones import (
    EXIT_AL_DIA,
    EXIT_PENDIENTE,
    _normalizar_dsn_psycopg2,
    hay_migraciones_pendientes,
    obtener_heads_locales,
    verificar_pendientes_en_bd,
)


def test_hay_migraciones_pendientes_logica_pura():
    assert hay_migraciones_pendientes([], ['z53actasficha']) is True
    assert hay_migraciones_pendientes(['z52programacionmensual'], ['z53actasficha']) is True
    assert hay_migraciones_pendientes(['z53actasficha'], ['z53actasficha']) is False
    assert hay_migraciones_pendientes(['a1', 'b2'], ['b2', 'a1']) is False
    assert hay_migraciones_pendientes(['a1'], []) is False


def test_normalizar_dsn_psycopg2():
    assert _normalizar_dsn_psycopg2('postgresql+psycopg2://u:p@host:5432/db') == 'postgresql://u:p@host:5432/db'
    assert _normalizar_dsn_psycopg2('"postgres://u:p@host:5432/db"') == 'postgresql://u:p@host:5432/db'


def test_head_unico_incluye_z53actasficha():
    heads = obtener_heads_locales()
    assert len(heads) == 1
    assert heads[0]


def test_verificar_pendientes_y_lock_con_doble_tipado(monkeypatch):
    class _FakeCursor:
        def __init__(self, estado):
            self.estado = estado
            self._rows = []

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, sql, _params=None):
            if 'information_schema.tables' in sql:
                self._rows = [(self.estado['tabla'],)]
            elif 'FROM alembic_version' in sql:
                self._rows = [(v,) for v in self.estado['versiones']]
            else:
                self._rows = []

        def fetchone(self):
            return self._rows[0] if self._rows else None

        def fetchall(self):
            return list(self._rows)

    class _FakeConn:
        def __init__(self, estado):
            self.estado = estado

        def cursor(self):
            return _FakeCursor(self.estado)

        def commit(self):
            pass

        def close(self):
            pass

    head_actual = obtener_heads_locales()[0]
    estado = {'tabla': True, 'versiones': [head_actual]}
    import psycopg2
    monkeypatch.setattr(psycopg2, 'connect', lambda *_a, **_kw: _FakeConn(estado))
    monkeypatch.setenv('DATABASE_URL', 'postgresql+psycopg2://u:p@127.0.0.1:5434/adso')

    assert verificar_pendientes_en_bd() == EXIT_AL_DIA

    estado['versiones'] = ['z52programacionmensual']
    assert verificar_pendientes_en_bd() == EXIT_PENDIENTE
