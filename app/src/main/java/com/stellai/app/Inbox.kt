package com.stellai.app

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject

/** One "ask first" request waiting in the server's approval inbox. */
data class InboxApproval(
    val id: String, val title: String, val detail: String, val kind: String, val tool: String,
    val risk: String, val createdAt: Long, val convId: String,
) {
    val highRisk get() = risk == "high"

    companion object {
        fun fromJson(o: JSONObject) = InboxApproval(
            o.optString("id"), o.optString("title"), o.optString("detail"), o.optString("kind"), o.optString("tool"),
            o.optString("risk"), o.optLong("created_at"), o.optString("conv_id"),
        )
    }
}

data class BackgroundTask(val id: String, val title: String, val status: String, val progress: Double?) {
    companion object {
        fun fromJson(o: JSONObject) = BackgroundTask(
            o.optString("id"), o.optString("title"), o.optString("status"),
            if (o.isNull("progress")) null else o.optDouble("progress"),
        )
    }
}

/**
 * The approval inbox on this phone: every "ask first" request (a GitHub commit, an install, an action after outside
 * content came into a chat, a background job that needs an OK) arrives as a notification with Approve / Deny, and
 * alerts (a finished background task, a problem) as plain notifications. While the app is open or connected in the
 * background it long-polls the server, so a request shows within a second or two; otherwise the 15-minute background
 * check picks it up.
 */
class InboxManager(private val app: App) {

    var pending by mutableStateOf<List<InboxApproval>>(emptyList())
        private set
    var tasks by mutableStateOf<List<BackgroundTask>>(emptyList())
        private set
    var status by mutableStateOf("")
        private set

    private var job: Job? = null

    /** Starts (or keeps) the long poll while the app is visible or the background connection runs. */
    fun refreshPolling(active: Boolean) {
        if (active && job?.isActive != true) {
            job = app.scope.launch(Dispatchers.IO) {
                var seq = -1
                var failures = 0
                while (isActive) {
                    val s = app.settings
                    if (s.apiKey.isBlank() || s.serverUrl.isBlank()) {
                        delay(30_000)
                        continue
                    }
                    try {
                        val r = HubApi.inbox(s.serverUrl, s.apiKey, since(app), if (seq < 0) 0 else 50, seq)
                        seq = r.optInt("seq", -1)
                        applyInbox(app, r)
                        HomeLink.tick(app)
                        failures = 0
                    } catch (e: Exception) {
                        failures++
                        withContext(Dispatchers.Main) { status = "Inbox: ${app.engine.friendlyError(e)}" }
                        delay(minOf(60_000L, 5_000L * failures))
                        seq = -1
                    }
                }
            }
        } else if (!active) {
            job?.cancel()
            job = null
        }
    }

    suspend fun refresh() = withContext(Dispatchers.IO) {
        try {
            applyInbox(app, HubApi.inbox(app.settings.serverUrl, app.settings.apiKey, since(app)))
        } catch (e: Exception) {
            withContext(Dispatchers.Main) { status = "Inbox: ${app.engine.friendlyError(e)}" }
        }
    }

    suspend fun decide(a: InboxApproval, approved: Boolean) = withContext(Dispatchers.IO) {
        try {
            HubApi.decideApproval(app.settings.serverUrl, app.settings.apiKey, a.id, approved)
            NotificationManagerCompat.from(app).cancel(notificationId(a.id))
        } catch (e: Exception) {
            withContext(Dispatchers.Main) { status = "Couldn't answer: ${app.engine.friendlyError(e)}" }
        }
        refresh()
    }

    suspend fun cancelTask(t: BackgroundTask) = withContext(Dispatchers.IO) {
        try {
            HubApi.cancelTask(app.settings.serverUrl, app.settings.apiKey, t.id)
        } catch (_: Exception) {
        }
        refresh()
    }

    /** Called with each answer from the server: updates the screen and the notifications. */
    private suspend fun applyInbox(app: App, r: JSONObject) {
        val approvals = r.optJSONArray("approvals") ?: JSONArray()
        val list = (0 until approvals.length()).mapNotNull { approvals.optJSONObject(it)?.let(InboxApproval::fromJson) }
        val tk = r.optJSONArray("tasks") ?: JSONArray()
        val taskList = (0 until tk.length()).mapNotNull { tk.optJSONObject(it)?.let(BackgroundTask::fromJson) }
        withContext(Dispatchers.Main) {
            pending = list
            tasks = taskList
            status = ""
            app.engine.dropAnsweredApproval(list.map { it.id }.toSet())
        }
        showNotifications(app, list, r.optJSONArray("alerts") ?: JSONArray())
    }

    companion object {
        const val CHANNEL_APPROVALS = "approvals"
        const val CHANNEL_ALERTS = "alerts"
        private const val PREFS = "inbox"

        fun notificationId(id: String) = 0x6000 + (id.hashCode() and 0x0FFF)
        private fun alertNotificationId(id: String) = 0x7000 + (id.hashCode() and 0x0FFF)

        private fun since(context: Context): Long {
            val p = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            val v = p.getLong("alerts_since", 0L)
            if (v == 0L) {
                val start = System.currentTimeMillis() - 10 * 60_000L
                p.edit().putLong("alerts_since", start).apply()
                return start
            }
            return v
        }

        fun createChannels(context: Context) {
            val nm = context.getSystemService(NotificationManager::class.java) ?: return
            if (nm.getNotificationChannel(CHANNEL_APPROVALS) == null) {
                nm.createNotificationChannel(NotificationChannel(CHANNEL_APPROVALS, "Approvals", NotificationManager.IMPORTANCE_HIGH).apply {
                    description = "Things Stella asks your OK for (commits, installs, actions after outside content)"
                })
            }
            if (nm.getNotificationChannel(CHANNEL_ALERTS) == null) {
                nm.createNotificationChannel(NotificationChannel(CHANNEL_ALERTS, "Alerts", NotificationManager.IMPORTANCE_DEFAULT).apply {
                    description = "Finished background tasks and problems on your server"
                })
            }
        }

        /** Blocking: one check, for the 15-minute background work when the app isn't running. */
        fun checkOnce(context: Context) {
            val app = App.instance
            if (app.settings.apiKey.isBlank()) return
            try {
                val r = HubApi.inbox(app.settings.serverUrl, app.settings.apiKey, since(context))
                val approvals = r.optJSONArray("approvals") ?: JSONArray()
                val list = (0 until approvals.length()).mapNotNull { approvals.optJSONObject(it)?.let(InboxApproval::fromJson) }
                showNotifications(context, list, r.optJSONArray("alerts") ?: JSONArray())
            } catch (_: Exception) {
            }
        }

        private fun allowed(context: Context) = Build.VERSION.SDK_INT < 33 ||
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

        private fun showNotifications(context: Context, approvals: List<InboxApproval>, alerts: JSONArray) {
            createChannels(context)
            val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            val shown = prefs.getStringSet("shown", emptySet()) ?: emptySet()
            val nm = NotificationManagerCompat.from(context)
            val ids = approvals.map { it.id }.toSet()
            for (old in shown - ids) nm.cancel(notificationId(old))    // answered elsewhere, or expired
            if (allowed(context)) {
                for (a in approvals) if (a.id !in shown) notifyApproval(context, a)
                var newest = prefs.getLong("alerts_since", 0L)
                for (i in 0 until alerts.length()) {
                    val o = alerts.optJSONObject(i) ?: continue
                    val ts = o.optLong("ts")
                    if (ts <= prefs.getLong("alerts_since", 0L)) continue
                    newest = maxOf(newest, ts)
                    notifyAlert(context, o)
                }
                prefs.edit().putLong("alerts_since", newest).apply()
            }
            prefs.edit().putStringSet("shown", ids).apply()
        }

        private fun notifyApproval(context: Context, a: InboxApproval) {
            fun decide(approve: Boolean) = PendingIntent.getBroadcast(
                context, a.id.hashCode() + if (approve) 1 else 2,
                Intent(context, InboxReceiver::class.java).setAction(if (approve) InboxReceiver.APPROVE else InboxReceiver.DENY)
                    .putExtra("id", a.id),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            val open = PendingIntent.getActivity(
                context, a.id.hashCode(), Intent(context, MainActivity::class.java).putExtra(MainActivity.EXTRA_SCREEN, "inbox")
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            // Risky requests (installs, commits, after outside content): Approve needs the phone unlocked first
            val approve = NotificationCompat.Action.Builder(0, "Approve", if (a.highRisk && Build.VERSION.SDK_INT < 31) open else decide(true))
                .apply { if (a.highRisk) setAuthenticationRequired(true) }
                .build()
            val deny = NotificationCompat.Action.Builder(0, "Deny", decide(false)).build()
            val name = App.instance.settings.assistantName.ifBlank { "Stella" }
            val n = NotificationCompat.Builder(context, CHANNEL_APPROVALS)
                .setSmallIcon(R.drawable.ic_stat_listen)
                .setContentTitle(a.title)
                .setContentText(a.detail.lineSequence().firstOrNull().orEmpty().ifBlank { "$name asks for your OK" })
                .setStyle(NotificationCompat.BigTextStyle().bigText(a.detail.take(900)))
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setCategory(NotificationCompat.CATEGORY_RECOMMENDATION)
                .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
                .setContentIntent(open)
                .setAutoCancel(false)
                .addAction(deny)
                .addAction(approve)
                .build()
            try {
                NotificationManagerCompat.from(context).notify(notificationId(a.id), n)
            } catch (_: SecurityException) {
            }
        }

        private fun notifyAlert(context: Context, o: JSONObject) {
            if (o.optString("kind") == "find_phone") {        // "find my phone": ring, even on silent
                FindPhone.ring(context, o.optString("text"))
                return
            }
            val conv = o.optString("conv_id")
            val open = PendingIntent.getActivity(
                context, o.optString("id").hashCode(), Intent(context, MainActivity::class.java)
                    .putExtra(MainActivity.EXTRA_SCREEN, if (conv.isNotBlank()) "chat:$conv" else "inbox")
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            val builder = NotificationCompat.Builder(context, CHANNEL_ALERTS)
                .setSmallIcon(R.drawable.ic_stat_listen)
                .setContentTitle(o.optString("title"))
                .setContentText(o.optString("text"))
                .setStyle(NotificationCompat.BigTextStyle().bigText(o.optString("text")))
                .setPriority(if (o.optBoolean("urgent")) NotificationCompat.PRIORITY_HIGH else NotificationCompat.PRIORITY_DEFAULT)
                .setContentIntent(open)
                .setAutoCancel(true)
            if (o.optString("kind") == "briefing")      // the morning briefing: Play says it here, section by section
                builder.addAction(0, "Play", BriefingPlayer.playIntent(context))
            val n = builder.build()
            try {
                NotificationManagerCompat.from(context).notify(alertNotificationId(o.optString("id")), n)
            } catch (_: SecurityException) {
            }
        }
    }
}

/** Approve / Deny buttons on approval notifications. */
class InboxReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val pending = goAsync()
        CoroutineScope(SupervisorJob() + Dispatchers.IO).launch {
            try {
                val id = intent.getStringExtra("id").orEmpty()
                val s = App.instance.settings
                NotificationManagerCompat.from(context).cancel(InboxManager.notificationId(id))
                try {
                    HubApi.decideApproval(s.serverUrl, s.apiKey, id, intent.action == APPROVE)
                } catch (_: Exception) {
                    // couldn't reach the server: show it again so the answer isn't lost
                    App.instance.scope.launch(Dispatchers.Main) {
                        android.widget.Toast.makeText(context, "Couldn't reach the server; open StellAI to answer",
                            android.widget.Toast.LENGTH_LONG).show()
                    }
                }
                App.instance.scope.launch { App.instance.inbox.refresh() }
            } finally {
                pending.finish()
            }
        }
    }

    companion object {
        const val APPROVE = "com.stellai.app.APPROVAL_YES"
        const val DENY = "com.stellai.app.APPROVAL_NO"
    }
}

/**
 * Backup servers (set up on the server: Settings → Backup servers). When the server doesn't answer twice in a row,
 * or says it's busy with a game, the phone switches to the first backup that answers, and back again once the main
 * one is free. Each server keeps its own chats, so the sync position is remembered per server.
 */
class FailoverManager(private val app: App) {
    var usingBackup by mutableStateOf("")
        private set

    private var job: Job? = null
    private val prefs = app.getSharedPreferences("failover", Context.MODE_PRIVATE)

    /** Saved after each successful sync: the list the main server knows about. */
    fun remember(servers: JSONArray) {
        if (usingBackup.isEmpty()) prefs.edit().putString("servers", servers.toString()).apply()
    }

    fun refreshWatching(active: Boolean) {
        if (active && job?.isActive != true) {
            usingBackup = prefs.getString("backup_name", "").orEmpty()
            job = app.scope.launch(Dispatchers.IO) {
                var misses = 0
                while (isActive) {
                    delay(30_000)
                    try {
                        misses = check(misses)
                    } catch (_: Exception) {
                    }
                }
            }
        } else if (!active) {
            job?.cancel()
            job = null
        }
    }

    private fun busyOrDown(url: String): Boolean = try {
        HubApi.healthInfo(url).optString("busy").isNotBlank()
    } catch (_: Exception) {
        true
    }

    private suspend fun check(missesIn: Int): Int {
        val s = app.settings
        if (s.apiKey.isBlank()) return 0
        val primary = prefs.getString("primary_url", "").orEmpty()
        if (usingBackup.isNotEmpty() && primary.isNotBlank()) {
            if (!busyOrDown(primary)) switchTo(primary, prefs.getString("primary_key", "").orEmpty(), "", "Back on your main server")
            return 0
        }
        if (!busyOrDown(s.serverUrl)) return 0
        val misses = missesIn + 1
        if (misses < 2) return misses
        val list = try { JSONArray(prefs.getString("servers", "[]")) } catch (_: Exception) { JSONArray() }
        for (i in 0 until list.length()) {
            val o = list.optJSONObject(i) ?: continue
            val url = o.optString("url")
            if (url.isBlank() || url.trimEnd('/') == s.serverUrl.trimEnd('/') || busyOrDown(url)) continue
            prefs.edit().putString("primary_url", s.serverUrl).putString("primary_key", s.apiKey).apply()
            switchTo(url, o.optString("key").ifBlank { s.apiKey }, o.optString("name").ifBlank { url },
                "Main server is busy or away: using ${o.optString("name").ifBlank { url }}")
            return 0
        }
        return misses
    }

    private suspend fun switchTo(url: String, key: String, backupName: String, message: String) {
        val s = app.settings
        // remember where each server's sync stopped, and pick up the other one's
        prefs.edit().putLong("cursor:" + s.serverUrl, s.syncCursor).putString("sid:" + s.serverUrl, s.syncServerId).apply()
        withContext(Dispatchers.Main) {
            s.serverUrl = url
            s.apiKey = key
            s.syncCursor = prefs.getLong("cursor:$url", 0L)
            s.syncServerId = prefs.getString("sid:$url", "").orEmpty()
            usingBackup = backupName
            prefs.edit().putString("backup_name", backupName).apply()
            if (backupName.isEmpty()) prefs.edit().remove("primary_url").remove("primary_key").apply()
            android.widget.Toast.makeText(app, message, android.widget.Toast.LENGTH_LONG).show()
            app.sync.request()
        }
    }
}
