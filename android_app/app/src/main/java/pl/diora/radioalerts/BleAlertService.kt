package pl.diora.radioalerts

import android.Manifest
import android.annotation.SuppressLint
import android.app.Service
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothGatt
import android.bluetooth.BluetoothGattCallback
import android.bluetooth.BluetoothGattCharacteristic
import android.bluetooth.BluetoothGattDescriptor
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothProfile
import android.bluetooth.le.BluetoothLeScanner
import android.bluetooth.le.ScanCallback
import android.bluetooth.le.ScanFilter
import android.bluetooth.le.ScanResult
import android.bluetooth.le.ScanSettings
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.ParcelUuid
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import java.nio.charset.StandardCharsets

class BleAlertService : Service() {

    private val handler = Handler(Looper.getMainLooper())
    private var bluetoothAdapter: BluetoothAdapter? = null
    private var scanner: BluetoothLeScanner? = null
    private var bluetoothGatt: BluetoothGatt? = null
    private var isScanning = false
    private var shouldReconnect = false
    private val chunkBuffer = StringBuilder()

    override fun onCreate() {
        super.onCreate()
        val bm = getSystemService(Context.BLUETOOTH_SERVICE) as? BluetoothManager
        bluetoothAdapter = bm?.adapter
        NotificationHelper.ensureChannels(this)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            BleConstants.ACTION_STOP_BLE -> {
                shouldReconnect = false
                disconnectAndStop()
                return START_NOT_STICKY
            }
            else -> {
                startAsForeground("Szukam laptopa DIORA-STT-74 po Bluetooth...")
                shouldReconnect = true
                startBleScan()
                return START_STICKY
            }
        }
    }

    override fun onDestroy() {
        shouldReconnect = false
        cleanupBle()
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    private fun startAsForeground(statusText: String) {
        val notif = NotificationHelper.buildForegroundNotification(this, statusText)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(
                BleConstants.FOREGROUND_NOTIFICATION_ID,
                notif,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE
            )
        } else {
            startForeground(BleConstants.FOREGROUND_NOTIFICATION_ID, notif)
        }
    }

    private fun updateForegroundStatus(statusText: String) {
        try {
            val notif = NotificationHelper.buildForegroundNotification(this, statusText)
            NotificationManagerCompat.from(this)
                .notify(BleConstants.FOREGROUND_NOTIFICATION_ID, notif)
        } catch (_: SecurityException) {
            // Ignore if notification permission not granted
        }
    }

    private fun hasScanPermission(): Boolean {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            ContextCompat.checkSelfPermission(this, Manifest.permission.BLUETOOTH_SCAN) ==
                PackageManager.PERMISSION_GRANTED
        } else {
            ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_FINE_LOCATION) ==
                PackageManager.PERMISSION_GRANTED
        }
    }

    private fun hasConnectPermission(): Boolean {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            ContextCompat.checkSelfPermission(this, Manifest.permission.BLUETOOTH_CONNECT) ==
                PackageManager.PERMISSION_GRANTED
        } else {
            true
        }
    }

    @SuppressLint("MissingPermission")
    private fun startBleScan() {
        handler.removeCallbacks(reconnectRunnable)
        val adapter = bluetoothAdapter
        if (adapter == null || !adapter.isEnabled) {
            AlertRepository.updateConnection(
                BleConnectionState.ERROR,
                "Bluetooth w telefonie jest wyłączony — włącz BT i kliknij Połącz"
            )
            AlertRepository.addLog("Bluetooth na Androidzie jest wyłączony")
            return
        }

        if (!hasScanPermission() || !hasConnectPermission()) {
            AlertRepository.updateConnection(
                BleConnectionState.ERROR,
                "Brak uprawnień Bluetooth — nadaj je w aplikacji"
            )
            return
        }

        stopBleScan()
        closeGatt()

        val leScanner = adapter.bluetoothLeScanner
        if (leScanner == null) {
            AlertRepository.updateConnection(
                BleConnectionState.ERROR,
                "Brak skanera BLE na tym urządzeniu"
            )
            return
        }

        scanner = leScanner
        val filter = ScanFilter.Builder()
            .setServiceUuid(ParcelUuid(BleConstants.SERVICE_UUID))
            .build()
        val settings = ScanSettings.Builder()
            .setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY)
            .build()

        isScanning = true
        AlertRepository.updateConnection(
            BleConnectionState.SCANNING,
            "Szukam laptopa DIORA-STT-74 przez Bluetooth (bez internetu)..."
        )
        AlertRepository.addLog("Skanowanie BLE (UUID: ${BleConstants.SERVICE_UUID})")
        updateForegroundStatus("Szukam laptopa DIORA-STT-74 po Bluetooth...")

        leScanner.startScan(listOf(filter), settings, scanCallback)
    }

    @SuppressLint("MissingPermission")
    private fun stopBleScan() {
        if (isScanning && hasScanPermission()) {
            try {
                scanner?.stopScan(scanCallback)
            } catch (_: Exception) {
            }
        }
        isScanning = false
    }

    private val scanCallback = object : ScanCallback() {
        @SuppressLint("MissingPermission")
        override fun onScanResult(callbackType: Int, result: ScanResult) {
            val device = result.device ?: return
            stopBleScan()
            val label = try {
                device.name ?: device.address
            } catch (_: SecurityException) {
                device.address
            }
            AlertRepository.addLog("Znaleziono nadajnik DIORA: $label (${result.rssi} dBm)")
            connectToDevice(device)
        }

        override fun onScanFailed(errorCode: Int) {
            isScanning = false
            AlertRepository.updateConnection(
                BleConnectionState.ERROR,
                "Błąd skanowania BLE (kod $errorCode)"
            )
            AlertRepository.addLog("Błąd skanowania BLE: kod $errorCode")
            scheduleReconnect()
        }
    }

    @SuppressLint("MissingPermission")
    private fun connectToDevice(device: BluetoothDevice) {
        if (!hasConnectPermission()) return
        closeGatt()
        chunkBuffer.setLength(0)

        AlertRepository.updateConnection(
            BleConnectionState.CONNECTING,
            "Łączenie z laptopem DIORA-STT-74..."
        )
        updateForegroundStatus("Łączenie z laptopem DIORA-STT-74...")
        bluetoothGatt = device.connectGatt(this, false, gattCallback, BluetoothDevice.TRANSPORT_LE)
    }

    private val gattCallback = object : BluetoothGattCallback() {
        @SuppressLint("MissingPermission")
        override fun onConnectionStateChange(gatt: BluetoothGatt, status: Int, newState: Int) {
            if (newState == BluetoothProfile.STATE_CONNECTED && status == BluetoothGatt.GATT_SUCCESS) {
                AlertRepository.addLog("Połączono GATT — negocjacja MTU 247...")
                val mtuRequested = gatt.requestMtu(247)
                if (!mtuRequested) {
                    gatt.discoverServices()
                }
            } else {
                AlertRepository.addLog("Rozłączono BLE (status=$status)")
                AlertRepository.updateConnection(
                    BleConnectionState.DISCONNECTED,
                    "Rozłączono z laptopem — próba ponownego połączenia..."
                )
                updateForegroundStatus("Rozłączono — oczekiwanie na laptopa...")
                closeGatt()
                if (shouldReconnect) {
                    scheduleReconnect()
                }
            }
        }

        @SuppressLint("MissingPermission")
        override fun onMtuChanged(gatt: BluetoothGatt, mtu: Int, status: Int) {
            AlertRepository.addLog("MTU ustawione na $mtu B — odkrywanie usług...")
            gatt.discoverServices()
        }

        @SuppressLint("MissingPermission")
        override fun onServicesDiscovered(gatt: BluetoothGatt, status: Int) {
            if (status != BluetoothGatt.GATT_SUCCESS) {
                AlertRepository.addLog("Błąd odkrywania usług GATT (status=$status)")
                scheduleReconnect()
                return
            }

            val service = gatt.getService(BleConstants.SERVICE_UUID)
            val alertChar = service?.getCharacteristic(BleConstants.ALERT_CHAR_UUID)
            if (alertChar == null) {
                AlertRepository.addLog("Nie znaleziono charakterystyki alertów DIORA")
                AlertRepository.updateConnection(
                    BleConnectionState.ERROR,
                    "Połączono, ale brak usługi DIORA STT-74"
                )
                return
            }

            gatt.setCharacteristicNotification(alertChar, true)
            val cccd = alertChar.getDescriptor(BleConstants.CCCD_UUID)
            if (cccd != null) {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                    gatt.writeDescriptor(cccd, BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE)
                } else {
                    @Suppress("DEPRECATION")
                    cccd.value = BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE
                    @Suppress("DEPRECATION")
                    gatt.writeDescriptor(cccd)
                }
            } else {
                markReadyAndReadLatest(gatt, alertChar)
            }
        }

        @SuppressLint("MissingPermission")
        override fun onDescriptorWrite(
            gatt: BluetoothGatt,
            descriptor: BluetoothGattDescriptor,
            status: Int
        ) {
            if (descriptor.uuid == BleConstants.CCCD_UUID) {
                val alertChar = gatt.getService(BleConstants.SERVICE_UUID)
                    ?.getCharacteristic(BleConstants.ALERT_CHAR_UUID)
                if (alertChar != null) {
                    markReadyAndReadLatest(gatt, alertChar)
                }
            }
        }

        // Android 13+ (API 33+)
        override fun onCharacteristicChanged(
            gatt: BluetoothGatt,
            characteristic: BluetoothGattCharacteristic,
            value: ByteArray
        ) {
            if (characteristic.uuid == BleConstants.ALERT_CHAR_UUID) {
                handleIncomingBytes(value)
            }
        }

        // Android 8-12 (API 26-32)
        @Deprecated("Deprecated in Java")
        override fun onCharacteristicChanged(
            gatt: BluetoothGatt,
            characteristic: BluetoothGattCharacteristic
        ) {
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU &&
                characteristic.uuid == BleConstants.ALERT_CHAR_UUID
            ) {
                @Suppress("DEPRECATION")
                val bytes = characteristic.value ?: return
                handleIncomingBytes(bytes)
            }
        }

        // Android 13+ (API 33+)
        override fun onCharacteristicRead(
            gatt: BluetoothGatt,
            characteristic: BluetoothGattCharacteristic,
            value: ByteArray,
            status: Int
        ) {
            if (status == BluetoothGatt.GATT_SUCCESS &&
                characteristic.uuid == BleConstants.ALERT_CHAR_UUID
            ) {
                handleIncomingBytes(value)
            }
        }

        // Android 8-12 (API 26-32)
        @Deprecated("Deprecated in Java")
        override fun onCharacteristicRead(
            gatt: BluetoothGatt,
            characteristic: BluetoothGattCharacteristic,
            status: Int
        ) {
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU &&
                status == BluetoothGatt.GATT_SUCCESS &&
                characteristic.uuid == BleConstants.ALERT_CHAR_UUID
            ) {
                @Suppress("DEPRECATION")
                val bytes = characteristic.value ?: return
                handleIncomingBytes(bytes)
            }
        }
    }

    @SuppressLint("MissingPermission")
    private fun markReadyAndReadLatest(
        gatt: BluetoothGatt,
        alertChar: BluetoothGattCharacteristic
    ) {
        AlertRepository.updateConnection(
            BleConnectionState.CONNECTED,
            "POŁĄCZONY przez Bluetooth z DIORA-STT-74 (offline)"
        )
        AlertRepository.addLog("Subskrypcja alertów BLE aktywna — gotowy na powiadomienia")
        updateForegroundStatus("Połączono z DIORA-STT-74 · nasłuch alarmów aktywny")

        // Read the latest value in case a threat arrived just before connecting
        try {
            gatt.readCharacteristic(alertChar)
        } catch (_: Exception) {
        }
    }

    private fun handleIncomingBytes(bytes: ByteArray) {
        if (bytes.isEmpty()) return
        val chunk = String(bytes, StandardCharsets.UTF_8)
        synchronized(chunkBuffer) {
            chunkBuffer.append(chunk)

            var nlIdx = chunkBuffer.indexOf("\n")
            while (nlIdx >= 0) {
                val frame = chunkBuffer.substring(0, nlIdx).trim()
                chunkBuffer.delete(0, nlIdx + 1)
                processJsonFrame(frame)
                nlIdx = chunkBuffer.indexOf("\n")
            }

            val trimmed = chunkBuffer.toString().trim()
            if (trimmed.startsWith("{") && trimmed.endsWith("}")) {
                if (processJsonFrame(trimmed)) {
                    chunkBuffer.setLength(0)
                }
            }

            if (chunkBuffer.length > 8192) {
                chunkBuffer.setLength(0)
            }
        }
    }

    private fun processJsonFrame(rawJson: String): Boolean {
        if (rawJson.isBlank()) return false
        val alert = AlertItem.fromJsonOrNull(rawJson) ?: return false
        val isNew = AlertRepository.recordAlertIfNew(alert)
        if (isNew) {
            AlertRepository.addLog("ALARM BT [${alert.severity}] ${alert.category}")
            NotificationHelper.showThreatNotification(this, alert)
        }
        return true
    }

    private val reconnectRunnable = Runnable {
        if (shouldReconnect) {
            startBleScan()
        }
    }

    private fun scheduleReconnect() {
        handler.removeCallbacks(reconnectRunnable)
        handler.postDelayed(reconnectRunnable, 4000L)
    }

    @SuppressLint("MissingPermission")
    private fun closeGatt() {
        val gatt = bluetoothGatt
        bluetoothGatt = null
        if (gatt != null && hasConnectPermission()) {
            try {
                gatt.disconnect()
            } catch (_: Exception) {
            }
            try {
                gatt.close()
            } catch (_: Exception) {
            }
        }
    }

    private fun cleanupBle() {
        handler.removeCallbacks(reconnectRunnable)
        stopBleScan()
        closeGatt()
    }

    private fun disconnectAndStop() {
        cleanupBle()
        AlertRepository.updateConnection(
            BleConnectionState.DISCONNECTED,
            "Rozłączono ręcznie"
        )
        AlertRepository.addLog("Zatrzymano nasłuch Bluetooth")
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }
}
