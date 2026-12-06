package pl.diora.radioalerts

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Bundle
import android.view.View
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.recyclerview.widget.LinearLayoutManager
import pl.diora.radioalerts.databinding.ActivityMainBinding
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

class MainActivity : AppCompatActivity() {

    private lateinit var binding: ActivityMainBinding
    private val adapter = AlertAdapter()

    private val permissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { grants ->
        val denied = grants.filterValues { !it }.keys
        if (denied.isEmpty()) {
            AlertRepository.addLog("Przyznano uprawnienia Bluetooth i powiadomień")
            startBleService()
        } else {
            AlertRepository.updateConnection(
                BleConnectionState.ERROR,
                "Brak wymaganych uprawnień: ${denied.joinToString()}"
            )
            AlertRepository.addLog("Odmówiono uprawnień: ${denied.joinToString()}")
        }
    }

    private val stateListener: (RadioUiState) -> Unit = { ui ->
        renderState(ui)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)

        NotificationHelper.ensureChannels(this)

        binding.rvAlerts.layoutManager = LinearLayoutManager(this)
        binding.rvAlerts.adapter = adapter
        binding.tvUuidInfo.text = "BLE UUID: ${BleConstants.SERVICE_UUID}"

        binding.btnConnect.setOnClickListener {
            ensurePermissionsAndStart()
        }

        binding.btnDisconnect.setOnClickListener {
            val stopIntent = Intent(this, BleAlertService::class.java).apply {
                action = BleConstants.ACTION_STOP_BLE
            }
            startService(stopIntent)
        }

        binding.btnTestNotif.setOnClickListener {
            val now = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.getDefault()).format(Date())
            val sample = AlertItem(
                id = "local-test-${System.currentTimeMillis()}",
                severity = "KRYTYCZNY",
                category = "Test lokalny",
                summary = "Testowe powiadomienie zagrożenia DIORA STT-74 (offline bez internetu).",
                quote = "Uwaga, wykryto pożar w serwerowni!",
                timestamp = now
            )
            AlertRepository.recordAlertIfNew(sample)
            NotificationHelper.showThreatNotification(this, sample)
            AlertRepository.addLog("Wysłano lokalny test powiadomienia")
        }

        // Automatically request permissions and connect on startup
        ensurePermissionsAndStart()
    }

    override fun onStart() {
        super.onStart()
        AlertRepository.addListener(stateListener)
    }

    override fun onStop() {
        AlertRepository.removeListener(stateListener)
        super.onStop()
    }

    private fun requiredPermissions(): List<String> {
        val perms = mutableListOf<String>()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            perms.add(Manifest.permission.BLUETOOTH_SCAN)
            perms.add(Manifest.permission.BLUETOOTH_CONNECT)
        } else {
            perms.add(Manifest.permission.ACCESS_FINE_LOCATION)
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            perms.add(Manifest.permission.POST_NOTIFICATIONS)
        }
        return perms
    }

    private fun ensurePermissionsAndStart() {
        val missing = requiredPermissions().filter {
            ContextCompat.checkSelfPermission(this, it) != PackageManager.PERMISSION_GRANTED
        }
        if (missing.isEmpty()) {
            startBleService()
        } else {
            permissionLauncher.launch(missing.toTypedArray())
        }
    }

    private fun startBleService() {
        val intent = Intent(this, BleAlertService::class.java).apply {
            action = BleConstants.ACTION_START_BLE
        }
        ContextCompat.startForegroundService(this, intent)
    }

    private fun renderState(ui: RadioUiState) {
        val lampColorRes = when (ui.connectionState) {
            BleConnectionState.CONNECTED -> R.color.emerald_on
            BleConnectionState.SCANNING, BleConnectionState.CONNECTING -> R.color.amber_glow
            BleConnectionState.DISCONNECTED, BleConnectionState.ERROR -> R.color.ruby_on
        }
        val stateLabel = when (ui.connectionState) {
            BleConnectionState.CONNECTED -> "POŁĄCZONY · BLE"
            BleConnectionState.SCANNING -> "SKANOWANIE BT..."
            BleConnectionState.CONNECTING -> "ŁĄCZENIE..."
            BleConnectionState.DISCONNECTED -> "ROZŁĄCZONY"
            BleConnectionState.ERROR -> "BŁĄD BLUETOOTH"
        }

        val dot = binding.statusLamp.background as? GradientDrawable
        dot?.setColor(ContextCompat.getColor(this, lampColorRes))

        binding.tvConnectionState.text = stateLabel
        binding.tvStatusMessage.text = ui.statusMessage
        binding.tvAlertsHeader.text = "ODEBRANE ALARMY ZAGROŻEŃ (${ui.alerts.size})"

        adapter.submitList(ui.alerts)
        binding.tvEmptyAlerts.visibility = if (ui.alerts.isEmpty()) View.VISIBLE else View.GONE

        binding.tvLogOutput.text = if (ui.logs.isEmpty()) {
            "Oczekiwanie na zdarzenia Bluetooth..."
        } else {
            ui.logs.take(5).joinToString("\n")
        }
    }
}
