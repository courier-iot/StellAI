package com.stellai.app

import android.content.Context
import androidx.compose.runtime.mutableStateOf
import kotlin.properties.ReadWriteProperty
import kotlin.reflect.KProperty

/** All app settings. Each property is Compose state and is saved immediately. */
class AppSettings(context: Context) {

    private val prefs = context.getSharedPreferences("settings", Context.MODE_PRIVATE)

    var serverUrl by stringPref("server_url", "")          // set by scanning the server's QR code (0.44: no sample address)
    var language by stringPref("language", "")              // "" follows the phone (English if it isn't supported)
    var apiKey by stringPref("api_key", "")
    /** Who this phone is signed in as (0.49), "" when it uses an API key instead. */
    var signedInAs by stringPref("signed_in_as", "")
    /** "auto" (think on hard questions only), "on" or "off". Older versions had an on/off switch. */
    var thinkingMode by stringPref("thinking_mode", if (prefs.getBoolean("thinking", false)) "on" else "auto")
    var assistantName by stringPref("assistant_name", "Stella")
    var accentColor by stringPref("accent_color", "cyan")
    var learnFromChats by boolPref("learn_from_chats", true)
    /** Tell the server when this phone is home (on the same network), for "when I get home" routines. */
    var reportPresence by boolPref("report_presence", false)
    /** Share today's calendar events with the server each morning, for the morning briefing. */
    var shareCalendar by boolPref("share_calendar", false)

    // Phone wake word + voice
    var wakeWordEnabled by boolPref("wake_enabled", false)
    var wakeWord by stringPref("wake_word", "hey_jarvis")
    var wakeSensitivity by intPref("wake_sensitivity", 1)
    /** General chats pick the right mode per message: "auto" (switch when sure), "ask" (suggest only), "off". */
    var autoModes by stringPref("auto_modes", "auto")
    var speakReplies by boolPref("speak_replies", true)
    /** After a spoken answer, keep listening for a reply without the wake word. */
    var followUp by boolPref("follow_up", true)
    /** Talking while she speaks stops her and she listens (after a voice question). */
    var bargeIn by boolPref("barge_in", true)
    /** Keep running (with a quiet notification) when you switch apps, so the server connection isn't dropped. */
    var stayConnected by boolPref("stay_connected", true)

    // On-phone brain (a small model on this phone, see OnPhoneBrain)
    /** Who answers: "server", "auto" (the phone when the server can't be reached) or "phone" (always the phone). */
    var brainSource by stringPref("brain_source", "auto")
    /** Model downloads may use mobile data (otherwise Wi-Fi only). */
    var onPhoneMobileData by boolPref("onphone_mobile_data", false)
    /** Look for a better model about once a week and suggest it. */
    var onPhoneAutoFind by boolPref("onphone_auto_find", true)
    /** Who turns speech into text: "server", "auto" (the phone when the server can't be reached) or "phone". */
    var speechSource by stringPref("speech_source", "auto")
    /** The first-run suggestion has been answered (so it isn't shown again). */
    var onPhoneAsked by boolPref("onphone_asked", false)

    var lastConversation by stringPref("last_conversation", "")

    /** Last memories fetched from the server, so Stella still knows you if the server is briefly unreachable. */
    var memoryCache: String
        get() = prefs.getString("memory_cache", "[]") ?: "[]"
        set(v) = prefs.edit().putString("memory_cache", v).apply()

    /** Stella's instructions and the built-in modes, as last fetched from the server (GET /prompts). */
    var promptCache: String
        get() = prefs.getString("prompt_cache", "{}") ?: "{}"
        set(v) = prefs.edit().putString("prompt_cache", v).apply()

    /** Your own modes, as last fetched from the server. */
    var modeCache: String
        get() = prefs.getString("mode_cache", "[]") ?: "[]"
        set(v) = prefs.edit().putString("mode_cache", v).apply()

    /** Last project list fetched from the server (names, notes, file list). */
    var projectCache: String
        get() = prefs.getString("project_cache", "[]") ?: "[]"
        set(v) = prefs.edit().putString("project_cache", v).apply()

    // Sync bookkeeping (not UI state)
    var syncCursor: Long
        get() = prefs.getLong("sync_cursor", 0L)
        set(v) = prefs.edit().putLong("sync_cursor", v).apply()
    var syncServerId: String
        get() = prefs.getString("sync_server_id", "") ?: ""
        set(v) = prefs.edit().putString("sync_server_id", v).apply()

    val wakeThreshold: Float
        get() = when (wakeSensitivity) {
            0 -> 0.7f
            2 -> 0.3f
            else -> 0.5f
        }

    val wakeWordLabel: String
        get() = WAKE_WORDS.firstOrNull { it.first == wakeWord }?.second
            ?: if (wakeWord.startsWith(CUSTOM_PREFIX)) customLabel(wakeWord.removePrefix(CUSTOM_PREFIX)) else "Hey Jarvis"

    // ---- Persistent Compose-state delegates ----------------------------------------
    private fun stringPref(key: String, default: String) = object : ReadWriteProperty<Any?, String> {
        private val state = mutableStateOf(prefs.getString(key, default) ?: default)
        override fun getValue(thisRef: Any?, property: KProperty<*>) = state.value
        override fun setValue(thisRef: Any?, property: KProperty<*>, value: String) {
            state.value = value
            prefs.edit().putString(key, value).apply()
        }
    }

    private fun boolPref(key: String, default: Boolean) = object : ReadWriteProperty<Any?, Boolean> {
        private val state = mutableStateOf(prefs.getBoolean(key, default))
        override fun getValue(thisRef: Any?, property: KProperty<*>) = state.value
        override fun setValue(thisRef: Any?, property: KProperty<*>, value: Boolean) {
            state.value = value
            prefs.edit().putBoolean(key, value).apply()
        }
    }

    private fun intPref(key: String, default: Int) = object : ReadWriteProperty<Any?, Int> {
        private val state = mutableStateOf(prefs.getInt(key, default))
        override fun getValue(thisRef: Any?, property: KProperty<*>) = state.value
        override fun setValue(thisRef: Any?, property: KProperty<*>, value: Int) {
            state.value = value
            prefs.edit().putInt(key, value).apply()
        }
    }

    companion object {
        /** Pre-trained openWakeWord models bundled with the app: id to spoken phrase. */
        val WAKE_WORDS = listOf(
            "hey_jarvis" to "Hey Jarvis",
            "alexa" to "Alexa",
            "hey_mycroft" to "Hey Mycroft",
        )

        /** Wake words trained by you and stored on the server are saved as "custom:<file name>". */
        const val CUSTOM_PREFIX = "custom:"

        /** "hey_stella_v0.1" -> "Hey Stella" (same rule as the server). */
        fun customLabel(id: String): String =
            id.replace(Regex("_v\\d.*$"), "").split('_', '-').filter { it.isNotBlank() }
                .joinToString(" ") { w -> w.replaceFirstChar { it.uppercaseChar() } }

        fun normalizeUrl(url: String): String {
            val cleaned = url.trim().trimEnd('/')
            return if (cleaned.isNotEmpty() && !cleaned.startsWith("http://") && !cleaned.startsWith("https://")) {
                "http://$cleaned"
            } else cleaned
        }
    }
}
