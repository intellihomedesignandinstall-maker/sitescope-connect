# SiteScope Connect

Connects a home's Home Assistant to its job in [SiteScope](https://sitescopeav.com), so the installer's Home Assistant
setup (rooms, Good night, Away, Welcome home, outside lights) arrives as an update in Home Assistant.

- Pair once with a one-time code from SiteScope (the job's **Home Assistant setup** section, **Connect a Home Assistant**).
- SiteScope checks for a newer published version every 6 hours. A new one shows under **Settings > Updates** as
  "Home Assistant setup". Nothing changes until someone presses **Install**.
- Installing adds the job's floors and rooms (areas) that aren't in Home Assistant yet, writes
  `/config/packages/sitescope.yaml` (plus a README and room list in `/config/sitescope/`) and reloads scripts and
  automations. Existing floors and rooms are reused, never renamed, moved or removed. The previous files are kept in
  `/config/sitescope/previous/`.
- Still done on site: adding the integrations (most need a pairing button or the client's sign-in) and putting each
  device in its room. The README lists them.
- **Remote address:** each check also tells SiteScope this home's outside address (its Nabu Casa remote address, or
  its own external https address), so the installer's company admins can open it with **Connect** on the job. Only
  the address is sent, never a password or token.
- **IntelliHome alerts:** the IntelliHome app can register phones here, and alerts are then sent through SiteScope under
  the IntelliHome name while the license is active.
- Every update is signed by SiteScope for this house, and is refused if the signature doesn't match.
- **Works offline.** What's installed is ordinary Home Assistant configuration on this box. If SiteScope or the internet
  is down, or the SiteScope license is revoked or has lapsed, nothing is removed or turned off: only new updates stop.
  Removing this integration also leaves the files in place.

Requires a SiteScope subscription for the installing company.

## Install

**HACS:** HACS > three dots > Custom repositories > add `https://github.com/intellihomedesignandinstall-maker/sitescope-connect`
as an *Integration*. Then download **SiteScope Connect** and restart Home Assistant.

**By hand:** copy `custom_components/sitescope_connect` into `/config/custom_components/` and restart Home Assistant.

Then **Settings > Devices & services > Add integration > SiteScope Connect** and enter the code.

The configuration package needs this in `configuration.yaml` once (Home Assistant shows a notice if it's missing):

```yaml
homeassistant:
  packages: !include_dir_named packages
```

## Entities

- `update.home_assistant_setup`: installed version vs the newest version published in SiteScope.
- `sensor.sitescope_license`: `active`, `revoked`, `lapsed`, `unpaired` (pair again with a new code) or `offline`.
- Action `sitescope_connect.check_now`: check SiteScope now.
- Actions `sitescope_connect.register_device`, `forget_device` and `notify`: IntelliHome alerts (used by the IntelliHome app).

Pairing again (after a revoke, a transfer, or moving to new hardware): open the integration, three dots, **Reconfigure**,
and enter a new code.

© IntelliHome Design & Installations. All rights reserved. See [LICENSE](LICENSE).
