"""CalDAV calendars and task lists, against a real CalDAV server (Radicale), through the manager's contract."""
from datetime import datetime
from zoneinfo import ZoneInfo

from conftest import FakeBus, FakePeers
from radicale_server import PASSWORD, USER

CPH = ZoneInfo("Europe/Copenhagen")


def day(y, m, d, h=0):
    return datetime(y, m, d, h, tzinfo=CPH).isoformat()


def server_events(server, title):
    cal = next(c for c in server.client.principal().calendars() if c.get_display_name() == title)
    return [c for o in cal.events() for c in o.icalendar_instance.walk("VEVENT")]


def server_todos(server, title):
    cal = next(c for c in server.client.principal().calendars() if c.get_display_name() == title)
    return {str(t.icalendar_component["SUMMARY"]): str(t.icalendar_component.get("STATUS"))
            for t in cal.todos(include_completed=True)}


def test_collections_become_calendars_and_lists(plugin, bus, server):
    plugin(source={"url": server.url, "username": USER, "password": PASSWORD, "people": {"Emil": "Emil"}})
    cals = {c["title"]: c for c in bus.ask("ovos.calendar.calendars.get")["calendars"] if c["source"] == "caldav"}
    assert set(cals) == {"Familien", "Emil"} and cals["Emil"]["person"] == "Emil"
    assert cals["Familien"]["writable"] and cals["Familien"]["id"].startswith("caldav:")
    lists = {li["title"] for li in bus.ask("ovos.lists.get")["lists"] if li["source"] == "caldav"}
    assert lists == {"Indkøb", "Emil"}


def test_repeats_and_a_moved_occurrence(plugin, bus):
    plugin()
    got = bus.ask("ovos.calendar.events.get", {"start": day(2026, 12, 5), "end": day(2026, 12, 20)})["events"]
    foot = [(e["title"], e["start"][:16]) for e in got if e["title"].startswith("Emils fodbold")]
    assert foot == [("Emils fodbold", "2026-12-05T16:00"), ("Emils fodbold (stævne)", "2026-12-12T10:00"),
                    ("Emils fodbold", "2026-12-19T16:00")]
    assert len({e["id"] for e in got}) == 1 and got[0]["recurring"] and got[0]["where"] == "Kvistgård stadion"
    # summer time: still 16:00 here
    june = bus.ask("ovos.calendar.events.get", {"start": day(2027, 6, 5), "end": day(2027, 6, 6)})["events"]
    assert june[0]["start"].startswith("2027-06-05T16:00") and june[0]["start"].endswith("+02:00")


def test_add_change_and_remove_an_event(plugin, bus, server):
    plugin()
    ev = bus.ask("ovos.calendar.event.add", {"calendar": "familien", "title": "Tandlæge",
                                            "start": day(2026, 12, 8, 10), "end": day(2026, 12, 8, 11),
                                            "where": "Helsingør"})
    assert ev["ok"], ev
    ev = ev["event"]
    made = [c for c in server_events(server, "Familien") if str(c["SUMMARY"]) == "Tandlæge"][0]
    assert str(made["LOCATION"]) == "Helsingør" and made["DTSTART"].dt.hour == 10
    assert str(made["DTSTART"].dt.tzinfo) == "Europe/Copenhagen"

    moved = bus.ask("ovos.calendar.event.update", {"id": ev["id"], "start": day(2026, 12, 9, 13)})
    assert moved["ok"], moved
    made = [c for c in server_events(server, "Familien") if str(c["SUMMARY"]) == "Tandlæge"][0]
    assert (made["DTSTART"].dt.day, made["DTSTART"].dt.hour, made["DTEND"].dt.hour) == (9, 13, 14)
    assert str(made["LOCATION"]) == "Helsingør"                              # what wasn't said stays

    assert bus.ask("ovos.calendar.event.remove", {"id": ev["id"]})["ok"]
    assert not [c for c in server_events(server, "Familien") if str(c["SUMMARY"]) == "Tandlæge"]


def test_a_whole_day_and_a_repeat(plugin, bus, server):
    plugin()
    bus.ask("ovos.calendar.event.add", {"calendar": "familien", "title": "Juletræ", "start": "2026-12-12"})
    bus.ask("ovos.calendar.event.add", {"calendar": "familien", "title": "Svømning",
                                       "start": day(2026, 12, 7, 17), "end": day(2026, 12, 7, 18),
                                       "repeat": "FREQ=WEEKLY;BYDAY=MO"})
    got = bus.ask("ovos.calendar.events.get", {"start": day(2026, 12, 7), "end": day(2026, 12, 21)})["events"]
    assert [e["title"] for e in got].count("Svømning") == 2
    tree = [e for e in got if e["title"] == "Juletræ"][0]
    assert tree["all_day"] and tree["start"] == "2026-12-12"


def test_changing_a_repeat_changes_the_series(plugin, bus, server):
    plugin()
    got = bus.ask("ovos.calendar.events.get", {"start": day(2026, 12, 5), "end": day(2026, 12, 6)})["events"]
    assert bus.ask("ovos.calendar.event.update", {"id": got[0]["id"], "where": "Hallen"})["ok"]
    master = [c for c in server_events(server, "Familien") if c.get("RECURRENCE-ID") is None][0]
    assert str(master["LOCATION"]) == "Hallen" and master.get("RRULE")
    assert len(server_events(server, "Familien")) == 2                       # the moved one kept
    assert bus.ask("ovos.calendar.event.remove", {"id": got[0]["id"]})["ok"]
    assert server_events(server, "Familien") == []


def test_the_shopping_list(plugin, bus, server):
    plugin()
    got = bus.ask("ovos.lists.items.get", {"list": "indkøb"})
    assert [(i["text"], i["done"]) for i in got["items"]] == [("mælk", False)]
    added = bus.ask("ovos.lists.item.add", {"list": "indkøb", "text": "æg"})
    assert added["ok"] and added["item"]["text"] == "æg"
    assert bus.ask("ovos.lists.item.update", {"list": "indkøb", "said": "mælk", "done": True})["item"]["done"]
    assert server_todos(server, "Indkøb")["mælk"] == "COMPLETED"
    assert bus.ask("ovos.lists.item.update", {"list": "indkøb", "id": added["item"]["id"], "text": "10 æg"})["ok"]
    assert bus.ask("ovos.lists.item.update", {"list": "indkøb", "said": "mælk", "done": False})["ok"]
    assert server_todos(server, "Indkøb") == {"mælk": "NEEDS-ACTION", "10 æg": "NEEDS-ACTION"}
    assert bus.ask("ovos.lists.item.remove", {"list": "indkøb", "said": "æg"})["ok"]
    assert list(server_todos(server, "Indkøb")) == ["mælk"]


def test_a_wrong_password_takes_nothing_else_down(plugin, bus, server):
    plugin(source={"url": server.url, "username": USER, "password": "forkert"})
    bus.ask("ovos.calendar.event.add", {"title": "Tandlæge", "start": day(2026, 12, 8, 10)})   # in "my"
    got = bus.ask("ovos.calendar.events.get", {"start": day(2026, 12, 8), "end": day(2026, 12, 9)})
    assert [e["title"] for e in got["events"]] == ["Tandlæge"]
    assert not [li for li in bus.ask("ovos.lists.get")["lists"] if li["source"] == "caldav"]


def test_the_password_from_the_panel_is_a_secret(plugin, bus, server):
    import json
    p = plugin(source={})
    p.update_source({"name": "caldav", "config": {"url": server.url, "username": USER},
                     "secrets": {"password": PASSWORD}})
    assert [li["title"] for li in bus.ask("ovos.lists.get")["lists"] if li["source"] == "caldav"]
    assert PASSWORD not in json.dumps(bus.ask("ovos.calendar.sources.get"))


def test_poll_sees_what_changed_on_the_server(plugin, server):
    p = plugin()
    src = p.manager.sources["caldav"]
    assert src.poll() == []
    cal = next(c for c in server.client.principal().calendars() if c.get_display_name() == "Indkøb")
    cal.save_todo(summary="kaffe")
    changed = src.poll()
    assert changed == [next(li["id"] for li in src.lists() if li["title"] == "Indkøb")]
    assert src.poll() == []


def test_the_house_lends_its_caldav_calendar_and_lists(plugin, tmp_path, server, monkeypatch):
    """SPEC part 4: a device with its own manager borrows the house's, alongside, through peers."""
    import ovos_phal_plugin_calendar as cal
    house_bus, tab_bus = FakeBus(), FakeBus()
    plugin(folder=tmp_path / "house", on_bus=house_bus)                  # the house has Nextcloud
    monkeypatch.setattr(cal, "_phal_installed", lambda name: True)        # the tab has peers
    FakePeers(tab_bus, house_bus)
    tab = plugin(folder=tmp_path / "tab", on_bus=tab_bus, source={"enabled": False})
    assert "caldav" not in tab.manager.sources and "house" in tab.manager.sources

    tab_bus.ask("ovos.calendar.event.add", {"title": "Tandlæge", "start": day(2026, 12, 5, 10)})
    got = tab_bus.ask("ovos.calendar.events.get", {"start": day(2026, 12, 5), "end": day(2026, 12, 6)})["events"]
    assert [(e["title"], e["owner"]) for e in got] == [("Tandlæge", "me"), ("Emils fodbold", "house")]
    assert got[1]["id"].startswith("house:caldav:")

    assert tab_bus.ask("ovos.lists.item.add", {"list": "indkøb", "text": "brød"})["ok"]
    assert "brød" in server_todos(server, "Indkøb")
    ticked = tab_bus.ask("ovos.lists.item.update", {"list": "indkøb", "said": "brød", "done": True})
    assert ticked["ok"] and ticked["list"]["owner"] == "house"
    assert server_todos(server, "Indkøb")["brød"] == "COMPLETED"

    ev = tab_bus.ask("ovos.calendar.event.add", {"calendar": "familien", "title": "Juletræ",
                                                "start": "2026-12-12"})["event"]
    assert ev["owner"] == "house" and ev["id"].startswith("house:caldav:")
    assert tab_bus.ask("ovos.calendar.event.update", {"id": ev["id"], "start": "2026-12-13"})["ok"]
    tree = [c for c in server_events(server, "Familien") if str(c["SUMMARY"]) == "Juletræ"][0]
    assert tree["DTSTART"].dt.isoformat() == "2026-12-13"
    assert tab_bus.ask("ovos.calendar.event.remove", {"id": ev["id"]})["ok"]
    assert not [c for c in server_events(server, "Familien") if str(c["SUMMARY"]) == "Juletræ"]


def test_with_the_real_peers(plugin, tmp_path, server, monkeypatch):
    """The same, through ovos-PHAL-plugin-peers' own exchange over a loopback link."""
    import pytest
    pytest.importorskip("ovos_phal_plugin_peers")
    from ovos_phal_plugin_peers import offers as O
    from ovos_phal_plugin_peers.exchange import Exchange
    from ovos_phal_plugin_peers.link import loopback
    import ovos_phal_plugin_calendar as cal
    house_bus, tab_bus = FakeBus(), FakeBus()
    plugin(folder=tmp_path / "house", on_bus=house_bus)
    monkeypatch.setattr(cal, "_phal_installed", lambda name: True)
    pi = Exchange(house_bus, "pi", "Huset", offers={"ovos.calendar": O.clean("ovos.calendar"),
                                                     "ovos.lists": O.clean("ovos.lists")})
    tab = Exchange(tab_bus, "tab", "Emkay", kind="browser", timeout=5,
                   has_locally=lambda ns: ns in ("ovos.calendar", "ovos.lists"))
    plugin(folder=tmp_path / "tab", on_bus=tab_bus, source={"enabled": False})
    a, b = loopback("tab", "pi")
    pi.add_link(b)
    tab.add_link(a)
    try:
        assert "ovos.calendar" in tab.alongside
        got = tab_bus.ask("ovos.calendar.events.get", {"start": day(2026, 12, 5), "end": day(2026, 12, 6)})
        assert [(e["title"], e["owner"]) for e in got["events"]] == [("Emils fodbold", "house")]
        assert tab_bus.ask("ovos.lists.item.add", {"list": "indkøb", "text": "smør"})["ok"]
        assert "smør" in server_todos(server, "Indkøb")
    finally:
        pi.close()
        tab.close()


def test_never_set_up_is_not_away():
    """A house with no CalDAV server has nothing that can't be reached."""
    import pytest
    from ovos_calendar_plugin_caldav import CalDavSource
    from ovos_phal_plugin_calendar.source import SourceError
    with pytest.raises(SourceError) as e:
        CalDavSource({}).lists()
    assert e.value.code == "not_connected"
