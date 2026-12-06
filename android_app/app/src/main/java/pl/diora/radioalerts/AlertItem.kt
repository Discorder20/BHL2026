package pl.diora.radioalerts

import org.json.JSONObject

data class AlertItem(
    val id: String,
    val severity: String,
    val category: String,
    val summary: String,
    val quote: String,
    val timestamp: String
) {
    val isHighPriority: Boolean
        get() = severity.equals("KRYTYCZNY", ignoreCase = true) ||
            severity.equals("WYSOKI", ignoreCase = true)

    companion object {
        fun fromJsonOrNull(rawJson: String): AlertItem? {
            return try {
                val obj = JSONObject(rawJson)
                val msg = obj.optString("msg", obj.optString("summary", "")).trim()
                if (msg.isEmpty()) return null
                val sev = obj.optString("sev", obj.optString("severity", "ALARM")).uppercase()
                val cat = obj.optString("cat", obj.optString("category", "Bezpieczeństwo"))
                val quote = obj.optString("quote", "").trim()
                val ts = obj.optString("ts", obj.optString("timestamp", ""))
                val id = obj.optString("id", "$ts|$msg")
                AlertItem(
                    id = id,
                    severity = sev,
                    category = cat,
                    summary = msg,
                    quote = quote,
                    timestamp = ts
                )
            } catch (_: Exception) {
                null
            }
        }
    }
}
