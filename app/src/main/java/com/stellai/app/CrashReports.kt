package com.stellai.app

import android.content.Context
import android.os.Build
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.io.File

/**
 * Crashes go to the server's Problems page (0.43): the app saves what happened when it crashes, and sends it on its
 * next start (it can't send it while crashing). Keys and tokens are never in a stack trace; the server also strips
 * anything that looks like one.
 */
object CrashReports {
    private const val FILE = "last-crash.json"

    fun install(context: Context) {
        val previous = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { thread, error ->
            try {
                val o = JSONObject()
                    .put("error", "${error.javaClass.simpleName}: ${error.message.orEmpty()}".take(300))
                    .put("stack", error.stackTraceToString().take(8000))
                    .put("thread", thread.name)
                    .put("version", BuildConfigVersion.name(context))
                    .put("device", "${Build.MANUFACTURER} ${Build.MODEL}")
                    .put("android", Build.VERSION.RELEASE)
                    .put("at", System.currentTimeMillis())
                File(context.filesDir, FILE).writeText(o.toString())
            } catch (_: Throwable) {
            }
            previous?.uncaughtException(thread, error)
        }
    }

    /** Sends a crash saved last time, if any (once the server is set up). */
    fun sendPending(app: App) {
        val f = File(app.filesDir, FILE)
        if (!f.exists() || app.settings.apiKey.isBlank()) return
        app.scope.launch(Dispatchers.IO) {
            try {
                HubApi.reportCrash(app.settings.serverUrl, app.settings.apiKey, JSONObject(f.readText()))
                f.delete()
            } catch (_: Exception) {
                // the server isn't reachable now: kept for the next start
            }
        }
    }
}

/** The app's version name without BuildConfig (which this project doesn't generate). */
object BuildConfigVersion {
    fun name(context: Context): String = try {
        context.packageManager.getPackageInfo(context.packageName, 0).versionName ?: "?"
    } catch (_: Exception) {
        "?"
    }
}
