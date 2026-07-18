"""Script de lancement local pour Windows.

psycopg v3 async requiert SelectorEventLoop ; or sur Windows, uvicorn choisit
ProactorEventLoop par défaut (uvicorn/loops/asyncio.py) — sauf en mode reload,
où le superviseur de rechargement impose SelectorEventLoop (use_subprocess).

D'où deux chemins :
- sans --reload : asyncio.run() avec loop_factory=SelectorEventLoop
  (l'approche recommandée en Python 3.14+, l'API Policy étant dépréciée) ;
- avec --reload : délégation à uvicorn.run(), dont le mode reload utilise
  déjà SelectorEventLoop sur Windows. Appeler Server.serve() directement
  ignorerait silencieusement le flag reload (le superviseur ChangeReload
  n'existe que dans uvicorn.run()).

Usage :
    python run_dev.py [--port 8000] [--reload]
"""

import asyncio
import selectors
import sys

import uvicorn

APP = "anonymia.presentation.main:app"


async def _serve(port: int) -> None:
    config = uvicorn.Config(APP, host="0.0.0.0", port=port)
    server = uvicorn.Server(config)
    await server.serve()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()

    if args.reload:
        # Mode reload : uvicorn.run() gère le superviseur de rechargement et
        # sélectionne SelectorEventLoop sur Windows (subprocess requis).
        uvicorn.run(APP, host="0.0.0.0", port=args.port, reload=True)
    elif sys.platform == "win32":
        asyncio.run(
            _serve(args.port),
            loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()),
        )
    else:
        asyncio.run(_serve(args.port))
