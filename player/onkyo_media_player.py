#!/usr/bin/env python3
"""Standalone Onkyo TX-SR876 controller: owns ser2net and exports MQTT/HA state.

Does not import or communicate with the legacy onkyo2mqtt program.
It deliberately preserves the MQTT topics and HA unique IDs for a clean cutover.
"""
import configparser
import json
import socket
import threading
import time
from pathlib import Path

import paho.mqtt.client as mqtt

SER_HOST = "127.0.0.1"
SER_PORT = 60127
MQTT_HOST = "192.168.11.67"

# Client-specific settings are deliberately kept outside Git.
CONFIG_FILE = Path(__file__).resolve().with_name("settings.ini")
cfg = configparser.ConfigParser(interpolation=None)
if not cfg.read(CONFIG_FILE):
    raise RuntimeError(f"Missing standalone media player configuration: {CONFIG_FILE}")
MQTT_MODE = cfg.get("mqtt", "mode", fallback="password").lower()
if MQTT_MODE not in ("password", "mtls"):
    raise ValueError("mqtt.mode must be password or mtls")
MQTT_PORT = cfg.getint("mqtt", "port", fallback=(8883 if MQTT_MODE == "mtls" else 1883))
MQTT_USER = cfg.get("mqtt", "username", fallback="")
MQTT_PASS = cfg.get("mqtt", "password", fallback="")
CERT_DIR = CONFIG_FILE.parent / "certs"
MQTT_CA = cfg.get("mqtt", "ca_cert", fallback=str(CERT_DIR / "ca.crt"))
MQTT_CLIENT_CERT = cfg.get("mqtt", "client_cert", fallback=str(CERT_DIR / "onkyo-media-player.crt"))
MQTT_CLIENT_KEY = cfg.get("mqtt", "client_key", fallback=str(CERT_DIR / "onkyo-media-player.key"))

# One MQTT namespace for the physical receiver; extend it with future ISCP features.
MQTT_ROOT = "onkyo-876"
BASE_STATE = f"{MQTT_ROOT}/state"
BASE_SET = f"{MQTT_ROOT}/set"
AVAILABILITY_TOPIC = f"{MQTT_ROOT}/availability"
DISCOVERY_PREFIX = "homeassistant"
DEVICE_ID = "onkyo_tx_sr876"
DEVICE_NAME = "Onkyo TX-SR876"
INPUT_MAP = {
    "10": "DVD/BD", "00": "VCR/DVR", "01": "CBL/SAT",
    "02": "GAME", "03": "AUX", "05": "PC", "23": "TV/CD",
}
INPUT_MAP_REV = {label: code for code, label in INPUT_MAP.items()}

ser_sock = None
ser_lock = threading.Lock()
mqtt_client = None
state_power = None
state_volume = None
state_input = None
state_mute = None
just_sent_qstn = {"PWR": False, "MVL": False, "SLI": False, "AMT": False}


def connect_serial():
    global ser_sock
    while ser_sock is None:
        try:
            print(f"[SER] Connecting to {SER_HOST}:{SER_PORT} ...")
            conn = socket.create_connection((SER_HOST, SER_PORT), timeout=10)
            conn.settimeout(None)
            with ser_lock:
                ser_sock = conn
            print("[SER] Connected.")
            if mqtt_client is not None:
                mqtt_client.publish(AVAILABILITY_TOPIC, "online", qos=1, retain=True)
            # The receiver can answer state queries again.
            # Refresh real state after reconnection; never trust stale retained data.
            for command in ("PWR", "MVL", "SLI", "AMT"):
                just_sent_qstn[command] = True
                send_to_serial(f"!1{command}QSTN")
        except OSError as exc:
            print(f"[SER] Connect failed: {exc}; retrying")
            time.sleep(3)


def send_to_serial(command):
    global ser_sock
    with ser_lock:
        if ser_sock is None:
            return
        try:
            ser_sock.sendall(command.encode("ascii") + b"\x0d")
            print(f"[SER<-MQTT] {command}")
        except OSError as exc:
            print(f"[SER] Send failed: {exc}")
            try:
                ser_sock.close()
            except OSError:
                pass
            ser_sock = None


def serial_reader():
    global ser_sock
    buf = b""
    while True:
        if ser_sock is None:
            connect_serial()
            buf = b""
        try:
            chunk = ser_sock.recv(64)
            if not chunk:
                raise ConnectionError("serial socket closed")
            buf += chunk
            while True:
                positions = [buf.find(delim) for delim in (b"\x0d", b"\x1a")]
                positions = [pos for pos in positions if pos >= 0]
                if not positions:
                    break
                pos = min(positions)
                line, buf = buf[:pos], buf[pos + 1:]
                if line.startswith(b"!"):
                    try:
                        message = line.decode("ascii")
                    except UnicodeDecodeError:
                        continue
                    print(f"[SER->MQTT] {message}")
                    handle_iscp_message(message)
        except (OSError, ConnectionError) as exc:
            print(f"[SER] Disconnected: {exc}")
            if mqtt_client is not None:
                mqtt_client.publish(AVAILABILITY_TOPIC, "offline", qos=1, retain=True)
            with ser_lock:
                if ser_sock is not None:
                    try:
                        ser_sock.close()
                    except OSError:
                        pass
                ser_sock = None
            time.sleep(1)


def publish_state(field, value):
    """One retained JSON state document for all receiver properties."""
    snapshot = {
        "power": state_power,
        "volume": state_volume,
        "input": state_input,
        "mute": state_mute,
    }
    mqtt_client.publish(BASE_STATE, json.dumps(snapshot), qos=1, retain=True)


def publish_snapshot():
    publish_state(None, None)


def handle_iscp_message(message):
    global state_power, state_volume, state_input, state_mute
    if not message.startswith("!1") or len(message) < 6:
        return
    command, param = message[2:5], message[5:]
    if command == "PWR":
        state_power = "ON" if param == "01" else "OFF"
        publish_state("power", state_power)
        if just_sent_qstn["PWR"]:
            just_sent_qstn["PWR"] = False
        else:
            just_sent_qstn["PWR"] = True
            send_to_serial("!1PWRQSTN")
            if state_power == "ON":
                just_sent_qstn["MVL"] = True
                send_to_serial("!1MVLQSTN")
    elif command == "MVL":
        try:
            state_volume = max(0, min(100, int(param, 16)))
        except ValueError:
            return
        publish_state("volume", state_volume)
        # No acceleration or synthetic volume-step commands.
        if just_sent_qstn["MVL"]:
            just_sent_qstn["MVL"] = False
        else:
            just_sent_qstn["MVL"] = True
            send_to_serial("!1MVLQSTN")
    elif command == "SLI":
        state_input = INPUT_MAP.get(param, f"RAW_{param}")
        publish_state("input", state_input)
        if just_sent_qstn["SLI"]:
            just_sent_qstn["SLI"] = False
        else:
            just_sent_qstn["SLI"] = True
            send_to_serial("!1SLIQSTN")
    elif command == "AMT":
        state_mute = "ON" if param == "01" else "OFF"
        publish_state("mute", state_mute)


def handle_mqtt_message(client, userdata, msg):
    try:
        payload = msg.payload.decode().strip()
    except UnicodeDecodeError:
        return
    if not msg.topic.startswith(BASE_SET + "/"):
        return
    name = msg.topic[len(BASE_SET) + 1:]
    print(f"[MQTT->SER] {name}={payload}")
    if name == "power":
        value = payload.upper()
        if value in ("ON", "1", "TRUE"):
            send_to_serial("!1PWR01")
        elif value in ("OFF", "0", "FALSE"):
            send_to_serial("!1PWR00")
    elif name == "volume":
        try:
            volume = max(0, min(100, int(payload)))
        except ValueError:
            return
        send_to_serial(f"!1MVL{volume:02X}")
    elif name == "input":
        if payload in INPUT_MAP_REV:
            send_to_serial(f"!1SLI{INPUT_MAP_REV[payload]}")
    elif name == "mute":
        if payload.upper() in ("ON", "1", "TRUE"):
            send_to_serial("!1AMT01")
        elif payload.upper() in ("OFF", "0", "FALSE"):
            send_to_serial("!1AMT00")
    elif name == "volup":
        send_to_serial("!1MVLUP")
    elif name == "voldown":
        send_to_serial("!1MVLDOWN")


def publish_discovery():
    """Publish native MQTT entities, all grouped under one HA device."""
    device = {
        "identifiers": [DEVICE_ID],
        "name": DEVICE_NAME,
        "manufacturer": "Onkyo",
        "model": "TX-SR876",
    }

    def announce(kind, suffix, config):
        config["device"] = device
        config["availability_topic"] = AVAILABILITY_TOPIC
        mqtt_client.publish(
            f"{DISCOVERY_PREFIX}/{kind}/{DEVICE_ID}/{suffix}/config",
            json.dumps(config), qos=1, retain=True,
        )

    announce("switch", "power", {
        "name": f"{DEVICE_NAME} Power", "unique_id": f"{DEVICE_ID}_power",
        "state_topic": BASE_STATE,
        "value_template": "{{ value_json.power }}",
        "command_topic": f"{BASE_SET}/power",
        "payload_on": "ON", "payload_off": "OFF", "icon": "mdi:power",
    })
    announce("number", "volume", {
        "name": f"{DEVICE_NAME} Volume", "unique_id": f"{DEVICE_ID}_volume",
        "state_topic": BASE_STATE,
        "value_template": "{{ value_json.volume }}",
        "command_topic": f"{BASE_SET}/volume",
        "min": 0, "max": 100, "step": 1,
        "unit_of_measurement": "%", "icon": "mdi:volume-high",
    })
    announce("select", "input", {
        "name": f"{DEVICE_NAME} Input", "unique_id": f"{DEVICE_ID}_input",
        "state_topic": BASE_STATE,
        "value_template": "{{ value_json.input }}",
        "command_topic": f"{BASE_SET}/input",
        "options": list(INPUT_MAP_REV), "icon": "mdi:video-input-hdmi",
    })
    announce("switch", "mute", {
        "name": f"{DEVICE_NAME} Mute", "unique_id": f"{DEVICE_ID}_mute",
        "state_topic": BASE_STATE,
        "value_template": "{{ value_json.mute }}",
        "command_topic": f"{BASE_SET}/mute",
        "payload_on": "ON", "payload_off": "OFF",
        "icon": "mdi:volume-mute",
    })
    for name, icon in (("volup", "mdi:volume-plus"),
                       ("voldown", "mdi:volume-minus")):
        announce("button", name, {
            "name": f"{DEVICE_NAME} Volume {'Up' if name == 'volup' else 'Down'}",
            "unique_id": f"{DEVICE_ID}_{name}",
            "command_topic": f"{BASE_SET}/{name}", "icon": icon,
        })
    announce("sensor", "volume_state", {
        "name": f"{DEVICE_NAME} Volume Sensor",
        "unique_id": f"{DEVICE_ID}_volume_sensor",
        "state_topic": BASE_STATE,
        "value_template": "{{ value_json.volume }}",
        "unit_of_measurement": "%", "state_class": "measurement",
        "icon": "mdi:volume-medium",
    })
    # Remove retained discovery from the previously attempted custom integration.
    mqtt_client.publish(
        "homeassistant/media_player/onkyo_tx_sr876/config",
        b"", qos=1, retain=True,
    )
    print("[MQTT] Discovery published for one Onkyo device.")


def on_mqtt_connect(client, userdata, flags, rc):
    if rc == 0:
        print("[MQTT] Connected.")
        client.subscribe(f"{BASE_SET}/#")
        publish_discovery()
        publish_snapshot()
        client.publish(
            AVAILABILITY_TOPIC,
            "online" if ser_sock is not None else "offline",
            qos=1, retain=True,
        )
    else:
        print(f"[MQTT] Connection failed: {rc}")


def main():
    global mqtt_client
    mqtt_client = mqtt.Client()
    mqtt_client.will_set(
        AVAILABILITY_TOPIC, "offline", qos=1, retain=True
    )
    if MQTT_MODE == "mtls":
        # Requires a broker cert with a SAN matching MQTT_HOST.
        mqtt_client.tls_set(
            ca_certs=MQTT_CA,
            certfile=MQTT_CLIENT_CERT,
            keyfile=MQTT_CLIENT_KEY,
        )
        print(f"[MEDIA PLAYER] Using client-certificate TLS to {MQTT_HOST}:{MQTT_PORT}")
    elif MQTT_USER and MQTT_PASS:
        mqtt_client.username_pw_set(MQTT_USER, MQTT_PASS)
    else:
        raise RuntimeError("Password mode requires MQTT username and password")
    mqtt_client.on_connect = on_mqtt_connect
    mqtt_client.on_message = handle_mqtt_message
    while True:
        try:
            mqtt_client.connect(MQTT_HOST, MQTT_PORT, 60)
            break
        except OSError as exc:
            print(f"[MQTT] Connect failed: {exc}; retrying")
            time.sleep(3)
    mqtt_client.loop_start()
    threading.Thread(target=serial_reader, name="onkyo-serial", daemon=True).start()
    while True:
        time.sleep(60)


if __name__ == "__main__":
    main()
