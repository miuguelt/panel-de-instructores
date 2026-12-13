"""Seed the CGAO catalogue (nodes, areas, teams, careers, programmes) idempotently.

Usage: python scripts/seed_catalogo_formacion.py [--fichas]
--fichas also assigns the programme team to existing fichas without team.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402
from app.services.catalogo_formacion import (  # noqa: E402
    asignar_equipos_a_fichas_sin_equipo,
    sembrar_catalogo,
)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    with create_app().app_context():
        creados = sembrar_catalogo()
        print('Catálogo de formación al día:', creados)
        if '--fichas' in argv:
            print('Fichas asignadas a su equipo:', asignar_equipos_a_fichas_sin_equipo())
    return 0


if __name__ == '__main__':
    sys.exit(main())
