package com.stellai.app

import android.content.Intent
import android.net.Uri
import android.graphics.Color
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.journeyapps.barcodescanner.ScanContract
import okhttp3.MediaType.Companion.toMediaType
import okio.source
import com.journeyapps.barcodescanner.ScanOptions
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class MainActivity : ComponentActivity() {

    private val app get() = application as App

    /** Screen asked for by a notification (e.g. "tasks"). */
    private var requestedScreen by mutableStateOf<String?>(null)

    /** Server address + key from a pairing QR code, waiting for the user to confirm. */
    private var pendingPair by mutableStateOf<Pair<String, String>?>(null)

    /** A problem with scanning, shown in a dialog. */
    private var scanMessage by mutableStateOf<String?>(null)

    /** The QR scanner (ZXing: open source, works offline, no Google Play services). */
    private val scanLauncher = registerForActivityResult(ScanContract()) { result ->
        val raw = result.contents?.trim() ?: return@registerForActivityResult   // cancelled
        if (!offerPair(Uri.parse(raw))) {
            scanMessage = "That isn't a StellAI pairing code. Scan the QR code shown by StellAI Server " +
                "(Windows: the server window; Linux: the StellAI Server terminal)."
        }
    }

    /** Opens the QR scanner for the pairing code shown by StellAI Server. */
    fun scanPairCode() {
        val options = ScanOptions()
            .setDesiredBarcodeFormats(ScanOptions.QR_CODE)
            .setPrompt("Point at the QR code shown by StellAI Server")
            .setBeepEnabled(false)
        try {
            scanLauncher.launch(options)
        } catch (e: Exception) {
            scanMessage = "Couldn't open the scanner: ${e.message}. You can scan the code with the phone's camera " +
                "app instead, or type the address and API key."
        }
    }

    /** A stellai://pair link (from a scan or the camera app): ask before using it. */
    private fun offerPair(data: Uri?): Boolean {
        if (data?.scheme != "stellai" || data.host != "pair") return false
        val url = AppSettings.normalizeUrl(data.getQueryParameter("url").orEmpty())
        val key = data.getQueryParameter("key").orEmpty().trim()
        val validUrl = Regex("^https?://[A-Za-z0-9.:\\[\\]-]+(:\\d+)?$").matches(url)
        if (!validUrl || key.length !in 8..200 || key.any { it.isWhitespace() }) return false
        pendingPair = url to key
        return true
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // Space theme is always dark: light status/navigation bar icons.
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.dark(Color.TRANSPARENT),
        )
        if (savedInstanceState == null) handleIntent(intent)
        // On-phone brain: suggest a model for this phone the first time, later a better one now and then
        app.onPhone.onAppStart()
        setContent {
            StellarTheme {
                // Open settings first if the app hasn't been set up yet.
                // "chat", "settings", "memory", or "project:<id>" ("project:new" to create one)
                // (with an on-phone brain and no server, chatting works straight away)
                var screen by rememberSaveable {
                    mutableStateOf(if (app.settings.apiKey.isBlank() && app.onPhone.installed == null) "settings" else "chat")
                }
                // A reminder notification asks for the reminders screen
                LaunchedEffect(requestedScreen) {
                    requestedScreen?.let { s ->
                        if (app.settings.apiKey.isNotBlank()) {
                            if (s.startsWith("chat:")) {     // a notification about one chat (a finished task)
                                app.sync.syncNow()
                                app.engine.open(s.removePrefix("chat:"))
                                screen = "chat"
                            } else screen = s
                        }
                        requestedScreen = null
                    }
                }
                when (screen) {
                    "settings" -> {
                        BackHandler { screen = "chat" }
                        SettingsScreen(onDone = { screen = "chat" }, onOpenMemory = { screen = "memory" }, onScan = { scanPairCode() })
                    }
                    "tasks" -> {
                        BackHandler { screen = "chat" }
                        TasksScreen(onDone = { screen = "chat" })
                    }
                    "inbox" -> {
                        BackHandler { screen = "chat" }
                        InboxScreen(onDone = { screen = "chat" }, onOpenChat = { id -> app.engine.open(id); screen = "chat" })
                    }
                    "modes" -> {
                        BackHandler { screen = "chat" }
                        ModesScreen(onDone = { screen = "chat" })
                    }
                    "avatar" -> {
                        BackHandler { screen = "chat" }
                        AvatarScreen(onDone = { screen = "chat" })
                    }
                    "server" -> {
                        BackHandler { screen = "chat" }
                        ServerScreen(onDone = { screen = "chat" })
                    }
                    "memory" -> {
                        BackHandler { screen = "settings" }
                        MemoryScreen(onDone = { screen = "settings" })
                    }
                    else -> if (screen.startsWith("project:")) {
                        BackHandler { screen = "chat" }
                        ProjectScreen(
                            projectId = screen.removePrefix("project:"),
                            onDone = { screen = "chat" },
                            onCreated = { id -> screen = "project:$id" },
                            onOpenChat = { id -> app.engine.open(id); screen = "chat" },
                            onNewChat = { id -> app.engine.newChat(id); screen = "chat" },
                        )
                    } else {
                        ChatScreen(
                            onOpenSettings = { screen = "settings" },
                            onOpenProject = { id -> screen = "project:$id" },
                            onOpenModes = { screen = "modes" },
                            onOpenTasks = { screen = "tasks" },
                            onOpenInbox = { screen = "inbox" },
                            onOpenServer = { screen = "server" },
                            onOpenAvatar = { screen = "avatar" },
                        )
                    }
                }
                // On-phone brain: the first-run suggestion, or a better model it found
                OnPhoneOfferDialog()
                scanMessage?.let { m ->
                    AlertDialog(
                        onDismissRequest = { scanMessage = null },
                        text = { Text(m) },
                        confirmButton = { TextButton(onClick = { scanMessage = null }) { Text(tr("OK")) } },
                    )
                }
                pendingPair?.let { (url, key) ->
                    PairDialog(
                        url = url,
                        replacing = app.settings.serverUrl.isNotBlank() && app.settings.serverUrl != url,
                        onConfirm = {
                            app.settings.serverUrl = url
                            app.settings.apiKey = key
                            pendingPair = null
                            app.applySettings(this@MainActivity)
                            screen = "chat"
                        },
                        onDismiss = { pendingPair = null },
                    )
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleIntent(intent)
    }

    override fun onStart() {
        super.onStart()
        app.setAppVisible(true)
        // Restarts wake word listening after a reboot (Android only allows that from the foreground).
        app.applySettings(this)
    }

    override fun onStop() {
        app.setAppVisible(false)
        super.onStop()
    }

    /** Assistant gesture, headset voice button, or our own assist session: start listening. */
    private fun handleIntent(intent: Intent?) {
        intent ?: return
        intent.getStringExtra(EXTRA_SCREEN)?.let {
            requestedScreen = it
            intent.removeExtra(EXTRA_SCREEN)
        }
        if (intent.action == Intent.ACTION_SEND || intent.action == Intent.ACTION_SEND_MULTIPLE) {
            handleShare(intent)
            setIntent(Intent(this, MainActivity::class.java))
            return
        }
        val data = intent.data
        if (intent.action == Intent.ACTION_VIEW && data?.scheme == "stellai" && data.host == "pair") {
            offerPair(data)
            setIntent(Intent(this, MainActivity::class.java))
            return
        }
        val listen = intent.getBooleanExtra(EXTRA_LISTEN, false) ||
            intent.action == Intent.ACTION_ASSIST ||
            intent.action == Intent.ACTION_VOICE_COMMAND
        if (!listen) return
        intent.removeExtra(EXTRA_LISTEN)
        if (app.voice.hasMicPermission() && app.settings.apiKey.isNotBlank()) app.voice.listenNow()
    }

    /**
     * Share to Stella: a link or text starts a chat about it (YouTube, Reddit… go through Agent Reach on the
     * server); pictures are attached to a new message; apps, programs and other files go to the server's Reverse
     * Engineer sandbox (never run) and open a Reverse Engineer chat about them.
     */
    private fun handleShare(intent: Intent) {
        if (app.settings.apiKey.isBlank()) {
            scanMessage = "Connect to your StellAI server first (Settings), then share again."
            return
        }
        val uris = if (intent.action == Intent.ACTION_SEND_MULTIPLE) {
            @Suppress("DEPRECATION")
            intent.getParcelableArrayListExtra<Uri>(Intent.EXTRA_STREAM).orEmpty()
        } else {
            @Suppress("DEPRECATION")
            listOfNotNull(intent.getParcelableExtra<Uri>(Intent.EXTRA_STREAM))
        }
        val text = intent.getStringExtra(Intent.EXTRA_TEXT).orEmpty().trim()
        if (uris.isEmpty()) {
            if (text.isBlank()) return
            app.engine.newChat()
            requestedScreen = "chat"
            val link = Regex("https?://\\S+").find(text)?.value
            app.engine.send(if (link != null && text.length < link.length + 80) "Have a look at this and tell me what it says: $text"
                            else "About this:\n\n$text")
            return
        }
        val images = uris.filter { (contentResolver.getType(it) ?: "").startsWith("image/") }
        val files = uris - images.toSet()
        app.engine.newChat()
        requestedScreen = "chat"
        app.scope.launch {
            for (u in images.take(4)) {
                try {
                    app.engine.addPhoto(withContext(Dispatchers.IO) { Photos.prepare(this@MainActivity, u) })
                } catch (_: Exception) {
                }
            }
            if (files.isEmpty()) {
                if (text.isNotBlank()) app.engine.draft = text
                return@launch
            }
            android.widget.Toast.makeText(this@MainActivity, "Sending ${files.size} file(s) to your server…",
                android.widget.Toast.LENGTH_SHORT).show()
            val names = mutableListOf<String>()
            for (u in files) {
                try {
                    names += withContext(Dispatchers.IO) { uploadForReverse(u) }
                } catch (e: Exception) {
                    android.widget.Toast.makeText(this@MainActivity, "Couldn't send a file: ${app.engine.friendlyError(e)}",
                        android.widget.Toast.LENGTH_LONG).show()
                }
            }
            if (names.isEmpty()) return@launch
            app.engine.setMode("reverse")
            app.engine.send("I shared " + names.joinToString { "“$it”" } + " (in the Reverse Engineer sandbox). " +
                (if (text.isNotBlank()) text else "What is it, and what does it do?"))
        }
    }

    /** Streams one shared file to the server's sandbox. Returns the name it got there. */
    private fun uploadForReverse(uri: Uri): String {
        var name = "shared-file"
        var size = -1L
        contentResolver.query(uri, arrayOf(android.provider.OpenableColumns.DISPLAY_NAME, android.provider.OpenableColumns.SIZE),
            null, null, null)?.use { c ->
            if (c.moveToFirst()) {
                name = c.getString(0) ?: name
                if (!c.isNull(1)) size = c.getLong(1)
            }
        }
        val type = contentResolver.getType(uri) ?: "application/octet-stream"
        val body = object : okhttp3.RequestBody() {
            override fun contentType() = "application/octet-stream".toMediaType()
            override fun contentLength() = size
            override fun writeTo(sink: okio.BufferedSink) {
                val input = contentResolver.openInputStream(uri) ?: throw java.io.IOException("can't read $name")
                input.use { sink.writeAll(it.source()) }
            }
        }
        if (size < 0) throw java.io.IOException("$name: the sharing app didn't say how big it is ($type)")
        return HubApi.uploadReverseFile(app.settings.serverUrl, app.settings.apiKey, name, body).optString("file", name)
    }

    companion object {
        const val EXTRA_LISTEN = "com.stellai.app.LISTEN"
        const val EXTRA_SCREEN = "com.stellai.app.SCREEN"
    }
}

/** Asks before using a server from a pairing QR code: never trust a scanned link silently. */
@androidx.compose.runtime.Composable
private fun PairDialog(url: String, replacing: Boolean, onConfirm: () -> Unit, onDismiss: () -> Unit) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(tr("Connect to this server?")) },
        text = {
            Column {
                Text(url, color = Space.Accent)
                Spacer(Modifier.height(8.dp))
                Text(
                    if (replacing) "This replaces your current server and API key. Only connect to your own computer."
                    else "The address and API key come from the QR code on your StellAI server. " +
                        "Only connect to your own computer.",
                    style = MaterialTheme.typography.bodySmall,
                    color = Space.Muted,
                )
            }
        },
        confirmButton = { TextButton(onClick = onConfirm) { Text(tr("Connect")) } },
        dismissButton = { TextButton(onClick = onDismiss) { Text(tr("Cancel")) } },
    )
}
