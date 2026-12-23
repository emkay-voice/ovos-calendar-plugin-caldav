"""ovos-calendar-plugin-caldav: calendars and lists on a CalDAV server.

Nextcloud, iCloud, Fastmail, Radicale, Baïkal, mailbox.org … - straight from
the server, for a house without Home Assistant. Every collection that keeps
events (VEVENT) is a calendar, every one that keeps tasks (VTODO) is a list;
a collection that keeps both is both.

Events are read, added, changed and removed; repeats, exceptions and moved
occurrences are the server's own and answered as they are, each occurrence
with its series' id. Changing or removing a repeating event changes the whole
series. List items are added, ticked off, renamed and removed. Calendars and
lists themselves are made on the server.

Configuration (the manager's ``sources.caldav``; the password is a secret,
kept by the manager)::

    {"url": "https://cloud.example.org/remote.php/dav",
     "username": "andreas",
     "people": {"Emil": "Emil"}}          # calendar title -> whose it is
"""
from __future__ import annotations

import hashlib
import time
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta

import icalendar
import recurring_ical_events
from ovos_phal_plugin_calendar.source import CalendarSource, SourceError
from ovos_phal_plugin_calendar.times import local_tz, parse

TIMEOUT = 20
COLLECTIONS_FOR = 300           # seconds the list of collections is kept
POLL_DAYS = 31


def collection_id(url) -> str:
    return hashlib.sha1(str(url).rstrip("/").encode()).hexdigest()[:10]


def _iso(value) -> str:
    if isinstance(value, datetime) and value.tzinfo is None:
        value = value.replace(tzinfo=local_tz())
    return value.isoformat()


def _ical_time(value):
    """A contract time for the server: a date, or a datetime in the device's zone
    (so a repeat at 16:00 stays at 16:00 over summer time)."""
    when = parse(value)
    if isinstance(when, datetime):
        if when.tzinfo is None:
            when = when.replace(tzinfo=local_tz())
        return when.astimezone(local_tz())
    return when


@contextmanager
def _speaking(what: str = ""):
    """The server's troubles as the contract's errors."""
    from caldav.lib import error
    try:
        yield
    except SourceError:
        raise
    except error.AuthorizationError:
        raise SourceError("source_unavailable", "the CalDAV server refused the login")
    except error.NotFoundError:
        raise SourceError("not_found", what)
    except Exception as e:  # noqa: BLE001 - the network, the server, anything on the way
        raise SourceError("source_unavailable", f"the CalDAV server: {e}")


class CalDavSource(CalendarSource):
    name = "caldav"
    display_name = "CalDAV"
    lists_too = True

    def __init__(self, config=None, secrets=None, state_dir=None, bus=None):
        super().__init__(config, secrets, state_dir, bus)
        self.url = (self.config.get("url") or "").strip()
        self.username = self.config.get("username") or ""
        self.password = self.secrets.get("password") or self.config.get("password") or ""
        self.people = dict(self.config.get("people") or {})
        self._client = None
        self._found: tuple[float, dict] = (0.0, {})      # id -> (collection, title, components)
        self._digests: dict[str, str] = {}

    # ---- the server ----------------------------------------------------------------
    def _collections(self) -> dict:
        at, found = self._found
        if found and time.time() - at < COLLECTIONS_FOR:
            return found
        if not self.url:
            raise SourceError("not_connected", "no CalDAV address")   # nobody set one up: left out quietly
        import caldav
        with _speaking():
            if self._client is None:
                self._client = caldav.DAVClient(self.url, username=self.username or None,
                                                password=self.password or None, timeout=TIMEOUT,
                                                require_tls=not self.url.startswith("http://"))
            found = {}
            for cal in self._client.principal().calendars():
                comps = set(cal.get_supported_components())
                found[collection_id(cal.url)] = (cal, cal.get_display_name() or str(cal.url), comps)
        self._found = (time.time(), found)
        return found

    def _collection(self, cid: str, component: str):
        found = self._collections().get(cid)
        if found is None or component not in found[2]:
            raise SourceError("not_found", cid)
        return found[0]

    def shutdown(self) -> None:
        if self._client is not None:
            try:
                self._client.close()
            except Exception:  # noqa: BLE001
                pass

    # ---- calendars -------------------------------------------------------------------
    def calendars(self) -> list:
        return [{"id": cid, "title": title, "kind": "events", "writable": True,
                 "person": self.people.get(title)}
                for cid, (_, title, comps) in self._collections().items() if "VEVENT" in comps]

    def events(self, calendar_id, start, end) -> list:
        cal = self._collection(calendar_id, "VEVENT")
        with _speaking(calendar_id):
            found = cal.search(start=start, end=end, event=True, expand=False)
            out = []
            for obj in found:
                for comp in recurring_ical_events.of(obj.icalendar_instance).between(start, end):
                    ev = self._event(calendar_id, comp)
                    if ev:
                        out.append(ev)
        return out

    @staticmethod
    def _event(calendar_id: str, comp) -> dict:
        s = comp.get("DTSTART")
        if s is None:
            return {}
        s = s.dt
        e = comp.get("DTEND")
        ev = {"id": f"{calendar_id}/{comp.get('UID')}", "calendar": calendar_id,
              "title": str(comp.get("SUMMARY") or ""), "start": _iso(s),
              "all_day": isinstance(s, date) and not isinstance(s, datetime)}
        if e is not None:
            ev["end"] = _iso(e.dt)
        if comp.get("LOCATION"):
            ev["where"] = str(comp["LOCATION"])
        if comp.get("DESCRIPTION"):
            ev["notes"] = str(comp["DESCRIPTION"])
        if comp.get("RRULE") or comp.get("RECURRENCE-ID"):
            ev["recurring"] = True
        return ev

    @staticmethod
    def _fill(comp, event: dict) -> None:
        """Put the contract's fields on a VEVENT."""
        for key, prop in (("title", "SUMMARY"), ("where", "LOCATION"), ("notes", "DESCRIPTION")):
            if key in event:
                comp.pop(prop, None)
                if event[key]:
                    comp.add(prop, event[key])
        if "start" in event:
            comp.pop("DTSTART", None)
            comp.add("DTSTART", _ical_time(event["start"]))
        if "end" in event:
            comp.pop("DTEND", None)
            if event["end"]:
                comp.add("DTEND", _ical_time(event["end"]))
        if "repeat" in event:
            comp.pop("RRULE", None)
            if event["repeat"]:
                comp.add("RRULE", icalendar.vRecur.from_ical(event["repeat"]))

    def add_event(self, calendar_id: str, event: dict) -> dict:
        cal = self._collection(calendar_id, "VEVENT")
        comp = icalendar.Event()
        comp.add("UID", str(uuid.uuid4()))
        comp.add("DTSTAMP", datetime.now(local_tz()))
        self._fill(comp, {k: v for k, v in event.items() if v is not None})
        vcal = icalendar.Calendar()
        vcal.add("PRODID", "-//OpenVoiceOS//ovos-calendar-plugin-caldav//EN")
        vcal.add("VERSION", "2.0")
        vcal.add_component(comp)
        vcal.add_missing_timezones()
        with _speaking(calendar_id):
            cal.save_event(ical=vcal.to_ical().decode())
        made = self._event(calendar_id, comp)
        if event.get("repeat"):
            made["repeat"] = event["repeat"]
        return made

    def _object(self, event_id: str):
        calendar_id, _, uid = str(event_id).partition("/")
        cal = self._collection(calendar_id, "VEVENT")
        with _speaking(event_id):
            return calendar_id, cal.get_event_by_uid(uid)

    def update_event(self, event_id: str, fields: dict) -> dict:
        calendar_id, obj = self._object(event_id)
        with _speaking(event_id):
            vcal = obj.icalendar_instance
            master = next(c for c in vcal.walk("VEVENT") if c.get("RECURRENCE-ID") is None)
            changes = {k: v for k, v in fields.items() if k in ("title", "start", "end", "where", "notes", "repeat")}
            if "start" in changes and "end" not in changes and master.get("DTEND") is not None:
                # keep its length when only the start moves
                length = master["DTEND"].dt - master["DTSTART"].dt
                changes["end"] = (parse(changes["start"]) + length).isoformat()
            self._fill(master, changes)
            master.pop("DTSTAMP", None)
            master.add("DTSTAMP", datetime.now(local_tz()))
            vcal.add_missing_timezones()
            obj.icalendar_instance = vcal
            obj.save()
        made = self._event(calendar_id, master)
        if master.get("RRULE"):
            made["repeat"] = master["RRULE"].to_ical().decode()
        return made

    def remove_event(self, event_id: str) -> None:
        _, obj = self._object(event_id)
        with _speaking(event_id):
            obj.delete()

    # ---- lists -----------------------------------------------------------------------
    def lists(self) -> list:
        return [{"id": cid, "title": title, "writable": True}
                for cid, (_, title, comps) in self._collections().items() if "VTODO" in comps]

    def _todos(self, list_id: str) -> list:
        cal = self._collection(list_id, "VTODO")
        with _speaking(list_id):
            return cal.todos(include_completed=True)

    @staticmethod
    def _item(todo) -> dict:
        comp = todo.icalendar_component
        return {"id": str(comp.get("UID")), "text": str(comp.get("SUMMARY") or ""),
                "done": str(comp.get("STATUS") or "").upper() == "COMPLETED"}

    def items(self, list_id: str) -> list:
        return [self._item(t) for t in self._todos(list_id)]

    def add_item(self, list_id: str, text: str) -> dict:
        text = (text or "").strip()
        if not text:
            raise SourceError("invalid", "an item needs a text")
        cal = self._collection(list_id, "VTODO")
        with _speaking(list_id):
            return self._item(cal.save_todo(summary=text))

    def _todo(self, list_id: str, item_id: str):
        cal = self._collection(list_id, "VTODO")
        with _speaking(item_id):
            return cal.get_todo_by_uid(item_id)

    def update_item(self, list_id: str, item_id: str, **fields) -> dict:
        todo = self._todo(list_id, item_id)
        with _speaking(item_id):
            if fields.get("text"):
                comp = todo.icalendar_component
                comp.pop("SUMMARY", None)
                comp.add("SUMMARY", str(fields["text"]).strip())
                todo.save()
            if fields.get("done") is True:
                todo.complete()
            elif fields.get("done") is False:
                todo.uncomplete()
            return self._item(todo)

    def remove_item(self, list_id: str, item_id: str) -> None:
        todo = self._todo(list_id, item_id)
        with _speaking(item_id):
            todo.delete()

    # ---- changes ---------------------------------------------------------------------
    def poll(self) -> list:
        """Calendars (the coming month) and lists that changed on the server since last time."""
        self._found = (0.0, {})
        try:
            found = self._collections()
        except SourceError:
            return []
        start = datetime.now(local_tz()).replace(hour=0, minute=0, second=0, microsecond=0)
        changed = []
        for cid, (cal, _, comps) in found.items():
            try:
                with _speaking(cid):
                    seen = []
                    if "VEVENT" in comps:
                        seen += [o.data for o in cal.search(start=start, end=start + timedelta(days=POLL_DAYS),
                                                            event=True, expand=False)]
                    if "VTODO" in comps:
                        seen += [o.data for o in cal.todos(include_completed=True)]
            except SourceError:
                continue
            digest = hashlib.sha1("\n".join(sorted(seen)).encode()).hexdigest()
            if self._digests.get(cid) not in (None, digest):
                changed.append(cid)
            self._digests[cid] = digest
        return changed
