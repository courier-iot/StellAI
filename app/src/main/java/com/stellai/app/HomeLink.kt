package com.stellai.app

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioAttributes
import android.media.AudioManager
import android.media.MediaPlayer
import android.media.RingtoneManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.CalendarContract
import android.service.quicksettings.TileService
import android.widget.RemoteViews
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.net.InetSocketAddress
import java.net.Socket
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale

/**
 * Home (0.41): tells the server when this phone is home, shares today's calendar for the morning briefing (both
 * opt-in), and rings when someone asks Stella to find the phone.
 */
object HomeLink {

    private const val PREFS = "home_link"
    private const val PRESENCE_EVERY_MS = 5 * 60_000L

    /** Called from the inbox poll and the 15-minute background check; does its own rate limiting. */
    fun tick(context: Context) {
        val s = App.instance.settings
        if (s.apiKey.isBlank() || s.serverUrl.isBlank()) return
        val p = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val now = System.currentTimeMillis()
        if (s.reportPresence && now - p.getLong("presence_at", 0L) > PRESENCE_EVERY_MS) {
            p.edit().putLong("presence_at", now).apply()
            try {
                reportPresence(context)
            } catch (_: Exception) {
            }
        }
        val today = SimpleDateFormat("yyyy-MM-dd", Locale.US).format(Date())
        val hour = Calendar.getInstance().get(Calendar.HOUR_OF_DAY)
        if (s.shareCalendar && hour >= 3 && p.getString("calendar_day", "") != today) {
            try {
                uploadCalendar(context, today)
                p.edit().putString("calendar_day", today).apply()
            } catch (_: Exception) {
            }
        }
        if (now - p.getLong("widget_at", 0L) > 2 * 60_000L) {
            p.edit().putLong("widget_at", now).apply()
            StellaWidget.refresh(context)
        }
    }

    /** "Home" means: this phone can reach the server at one of its home-network addresses. */
    private fun reportPresence(context: Context) {
        val s = App.instance.settings
        val info = HubApi.presence(s.serverUrl, s.apiKey)
        val port = info.optInt("port", 0)
        val lan = info.optJSONArray("lan") ?: JSONArray()
        var home = false
        if (port > 0) {
            for (i in 0 until lan.length()) {
                try {
                    Socket().use { it.connect(InetSocketAddress(lan.optString(i), port), 1200) }
                    home = true
                    break
                } catch (_: Exception) {
                }
            }
        }
        val p = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val was = if (p.contains("home")) p.getBoolean("home", false) else null
        if (was != home || System.currentTimeMillis() - p.getLong("sent_at", 0L) > 30 * 60_000L) {
            HubApi.reportPresence(s.serverUrl, s.apiKey, deviceName(), home)
            p.edit().putBoolean("home", home).putLong("sent_at", System.currentTimeMillis()).apply()
        }
    }

    fun deviceName(): String = (Build.MODEL ?: "Phone").trim().ifBlank { "Phone" }

    private fun uploadCalendar(context: Context, today: String) {
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.READ_CALENDAR) != PackageManager.PERMISSION_GRANTED) return
        val start = Calendar.getInstance().apply {
            set(Calendar.HOUR_OF_DAY, 0); set(Calendar.MINUTE, 0); set(Calendar.SECOND, 0); set(Calendar.MILLISECOND, 0)
        }.timeInMillis
        val end = start + 24 * 3600_000L
        val uri = CalendarContract.Instances.CONTENT_URI.buildUpon()
            .appendPath(start.toString()).appendPath(end.toString()).build()
        val events = JSONArray()
        val fmt = SimpleDateFormat("HH:mm", Locale.US)
        context.contentResolver.query(
            uri,
            arrayOf(CalendarContract.Instances.TITLE, CalendarContract.Instances.BEGIN, CalendarContract.Instances.ALL_DAY,
                CalendarContract.Instances.EVENT_LOCATION),
            null, null, CalendarContract.Instances.BEGIN + " ASC",
        )?.use { c ->
            while (c.moveToNext() && events.length() < 30) {
                val o = JSONObject().put("title", c.getString(0) ?: "")
                if (c.getInt(2) == 1) o.put("all_day", true) else o.put("start", fmt.format(Date(c.getLong(1))))
                val where = c.getString(3)
                if (!where.isNullOrBlank()) o.put("where", where)
                events.put(o)
            }
        }
        val s = App.instance.settings
        HubApi.uploadCalendar(s.serverUrl, s.apiKey, today, events)
    }
}

/** "Find my phone": rings at full alarm volume for 30 seconds, even on silent, with a Stop button. */
object FindPhone {
    const val CHANNEL = "find_phone"
    private const val NOTIFICATION_ID = 0x7F01
    private var player: MediaPlayer? = null
    private var oldVolume = -1
    private val handler = Handler(Looper.getMainLooper())

    fun ring(context: Context, text: String) {
        handler.post {
            stop(context)
            val am = context.getSystemService(AudioManager::class.java)
            try {
                oldVolume = am.getStreamVolume(AudioManager.STREAM_ALARM)
                am.setStreamVolume(AudioManager.STREAM_ALARM, am.getStreamMaxVolume(AudioManager.STREAM_ALARM), 0)
            } catch (_: Exception) {
            }
            val uri = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM)
                ?: RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE)
            try {
                player = MediaPlayer().apply {
                    setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build())
                    setDataSource(context, uri)
                    isLooping = true
                    prepare()
                    start()
                }
            } catch (_: Exception) {
                player = null
            }
            showNotification(context, text)
            handler.postDelayed({ stop(context) }, 30_000L)
        }
    }

    fun stop(context: Context) {
        handler.removeCallbacksAndMessages(null)
        player?.let {
            try {
                it.stop()
            } catch (_: Exception) {
            }
            it.release()
        }
        player = null
        if (oldVolume >= 0) {
            try {
                context.getSystemService(AudioManager::class.java).setStreamVolume(AudioManager.STREAM_ALARM, oldVolume, 0)
            } catch (_: Exception) {
            }
            oldVolume = -1
        }
        NotificationManagerCompat.from(context).cancel(NOTIFICATION_ID)
    }

    private fun showNotification(context: Context, text: String) {
        val nm = context.getSystemService(NotificationManager::class.java)
        if (nm != null && nm.getNotificationChannel(CHANNEL) == null) {
            nm.createNotificationChannel(NotificationChannel(CHANNEL, "Find my phone", NotificationManager.IMPORTANCE_HIGH).apply {
                description = "Rings when you ask Stella to find this phone"
                setSound(null, null)
            })
        }
        val stop = PendingIntent.getBroadcast(
            context, 0x7F02, Intent(context, FindPhoneReceiver::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val n = NotificationCompat.Builder(context, CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_listen)
            .setContentTitle("Here I am!")
            .setContentText(text.ifBlank { "Stella is ringing this phone" })
            .setPriority(NotificationCompat.PRIORITY_MAX)
            .setCategory(NotificationCompat.CATEGORY_ALARM)
            .setOngoing(true)
            .setContentIntent(stop)
            .addAction(0, "Stop", stop)
            .build()
        try {
            NotificationManagerCompat.from(context).notify(NOTIFICATION_ID, n)
        } catch (_: SecurityException) {
        }
    }
}

class FindPhoneReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) = FindPhone.stop(context)
}

/** Home-screen widget: is the server up, how much power it draws, approvals waiting, and a talk button. */
class StellaWidget : AppWidgetProvider() {

    override fun onUpdate(context: Context, manager: AppWidgetManager, ids: IntArray) {
        draw(context, manager, ids)
        val pending = goAsync()
        CoroutineScope(SupervisorJob() + Dispatchers.IO).launch {
            try {
                fetch(context)
                draw(context, manager, ids)
            } finally {
                pending.finish()
            }
        }
    }

    companion object {
        private const val PREFS = "widget"

        /** Re-reads the server's state and redraws any widgets (called from the background checks). */
        fun refresh(context: Context) {
            val manager = AppWidgetManager.getInstance(context)
            val ids = manager.getAppWidgetIds(ComponentName(context, StellaWidget::class.java))
            if (ids.isEmpty()) return
            fetch(context)
            draw(context, manager, ids)
        }

        private fun fetch(context: Context) {
            val s = App.instance.settings
            val p = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
            try {
                val e = HubApi.energy(s.serverUrl, s.apiKey)
                val w = if (e.isNull("wall_w")) (if (e.isNull("gpu_w")) -1.0 else e.optDouble("gpu_w")) else e.optDouble("wall_w")
                p.putBoolean("online", true).putInt("watts", if (w >= 0) w.toInt() else -1)
                    .putBoolean("saver", e.optBoolean("save_energy"))
                    .putString("model", e.optString("model").take(28))
            } catch (_: Exception) {
                p.putBoolean("online", false)
            }
            p.putInt("waiting", App.instance.inbox.pending.size).putLong("at", System.currentTimeMillis()).apply()
        }

        private fun draw(context: Context, manager: AppWidgetManager, ids: IntArray) {
            val p = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            val name = App.instance.settings.assistantName.ifBlank { "Stella" }
            val online = p.getBoolean("online", false)
            val watts = p.getInt("watts", -1)
            val waiting = p.getInt("waiting", 0)
            val status = buildString {
                append(if (!p.contains("at")) "Tap to open" else if (online) "Server online" else "Server offline")
                val model = p.getString("model", "").orEmpty()
                if (online && model.isNotBlank()) append(" · $model")
                if (online && watts >= 0) append(" · $watts W")
                if (online && p.getBoolean("saver", false)) append(" · saving energy")
            }
            val open = PendingIntent.getActivity(
                context, 0x7E01, Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            val talk = PendingIntent.getActivity(
                context, 0x7E02, Intent(context, MainActivity::class.java).putExtra(MainActivity.EXTRA_LISTEN, true)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            val inbox = PendingIntent.getActivity(
                context, 0x7E03, Intent(context, MainActivity::class.java).putExtra(MainActivity.EXTRA_SCREEN, "inbox")
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            for (id in ids) {
                val v = RemoteViews(context.packageName, R.layout.widget_stella)
                v.setTextViewText(R.id.widget_name, name)
                v.setTextViewText(R.id.widget_status, status)
                v.setTextViewText(R.id.widget_waiting, if (waiting > 0) "$waiting waiting for your OK" else "")
                v.setOnClickPendingIntent(R.id.widget_root, open)
                v.setOnClickPendingIntent(R.id.widget_talk, talk)
                if (waiting > 0) v.setOnClickPendingIntent(R.id.widget_waiting, inbox)
                manager.updateAppWidget(id, v)
            }
        }
    }
}

/** Quick-settings tile: tap to talk to Stella from anywhere. */
class TalkTileService : TileService() {
    override fun onClick() {
        super.onClick()
        val intent = Intent(this, MainActivity::class.java).putExtra(MainActivity.EXTRA_LISTEN, true)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
        if (Build.VERSION.SDK_INT >= 34) {
            startActivityAndCollapse(PendingIntent.getActivity(this, 0x7E04, intent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE))
        } else {
            @Suppress("DEPRECATION", "StartActivityAndCollapseDeprecated")
            startActivityAndCollapse(intent)
        }
    }
}
