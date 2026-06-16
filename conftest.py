import asyncio
import selectors
import sys
from collections.abc import Mapping
from typing import Any

import pytest

# Sur Windows, le ProactorEventLoop (défaut Python ≥ 3.8) est incompatible avec
# psycopg async. pytest-asyncio 1.x expose le hook pytest_asyncio_loop_factories
# pour fournir une factory de SelectorEventLoop sans l'API Policy dépréciée.
if sys.platform == "win32":

    class _SelectorLoopPlugin:
        @staticmethod
        def pytest_asyncio_loop_factories(
            config: pytest.Config,
            item: pytest.Item,
        ) -> Mapping[str, Any]:
            return {
                "selector": lambda: asyncio.SelectorEventLoop(
                    selectors.SelectSelector()
                )
            }

    def pytest_configure(config: pytest.Config) -> None:
        config.pluginmanager.register(_SelectorLoopPlugin(), "selector_loop")
