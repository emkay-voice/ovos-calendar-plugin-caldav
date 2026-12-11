"""The package is installed (pip install -e ".[test]"), with ovos-PHAL-plugin-calendar and Radicale."""
import json
import threading
from zoneinfo import ZoneInfo

import pytest
from ovos_bus_client.message import Message

from ovos_phal_plugin_calendar import times

from radicale_server import PASSWORD, USER, Radicale


times.set_zone(ZoneInfo("Europe/Copenhagen"))


class FakeBus:
    """Enough of a MessageBusClient: on/emit/wait_for_response, and a record of what was emitted."""

    def __init__(self):
        self.handlers = {}
        self.emitted = []
        self.lock = threading.Lock()

    def on(self, msg_type, handler):
        self.handlers.setdefault(msg_type, []).append(handler)

    def remove(self, msg_type, handler):
        if handler in self.handlers.get(msg_type, []):
            self.handlers[msg_type].remove(handler)

    def once(self, msg_type, handler):
        self.on(msg_type, handler)

    def emit(self, message):
        json.dumps(message.data)                 # what goes on the bus must be JSON
        with self.lock:
            self.emitted.append(message)
        for h in list(self.handlers.get(message.msg_type, [])):
            h(message)

    def wait_for_response(self, message, reply_type=None, timeout=3.0):
        reply_type = reply_type or message.msg_type + ".response"
        got = []
        self.on(reply_type, got.append)
        self.emit(message)
        self.remove(reply_type, got.append)
        return got[0] if got else None

    def ask(self, msg_type, data=None):
        return self.wait_for_response(Message(msg_type, data or {}), msg_type + ".response").data

    def all(self, msg_type):
        with self.lock:
            return [m for m in self.emitted if m.msg_type == msg_type]


class FakePeers:
    """What ovos-PHAL-plugin-peers does for an alongside offer: a request marked
    context.peers_borrow goes to the house's bus without the mark, and its answer
    comes back on <request>.response.borrowed."""

    TYPES = ("ovos.calendar.calendars.get", "ovos.calendar.events.get", "ovos.calendar.event.add",
             "ovos.calendar.event.update", "ovos.calendar.event.remove", "ovos.lists.get",
             "ovos.lists.items.get", "ovos.lists.item.add", "ovos.lists.item.update",
             "ovos.lists.item.remove", "ovos.lists.add")

    def __init__(self, bus, house_bus):
        self.bus, self.house_bus = bus, house_bus
        for t in self.TYPES:
            bus.on(t, self.forward)

    def forward(self, m):
        if not (m.context or {}).get("peers_borrow"):
            return
        ctx = {k: v for k, v in m.context.items() if k != "peers_borrow"}
        ctx["peers"] = {"from": "tab", "request": "r1"}
        answer = self.house_bus.wait_for_response(Message(m.msg_type, m.data, ctx), m.msg_type + ".response", 2)
        r = m.reply(m.msg_type + ".response.borrowed", answer.data)
        r.context["peers"] = {"from": "house"}
        self.bus.emit(r)


@pytest.fixture
def server(tmp_path):
    """Radicale with a family calendar (a weekly event), a shopping list, and one that keeps both."""
    import caldav
    srv = Radicale(tmp_path)
    client = caldav.DAVClient(srv.url, username=USER, password=PASSWORD, require_tls=False)
    p = client.principal()
    fam = p.make_calendar(name="Familien", supported_calendar_component_set=["VEVENT"])
    fam.save_event(ical=FOOTBALL)
    shop = p.make_calendar(name="Indkøb", supported_calendar_component_set=["VTODO"])
    shop.save_todo(summary="mælk")
    p.make_calendar(name="Emil", supported_calendar_component_set=["VEVENT", "VTODO"])
    srv.client = client
    yield srv
    client.close()
    srv.stop()


FOOTBALL = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//test//EN
BEGIN:VEVENT
UID:foot
DTSTAMP:20261201T120000Z
DTSTART;TZID=Europe/Copenhagen:20261205T160000
DTEND;TZID=Europe/Copenhagen:20261205T173000
RRULE:FREQ=WEEKLY
SUMMARY:Emils fodbold
LOCATION:Kvistgård stadion
END:VEVENT
BEGIN:VEVENT
UID:foot
DTSTAMP:20261201T120000Z
RECURRENCE-ID;TZID=Europe/Copenhagen:20261212T160000
DTSTART;TZID=Europe/Copenhagen:20261212T100000
DTEND;TZID=Europe/Copenhagen:20261212T113000
SUMMARY:Emils fodbold (stævne)
END:VEVENT
END:VCALENDAR
"""


@pytest.fixture
def bus():
    return FakeBus()


@pytest.fixture
def plugin(bus, tmp_path, server, monkeypatch):
    """The manager with the CalDAV server as a source (peers not installed unless a test says so)."""
    import ovos_phal_plugin_calendar as cal
    from ovos_phal_plugin_calendar import CalendarPlugin
    monkeypatch.setattr(cal, "_phal_installed", lambda name: False)

    def make(folder=None, on_bus=None, source=None):
        source = source if source is not None else {"url": server.url, "username": USER, "password": PASSWORD}
        conf = {"data_dir": str(folder or tmp_path / "data"), "lang": "da-dk", "poll": 3600,
                "sources": {"caldav": source}}
        return CalendarPlugin(bus=on_bus or bus, config=conf)
    return make
