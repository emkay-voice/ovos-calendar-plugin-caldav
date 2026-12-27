# <img src='icon.png' card_color='#5C6BC0' width='50' height='50' style='vertical-align:bottom'/> ovos-calendar-plugin-caldav

CalDAV calendars and task lists for
[ovos-PHAL-plugin-calendar](https://github.com/emkay-voice/ovos-PHAL-plugin-calendar),
the one calendar and set of lists for OpenVoiceOS: **Nextcloud, iCloud,
Fastmail, Radicale, Baïkal, mailbox.org** and any other CalDAV server,
straight from the server – for a house without Home Assistant (with Home
Assistant, [ovos-calendar-plugin-homeassistant](https://github.com/emkay-voice/ovos-calendar-plugin-homeassistant)
brings its CalDAV calendars too).

```
pip install ovos-calendar-plugin-caldav
```

Made for [Emkay](https://emkay.ai), and works on any OVOS with the calendar plugin.

## What comes along

| On the server | Here | |
|---|---|---|
| a calendar that keeps events (VEVENT) | a calendar | events read, added, changed and removed |
| a calendar that keeps tasks (VTODO) | a list | items read, added, ticked off, renamed and removed |

A collection that keeps both (as Nextcloud's do by default) is both a calendar
and a list. Repeats, exceptions and moved occurrences are the server's own and
answered as they are; changing or removing a repeating event changes the whole
series. New events are written in the device's own time zone, so a weekly
16:00 stays at 16:00 over summer time. Calendars and lists themselves are made
on the server.

## Setting it up

On the control panel's **Calendar** page, **CalDAV**: the address, the user
name and the password. The password is kept by the calendar plugin, readable
only by OVOS, and never shown again.

| Server | Address | Password |
|---|---|---|
| Nextcloud | `https://<your nextcloud>/remote.php/dav` | an app password (Settings → Security → Devices & sessions) |
| iCloud | `https://caldav.icloud.com` | an app-specific password (account.apple.com → Sign-In and Security); iCloud's Reminders aren't on CalDAV any more, so its lists don't come along |
| Fastmail | `https://caldav.fastmail.com/dav/` | an app password (Settings → Privacy & Security → App passwords) |
| Radicale, Baïkal … | the server's address | the user's |

An address with `http://` is allowed (a server on your own network) – the
password then goes over it unencrypted.

## Without the control panel

The settings are in `~/.config/mycroft/mycroft.conf`, under `PHAL` → `ovos-PHAL-plugin-calendar` → `sources` → `caldav`:

| Setting | Default | What it does |
|---|---|---|
| `url` | not set | The server's address, from the table above |
| `username` | not set | Your user name |
| `password` | not set | Best an app password made for this device |
| `people` | `{}` | Whose a calendar is, by the calendar's title, for "what does Emil have tomorrow?" |
| `enabled` | `true` | The source itself. `false` turns it off |

For example, a Nextcloud, with Emil's calendar:

```json
{
  "PHAL": {
    "ovos-PHAL-plugin-calendar": {
      "sources": {
        "caldav": {
          "url": "https://cloud.example.org/remote.php/dav",
          "username": "andreas",
          "password": "YOUR-APP-PASSWORD",
          "people": {
            "Emil": "Emil"
          }
        }
      }
    }
  }
}
```

If `mycroft.conf` already has a `PHAL` part, put this inside it. Restart OpenVoiceOS afterwards.

What the control panel sets goes over what is in the file.

## Shared by the house

On Emkay Home (or any OVOS that lends its calendar with
[ovos-PHAL-plugin-peers](https://github.com/emkay-voice/ovos-PHAL-plugin-peers)),
the CalDAV calendars and lists are the house's: the family's Emkays borrow
them alongside their own, and "put bread on the shopping list" on a child's
tablet lands on the server – the house's permits decide who may. Only the
house needs the password.

## How it talks

With [python-caldav](https://github.com/python-caldav/caldav). Every few
minutes the manager asks what changed on the server (the coming month of each
calendar, each list) and tells the skills.

## Tested

Against a real CalDAV server, [Radicale](https://radicale.org), started by the
tests – repeats, a moved occurrence, summer time, the shopping list, a wrong
password, and a device borrowing it all from the house through
ovos-PHAL-plugin-peers. Reports from Nextcloud, iCloud and Fastmail are very
welcome in the issues.

## Questions and ideas

Ask, share an idea or show what you made in [Smart home](https://github.com/orgs/emkay-voice/discussions/categories/smart-home) in Emkay's discussions – reading needs no account. Something that doesn't work goes in this repo's [issues](https://github.com/emkay-voice/ovos-calendar-plugin-caldav/issues).

## License

Apache-2.0. Made by [emkay-voice](https://github.com/emkay-voice), maintained by Andreas Lorensen.
