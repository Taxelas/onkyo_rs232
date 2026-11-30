# Onkyo TX-SR876 RS-232 to MQTT bridge

The running receiver is connected to the Raspberry Pi via RS-232. The script communicates with the Pi's local serial TCP endpoint `127.0.0.1:60127`; it does not use a MikroTik router.

The production service runs as `pi` through Supervisor using:

```ini
[program:onkyo2mqtt]
command=/home/pi/onkyo2mqtt/venv/bin/python /home/pi/onkyo2mqtt/onkyo2mqtt.py
directory=/home/pi/onkyo2mqtt
user=pi
```

This branch removes automatic volume acceleration and takes MQTT credentials from `credentials.ini` (never committed).

## One-time: read-only SSH deploy key on Raspberry Pi

Run as `pi`. A dedicated key grants read-only access to this single GitHub repository.

```bash
install -d -m 700 ~/.ssh
ssh-keygen -t ed25519 -a 100 -f ~/.ssh/onkyo_github_deploy -C "rpi-876-readonly"
cat ~/.ssh/onkyo_github_deploy.pub
```

Add **only the public key** to GitHub: repository **Settings → Deploy keys → Add deploy key**. Leave **Allow write access** unchecked.

Pin SSH to this key in `~/.ssh/config`:

```sshconfig
Host github-onkyo
    HostName github.com
    User git
    IdentityFile ~/.ssh/onkyo_github_deploy
    IdentitiesOnly yes
```

```bash
chmod 600 ~/.ssh/config
# Confirm the GitHub host fingerprint with GitHub's published SSH fingerprints
# before first accepting the host key:
ssh -T github-onkyo
git clone -b feature/onkyo2mqtt-git-deploy git@github-onkyo:Taxelas/onkyo_rs232.git /home/pi/onkyo-source
```

The generated **private key stays on the Pi**. Do not copy it into chat, Git, or the MQTT settings.

## One-time: local MQTT credentials

Keep the existing running `/home/pi/onkyo2mqtt/` location intact. Create the local credentials file there, not in Git:

```bash
cd /home/pi/onkyo2mqtt
umask 077
cp /home/pi/onkyo-source/credentials.ini.example credentials.ini
nano credentials.ini
chmod 600 credentials.ini
```

Rotate the MQTT password that was previously shared in plaintext, update the broker, and store the replacement only in this file. GitHub SSH deploy keys authenticate **Git fetch/pull**, not MQTT. MQTT remains username/password authentication in this version.

## Deploy and validate

```bash
cd /home/pi/onkyo-source
git pull --ff-only
bash deploy.sh
sudo supervisorctl restart onkyo2mqtt
sudo supervisorctl status onkyo2mqtt
sudo tail -n 40 /var/log/onkyo2mqtt.err.log
sudo tail -n 40 /var/log/onkyo2mqtt.out.log
```

The deploy script runs `py_compile`, backs up the old Python script with a timestamp, and copies the new script into the existing Supervisor location. It **does not** replace your existing virtual environment, change Supervisor settings, restart the service automatically, or touch `mqtt_io`.

## Rollback

```bash
ls -lt /home/pi/onkyo2mqtt/onkyo2mqtt.py.bak.*
cp -p /home/pi/onkyo2mqtt/onkyo2mqtt.py.bak.YYYYMMDDTHHMMSSZ /home/pi/onkyo2mqtt/onkyo2mqtt.py
sudo supervisorctl restart onkyo2mqtt
```

Replace the placeholder backup timestamp with the actual filename.

## MQTT API (unchanged)

- State: `onkyo/state/power`, `volume`, `input`, `mute`
- Commands: `onkyo/set/power`, `volume`, `input`, `mute`, `volup`, `voldown`
- Discovery: `homeassistant/<component>/onkyo_tx_sr876/<name>/config`

The volume change handler publishes the receiver-reported volume without injecting additional volume-up or volume-down ISCP commands.

## Security notes

- Protect `credentials.ini` with file mode 600; never commit secrets.
- Use a dedicated deploy key with write access **disabled**.
- SSH-key authentication protects Git access; MQTT over port 1883 is not TLS-encrypted. MQTT mutual TLS/client-certificate authentication would require a separate broker and client configuration change.
- The broker username/password previously exposed should be rotated.
