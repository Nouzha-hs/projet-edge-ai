"""
simulateur_souss.py - Membre 3
Simule le climat du Souss (Agadir / Taroudant) et publie en MQTT.

Usage:
    python simulateur_souss.py                      # scenario canicule, 1 s = 30 min simulees
    python simulateur_souss.py --scenario chergui
    python simulateur_souss.py --scenario hiver --interval 0.5
    python simulateur_souss.py --dry-run            # sans broker (affiche seulement)

Topics:
    souss/sensors  (publie, QoS 1) -> JSON horodaté: t, rh, wind, rad, et0, soil, p_eff...
    souss/pump     (ecoute)  -> "ON" ou "OFF" (decision envoyee par la STM32 via le bridge)

NB: l'ET0 ici est une approximation simplifiee. Remplace-la par l'ET0 FAO-56
reelle de Membre 2 (Copernicus) quand elle est disponible.
"""
import argparse
import json
import math
import random
import sqlite3
import time
import uuid
from pathlib import Path

try:
    import paho.mqtt.client as mqtt
except ImportError:
    mqtt = None

KC = 0.85  # coefficient cultural (cf. document)

# Tmin, Tmax (deg C), humidite relative min/max (%), vent moyen (m/s), rayonnement max (W/m2)
SCENARIOS = {
    "canicule": dict(tmin=24, tmax=38, rh_min=18, rh_max=45, wind=4.0, rad_max=950),
    "chergui":  dict(tmin=28, tmax=42, rh_min=8,  rh_max=22, wind=8.0, rad_max=900),
    "hiver":    dict(tmin=8,  tmax=16, rh_min=55, rh_max=85, wind=2.0, rad_max=500),
}
TOPIC_SENSORS = "souss/sensors"
TOPIC_PUMP = "souss/pump"


class SensorOutbox:
    """SQLite outbox: garde une mesure jusqu'à l'accusé MQTT QoS 1."""

    def __init__(self, path, max_rows):
        self.path = path
        self.max_rows = max_rows
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=10)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS sensor_outbox ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, payload TEXT NOT NULL)"
        )
        self.db.commit()

    def enqueue(self, payload):
        self.db.execute("INSERT INTO sensor_outbox(payload) VALUES (?)", (payload,))
        count = self.db.execute("SELECT COUNT(*) FROM sensor_outbox").fetchone()[0]
        dropped = max(0, count - self.max_rows)
        if dropped:
            self.db.execute(
                "DELETE FROM sensor_outbox WHERE id IN "
                "(SELECT id FROM sensor_outbox ORDER BY id LIMIT ?)",
                (dropped,),
            )
        self.db.commit()
        if dropped:
            print(f"[OUTBOX] Limite atteinte : {dropped} ancienne(s) mesure(s) supprimée(s).", flush=True)

    def pending(self, limit):
        return self.db.execute(
            "SELECT id, payload FROM sensor_outbox ORDER BY id LIMIT ?", (limit,)
        ).fetchall()

    def acknowledge(self, row_id):
        self.db.execute("DELETE FROM sensor_outbox WHERE id = ?", (row_id,))
        self.db.commit()

    def close(self):
        self.db.close()


def flush_outbox(client, outbox, batch_size):
    """Transmet les mesures en attente dans l'ordre; ne les retire qu'après PUBACK."""
    if client is None or not client.is_connected():
        return 0
    sent = 0
    for row_id, payload in outbox.pending(batch_size):
        try:
            info = client.publish(TOPIC_SENSORS, payload, qos=1, retain=False)
            if info.rc != mqtt.MQTT_ERR_SUCCESS:
                break
            info.wait_for_publish(timeout=2)
            if not info.is_published():
                break
        except (RuntimeError, ValueError):
            break
        outbox.acknowledge(row_id)
        sent += 1
    return sent


def meteo(hour, sc):
    """Meteo pour une heure donnee (0-24) selon le scenario."""
    # Temperature: minimum ~6h, maximum ~15h
    t_mean = (sc["tmax"] + sc["tmin"]) / 2
    amp = (sc["tmax"] - sc["tmin"]) / 2
    t = t_mean + amp * math.sin(2 * math.pi * (hour - 9) / 24) + random.gauss(0, 0.3)

    # Humidite: inverse de la temperature
    frac = (t - sc["tmin"]) / (sc["tmax"] - sc["tmin"])
    frac = min(1, max(0, frac))
    rh = sc["rh_max"] - frac * (sc["rh_max"] - sc["rh_min"]) + random.gauss(0, 1)
    rh = min(100, max(3, rh))

    # Vent: plus fort l'apres-midi
    wind = max(0.0, sc["wind"] * (0.7 + 0.5 * max(0, math.sin(math.pi * (hour - 8) / 12))) + random.gauss(0, 0.3))

    # Rayonnement: courbe solaire 6h-18h
    if 6 <= hour <= 18:
        rad = sc["rad_max"] * math.sin(math.pi * (hour - 6) / 12) + random.gauss(0, 15)
    else:
        rad = 0.0
    rad = max(0.0, rad)
    return t, rh, wind, rad


def et0_hourly(t, rh, wind, rad):
    """ET0 approximative en mm/h (formule simplifiee, a remplacer par FAO-56 reelle)."""
    et0 = 0.0004 * rad * (1 + 0.02 * (t - 20)) + 0.05 * wind * (1 - rh / 100)
    return max(0.0, et0)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--scenario", choices=SCENARIOS, default="canicule")
    p.add_argument("--host", default="localhost")
    p.add_argument("--port", type=int, default=1883)
    p.add_argument("--interval", type=float, default=1.0, help="secondes reelles par pas")
    p.add_argument("--step-min", type=int, default=30, help="minutes simulees par pas")
    p.add_argument("--days", type=int, default=1)
    p.add_argument("--soil0", type=float, default=45.0, help="humidite initiale du sol (%%)")
    p.add_argument("--outbox", default=str(Path(__file__).with_name("souss_outbox.sqlite3")),
                   help="fichier SQLite de mesures à transmettre (mode MQTT)")
    p.add_argument("--outbox-max-rows", type=int, default=100000,
                   help="capacité maximale de la file persistante")
    p.add_argument("--outbox-batch", type=int, default=25,
                   help="nombre maximum de mesures acquittées par pas")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()
    if args.interval <= 0 or args.step_min <= 0 or args.days <= 0:
        p.error("--interval, --step-min et --days doivent être positifs")
    if args.outbox_max_rows <= 0 or args.outbox_batch <= 0:
        p.error("--outbox-max-rows et --outbox-batch doivent être positifs")

    sc = SCENARIOS[args.scenario]
    state = {"pump": False}
    client = None
    outbox = None

    if not args.dry_run:
        if mqtt is None:
            raise SystemExit("paho-mqtt manquant: pip install paho-mqtt (ou utilise --dry-run)")

        def on_message(c, u, msg):
            command = msg.payload.decode(errors="ignore").strip().upper()
            if command in {"ON", "OFF"}:
                state["pump"] = command == "ON"
            else:
                print(f"Commande pompe MQTT ignorée: {command!r}", flush=True)

        def on_connect(c, u, flags, reason_code, properties=None):
            try:
                failed = bool(reason_code.is_failure)
            except AttributeError:
                failed = int(reason_code) != 0
            if not failed:
                c.subscribe(TOPIC_PUMP, qos=1)
                print("MQTT connecté ; abonnement à souss/pump actif.", flush=True)

        try:
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)  # paho-mqtt >= 2.0
        except AttributeError:
            client = mqtt.Client()  # paho-mqtt 1.x
        client.on_message = on_message
        client.on_connect = on_connect
        client.connect_async(args.host, args.port)
        client.loop_start()
        outbox = SensorOutbox(args.outbox, args.outbox_max_rows)
        print(f"File persistante SQLite : {args.outbox}", flush=True)

    soil = args.soil0
    step_h = args.step_min / 60
    steps = int(24 / step_h) * args.days
    stream_id = uuid.uuid4().hex

    for i in range(steps):
        hour = (i * step_h) % 24
        t, rh, wind, rad = meteo(hour, sc)
        et0 = et0_hourly(t, rh, wind, rad)

        # Bilan hydrique du sol (%): pertes = Kc*ET0, gain = irrigation si pompe ON
        soil -= KC * et0 * step_h * 2.0
        if state["pump"]:
            soil += 1.5
        soil = min(100.0, max(0.0, soil))

        msg = {
            "source_time": time.time(),
            "stream_id": stream_id,
            "seq": i,
            "hour": round(hour, 2),
            "t": round(t, 1),
            "rh": round(rh, 1),
            "wind": round(wind, 1),
            "rad": round(rad, 0),
            "et0": round(et0, 3),
            "p_eff": 0.0,  # Aucun pluviomètre simulé : pluie efficace absente par défaut.
            "soil": round(soil, 1),
            "pump": state["pump"],
            "scenario": args.scenario,
        }
        payload = json.dumps(msg)
        if outbox:
            outbox.enqueue(payload)
            flush_outbox(client, outbox, args.outbox_batch)
        print(payload)
        time.sleep(args.interval)

    if client:
        try:
            # Dernière tentative courte; les éléments non acquittés restent sur disque.
            flush_outbox(client, outbox, args.outbox_batch)
        finally:
            client.loop_stop()
            client.disconnect()
    if outbox:
        outbox.close()


if __name__ == "__main__":
    main()
