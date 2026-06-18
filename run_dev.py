"""Script de lancement local pour Windows.

psycopg v3 async requiert SelectorEventLoop ; uvicorn utilise ProactorEventLoop
par défaut sur Windows. Ce script démarre le serveur via asyncio.run() avec
loop_factory=SelectorEventLoop, ce qui est l'approche recommandée en Python 3.14+.

Usage :
    python run_dev.py [--port 8000] [--reload]
"""

import asyncio
import selectors
import sys

import uvicorn


async def _serve(port: int, reload: bool) -> None:
    config = uvicorn.Config(
        "anonymia.presentation.main:app",
        host="0.0.0.0",
        port=port,
        reload=reload,
    )
    server = uvicorn.Server(config)
    await server.serve()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()

    if sys.platform == "win32":
        asyncio.run(
            _serve(args.port, args.reload),
            loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()),
        )
    else:
        asyncio.run(_serve(args.port, args.reload))
