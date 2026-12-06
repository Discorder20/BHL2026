from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import threading
import time
import uuid
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

# Shared BLE UUIDs — identical to android_app/.../BleConstants.kt
BLE_SERVICE_UUID = "d10a7400-1974-4b1e-9a55-d10a57740001"
BLE_ALERT_CHAR_UUID = "d10a7400-1974-4b1e-9a55-d10a57740002"
BLE_DEVICE_NAME = "DIORA-STT-74"
DAEMON_HOST = "127.0.0.1"
DAEMON_PORT = int(os.environ.get("RADIO_BT_PORT", "17474"))
BLE_CHUNK_SIZE = 150

AGENT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = Path(os.environ.get("RADIO_PROJECT_DIR") or AGENT_DIR.parent).resolve()
OUTBOX_PATH = PROJECT_ROOT / "bluetooth_outbox.json"


def _log(msg: str) -> None:
    print(f"[radio-bt] {msg}", file=sys.stderr, flush=True)


def build_alert_payload(
    severity: str,
    category: str,
    summary: str,
    quote: str = "",
    timestamp: str | None = None,
) -> dict[str, Any]:
    ts = timestamp or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    short_msg = (summary or "").strip()
    if len(short_msg) > 260:
        short_msg = short_msg[:257] + "..."
    short_quote = (quote or "").strip()
    if len(short_quote) > 140:
        short_quote = short_quote[:137] + "..."
    return {
        "id": f"alert-{int(time.time() * 1000)}",
        "sev": (severity or "SREDNI").upper().strip(),
        "cat": (category or "Bezpieczeństwo").strip()[:48],
        "msg": short_msg,
        "quote": short_quote,
        "ts": ts,
    }


def _chunk_bytes(data: bytes, chunk_size: int = BLE_CHUNK_SIZE) -> list[bytes]:
    if not data:
        return []
    return [data[i : i + chunk_size] for i in range(0, len(data), chunk_size)]


def _save_to_outbox(payload: dict[str, Any]) -> None:
    try:
        items: list[dict[str, Any]] = []
        if OUTBOX_PATH.exists():
            raw = json.loads(OUTBOX_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                items = raw
        items.append(payload)
        OUTBOX_PATH.write_text(
            json.dumps(items[-20:], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass


async def check_bluetooth_radio() -> dict[str, Any]:
    """Checks whether the laptop's Bluetooth adapter exists, is powered ON, and supports BLE Peripheral."""
    if sys.platform != "win32":
        return {
            "available": False,
            "poweredOn": False,
            "peripheralSupported": False,
            "reason": "non-windows",
        }
    try:
        from winrt.windows.devices.bluetooth import BluetoothAdapter
        from winrt.windows.devices.radios import RadioState

        adapter = await BluetoothAdapter.get_default_async()
        if adapter is None:
            return {
                "available": False,
                "poweredOn": False,
                "peripheralSupported": False,
                "reason": "Brak adaptera Bluetooth w laptopie",
            }
        radio = await adapter.get_radio_async()
        powered_on = bool(radio and radio.state == RadioState.ON)
        return {
            "available": True,
            "poweredOn": powered_on,
            "peripheralSupported": bool(adapter.is_peripheral_role_supported),
            "lowEnergySupported": bool(adapter.is_low_energy_supported),
            "reason": None if powered_on else "Bluetooth jest wyłączony w ustawieniach Windows",
        }
    except Exception as exc:
        return {
            "available": False,
            "poweredOn": False,
            "peripheralSupported": False,
            "reason": str(exc),
        }


async def scan_nearby_ble(timeout: float = 3.0) -> dict[str, Any]:
    """Scans nearby BLE devices (useful for diagnostics and Android phone visibility)."""
    radio_info = await check_bluetooth_radio()
    found: list[dict[str, Any]] = []
    if radio_info.get("poweredOn"):
        try:
            from bleak import BleakScanner

            devices_and_adv = await BleakScanner.discover(timeout=timeout, return_adv=True)
            for _addr, (dev, adv) in devices_and_adv.items():
                name = (dev.name or adv.local_name or "").strip()
                uuids = [u.lower() for u in (adv.service_uuids or [])]
                if name or BLE_SERVICE_UUID.lower() in uuids:
                    found.append(
                        {
                            "name": name or dev.address,
                            "address": dev.address,
                            "rssi": adv.rssi,
                            "hasService": BLE_SERVICE_UUID.lower() in uuids,
                        }
                    )
        except Exception as exc:
            _log(f"BLE scan warning: {exc}")

    return {
        "radio": radio_info,
        "devices": found[:15],
        "scannedAt": datetime.now().strftime("%H:%M:%S"),
    }


class DioraBluetoothDaemon:
    """
    Persistent Windows BLE GATT Peripheral Server (WinRT GattServiceProvider)
    delivering offline security notifications to the Android companion app
    with ZERO Wi-Fi or internet connection.
    """

    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop
        self.provider = None
        self.characteristic = None
        self.advertising = False
        self.subscribed_clients = 0
        self.last_error: str | None = None
        self.radio_state: dict[str, Any] = {
            "available": False,
            "poweredOn": False,
            "peripheralSupported": False,
        }
        self.latest_payload_bytes: bytes = b""
        self.last_alert: dict[str, Any] | None = None
        self.sent_count: int = 0
        self._stop_event = asyncio.Event()

    async def start_gatt_server(self) -> bool:
        self.radio_state = await check_bluetooth_radio()
        if not self.radio_state.get("poweredOn"):
            self.advertising = False
            self.last_error = self.radio_state.get("reason") or "Bluetooth jest wyłączony"
            return False

        if self.advertising and self.provider and self.characteristic:
            return True

        try:
            import winrt.windows.devices.bluetooth.genericattributeprofile as gatt
            from winrt.windows.storage.streams import DataWriter

            service_uuid = uuid.UUID(BLE_SERVICE_UUID)
            char_uuid = uuid.UUID(BLE_ALERT_CHAR_UUID)

            provider_result = await gatt.GattServiceProvider.create_async(service_uuid)
            if provider_result.error != 0:  # 0 == BluetoothError.SUCCESS
                self.advertising = False
                self.last_error = (
                    f"Nie udało się utworzyć usługi BLE GATT (kod {provider_result.error})."
                )
                return False

            provider = provider_result.service_provider
            char_params = gatt.GattLocalCharacteristicParameters()
            char_params.characteristic_properties = (
                gatt.GattCharacteristicProperties.READ
                | gatt.GattCharacteristicProperties.NOTIFY
            )
            char_params.read_protection_level = gatt.GattProtectionLevel.PLAIN
            char_params.user_description = "DIORA STT-74 Android Security Alerts"

            char_result = await provider.service.create_characteristic_async(
                char_uuid, char_params
            )
            if char_result.error != 0:
                self.advertising = False
                self.last_error = (
                    f"Nie udało się utworzyć charakterystyki BLE (kod {char_result.error})."
                )
                return False

            characteristic = char_result.characteristic

            def on_read_requested(_sender, args) -> None:
                deferral = args.get_deferral()
                try:
                    req = args.get_request_async()

                    def _finish_read(fut) -> None:
                        try:
                            request = fut.get_results()
                            writer = DataWriter()
                            data = self.latest_payload_bytes or b'{"status":"ready"}\n'
                            writer.write_bytes(data)
                            request.respond_with_value(writer.detach_buffer())
                        except Exception as exc:
                            _log(f"BLE read handler error: {exc}")
                        finally:
                            deferral.complete()

                    req.completed = lambda op, _status: _finish_read(op)
                except Exception as exc:
                    _log(f"BLE read setup error: {exc}")
                    deferral.complete()

            def on_subscribed_changed(sender, _args) -> None:
                try:
                    count = len(sender.subscribed_clients)
                    self.subscribed_clients = count
                    _log(f"Podłączone telefony Android (subskrybenci BLE): {count}")
                except Exception:
                    pass

            characteristic.add_read_requested(on_read_requested)
            characteristic.add_subscribed_clients_changed(on_subscribed_changed)

            adv_params = gatt.GattServiceProviderAdvertisingParameters()
            adv_params.is_connectable = True
            adv_params.is_discoverable = True

            provider.start_advertising_with_parameters(adv_params)

            self.provider = provider
            self.characteristic = characteristic
            self.advertising = True
            self.last_error = None
            _log(f"Serwer BLE GATT uruchomiony dla Androida ({BLE_SERVICE_UUID})")
            return True
        except Exception as exc:
            self.advertising = False
            self.last_error = f"Błąd uruchamiania serwera BLE: {exc}"
            _log(self.last_error)
            return False

    async def stop_gatt_server(self) -> None:
        if self.provider:
            try:
                self.provider.stop_advertising()
            except Exception:
                pass
        self.provider = None
        self.characteristic = None
        self.advertising = False
        self.subscribed_clients = 0

    async def refresh_radio(self) -> dict[str, Any]:
        self.radio_state = await check_bluetooth_radio()
        if self.radio_state.get("poweredOn") and not self.advertising:
            await self.start_gatt_server()
        elif not self.radio_state.get("poweredOn") and self.advertising:
            await self.stop_gatt_server()
        return self.get_status()

    async def push_alert(self, payload: dict[str, Any]) -> dict[str, Any]:
        encoded = (
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
        ).encode("utf-8")
        self.latest_payload_bytes = encoded
        self.last_alert = payload
        _save_to_outbox(payload)

        self.radio_state = await check_bluetooth_radio()
        if not self.radio_state.get("poweredOn"):
            return {
                "ok": False,
                "delivered": False,
                "method": "outbox",
                "message": "Bluetooth w laptopie jest wyłączony — włącz BT, aby wysłać alarm na Androida.",
                "status": self.get_status(),
            }

        if not self.advertising:
            await self.start_gatt_server()

        notified_clients = 0
        if self.characteristic is not None:
            try:
                from winrt.windows.storage.streams import DataWriter

                notified_clients = len(self.characteristic.subscribed_clients)
                self.subscribed_clients = notified_clients
                if notified_clients > 0:
                    for chunk in _chunk_bytes(encoded):
                        writer = DataWriter()
                        writer.write_bytes(chunk)
                        await self.characteristic.notify_value_async(writer.detach_buffer())
                        await asyncio.sleep(0.03)
                    self.sent_count += 1
                    _log(
                        f"Wysłano powiadomienie BLE Notify do {notified_clients} telefonów Android."
                    )
                    return {
                        "ok": True,
                        "delivered": True,
                        "method": "ble-gatt-notify",
                        "subscribedClients": notified_clients,
                        "message": f"Wysłano powiadomienie przez Bluetooth na telefon Android ({notified_clients} aktywne połączenie BLE).",
                        "status": self.get_status(),
                    }
            except Exception as exc:
                _log(f"BLE Notify error: {exc}")

        return {
            "ok": True,
            "delivered": False,
            "method": "ble-advertising-waiting",
            "subscribedClients": 0,
            "message": (
                f"Alert czeka w nadajniku BLE ({BLE_DEVICE_NAME}) — "
                "połącz aplikację DIORA Alert na telefonie Android przez Bluetooth."
            ),
            "status": self.get_status(),
        }

    def get_status(self) -> dict[str, Any]:
        return {
            "ok": True,
            "daemonRunning": True,
            "serviceUuid": BLE_SERVICE_UUID,
            "characteristicUuid": BLE_ALERT_CHAR_UUID,
            "deviceName": BLE_DEVICE_NAME,
            "radio": self.radio_state,
            "advertising": self.advertising,
            "subscribedClients": self.subscribed_clients,
            "sentCount": self.sent_count,
            "lastAlert": self.last_alert,
            "error": self.last_error,
        }

    async def background_monitor(self) -> None:
        while not self._stop_event.is_set():
            try:
                await self.refresh_radio()
            except Exception as exc:
                _log(f"Background BT monitor warning: {exc}")
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=6.0)
            except asyncio.TimeoutError:
                pass


def _start_control_http_server(daemon: DioraBluetoothDaemon) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_json(self, code: int, data: dict[str, Any]) -> None:
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/status":
                self._send_json(200, daemon.get_status())
            elif self.path == "/refresh":
                fut = asyncio.run_coroutine_threadsafe(daemon.refresh_radio(), daemon.loop)
                try:
                    self._send_json(200, fut.result(timeout=8))
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
            else:
                self._send_json(404, {"ok": False, "error": "Not found"})

        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/notify":
                self._send_json(404, {"ok": False, "error": "Not found"})
                return
            length = int(self.headers.get("Content-Length", "0") or "0")
            body = self.rfile.read(length).decode("utf-8", errors="replace") if length else "{}"
            try:
                payload = json.loads(body)
            except Exception as exc:
                self._send_json(400, {"ok": False, "error": f"Invalid JSON: {exc}"})
                return

            fut = asyncio.run_coroutine_threadsafe(daemon.push_alert(payload), daemon.loop)
            try:
                res = fut.result(timeout=12)
                self._send_json(200, res)
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})

    server = ThreadingHTTPServer((DAEMON_HOST, DAEMON_PORT), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def send_bluetooth_alert(
    severity: str,
    category: str,
    summary: str,
    quote: str = "",
    timestamp: str | None = None,
) -> dict[str, Any]:
    """
    Synchronous entrypoint called by security_agent/tools.py immediately when the chatbot
    detects a threat and writes to notatki.txt. Sends over local BLE GATT daemon (no internet!).
    """
    payload = build_alert_payload(
        severity=severity,
        category=category,
        summary=summary,
        quote=quote,
        timestamp=timestamp,
    )

    try:
        resp = httpx.post(
            f"http://{DAEMON_HOST}:{DAEMON_PORT}/notify",
            json=payload,
            timeout=10.0,
        )
        if resp.status_code == 200:
            return resp.json()
    except Exception:
        pass

    _save_to_outbox(payload)
    return {
        "ok": False,
        "delivered": False,
        "method": "outbox",
        "message": (
            "Serwer Bluetooth nie jest uruchomiony — alert zapisano w bluetooth_outbox.json. "
            "Uruchom aplikację Electron (lub `python security_agent/bluetooth_bridge.py --daemon`)."
        ),
    }


async def run_daemon_forever() -> None:
    loop = asyncio.get_running_loop()
    daemon = DioraBluetoothDaemon(loop)
    http_server = _start_control_http_server(daemon)
    _log(f"Android BLE daemon listening on http://{DAEMON_HOST}:{DAEMON_PORT}")
    print(
        json.dumps({"event": "ready", "port": DAEMON_PORT, "serviceUuid": BLE_SERVICE_UUID}),
        flush=True,
    )
    try:
        await daemon.background_monitor()
    finally:
        await daemon.stop_gatt_server()
        http_server.shutdown()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Offline serwer Bluetooth LE (WinRT GATT) wysyłający alerty zagrożeń na telefon Android."
    )
    parser.add_argument("--daemon", action="store_true", help="Uruchom stały serwer BLE GATT.")
    parser.add_argument("--scan", action="store_true", help="Przeskanuj pobliskie urządzenia BLE.")
    parser.add_argument("--test-push", action="store_true", help="Wyślij testowy alarm na telefon Android przez BT.")
    args = parser.parse_args()

    if args.daemon:
        try:
            asyncio.run(run_daemon_forever())
        except KeyboardInterrupt:
            pass
        return

    if args.scan:
        print(json.dumps(asyncio.run(scan_nearby_ble()), ensure_ascii=False, indent=2))
        return

    if args.test_push:
        result = send_bluetooth_alert(
            severity="KRYTYCZNY",
            category="Test Bluetooth",
            summary="Testowe powiadomienie zagrożenia z radia DIORA STT-74 (wysłane przez Bluetooth bez internetu).",
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    try:
        resp = httpx.get(f"http://{DAEMON_HOST}:{DAEMON_PORT}/status", timeout=2.0)
        print(resp.text)
    except Exception:
        status = asyncio.run(check_bluetooth_radio())
        print(json.dumps({"daemonRunning": False, "radio": status}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
