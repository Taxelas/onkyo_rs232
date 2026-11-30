# Onkyo TX-SR876: direct Git deployment on Raspberry Pi

## Architecture

Onkyo TX-SR876 -> RS-232 -> Raspberry Pi local TCP serial bridge 127.0.0.1:60127 -> onkyo2mqtt -> Mosquitto MQTT -> Home Assistant.

No MikroTik router involved. Supervisor runs the Python program. The repository checkout lives at `/home/pi/onkyo-media-player`. The original `/home/pi/onkyo2mqtt/venv` remains in use until a later migration.

## One-time clone

The repository is public, so HTTPS read-only clone needs no GitHub credentials:

```bash
git clone https://github.com/Taxelas/onkyo_rs232.git /home/pi/onkyo-media-player
cd /home/pi/onkyo-media-player
```

## Certificates

Certificate creation happens in the Mosquitto deployment; this repository only consumes the issued Onkyo client certificate. **Do not copy the CA private key.** Certificate verification must succeed before switching the bridge to 8883:

```bash
cd /home/pi/mosquitto
openssl verify -CAfile certs/ca.crt -purpose sslserver certs/server.crt
openssl verify -CAfile certs/ca.crt -purpose sslclient certs/onkyo-media-player.crt
```

From the Pi (both directories are on the same host):

```bash
install -d -m 700 /home/pi/onkyo-media-player/certs
install -m 644 /home/pi/mosquitto/certs/ca.crt /home/pi/onkyo-media-player/certs/ca.crt
install -m 644 /home/pi/mosquitto/certs/onkyo-media-player.crt /home/pi/onkyo-media-player/certs/onkyo-media-player.crt
install -m 600 /home/pi/mosquitto/certs/onkyo-media-player.key /home/pi/onkyo-media-player/certs/onkyo-media-player.key
```

## MQTT configuration (untracked)

```bash
cd /home/pi/onkyo-media-player
umask 077
cp credentials.ini.example credentials.ini
chmod 600 credentials.ini
```

Use `mode = mtls`, `port = 8883` and the certificate paths from the example. There is no password in mTLS mode. For emergency rollback use `mode = password`, `port = 1883` and valid broker credentials, then restart the bridge.

## Supervisor configuration

Back up `/etc/supervisor/conf.d/onkyo2mqtt.conf`, then change only:

```ini
command=/home/pi/onkyo2mqtt/venv/bin/python /home/pi/onkyo-media-player/onkyo2mqtt.py
directory=/home/pi/onkyo-media-player
```

Keep `user=pi`, `autostart=true`, `autorestart=true`, logging settings, and `mqtt_io` unchanged.

Validate and activate:

```bash
/home/pi/onkyo2mqtt/venv/bin/python -m py_compile /home/pi/onkyo-media-player/onkyo2mqtt.py
sudo supervisorctl reread
sudo supervisorctl update
sudo supervisorctl status onkyo2mqtt
sudo tail -n 40 /var/log/onkyo2mqtt.out.log
sudo tail -n 40 /var/log/onkyo2mqtt.err.log
```

`supervisorctl update` restarts programs with changed configs.

## Home Assistant media player

Your MQTT discovery entities are bridged into a Universal Media Player. Open `homeassistant/onkyo-universal-example.yaml` and merge its `template:` and `media_player:` sections into your Home Assistant `configuration.yaml`, adjusting actual entity IDs in Developer Tools > States. Restart Home Assistant (or reload supported configurations).

## Update later

```bash
cd /home/pi/onkyo-media-player
git pull --ff-only
/home/pi/onkyo2mqtt/venv/bin/python -m py_compile onkyo2mqtt.py
sudo supervisorctl restart onkyo2mqtt
```

Your `credentials.ini` and `certs/` are ignored by Git. Never run `git clean -fdx` here: it can remove ignored secrets and keys.

## Troubleshooting

If TLS reports certificate verification errors, inspect the CA chain, SAN IP address, and expiration before restarting the bridge. Do not disable certificate verification. Port 1883 is retained for a controlled rollback.
