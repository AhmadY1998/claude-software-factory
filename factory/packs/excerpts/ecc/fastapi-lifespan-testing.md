---
source: github.com/affaan-m/ECC
path: skills/python-testing/SKILL.md
lines: 487-503
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
FastAPI tests for apps whose lifespan (startup/shutdown) must run.
- httpx's `ASGITransport` does not run lifespan events. Wrap the app in `asgi-lifespan`'s `LifespanManager` and send requests through `manager.app`:
```python
@pytest_asyncio.fixture
async def async_client():
    app = create_app()
    async with LifespanManager(app) as manager:
        transport = ASGITransport(app=manager.app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client
```
- Imports: `import pytest_asyncio`, `from asgi_lifespan import LifespanManager`, `from httpx import ASGITransport, AsyncClient`.
