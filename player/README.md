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

For the unified `media_player` entity, use `homeassistant/onkyo-universal-example.yaml` and verify actual discovered entity IDs (especially volume up/down buttons).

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

## MQTT-discovered Home Assistant media_player (no HA YAML)

Home Assistant core MQTT does **not** implement the `media_player` discovery platform.
Install this maintained separately custom Home Assistant integration first:

https://github.com/grzegorz914/homeassistant-mqtt-media-player

Using HACS: add it under custom repositories as an Integration, install
**MQTT Universal Media Player**, restart Home Assistant, then
Settings -> Devices & services -> Add integration -> MQTT Universal Media Player.

The standalone `player/onkyo_media_player.py` publishes retained config to:

```text
homeassistant/media_player/onkyo_tx_sr876/config
```

with `platform: mqtt_universal_media_player`.
It publishes JSON state to `onkyo/media_player/state`, listens for
JSON commands at `onkyo/media_player/set`, and reports its serial
connection availability at `onkyo/media_player/availability`.

The media player exposes Onkyo receiver power, volume, mute and input selection.
It does not expose playback or streaming features the receiver cannot report.
Existing seven MQTT entities are retained temporarily for backward compatibility.
Do not also install the legacy Universal Media Player YAML, or you will have
two `media_player` entities for the same receiver.

On Raspberry Pi, after connecting valid MQTT credentials/certificates:

```bash
cd /home/pi/onkyo-media-player
git pull --ff-only
.venv/bin/python -m py_compile player/onkyo_media_player.py
sudo supervisorctl restart onkyo-media-player
sudo supervisorctl tail -100 onkyo-media-player stdout
```

To inspect discovery/state without changing Home Assistant, use a properly
authenticated MQTT subscriber on `homeassistant/media_player/#` and
`onkyo/media_player/#`. The built-in HA MQTT integration will ignore the
media-player-specific discovery entry until the custom integration is installed.

**Dependency note:** This is a third-party Home Assistant integration, not
built-in Home Assistant functionality; review its code/security before
installing and pin a tested release where possible.
