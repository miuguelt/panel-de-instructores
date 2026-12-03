#!/usr/bin/env python3
"""Verifica y ejecuta migraciones Alembic solo cuando hay revisiones pendientes."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from typing import Iterable

from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
ALEMBIC_INI = ROOT / 'migrations' / 'alembic.ini'
MIGRATIONS_DIR = ROOT / 'migrations'
LOCK_KEY = 84208420

EXIT_AL_DIA = 0
EXIT_PENDIENTE = 10


def obtener_heads_locales(
    alembic_ini: Path = ALEMBIC_INI,
    script_location: Path = MIGRATIONS_DIR,
) -> tuple[str, ...]:
    """Obtiene las revisiones head declaradas en el repositorio."""
    cfg = AlembicConfig(str(alembic_ini))
    cfg.set_main_option('script_location', str(script_location))
    script = ScriptDirectory.from_config(cfg)
    return tuple(sorted(script.get_heads()))


def hay_migraciones_pendientes(
    revisiones_actuales: Iterable[str],
    heads_objetivo: Iterable[str],
) -> bool:
    """Indica si la base de datos requiere ejecutar migraciones."""
    heads = {str(h).strip() for h in heads_objetivo if str(h).strip()}
    if not heads:
        return False
    actuales = {str(r).strip() for r in revisiones_actuales if str(r).strip()}
    return actuales != heads


def _normalizar_dsn_psycopg2(database_url: str) -> str:
    url = (database_url or '').strip().strip('"').strip("'")
    if '://' in url:
        scheme, rest = url.split('://', 1)
        if '+' in scheme:
            scheme = scheme.split('+', 1)[0]
        if scheme == 'postgres':
            scheme = 'postgresql'
        return f'{scheme}://{rest}'
    return url


def _obtener_database_url() -> str:
    load_dotenv(ROOT / '.env', override=False)
    url = os.environ.get('DATABASE_URL', '').strip()
    if not url:
        raise RuntimeError('DATABASE_URL no está definida en el entorno.')
    return _normalizar_dsn_psycopg2(url)


def _leer_revisiones_bd(conn) -> tuple[str, ...]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT EXISTS ("
            "SELECT 1 FROM information_schema.tables "
            "WHERE table_schema = 'public' AND table_name = 'alembic_version'"
            ")"
        )
        existe = bool(cur.fetchone()[0])
        if not existe:
            return ()
        cur.execute('SELECT version_num FROM alembic_version')
        return tuple(sorted(str(row[0]).strip() for row in cur.fetchall() if row and row[0]))


def _verificar_estado(conn, heads: tuple[str, ...]) -> tuple[bool, tuple[str, ...]]:
    actuales = _leer_revisiones_bd(conn)
    return hay_migraciones_pendientes(actuales, heads), actuales


def verificar_pendientes_en_bd() -> int:
    """Devuelve 0 si la BD está al día, 10 si hay migraciones pendientes."""
    import psycopg2

    heads = obtener_heads_locales()
    dsn = _obtener_database_url()
    conn = psycopg2.connect(dsn, connect_timeout=5)
    try:
        pendiente, actuales = _verificar_estado(conn, heads)
    finally:
        conn.close()

    if not pendiente:
        print(f'Migraciones al día (revisión actual: {", ".join(actuales)}).')
        return EXIT_AL_DIA

    actual_txt = ', '.join(actuales) if actuales else 'sin inicializar'
    print(f'Migración pendiente: actual [{actual_txt}] -> objetivo [{", ".join(heads)}].')
    return EXIT_PENDIENTE


def ejecutar_con_bloqueo(comando: list[str]) -> int:
    """Ejecuta el comando de migración bajo advisory lock si aún sigue pendiente."""
    import psycopg2

    if not comando:
        raise ValueError('Debe indicar el comando de migración después de --.')

    heads = obtener_heads_locales()
    dsn = _obtener_database_url()
    conn = psycopg2.connect(dsn, connect_timeout=5)
    try:
        with conn.cursor() as cur:
            cur.execute('SELECT pg_advisory_lock(%s)', (LOCK_KEY,))
        conn.commit()
        try:
            pendiente, actuales = _verificar_estado(conn, heads)
            if not pendiente:
                print(
                    f'Otro proceso ya aplicó la migración '
                    f'(revisión actual: {", ".join(actuales)}).'
                )
                return EXIT_AL_DIA
            resultado = subprocess.run(comando, cwd=str(ROOT), check=False)
            return resultado.returncode
        finally:
            with conn.cursor() as cur:
                cur.execute('SELECT pg_advisory_unlock(%s)', (LOCK_KEY,))
            conn.commit()
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Control idempotente de migraciones Alembic.')
    grupo = parser.add_mutually_exclusive_group(required=True)
    grupo.add_argument('--verificar', action='store_true', help='Comprueba si hay migraciones pendientes.')
    grupo.add_argument('--ejecutar', action='store_true', help='Aplica la migración bajo lock si sigue pendiente.')
    parser.add_argument('comando', nargs=argparse.REMAINDER, help='Comando de migración después de --.')
    args = parser.parse_args(argv)

    if args.verificar:
        return verificar_pendientes_en_bd()

    comando = list(args.comando)
    if comando and comando[0] == '--':
        comando = comando[1:]
    return ejecutar_con_bloqueo(comando)


if __name__ == '__main__':
    raise SystemExit(main())
