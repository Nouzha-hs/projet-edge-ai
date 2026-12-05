"""
bridge_serial_mqtt.py - Membre 3
Pont entre la STM32 (port serie virtuel ST-Link) et le broker MQTT.

    simulateur --MQTT souss/sensors--> [ce bridge] --serie--> STM32
    STM32 --serie "PUMP=ON/OFF"--> [ce bridge] --MQTT souss/pump--> simulateur / dashboard

Usage:
    python bridge_serial_mqtt.py --list-ports            # trouver le port COM de la STM32
    python bridge_serial_mqtt.py --port COM5             # bridge reel
    python bridge_serial_mqtt.py --fake-stm32            # test SANS carte (decision simulee)

Installation:  pip install pyserial paho-mqtt

PROTOCOLE PAR DEFAUT (A CONFIRMER AVEC MEMBRE 1 - voir les constantes en haut):
  PC -> STM32 (une ligne par mesure, 115200 baud, fin de ligne \\n):
      format "kv":   T=38.2,RH=22.0,WIND=4.5,RAD=850,ET0=0.61,SOIL=31.0,P_EFF=0.0
      format "csv":  38.2,22.0,4.5,850,0.61,31.0,0.0  (ordre: T,RH,WIND,RAD,ET0,SOIL,P_EFF)
  STM32 -> PC (toute ligne contenant PUMP=ON ou PUMP=OFF est une decision;
               les autres lignes sont transmises telles quelles a souss/stm32/log):
      PUMP=ON
      PUMP=OFF

Supervision: si la STM32 ne repond plus pendant --timeout secondes alors que la pompe
est ON, le bridge publie OFF sur MQTT pour les consommateurs connectés. Cette action
ne coupe pas directement le relais ; la coupure matérielle doit rester locale STM32.
"""
import argparse
import json
import math
import re
import sys
import threading
import time

try:
    import paho.mqtt.client as mqtt
except ImportError:
    mqtt = None
try:
    import serial
    from serial.tools import list_ports
except ImportError:
    serial = None
    list_ports = None

TOPIC_SENSORS = "souss/sensors"
TOPIC_PUMP = "souss/pump"
TOPIC_LOG = "souss/stm32/log"
TOPIC_FOG_STATUS = "souss/fog/status"
TOPIC_FOG_HEALTH = "souss/fog/health"
TOPIC_FOG_SUMMARY = "souss/fog/summary"

# Garde-fous du contrat de données (unités définies par le simulateur).
MEASUREMENT_RANGES = {
    "t": (-20.0, 60.0), "rh": (0.0, 100.0), "wind": (0.0, 75.0),
    "rad": (0.0, 1500.0), "et0": (0.0, 25.0), "soil": (0.0, 100.0),
    "p_eff": (0.0, 500.0),
}

PUMP_RE = re.compile(r"PUMP\s*[=:]\s*(ON|OFF|1|0)", re.IGNORECASE)


def build_line(d, fmt="kv"):
    """Ligne envoyee a la STM32 pour une mesure d (dict du simulateur)."""
    vals = [d.get("t", 0), d.get("rh", 0), d.get("wind", 0),
            d.get("rad", 0), d.get("et0", 0), d.get("soil", 0),
            d.get("p_eff", 0)]
    if fmt == "csv":
        return ",".join(str(v) for v in vals) + "\n"
    keys = ["T", "RH", "WIND", "RAD", "ET0", "SOIL", "P_EFF"]
    return ",".join(f"{k}={v}" for k, v in zip(keys, vals)) + "\n"


def validate_measurement(d, now=None, max_age=None, future_skew=5.0):
    """Valide le schéma, les unités, l'horodatage et la fraîcheur d'une mesure."""
    if not isinstance(d, dict):
        raise ValueError("le message doit être un objet JSON")
    required = set(MEASUREMENT_RANGES) | {"source_time", "stream_id", "seq"}
    missing = required - d.keys()
    if missing:
        raise ValueError(f"champs manquants: {', '.join(sorted(missing))}")
    if not isinstance(d["stream_id"], str) or not d["stream_id"].strip():
        raise ValueError("stream_id doit être une chaîne non vide")
    if isinstance(d["seq"], bool) or not isinstance(d["seq"], int) or d["seq"] < 0:
        raise ValueError("seq doit être un entier positif ou nul")
    try:
        source_time = float(d["source_time"])
    except (TypeError, ValueError):
        raise ValueError("source_time doit être un timestamp Unix") from None
    if not math.isfinite(source_time):
        raise ValueError("source_time n'est pas fini")
    age = (time.time() if now is None else now) - source_time
    if max_age is not None and age > max_age:
        raise ValueError(f"mesure périmée ({age:.1f} s)")
    if age < -future_skew:
        raise ValueError("timestamp situé dans le futur")

    values = {}
    for key, (minimum, maximum) in MEASUREMENT_RANGES.items():
        value = d[key]
        if isinstance(value, bool):
            raise ValueError(f"{key} doit être numérique")
        try:
            value = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{key} doit être numérique") from None
        if not math.isfinite(value) or not minimum <= value <= maximum:
            raise ValueError(f"{key} hors limites [{minimum}, {maximum}]")
        values[key] = value
    return values, d["stream_id"], d["seq"]


def parse_decision(line):
    """'PUMP=ON' -> 'ON', 'PUMP=OFF' -> 'OFF', sinon None."""
    m = PUMP_RE.search(line)
    if not m:
        return None
    return "ON" if m.group(1).upper() in ("ON", "1") else "OFF"


def fake_decision(d):
    """Decision de remplacement pour tester SANS carte (pas l'IA de Membre 1)."""
    soil, rad = d.get("soil", 50), d.get("rad", 0)
    if soil < 30:
        return "ON"
    if soil < 40 and rad < 100:    # arrosage de nuit/aube seulement
        return "ON"
    return "OFF"


class FogWindowAggregator:
    """Calcule périodiquement des statistiques pour le niveau Fog/Cloud."""

    def __init__(self, interval_s):
        self.interval_s = interval_s
        self.window_started = None
        self.samples = []

    def add(self, values, received_at, pump_state=None):
        if self.window_started is None:
            self.window_started = received_at
        self.samples.append((dict(values), pump_state))
        if received_at - self.window_started < self.interval_s:
            return None

        aggregates = {}
        for key in ("t", "rh", "wind", "rad", "et0", "soil", "p_eff"):
            column = [sample[0][key] for sample in self.samples]
            aggregates[key] = {
                "mean": round(sum(column) / len(column), 3),
                "min": round(min(column), 3),
                "max": round(max(column), 3),
            }
        known_pump = [pump for _, pump in self.samples if isinstance(pump, bool)]
        summary = {
            "type": "fog_window_summary",
            "window_start": self.window_started,
            "window_end": received_at,
            "sample_count": len(self.samples),
            "measurements": aggregates,
            "pump_on_ratio": (sum(known_pump) / len(known_pump)) if known_pump else None,
        }
        self.samples = []
        self.window_started = received_at
        return summary


class Bridge:
    def __init__(self, args):
        self.args = args
        self.ser = None
        self.lock = threading.Lock()
        self.pump_state = "OFF"
        self.last_rx = time.time()
        self.client = None
        self.last_stream_id = None
        self.last_seq = -1
        self.stats_lock = threading.Lock()
        self.stats = {
            "measurements_accepted": 0,
            "measurements_rejected": 0,
            "measurements_stale": 0,
            "duplicates": 0,
            "sequence_gaps": 0,
            "serial_write_errors": 0,
            "pump_decisions": 0,
            "fog_summaries": 0,
        }
        self.last_sensor_at = None
        self.last_edge_rx = None
        self.last_health_publish = 0.0
        self.aggregator = FogWindowAggregator(args.summary_interval)

    def count(self, name, amount=1):
        with self.stats_lock:
            self.stats[name] += amount

    def publish_health(self):
        """Publie un état opérationnel compact pour le dashboard Fog."""
        if self.client is None or not self.client.is_connected():
            return
        now = time.time()
        if now - self.last_health_publish < self.args.health_interval:
            return
        self.last_health_publish = now
        sensor_age = round(now - self.last_sensor_at, 1) if self.last_sensor_at else None
        edge_age = round(now - self.last_edge_rx, 1) if self.last_edge_rx else None
        if self.args.fake_stm32:
            uart_state = "simulation"
        elif self.ser is None or not self.ser.is_open:
            uart_state = "closed"
        elif edge_age is None:
            uart_state = "waiting_response"
        elif edge_age > self.args.timeout:
            uart_state = "silent"
        else:
            uart_state = "responding"

        mqtt_state = "connected" if self.client.is_connected() else "disconnected"
        if mqtt_state != "connected":
            state = "offline"
        elif uart_state in {"closed", "silent"}:
            state = "degraded"
        elif sensor_age is None or sensor_age > self.args.max_age:
            state = "waiting_for_data" if sensor_age is None else "stale_data"
        else:
            state = "healthy"
        with self.stats_lock:
            counters = dict(self.stats)
        payload = {
            "timestamp": now,
            "state": state,
            "mqtt": mqtt_state,
            "uart": uart_state,
            "pump": self.pump_state,
            "sensor_age_s": sensor_age,
            "edge_last_rx_age_s": edge_age,
            **counters,
        }
        self.client.publish(TOPIC_FOG_HEALTH, json.dumps(payload), qos=1, retain=True)

    # ---------------- MQTT
    def on_message(self, client, userdata, msg):
        try:
            d = json.loads(msg.payload.decode())
        except (ValueError, UnicodeDecodeError):
            self.count("measurements_rejected")
            return
        try:
            values, stream_id, seq = validate_measurement(d)
        except ValueError as exc:
            self.count("measurements_rejected")
            print(f"[MESURE REJETÉE] {exc}", flush=True)
            return
        age = time.time() - float(d["source_time"])
        if age > self.args.max_age:
            # L'historique reste disponible aux autres abonnés MQTT, mais une
            # ancienne mesure ne doit pas déclencher une décision Edge tardive.
            self.count("measurements_stale")
            print(f"[HISTORIQUE] mesure âgée de {age:.1f} s laissée aux abonnés MQTT; "
                  "pas de transfert vers la STM32", flush=True)
            return
        if stream_id == self.last_stream_id and seq <= self.last_seq:
            self.count("duplicates")
            print(f"[MESURE REJETÉE] séquence répétée ou ancienne: {seq}", flush=True)
            return
        if stream_id == self.last_stream_id and self.last_seq >= 0 and seq > self.last_seq + 1:
            self.count("sequence_gaps", seq - self.last_seq - 1)
        self.last_stream_id, self.last_seq = stream_id, seq
        self.last_sensor_at = time.time()
        self.count("measurements_accepted")
        summary = self.aggregator.add(values, self.last_sensor_at, d.get("pump"))
        if summary is not None:
            self.client.publish(TOPIC_FOG_SUMMARY, json.dumps(summary), qos=1, retain=False)
            self.count("fog_summaries")
        if self.args.fake_stm32:
            self.publish_pump(fake_decision(values))
            return
        line = build_line(values, self.args.format)
        with self.lock:
            try:
                self.ser.write(line.encode("ascii"))
            except Exception as e:          # port deconnecte, etc.
                self.count("serial_write_errors")
                print(f"[ERREUR serie] ecriture impossible: {e}", flush=True)
                return
        print(f"PC -> STM32 : {line.strip()}", flush=True)

    def publish_pump(self, state):
        self.pump_state = state
        self.count("pump_decisions")
        self.client.publish(TOPIC_PUMP, state, qos=1, retain=False)
        print(f"decision -> {TOPIC_PUMP} : {state}", flush=True)

    def connect_mqtt(self):
        try:
            self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)   # paho-mqtt >= 2.0
        except AttributeError:
            self.client = mqtt.Client()                                  # paho-mqtt 1.x
        self.client.on_message = self.on_message
        self.client.will_set(
            TOPIC_FOG_HEALTH,
            json.dumps({"state": "offline", "reason": "fog_unexpected_disconnect"}),
            qos=1,
            retain=True,
        )
        self.client.connect(self.args.host, self.args.mqtt_port)
        self.client.publish(TOPIC_FOG_STATUS, "online", qos=1, retain=True)
        self.client.subscribe(TOPIC_SENSORS, qos=1)
        self.client.loop_start()
        print(f"MQTT connecte a {self.args.host}:{self.args.mqtt_port}, "
              f"ecoute {TOPIC_SENSORS}", flush=True)

    # ---------------- serie
    def open_serial(self):
        try:
            self.ser = serial.Serial(self.args.port, self.args.baud, timeout=0.2)
        except serial.SerialException as e:
            sys.exit(f"Impossible d'ouvrir {self.args.port}: {e}\n"
                     "- Mauvais port? Lance:  python bridge_serial_mqtt.py --list-ports\n"
                     "- Port deja utilise? Ferme le terminal serie de STM32CubeIDE / PuTTY / Tera Term.")
        print(f"Serie ouvert: {self.args.port} @ {self.args.baud} baud", flush=True)

    def run(self):
        try:
            self.connect_mqtt()
            if self.args.fake_stm32:
                print("MODE TEST: pas de carte, decision simulee (fake_decision).", flush=True)
                while True:
                    self.publish_health()
                    time.sleep(1)
            self.open_serial()
            while True:
                raw = self.ser.readline()
                if raw:
                    line = raw.decode("ascii", errors="ignore").strip()
                    if line:
                        self.last_rx = time.time()
                        self.last_edge_rx = self.last_rx
                        print(f"STM32 -> PC : {line}", flush=True)
                        self.client.publish(TOPIC_LOG, line, qos=1)
                        state = parse_decision(line)
                        if state:
                            self.publish_pump(state)
                elif (self.pump_state == "ON"
                      and time.time() - self.last_rx > self.args.timeout):
                    print(f"[SUPERVISION] STM32 muette depuis {self.args.timeout} s; "
                          "publication MQTT de OFF (la coupure relais reste locale STM32)",
                          flush=True)
                    self.publish_pump("OFF")
                    self.last_rx = time.time()
                self.publish_health()
        finally:
            self.shutdown()

    def shutdown(self):
        """Ferme proprement MQTT et le port série, y compris après Ctrl+C."""
        if self.client is not None:
            try:
                try:
                    info = self.client.publish(TOPIC_FOG_STATUS, "offline", qos=1, retain=True)
                    info.wait_for_publish(timeout=2)
                except (RuntimeError, ValueError):
                    # La connexion peut avoir échoué avant la fermeture.
                    pass
                self.client.disconnect()
            finally:
                self.client.loop_stop()
        if self.ser is not None and self.ser.is_open:
            self.ser.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", help="port COM de la STM32, ex: COM5")
    p.add_argument("--baud", type=int, default=115200)
    p.add_argument("--format", choices=["kv", "csv"], default="kv")
    p.add_argument("--host", default="localhost")
    p.add_argument("--mqtt-port", type=int, default=1883)
    p.add_argument("--timeout", type=float, default=30.0,
                   help="secondes sans reponse STM32 avant pompe OFF")
    p.add_argument("--max-age", type=float, default=60.0,
                   help="âge maximal accepté pour une mesure MQTT (secondes)")
    p.add_argument("--health-interval", type=float, default=5.0,
                   help="intervalle de publication de la supervision Fog (secondes)")
    p.add_argument("--summary-interval", type=float, default=60.0,
                   help="fenêtre d'agrégation Fog (secondes)")
    p.add_argument("--list-ports", action="store_true")
    p.add_argument("--fake-stm32", action="store_true", help="test sans carte")
    args = p.parse_args()

    if (args.max_age <= 0 or args.timeout <= 0 or args.health_interval <= 0
            or args.summary_interval <= 0):
        p.error("--max-age, --timeout, --health-interval et --summary-interval doivent être positifs")

    if args.list_ports:
        if list_ports is None:
            sys.exit("pyserial manquant: pip install pyserial")
        ports = list(list_ports.comports())
        if not ports:
            print("Aucun port serie trouve (carte branchee? driver ST-Link installe?)")
        for pt in ports:
            print(f"{pt.device}\t{pt.description}")
        return
    if mqtt is None:
        sys.exit("paho-mqtt manquant: pip install paho-mqtt")
    if not args.fake_stm32:
        if serial is None:
            sys.exit("pyserial manquant: pip install pyserial")
        if not args.port:
            sys.exit("Donne le port: --port COM5  (liste: --list-ports)  ou teste avec --fake-stm32")
    try:
        Bridge(args).run()
    except KeyboardInterrupt:
        print("\nArret du bridge.")


if __name__ == "__main__":
    main()
