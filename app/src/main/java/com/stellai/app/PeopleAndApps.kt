package com.stellai.app

import android.Manifest
import android.annotation.SuppressLint
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.SystemClock
import androidx.core.content.ContextCompat
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject

/**
 * Voice ID (0.42): when the server recognises who spoke, it says so with the words. This phone is the owner's, so
 * only someone the server knows (another adult or a kid) changes who a voice message is for; the owner and unknown
 * voices stay the owner here. Shared avatar screens decide the other way round (see the web chat).
 */
object VoiceId {
    @Volatile
    private var last: JSONObject? = null
    @Volatile
    private var at = 0L

    fun heard(speaker: JSONObject?) {
        if (speaker == null) return
        last = speaker
        at = SystemClock.elapsedRealtime()
    }

    fun profileFor(fromVoice: Boolean): String? {
        val s = last ?: return null
        if (!fromVoice || SystemClock.elapsedRealtime() - at > 60_000L) return null
        if (s.optBoolean("unknown") || s.optString("id") == "owner") return null
        return s.optString("id").ifBlank { null }
    }

    /** Records [seconds] of 16 kHz speech for a voice sample. Blocking; needs the microphone permission. */
    @SuppressLint("MissingPermission")
    fun record(context: Context, seconds: Int = 6): ShortArray {
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED)
            throw IllegalStateException("StellAI needs the microphone for this")
        val rate = 16000
        val min = AudioRecord.getMinBufferSize(rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        val rec = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, rate, AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT, maxOf(min, rate))
        val out = ShortArray(rate * seconds)
        var n = 0
        try {
            rec.startRecording()
            while (n < out.size) {
                val got = rec.read(out, n, minOf(1600, out.size - n))
                if (got <= 0) break
                n += got
            }
        } finally {
            try {
                rec.stop()
            } catch (_: Exception) {
            }
            rec.release()
        }
        return out.copyOf(n)
    }
}

/**
 * The morning briefing on the phone: section by section, with "skip", "repeat", "more on that" and "stop" (say them
 * while she talks, or after). Started from the briefing notification's Play button.
 */
object BriefingPlayer {
    private var sections: List<Pair<String, String>> = emptyList()   // title, text
    private var index = 0
    @Volatile
    var active = false
        private set

    private val STOP = Regex("""\b(stop|enough|that'?s (all|enough)|quiet)\b""", RegexOption.IGNORE_CASE)
    private val REPEAT = Regex("""\b(repeat|again|say that again|what was that)\b""", RegexOption.IGNORE_CASE)
    private val MORE = Regex("""\b(more|tell me more|details?)\b""", RegexOption.IGNORE_CASE)
    private val SKIP = Regex("""\b(skip|next|move on|go on)\b""", RegexOption.IGNORE_CASE)

    fun play(app: App) {
        app.scope.launch {
            val b = try {
                withContext(Dispatchers.IO) { HubApi.briefing(app.settings.serverUrl, app.settings.apiKey) }
            } catch (_: Exception) {
                null
            }
            val secs = b?.optJSONObject("last")?.optJSONArray("sections") ?: JSONArray()
            sections = (0 until secs.length()).mapNotNull { secs.optJSONObject(it) }
                .map { it.optString("title") to it.optString("text") }.filter { it.second.isNotBlank() }
            if (sections.isEmpty()) {
                app.speaker.speak("There's no briefing yet today.")
                return@launch
            }
            index = 0
            active = true
            say(app)
        }
    }

    private fun say(app: App) {
        if (!active) return
        val s = sections.getOrNull(index) ?: return finish(app)
        app.speaker.speak(s.second)
        app.speaker.whenDone {
            if (active && sections.getOrNull(index) == s) {
                index++
                say(app)
            }
        }
    }

    @Suppress("UNUSED_PARAMETER")
    private fun finish(app: App) {
        active = false
    }

    /** A voice or typed command while the briefing is on; true when it was one (and was handled). */
    fun handle(text: String): Boolean {
        if (!active) return false
        val t = text.trim()
        if (t.length > 40) return false        // a real question: the briefing steps aside
        val app = App.instance
        when {
            STOP.containsMatchIn(t) -> {
                active = false
                app.speaker.stop()
            }
            REPEAT.containsMatchIn(t) -> say(app)
            MORE.containsMatchIn(t) -> {
                val s = sections.getOrNull(index)
                active = false
                app.speaker.stop()
                if (s != null) app.engine.send("Tell me more about this from my morning briefing: ${s.second}", fromVoice = true)
            }
            SKIP.containsMatchIn(t) -> {
                app.speaker.stop()
                index++
                say(app)
            }
            else -> return false
        }
        return true
    }

    fun playIntent(context: Context): PendingIntent = PendingIntent.getBroadcast(
        context, 0x7D01, Intent(context, BriefingReceiver::class.java),
        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
    )
}

class BriefingReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) = BriefingPlayer.play(App.instance)
}

/**
 * The user's own apps (0.42). Each one can take a small, documented set of commands (docs/app-intents.md):
 *   Intent("<package>.action.ASSIST").setPackage(<package>) with extras "command" and "text".
 * An app that doesn't take commands yet is opened instead (notes: the text is shared to it, so it can be saved).
 */
object OwnApps {
    data class AppInfo(val key: String, val label: String, val packages: List<String>, val commands: Map<String, String>)

    val APPS = listOf(
        AppInfo("twin_star", "Twin Star S", listOf("com.stellar.twinstar"),
            mapOf("new_note" to "save text as a new note (title optional)", "search" to "search notes", "open" to "open")),
        AppInfo("autohub", "Stellar AutoHub", listOf("com.stellar.autohub", "com.stellapp.autohub"),
            mapOf("builds" to "show the latest builds (text: owner/repo, optional)", "last_error" to "show the last build error",
                "open" to "open")),
        AppInfo("simulcast", "Stellar Simulcast", listOf("com.stellar.simulcast", "com.stellapp.simulcast"),
            mapOf("airing_today" to "today's airing schedule", "search" to "find a show", "watchlist" to "open the watchlist",
                "open" to "open")),
        AppInfo("gallery", "Stellar Gallery", listOf("com.stellar.gallery", "com.stellapp.gallery"),
            mapOf("search" to "find photos (text: what's in them)", "slideshow" to "start a slideshow", "open" to "open")),
        AppInfo("terminal", "Stellar Terminal", listOf("com.stellar.terminal", "com.stellapp.terminal"),
            mapOf("ssh" to "connect to a saved host (text: its name)", "open" to "open")),
        AppInfo("file_space", "File Space S", listOf("com.stellar.filespace", "com.stellapp.filespace"),
            mapOf("search" to "find files", "open" to "open")),
        AppInfo("starfarers", "Starfarers S", listOf("com.stellar.starfarers", "com.stellapp.starfarers"),
            mapOf("open" to "open")),
        AppInfo("stellar_disc", "Stellar Disc", listOf("com.stellapp.disc"),
            mapOf("open" to "open (to play something, use play_music; to download, uplink_download)")),
    )

    /** The ones installed on this phone, checked at start (0.44: Stella only offers apps that are really here). */
    @Volatile var present: List<AppInfo> = emptyList()
        private set

    fun refresh(ctx: Context) {
        present = APPS.filter { a -> a.packages.any { installed(ctx, it) } }
    }

    fun has(key: String) = present.any { it.key == key }

    fun describe(): String = present.joinToString("; ") { a -> "${a.key} (${a.label}): " + a.commands.keys.joinToString(", ") }

    private fun installed(ctx: Context, pkg: String) = try {
        ctx.packageManager.getPackageInfo(pkg, 0)
        true
    } catch (_: PackageManager.NameNotFoundException) {
        false
    }

    fun run(ctx: Context, args: JSONObject): PhoneExtras.Res {
        val key = args.optString("app").trim().lowercase().replace(" ", "_")
        val app = APPS.firstOrNull { it.key == key || it.label.lowercase().replace(" ", "_") == key }
            ?: return PhoneExtras.Res(false, "I don't know that app. Mine: " + APPS.joinToString { it.label })
        val pkg = app.packages.firstOrNull { installed(ctx, it) } ?: PhoneExtras.findPackage(ctx, app.label)
            ?: return PhoneExtras.Res(false, "${app.label} isn't installed on this phone")
        val command = args.optString("command", "open").ifBlank { "open" }
        if (command !in app.commands) return PhoneExtras.Res(false, "${app.label} can: " + app.commands.keys.joinToString())
        val text = args.optString("text", "").trim()
        val title = args.optString("title", "").trim()
        // 1. The app's own command entry point, if it has one
        val assist = Intent("$pkg.action.ASSIST").setPackage(pkg).putExtra("command", command).putExtra("text", text)
            .putExtra("title", title).putExtra("from", "com.stellai.app").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        if (command != "open" && assist.resolveActivity(ctx.packageManager) != null) {
            ctx.startActivity(assist)
            return PhoneExtras.Res(true, "${app.label}: ${app.commands[command]}" + if (text.isNotEmpty()) " (\"$text\")" else "")
        }
        // 2. Notes: shared to the app as text, so it can be saved
        if (command == "new_note" && text.isNotEmpty()) {
            val share = Intent(Intent.ACTION_SEND).setType("text/plain").setPackage(pkg)
                .putExtra(Intent.EXTRA_TEXT, text).putExtra(Intent.EXTRA_SUBJECT, title).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            if (share.resolveActivity(ctx.packageManager) != null) {
                ctx.startActivity(share)
                return PhoneExtras.Res(true, "Sent the note to ${app.label} (tap Save there)")
            }
        }
        // 3. Just open it
        val launch = ctx.packageManager.getLaunchIntentForPackage(pkg)?.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            ?: return PhoneExtras.Res(false, "${app.label} can't be opened")
        ctx.startActivity(launch)
        return PhoneExtras.Res(true, if (command == "open") "Opened ${app.label}"
            else "Opened ${app.label} (it doesn't take \"$command\" from Stella yet)")
    }
}
