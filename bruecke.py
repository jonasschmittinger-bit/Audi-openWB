"""Lokale HTTP-Brücke für openWB. Wird durch einrichten.sh gestartet."""
import hashlib
import ipaddress
import json
import logging
import os
import socket
import subprocess
import sys
import termios
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from carconnectivity.carconnectivity import CarConnectivity
from carconnectivity.drive import ElectricDrive
from carconnectivity_connectors.audi.connector import Connector

logging.disable(logging.CRITICAL)
Connector.fetch_vehicle_images = lambda *args, **kwargs: None
Connector.fetch_parking_position = lambda *args, **kwargs: None
TOKEN = Path("zugang")
STORE = Path("sitzung.json")
CONFIG = Path("einstellungen.json")
NETWORKS = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]


def address(label, other=None):
    while True:
        try:
            ip = ipaddress.IPv4Address(input(label + " > ").strip())
            if any(ip in net for net in NETWORKS) and str(ip) != other:
                return str(ip)
        except ValueError:
            pass
        print("Bitte eine eigene private IPv4-Adresse je Gerät eingeben.")


def number(label, low, high, default=None):
    while True:
        hint = "" if default is None else f" [Standard {default}]"
        raw = input(f"{label} ({low} bis {high}){hint} > ").strip()
        if not raw and default is not None:
            return default
        if raw.isdecimal() and len(raw) <= 6 and low <= int(raw) <= high:
            return int(raw)


def login():
    print("Nur im Browser bei myAudi anmelden. Die vollständige localhost-URL")
    print("hier verdeckt einfügen und Enter drücken. Keine Login-Daten weitergeben.")
    print("Die Hinweise des Hilfsprogramms zu MQTT und sudo bitte ignorieren.", flush=True)
    old = termios.tcgetattr(sys.stdin)
    flags = old.copy()
    flags[3] &= ~termios.ECHO
    tmp = Path("zugang.neu")
    try:
        termios.tcsetattr(sys.stdin, termios.TCSANOW, flags)
        subprocess.run([sys.executable, "-I", "connector/tools/audi_auth0_login.py",
                        "--ui-locales", "de-DE", "--no-install", "--out", str(tmp)], check=True)
        if not tmp.stat().st_size:
            raise ValueError("Anmeldung fehlgeschlagen")
        tmp.chmod(0o600)
        STORE.unlink(missing_ok=True)
        tmp.replace(TOKEN)
    finally:
        termios.tcsetattr(sys.stdin, termios.TCSANOW, old)
        tmp.unlink(missing_ok=True)
        print()


def connection():
    # Pflichtfelder zur lokalen Sitzungszuordnung. Die Anmeldung nutzt nur die Tokendatei.
    cfg = dict(username="local", password="unused",
               auth0_refresh_token_file=str(TOKEN.resolve()), max_age=0)
    return CarConnectivity(config={"carConnectivity": {"connectors": [
        {"type": "audi", "config": cfg}]}}, tokenstore_file=str(STORE))


def vehicles(cc):
    try:
        cc.fetch_all()
    finally:
        for connector in cc.connectors.connectors.values():
            connector.persist()
        cc.persist()
    found = {}
    for car in cc.garage.list_vehicles():
        vin = str(car.vin.value or "").strip().upper()
        if len(vin) != 17:
            continue
        key = hashlib.sha256(vin.encode()).hexdigest()
        for drive in car.drives.drives.values():
            if isinstance(drive, ElectricDrive):
                found[key] = (vin[-4:], drive)
                break
    return found


def setup():
    pi = address("IPv4 des Raspberry Pi")
    wb = address("IPv4 der openWB", pi)
    port = number("HTTP-Port", 1024, 65535, 8787)
    with socket.socket() as test:
        test.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        test.bind((pi, port))
    poll = number("Audi-Abfrage in Minuten", 5, 60, 5)
    age = number("Maximales Messwertalter in Minuten", poll, 1440, max(30, 2 * poll))
    if not TOKEN.exists() or input("Bei myAudi neu anmelden? [j/N] ").lower() == "j":
        login()
    cc = connection()
    try:
        cars = vehicles(cc)
        if not cars:
            raise SystemExit("Kein Fahrzeug mit Elektroantrieb gefunden. Konto prüfen.")
        if len({v[0] for v in cars.values()}) != len(cars):
            raise SystemExit("FIN-Endungen nicht eindeutig. Keine Auswahl gespeichert.")
        for i, (suffix, _) in enumerate(cars.values(), 1):
            print(f"{i}. Fahrzeug mit FIN-Endung {suffix}")
        idx = number("Eigenes Fahrzeug wählen", 1, len(cars))
        key = list(cars)[idx - 1]
        cfg = dict(pi=pi, wb=wb, port=port, poll=poll, age=age, vehicle=key)
        tmp = CONFIG.with_suffix(".neu")
        tmp.write_text(json.dumps(cfg), encoding="utf-8")
        tmp.replace(CONFIG)
    finally:
        cc.shutdown()
    for path in ("soc", "range", "status"):
        print(f"http://{pi}:{port}/{path}")


def measure(cc, key):
    drive = vehicles(cc)[key][1]
    level, km = drive.level, drive.range
    if level.value is None or not 0 <= level.value <= 100 or not level.last_updated:
        raise ValueError("Kein gültiger Ladestand")
    return (round(level.value), level.last_updated, time.monotonic(),
            km.value, km.last_updated)


class Handler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def reply(self, code, message="Fehler"):
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(message.encode())

    def do_GET(self):
        cfg, data = self.server.settings, self.server.sample
        if self.client_address[0] not in (cfg["pi"], cfg["wb"]):
            return self.reply(403)
        if self.path not in ("/soc", "/range", "/status"):
            return self.reply(404)
        if not data:
            return self.reply(503, "Noch keine Daten")
        soc, stamp, fetched, km, km_stamp = data
        valid = km is not None and 0 <= km < float("inf") and km_stamp is not None
        if self.path == "/status":
            info = f"{round(km)} km | {km_stamp.isoformat()}" if valid else "keine Reichweite"
            return self.reply(200, f"{soc} % | {stamp.isoformat()} | {info}")
        value = soc
        if self.path == "/range":
            if not valid:
                return self.reply(503, "Reichweite fehlt")
            value, stamp = round(km), km_stamp
        age = time.time() - stamp.timestamp()
        if not -120 <= age <= cfg["age"] * 60 or time.monotonic() - fetched > cfg["poll"] * 180:
            return self.reply(503, "Messwert oder Abruf zu alt, Uhrzeit prüfen")
        self.reply(200, str(value))


def run():
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    with ThreadingHTTPServer((cfg["pi"], cfg["port"]), Handler) as server:
        server.settings, server.sample = cfg, None
        cc = connection()
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            while True:
                try:
                    server.sample = measure(cc, cfg["vehicle"])
                    print("Messwerte abgerufen")
                except Exception as exc:
                    print("Abruf fehlgeschlagen", type(exc).__name__)
                time.sleep(cfg["poll"] * 60)
        finally:
            server.shutdown()
            cc.shutdown()


if __name__ == "__main__":
    os.umask(0o077)
    try:
        if sys.argv[1:] == ["setup"]:
            setup()
        elif sys.argv[1:] == ["run"]:
            run()
        else:
            sys.exit("Bitte einrichten.sh verwenden.")
    except KeyboardInterrupt:
        if sys.argv[1:] == ["setup"]:
            sys.exit(130)
    except Exception as exc:
        sys.exit("Fehler " + type(exc).__name__ + ". Siehe ANLEITUNG.txt.")
