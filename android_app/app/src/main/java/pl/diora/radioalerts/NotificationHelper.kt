package pl.diora.radioalerts

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.media.AudioAttributes
import android.media.RingtoneManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat

object NotificationHelper {
    private var nextAlertNotifId = 8000

    fun ensureChannels(context: Context) {
        val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager

        val serviceChannel = NotificationChannel(
            BleConstants.CHANNEL_SERVICE_ID,
            "Nasłuch Bluetooth DIORA STT-74",
            NotificationManager.IMPORTANCE_LOW
        ).apply {
            description = "Utrzymuje połączenie Bluetooth z laptopem bez internetu"
            setShowBadge(false)
        }
        nm.createNotificationChannel(serviceChannel)

        val soundUri = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION)
        val audioAttrs = AudioAttributes.Builder()
            .setUsage(AudioAttributes.USAGE_NOTIFICATION_EVENT)
            .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
            .build()

        val alertChannel = NotificationChannel(
            BleConstants.CHANNEL_ALERTS_ID,
            "Alarmy bezpieczeństwa (Bluetooth)",
            NotificationManager.IMPORTANCE_HIGH
        ).apply {
            description = "Natychmiastowe alerty zagrożeń z agenta DIORA przesyłane przez Bluetooth"
            enableLights(true)
            lightColor = Color.RED
            enableVibration(true)
            vibrationPattern = longArrayOf(0, 300, 180, 300, 180, 450)
            lockscreenVisibility = Notification.VISIBILITY_PUBLIC
            setSound(soundUri, audioAttrs)
        }
        nm.createNotificationChannel(alertChannel)
    }

    fun buildForegroundNotification(context: Context, statusText: String): Notification {
        ensureChannels(context)
        val openIntent = PendingIntent.getActivity(
            context,
            0,
            Intent(context, MainActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        return NotificationCompat.Builder(context, BleConstants.CHANNEL_SERVICE_ID)
            .setSmallIcon(R.drawable.ic_radio_alert)
            .setContentTitle("DIORA STT-74 · Nasłuch Bluetooth")
            .setContentText(statusText)
            .setContentIntent(openIntent)
            .setOngoing(true)
            .setSilent(true)
            .build()
    }

    fun showThreatNotification(context: Context, alert: AlertItem) {
        ensureChannels(context)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            val granted = ContextCompat.checkSelfPermission(
                context,
                Manifest.permission.POST_NOTIFICATIONS
            ) == PackageManager.PERMISSION_GRANTED
            if (!granted) {
                AlertRepository.addLog("Brak zgody POST_NOTIFICATIONS — nie wyświetlono banera")
                return
            }
        }

        val openIntent = PendingIntent.getActivity(
            context,
            nextAlertNotifId,
            Intent(context, MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
            },
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        val prefix = if (alert.isHighPriority) "🚨" else "⚠️"
        val title = "$prefix [${alert.severity}] ${alert.category}"
        val bigText = buildString {
            append(alert.summary)
            if (alert.quote.isNotBlank()) {
                append("\n\nCytat: \"")
                append(alert.quote)
                append("\"")
            }
            if (alert.timestamp.isNotBlank()) {
                append("\nCzas: ")
                append(alert.timestamp)
            }
        }

        val notification = NotificationCompat.Builder(context, BleConstants.CHANNEL_ALERTS_ID)
            .setSmallIcon(R.drawable.ic_radio_alert)
            .setContentTitle(title)
            .setContentText(alert.summary)
            .setStyle(NotificationCompat.BigTextStyle().bigText(bigText))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_ALARM)
            .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
            .setDefaults(NotificationCompat.DEFAULT_ALL)
            .setAutoCancel(true)
            .setContentIntent(openIntent)
            .build()

        NotificationManagerCompat.from(context).notify(nextAlertNotifId++, notification)
    }
}
