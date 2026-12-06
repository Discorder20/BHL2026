package pl.diora.radioalerts

import java.util.UUID

object BleConstants {
    // Identical UUIDs to security_agent/bluetooth_bridge.py on the laptop
    val SERVICE_UUID: UUID = UUID.fromString("d10a7400-1974-4b1e-9a55-d10a57740001")
    val ALERT_CHAR_UUID: UUID = UUID.fromString("d10a7400-1974-4b1e-9a55-d10a57740002")
    val CCCD_UUID: UUID = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb")

    const val CHANNEL_SERVICE_ID = "diora_ble_service"
    const val CHANNEL_ALERTS_ID = "diora_security_alerts"
    const val FOREGROUND_NOTIFICATION_ID = 7401

    const val ACTION_START_BLE = "pl.diora.radioalerts.ACTION_START_BLE"
    const val ACTION_STOP_BLE = "pl.diora.radioalerts.ACTION_STOP_BLE"
}
