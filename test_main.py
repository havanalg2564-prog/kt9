import json
from datetime import datetime, timezone
import httpx
import pytest
from fastapi import Request
from sse_starlette.sse import AppStatus

import main


expectedCurrencies = {"USD", "GBP", "AUD"}


@pytest.fixture(autouse=True)
def stopAfterTwoLoops(monkeypatch):
    counter = {"loops": 0}

    async def fakeSleep(_seconds):
        return None

    async def fakeIsDisconnected(self):
        counter["loops"] += 1
        return counter["loops"] > 2

    monkeypatch.setattr(main.asyncio, "sleep", fakeSleep)
    monkeypatch.setattr(Request, "is_disconnected", fakeIsDisconnected)
    AppStatus.should_exit_event = None


async def fetchEvents():
    transport = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test", timeout=30
    ) as apiClient:
        return await apiClient.get("/events")


async def testRatesHaveExpectedKeys():
    data = await main.get_currency_rates()

    assert set(data) == {"base", "rates", "updated_at"}
    assert data["base"] == "EUR"


async def testRatesContainAllCurrencies():
    data = await main.get_currency_rates()

    assert set(data["rates"]) == expectedCurrencies
    for code, value in data["rates"].items():
        assert isinstance(value, (int, float)), code
        assert value > 0, code


async def testRatesUpdatedAtIsFreshUtc():
    data = await main.get_currency_rates()

    stamp = datetime.fromisoformat(data["updated_at"])
    assert stamp.utcoffset().total_seconds() == 0
    delta = (datetime.now(timezone.utc) - stamp).total_seconds()
    assert abs(delta) < 60


async def testEventsStreamHeaders():
    response = await fetchEvents()

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")


async def testEventsStreamHasCurrencyUpdate():
    response = await fetchEvents()

    assert "event: currency_update" in response.text
    payloadLines = [
        line[5:].strip()
        for line in response.text.splitlines()
        if line.startswith("data:")
    ]
    assert payloadLines, "в ответе нет data-строк"
    firstPayload = json.loads(payloadLines[0])
    assert set(firstPayload["rates"]) == expectedCurrencies