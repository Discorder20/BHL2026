package pl.diora.radioalerts

import android.os.Handler
import android.os.Looper
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.CopyOnWriteArraySet

enum class BleConnectionState {
    DISCONNECTED,
    SCANNING,
    CONNECTING,
    CONNECTED,
    ERROR
}

data class RadioUiState(
    val connectionState: BleConnectionState = BleConnectionState.DISCONNECTED,
    val statusMessage: String = "Gotowy do połączenia przez Bluetooth (bez internetu)",
    val alerts: List<AlertItem> = emptyList(),
    val logs: List<String> = emptyList()
)

object AlertRepository {
    private val mainHandler = Handler(Looper.getMainLooper())
    private val listeners = CopyOnWriteArraySet<(RadioUiState) -> Unit>()
    private val seenIds = HashSet<String>()
    private val timeFormat = SimpleDateFormat("HH:mm:ss", Locale.getDefault())

    @Volatile
    private var state = RadioUiState()

    fun currentState(): RadioUiState = state

    fun addListener(listener: (RadioUiState) -> Unit) {
        listeners.add(listener)
        listener(state)
    }

    fun removeListener(listener: (RadioUiState) -> Unit) {
        listeners.remove(listener)
    }

    @Synchronized
    fun updateConnection(connectionState: BleConnectionState, message: String) {
        state = state.copy(connectionState = connectionState, statusMessage = message)
        notifyListeners()
    }

    @Synchronized
    fun addLog(message: String) {
        val stamped = "[${timeFormat.format(Date())}] $message"
        val updated = (listOf(stamped) + state.logs).take(25)
        state = state.copy(logs = updated)
        notifyListeners()
    }

    /**
     * Adds an alert if its ID hasn't been seen yet. Returns true if it is brand new.
     */
    @Synchronized
    fun recordAlertIfNew(alert: AlertItem): Boolean {
        if (!seenIds.add(alert.id)) {
            return false
        }
        val updated = listOf(alert) + state.alerts
        state = state.copy(alerts = updated)
        notifyListeners()
        return true
    }

    private fun notifyListeners() {
        val snapshot = state
        mainHandler.post {
            listeners.forEach { it(snapshot) }
        }
    }
}
