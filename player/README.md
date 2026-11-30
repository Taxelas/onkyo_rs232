# Standalone Onkyo TX-SR876 media-player service

This is a **separate program** (`player/onkyo_media_player.py`), not an alias or wrapper for `onkyo2mqtt.py`. It connects directly to the existing local `ser2net` port `127.0.0.1:60127`, parses receiver responses, and publishes MQTT entities for Home Assistant.

**Only one of `onkyo2mqtt` and `onkyo-media-player` may run at a time** because they compete for one RS-232 stream. MQTT topics/HA discovery IDs are intentionally unchanged so Home Assistant can keep using its existing Universal Media Player definition.

## Install from Git (on Raspberry Pi)

```bash
cd /home/pi/onkyo-media-player
git switch main
git pull --ff-only
python3 -m venv .venv
.venv/bin/python -m pip install -r player/requirements.txt
.venv/bin/python -m py_compile player/onkyo_media_player.py
```

If `python3 -m venv` fails, install the Debian `python3-venv` package first.

## Local settings and certificates

The Mosquitto server must already be running with TLS on port 8883, and the CA chain must validate before switching:

```bash
cd /home/pi/mosquitto
openssl verify -CAfile certs/ca.crt -purpose sslserver certs/server.crt
openssl verify -CAfile certs/ca.crt -purpose sslclient certs/onkyo-media-player.crt
```

Install **client** material (never copy `ca.key`):

```bash
install -d -m 700 /home/pi/onkyo-media-player/certs
install -m 644 /home/pi/mosquitto/certs/ca.crt /home/pi/onkyo-media-player/certs/
install -m 644 /home/pi/mosquitto/certs/onkyo-media-player.crt /home/pi/onkyo-media-player/certs/
install -m 600 /home/pi/mosquitto/certs/onkyo-media-player.key /home/pi/onkyo-media-player/certs/
cd /home/pi/onkyo-media-player
umask 077
cp -n player/settings.ini.example player/settings.ini
chmod 600 player/settings.ini
```

The example config uses `mode = mtls`, `port = 8883`. If TLS is not ready, use `mode = password`, `port = 1883`, and populate the username/password locally instead. No passwords, keys, or certificates are committed.

## Controlled Supervisor cutover

Back up existing Supervisor configuration:

```bash
sudo cp -p /etc/supervisor/conf.d/onkyo2mqtt.conf /etc/supervisor/conf.d/onkyo2mqtt.conf.pre-player.bak
```

**Important:** Supervisor loads `*.conf` files, so do not save backup copies ending in `.conf`.

Edit `/etc/supervisor/conf.d/onkyo2mqtt.conf` and set:

```ini
autostart=false
autorestart=false
```

Stop the old controller and apply its new disabled startup policy:

```bash
sudo supervisorctl stop onkyo2mqtt
sudo supervisorctl reread
sudo supervisorctl update
```

Then install the new program definition:

```bash
sudo cp player/supervisor/onkyo-media-player.conf /etc/supervisor/conf.d/onkyo-media-player.conf
sudo supervisorctl reread
sudo supervisorctl update
sudo supervisorctl status
```

The new controller starts automatically. Do not start it while the old program is active.

## Confirm

```bash
sudo supervisorctl status onkyo2mqtt onkyo-media-player
sudo tail -n 50 /var/log/onkyo-media-player.out.log
sudo tail -n 50 /var/log/onkyo-media-player.err.log
sudo ss -tnp '( dport = :60127 )'
```

One TCP client connection to localhost:60127 is expected. Check power/volume from Home Assistant. The existing MQTT discovery topics are reused, so a new set of duplicate MQTT entities should not be necessary.

For the unified `media_player` entity, install `homeassistant/packages/onkyo_876.yaml` and verify actual discovered MQTT entity IDs.

## Rollback

```bash
sudo supervisorctl stop onkyo-media-player
sudo rm /etc/supervisor/conf.d/onkyo-media-player.conf
sudo mv /etc/supervisor/conf.d/onkyo2mqtt.conf.pre-player.bak /etc/supervisor/conf.d/onkyo2mqtt.conf
sudo supervisorctl reread
sudo supervisorctl update
sudo supervisorctl status
```

## Updating

```bash
cd /home/pi/onkyo-media-player
git pull --ff-only
.venv/bin/python -m py_compile player/onkyo_media_player.py
sudo supervisorctl restart onkyo-media-player
```

The `ser2net` service remains under systemd; the `mqtt_io` Supervisor service is unchanged.

## Home Assistant media player with native YAML

The standalone controller publishes MQTT native discovery for power, volume,
mute, input, and volume up/down. All these entities are under the single
Home Assistant MQTT device **Onkyo TX-SR876**, using the same stable unique IDs
as before. No custom Home Assistant integration is required.

The MQTT layout is designed for expansion (bass, tone, listening modes, etc.):

```text
onkyo-876/state             retained JSON {power, volume, input, mute, ...}
onkyo-876/availability      retained online/offline
onkyo-876/set/power         ON or OFF
onkyo-876/set/volume        integer 0..100
onkyo-876/set/mute          ON or OFF
onkyo-876/set/input         one of the source labels
onkyo-876/set/volup         any payload triggers one step
onkyo-876/set/voldown       any payload triggers one step
```

Discovery topics remain under `homeassistant/<component>/onkyo_tx_sr876/...`
because this is Home Assistant's discovery namespace, separate from the
device's operational MQTT namespace. The obsolete retained
`homeassistant/media_player/onkyo_tx_sr876/config` entry for the previously
attempted custom integration is deleted on every MQTT reconnect.

The native Universal Media Player definition is in:
`homeassistant/packages/onkyo_876.yaml`.

Option A: copy `homeassistant/onkyo-universal-example.yaml` sections into
Home Assistant `configuration.yaml`, merging any existing `template:` and
`media_player:` sections.

Option B (recommended for future expansion): copy the package to
`/config/packages/onkyo_876.yaml` in Home Assistant and enable packages with
this top-level configuration in `/config/configuration.yaml`:

```yaml
homeassistant:
  packages: !include_dir_named packages
```

Merge the `homeassistant:` key if it exists already. Restart Home Assistant,
and check `media_player.onkyo_tx_sr876` (possibly with a suffix if occupied).
The Universal Media Player is a standalone HA entity; the MQTT base entities
remain listed under one Onkyo device. It is not necessarily a device-registry
member of that MQTT device.

To activate the new MQTT namespace:

```bash
cd /home/pi/onkyo-media-player
git pull --ff-only
.venv/bin/python -m py_compile player/onkyo_media_player.py
sudo supervisorctl restart onkyo-media-player
sudo supervisorctl status onkyo-media-player
```

Because operational MQTT topics changed, restart the bridge before checking
the HA MQTT controls. If they do not update, check the retained discovery
configuration and the receiver's responses. No `ser2net` change is needed.

This package can be extended with discovered number/select/switch controls
for new ISCP features without changing the unified media-player controls.
