package com.stellai.app

import android.content.Context
import org.json.JSONObject
import java.util.Locale

/**
 * The app's languages (0.44). English is the source and the default; the other languages are the server's own
 * translation files (server/i18n/<language>.json), copied into the app's assets when it's built. A text that has no
 * translation stays in English. "" follows the phone's language when it's one of these, else English.
 */
object I18n {
    val SUPPORTED = linkedMapOf(
        "en" to "English", "es" to "Español", "fr" to "Français", "de" to "Deutsch",
        "pt" to "Português", "ja" to "日本語", "zh" to "中文",
    )

    @Volatile var lang: String = "en"
        private set
    @Volatile private var map: Map<String, String> = emptyMap()

    fun init(context: Context, choice: String) {
        lang = resolve(choice, Locale.getDefault().language)
        map = if (lang == "en") emptyMap() else load(context, lang)
    }

    /** The language to use: the user's choice, else the phone's when supported, else English. */
    fun resolve(choice: String, phone: String): String = when {
        choice in SUPPORTED -> choice
        phone.lowercase(Locale.ROOT) in SUPPORTED -> phone.lowercase(Locale.ROOT)
        else -> "en"
    }

    fun tr(text: String): String = map[text] ?: text

    fun parse(json: String): Map<String, String> {
        val o = JSONObject(json)
        return o.keys().asSequence().associateWith { o.optString(it) }.filterValues { it.isNotBlank() }
    }

    private fun load(context: Context, code: String): Map<String, String> = try {
        context.assets.open("i18n/$code.json").bufferedReader().use { parse(it.readText()) }
    } catch (e: Exception) {
        emptyMap()
    }
}

/** A menu text in the app's language. */
fun tr(text: String): String = I18n.tr(text)
