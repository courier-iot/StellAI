package com.stellai.app

import androidx.compose.material.icons.outlined.QrCodeScanner
import android.Manifest
import android.content.pm.PackageManager
import androidx.core.content.ContextCompat
import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.PowerManager
import androidx.core.app.NotificationManagerCompat
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.foundation.layout.Spacer
import androidx.compose.ui.text.style.TextOverflow
import java.util.Locale
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.LifecycleResumeEffect
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun SettingsScreen(onDone: () -> Unit, onOpenMemory: () -> Unit, onScan: () -> Unit = {}) {
    val app = App.instance
    val s = app.settings
    val context = LocalContext.current
    val scope = rememberCoroutineScope()

    var url by rememberSaveable { mutableStateOf(s.serverUrl) }
    var key by rememberSaveable { mutableStateOf(s.apiKey) }
    var showKey by rememberSaveable { mutableStateOf(false) }
    var thinking by rememberSaveable { mutableStateOf(s.thinkingMode) }
    var autoModes by rememberSaveable { mutableStateOf(s.autoModes) }
    var name by rememberSaveable { mutableStateOf(s.assistantName) }
    var wake by rememberSaveable { mutableStateOf(s.wakeWordEnabled) }
    var wakeWord by rememberSaveable { mutableStateOf(s.wakeWord) }
    var learn by rememberSaveable { mutableStateOf(s.learnFromChats) }
    // Custom wake words you've trained and put on the server
    var customWakeWords by remember { mutableStateOf<List<Pair<String, String>>>(emptyList()) }
    LaunchedEffect(Unit) {
        customWakeWords = try {
            withContext(Dispatchers.IO) { HubApi.wakeWords(s.serverUrl, s.apiKey) }
        } catch (_: Exception) {
            emptyList()
        }
    }
    var sensitivity by rememberSaveable { mutableStateOf(s.wakeSensitivity) }
    var speak by rememberSaveable { mutableStateOf(s.speakReplies) }
    var followUp by rememberSaveable { mutableStateOf(s.followUp) }
    var bargeIn by rememberSaveable { mutableStateOf(s.bargeIn) }
    var stayConnected by rememberSaveable { mutableStateOf(s.stayConnected) }
    var testResult by remember { mutableStateOf<String?>(null) }

    // Re-check permissions when returning from Android's settings pages.
    var overlayAllowed by remember { mutableStateOf(Settings.canDrawOverlays(context)) }
    var micAllowed by remember { mutableStateOf(app.voice.hasMicPermission()) }
    val power = remember { context.getSystemService(PowerManager::class.java) }
    var batteryFree by remember { mutableStateOf(power.isIgnoringBatteryOptimizations(context.packageName)) }
    LifecycleResumeEffect(Unit) {
        batteryFree = power.isIgnoringBatteryOptimizations(context.packageName)
        overlayAllowed = Settings.canDrawOverlays(context)
        micAllowed = app.voice.hasMicPermission()
        onPauseOrDispose {}
    }

    val permissions = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { result ->
        micAllowed = app.voice.hasMicPermission()
        if (result[Manifest.permission.RECORD_AUDIO] == false) wake = false
    }

    fun save() {
        s.serverUrl = AppSettings.normalizeUrl(url)
        s.apiKey = key.trim()
        s.thinkingMode = thinking
        s.autoModes = autoModes
        if (s.learnFromChats != learn) {      // the server does the learning now: tell it
            val m = if (learn) "review" else "off"
            app.scope.launch { app.memory.changeMode(m) }
        }
        s.learnFromChats = learn
        s.assistantName = name.trim().ifBlank { "Stella" }
        s.wakeWordEnabled = wake && micAllowed
        s.wakeWord = wakeWord
        s.wakeSensitivity = sensitivity
        s.speakReplies = speak
        s.followUp = followUp
        s.bargeIn = bargeIn
        s.stayConnected = stayConnected
        (context as? Activity)?.let { app.applySettings(it) }
        onDone()
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(tr("Settings")) },
                navigationIcon = {
                    IconButton(onClick = onDone) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back")
                    }
                },
                actions = { TextButton(onClick = { save() }) { Text(tr("Save")) } },
            )
        },
    ) { padding ->
        Column(
            Modifier
                .fillMaxSize()
                .padding(padding)
                .imePadding()
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            // Each group folds open with a tap; the page starts short. Connection is open until it's set up.
            SettingsSection("Connection", Icons.Outlined.QrCodeScanner, if (s.apiKey.isBlank()) "Not set up yet" else url.removePrefix("http://").removePrefix("https://"), startOpen = s.apiKey.isBlank()) {
                Button(onClick = onScan, modifier = Modifier.fillMaxWidth()) { IconText(Icons.Outlined.QrCodeScanner, "Scan to connect") }
                Hint("Scan the QR code shown by StellAI Server on your computer (Windows: the server window; Linux: the StellAI Server terminal). Or type the server address and API key it shows. Use the Tailscale address to reach it from anywhere.")
                OutlinedTextField(
                    value = url,
                    onValueChange = { url = it },
                    label = { Text(tr("Server address")) },
                    placeholder = { Text(tr("http://100.101.102.103:8080")) },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = key,
                    onValueChange = { key = it },
                    label = { Text(tr("API key")) },
                    singleLine = true,
                    visualTransformation = if (showKey) VisualTransformation.None else PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
                    trailingIcon = {
                        TextButton(onClick = { showKey = !showKey }) { Text(if (showKey) "Hide" else "Show") }
                    },
                    modifier = Modifier.fillMaxWidth(),
                )
                SignInBox(url, onKey = { newKey -> key = newKey; s.serverUrl = AppSettings.normalizeUrl(url); s.apiKey = newKey })
                OutlinedButton(onClick = {
                    testResult = "Connecting…"
                    scope.launch {
                        val server = AppSettings.normalizeUrl(url)
                        val ai = if (server.startsWith("https://") || key.startsWith("sk-dev-")) "✓ AI is reached through the server" else try {
                            val model = withContext(Dispatchers.IO) { LlamaClient().testConnection(server, key) }
                            "✓ AI connected — model: $model"
                        } catch (e: Exception) {
                            "✗ AI: ${app.engine.friendlyError(e)}"
                        }
                        val hub = if (withContext(Dispatchers.IO) { HubApi.health(server) }) {
                            "✓ Voice and sync service connected"
                        } else {
                            "✗ Stella's server program (port 8092) isn't answering. Check that it's running on the server."
                        }
                        testResult = "$ai\n$hub"
                    }
                }) { Text(tr("Test connection")) }
                testResult?.let { r -> Column { r.lines().forEach { StatusLine(it, okColor = Space.Accent, badColor = Space.Red) } } }
            }
            SettingsSection("Stella", LineIcons.Sparkle, name.ifBlank { "Stella" }, startOpen = false) {
                OutlinedTextField(
                    value = name,
                    onValueChange = { name = it.take(24) },
                    label = { Text(tr("Assistant name")) },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                PersonalitySettings()
                TrainingExportSettings()
                Text(tr("Theme color"), style = MaterialTheme.typography.labelLarge)
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(14.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    ACCENTS.forEach { a ->
                        ColorSwatch(a, selected = s.accentColor == a.id) { s.accentColor = a.id }
                    }
                }
                Text(tr("Thinking before answering"), style = MaterialTheme.typography.labelLarge)
                Hint("Auto: thinks only when a question looks hard (debugging, maths, design) and answers simple things " +
                    "straight away. Modes like Programmer or Writer can override this.")
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("auto" to "Auto", "on" to "Always", "off" to "Never").forEach { (v, label) ->
                        FilterChip(selected = thinking == v, onClick = { thinking = v }, label = { Text(label) })
                    }
                }
                Text(tr("Switching modes by herself"), style = MaterialTheme.typography.labelLarge)
                Hint("In General chats Stella picks the mode that fits each message (CAD for a bracket, PCB for a board) " +
                    "and shows a chip you can tap to change it. Ask: she only suggests. Off: modes are only what you pick. " +
                    "Picking a mode for a chat keeps it there.")
                // "auto" is Auto at normal sensitivity; "relaxed" and "eager" are Auto at the other two
                val autoOn = autoModes in setOf("auto", "relaxed", "eager")
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("auto" to "Auto", "ask" to "Ask first", "off" to "Off").forEach { (v, label) ->
                        FilterChip(selected = if (v == "auto") autoOn else autoModes == v,
                            onClick = { if (!(v == "auto" && autoOn)) autoModes = v }, label = { Text(label) })
                    }
                }
                if (autoOn) {
                    Hint("How sure she needs to be: Relaxed switches only when you ask for something on that topic; " +
                        "Normal also when the topic is clear; Eager on any mention. Just telling her about something " +
                        "(\"I finished the 3D model\") only shows a suggestion.")
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf("relaxed" to "Relaxed", "auto" to "Normal", "eager" to "Eager").forEach { (v, label) ->
                            FilterChip(selected = autoModes == v, onClick = { autoModes = v }, label = { Text(label) })
                        }
                    }
                }
            }
            SettingsSection("Voice", LineIcons.Mic, if (wake) "Wake word on" else "Wake word off", startOpen = false) {
                SettingSwitch(
                    "Wake word",
                    "Listen in the background for the wake word. Android shows a permanent notification, and it uses some battery.",
                    wake,
                ) { on ->
                    wake = on
                    if (on && !micAllowed) {
                        val perms = mutableListOf(Manifest.permission.RECORD_AUDIO)
                        if (Build.VERSION.SDK_INT >= 33) perms.add(Manifest.permission.POST_NOTIFICATIONS)
                        permissions.launch(perms.toTypedArray())
                    }
                }
                if (wake) {
                    Text(tr("Wake word"), style = MaterialTheme.typography.labelLarge)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        AppSettings.WAKE_WORDS.forEach { (id, label) ->
                            FilterChip(selected = wakeWord == id, onClick = { wakeWord = id }, label = { Text(label) })
                        }
                        customWakeWords.forEach { (id, label) ->
                            val key = AppSettings.CUSTOM_PREFIX + id
                            FilterChip(selected = wakeWord == key, onClick = { wakeWord = key }, label = { Text(label) },
                                trailingIcon = { Icon(LineIcons.Sparkle, contentDescription = "Your own", modifier = Modifier.size(14.dp)) })
                        }
                    }
                    Hint("Trained your own (like \"Hey Stella\")? Put the .onnx file in the server's wake word folder and it appears here, marked with a star.")
                    Text(tr("Sensitivity"), style = MaterialTheme.typography.labelLarge)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf("Low" to 0, "Normal" to 1, "High" to 2).forEach { (label, v) ->
                            FilterChip(selected = sensitivity == v, onClick = { sensitivity = v }, label = { Text(label) })
                        }
                    }
                    Hint("Raise sensitivity if it misses you; lower it if it wakes up by itself.")
                }
                SettingSwitch("Speak replies", "Read answers aloud when you asked by voice.", speak) { speak = it }
                SettingSwitch("Keep listening after she answers",
                    "Reply without the wake word for a few seconds after she speaks. Saying \"thanks\" or \"that's all\" ends it.",
                    followUp) { followUp = it }
                SettingSwitch("Interrupt her by talking",
                    "While she's answering out loud, start talking and she stops and listens. Works best on phones that cancel echo; turn it off if she stops by herself.",
                    bargeIn) { bargeIn = it }
            }
            SettingsSection("Memory", LineIcons.Memory, "${app.memory.items.size} remembered", startOpen = false) {
                SettingSwitch(
                    "Learn from conversations",
                    "A few minutes after a chat goes quiet, the server picks out lasting facts you said (projects, tools, preferences) and suggests them in Memory for you to keep or drop.",
                    learn,
                ) { learn = it }
                Text(
                    "${app.memory.items.size} thing${if (app.memory.items.size == 1) "" else "s"} remembered",
                    style = MaterialTheme.typography.bodyMedium,
                )
                OutlinedButton(onClick = onOpenMemory) { Text(tr("View and edit memories")) }
            }
            SettingsSection("Skills", LineIcons.Skills, "How-to guides and lessons", startOpen = false) {
                SkillsSettings()
            }
            SettingsSection("On-phone brain", LineIcons.Phone,
                app.onPhone.installed?.let { "${it.name} · " + when (s.brainSource) { "server" -> "not used"; "phone" -> "always"; else -> "when offline" } }
                    ?: "Answer without the server", startOpen = false) {
                OnPhoneSettings()
            }
            SettingsSection("Bigger brain", LineIcons.Memory, "A bigger model for hard problems", startOpen = false) {
                DeepSettings()
            }
            SettingsSection("Test set", LineIcons.Check, "Rated replies, replayed with a score", startOpen = false) {
                TestSetSettings()
            }
            SettingsSection("Background jobs", LineIcons.Reminder, "Things she does at set times", startOpen = false) {
                JobsSettings()
            }
            SettingsSection("Phone access", LineIcons.Phone, "What Stella may do on this phone", startOpen = false) {
                PhoneAccessSettings()
                SettingSwitch("Stay connected in the background",
                    "Keeps Stella connected when you switch apps, so replies still arrive and reminders keep syncing. Shows a quiet notification while it's on.",
                    stayConnected) { on ->
                    stayConnected = on
                    if (on && Build.VERSION.SDK_INT >= 33 && !NotificationManagerCompat.from(context).areNotificationsEnabled())
                        permissions.launch(arrayOf(Manifest.permission.POST_NOTIFICATIONS))
                }
                if ((stayConnected || wake) && !batteryFree) {
                    Hint("Some phones still stop apps in the background to save battery. If Stella keeps disconnecting, let StellAI run without battery limits.")
                    OutlinedButton(onClick = {
                        try {
                            context.startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:" + context.packageName)))
                        } catch (_: Exception) {
                            try { context.startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)) } catch (_: Exception) {}
                        }
                    }) { Text(tr("Allow running without battery limits")) }
                }

                Text(tr("Default assistant"), style = MaterialTheme.typography.labelLarge)
                Hint("Make StellAI your phone's assistant, so long-pressing the power or home button starts listening. Choose \"StellAI\" under Digital assistant app.")
                OutlinedButton(onClick = {
                    val intents = listOf(
                        Intent(Settings.ACTION_VOICE_INPUT_SETTINGS),
                        Intent(Settings.ACTION_MANAGE_DEFAULT_APPS_SETTINGS),
                        Intent(Settings.ACTION_SETTINGS),
                    )
                    for (i in intents) {
                        try {
                            context.startActivity(i)
                            break
                        } catch (_: Exception) {
                        }
                    }
                }) { Text(tr("Open assistant settings")) }

                Text(tr("Background actions"), style = MaterialTheme.typography.labelLarge)
                if (overlayAllowed) {
                    Hint("Allowed: voice commands can open apps, maps and the dialer even when the app isn't on screen.")
                } else {
                    Hint("Android blocks apps from opening other apps from the background. Allow \"Display over other apps\" so voice commands can open apps, maps and the dialer.")
                    OutlinedButton(onClick = {
                        try {
                            context.startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:${context.packageName}")))
                        } catch (_: Exception) {
                        }
                    }) { Text(tr("Allow background actions")) }
                }
            }
            SettingsSection("Home", LineIcons.Phone, "Presence and the morning briefing", startOpen = false) {
                HomeSettings()
            }
            SettingsSection("People", LineIcons.Mic, "Voice ID: who's talking", startOpen = false) {
                PeopleSettings()
            }
            SettingsSection("Server features", LineIcons.Check, "Turn parts of the server on or off", startOpen = false) {
                FeatureSettings()
            }
            SettingsSection("Sync", LineIcons.Sync, app.sync.status, startOpen = false) {
                Hint("Chats are stored on the server and shared by every phone or tablet set up with the same server and key.")
                Text(app.sync.status, style = MaterialTheme.typography.bodyMedium)
                OutlinedButton(onClick = { app.sync.request() }) { Text(tr("Sync now")) }
            }
            SettingsSection("Advanced", LineIcons.Code, "GitHub", startOpen = false) {
                GitHubSettings()
            }
            SettingsSection("Hardware", LineIcons.Code, "Robot arms, devices, the STOP button", startOpen = false) {
                HardwareSettings()
            }
            SettingsSection("Crew", LineIcons.Sparkle, "Larger jobs for Stella's helpers", startOpen = false) {
                CrewSettings()
            }
            SettingsSection("Integrations", LineIcons.Code, "Printer, music, MQTT, Proxmox, Paperless…", startOpen = false) {
                IntegrationsSettings()
            }
            SettingsSection("Notifications (ntfy)", LineIcons.Sparkle, "Rings even when the app is closed", startOpen = false) {
                NtfySettings()
            }
            SettingsSection("Screens", LineIcons.Sparkle, "TVs, projectors, displays", startOpen = false) {
                ScreensSettings()
            }
            SettingsSection("Language", LineIcons.Sparkle, I18n.SUPPORTED[I18n.lang] ?: "English", startOpen = false) {
                LanguageSettings()
            }
            SettingsSection("Help and legal", LineIcons.Check, "Report a bug, privacy, licences", startOpen = false) {
                HelpSettings()
            }

            Button(onClick = { save() }, modifier = Modifier.fillMaxWidth()) { Text(tr("Save")) }
        }
    }
}

/** Home (0.41): this phone's part in presence routines and the morning briefing. */
@Composable
private fun HomeSettings() {
    val s = App.instance.settings
    val context = LocalContext.current
    var presence by remember { mutableStateOf(s.reportPresence) }
    var calendar by remember { mutableStateOf(s.shareCalendar) }
    val calendarPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        calendar = granted
        s.shareCalendar = granted
    }
    SettingSwitch("Tell the server when I'm home",
        "Every few minutes this phone checks whether it can reach the server on your home network, so routines like \"when I get home, turn on the hall light\" work. Nothing about where you are is sent, only home or away.",
        presence) { on ->
        presence = on
        s.reportPresence = on
    }
    SettingSwitch("Share today's calendar for the morning briefing",
        "Once each morning, today's event titles and times go to your server so the briefing can mention them. Nothing else from the calendar is sent.",
        calendar) { on ->
        if (on && ContextCompat.checkSelfPermission(context, Manifest.permission.READ_CALENDAR) != PackageManager.PERMISSION_GRANTED) {
            calendarPermission.launch(Manifest.permission.READ_CALENDAR)
        } else {
            calendar = on
            s.shareCalendar = on
        }
    }
    Hint("Routines, cameras, the briefing's time and quiet hours are set on the server: open the web chat → Settings → Home.")
}

/** People (0.42): record this phone owner's voice for voice ID; the rest is set up in the web chat. */
@Composable
private fun PeopleSettings() {
    val app = App.instance
    val s = app.settings
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var people by remember { mutableStateOf<List<String>>(emptyList()) }
    var engine by remember { mutableStateOf("") }
    var status by remember { mutableStateOf("") }
    var recording by remember { mutableStateOf(false) }
    suspend fun load() {
        try {
            val r = withContext(Dispatchers.IO) { HubApi.people(s.serverUrl, s.apiKey) }
            val a = r.optJSONArray("profiles") ?: org.json.JSONArray()
            people = (0 until a.length()).mapNotNull { a.optJSONObject(it) }.map {
                "${it.optString("name")} · ${it.optString("label")} · " +
                    if (it.optInt("samples") > 0) "${it.optInt("samples")} voice sample(s)" else "no voice yet"
            }
            engine = r.optString("engine")
        } catch (e: Exception) {
            status = app.engine.friendlyError(e)
        }
    }
    LaunchedEffect(Unit) { load() }
    Hint("When the server knows voices, a kid or guest talking to Stella can't use locks, projects, GitHub, email or your memories, and their chats are never learned from. Add people and their voices in the web chat (Settings → People); here you can record yours. Voiceprints stay on your server.")
    if (engine.isNotBlank()) Text("Voice ID on the server: $engine", style = MaterialTheme.typography.bodyMedium)
    people.forEach { Text(it, style = MaterialTheme.typography.bodyMedium) }
    OutlinedButton(enabled = !recording, onClick = {
        if (!app.voice.hasMicPermission()) {
            status = "Allow the microphone first (Voice above)"
            return@OutlinedButton
        }
        recording = true
        status = "Recording 6 seconds: read out \"The quick brown fox jumps over the lazy dog. I'd like a cup of tea and a slice of toast.\""
        scope.launch {
            status = try {
                val pcm = withContext(Dispatchers.IO) { VoiceId.record(context, 6) }
                val r = withContext(Dispatchers.IO) { HubApi.enrollVoice(s.serverUrl, s.apiKey, "owner", pcm) }
                load()
                "Saved (${r.optInt("samples")} sample(s)). Three or more work best."
            } catch (e: Exception) {
                e.message ?: "Couldn't record"
            }
            recording = false
        }
    }) { Text(if (recording) "Listening…" else "Record my voice") }
    if (status.isNotBlank()) Hint(status)
}

/** The server's feature switches (0.42: on the phone too, not only in the web chat). */
@Composable
private fun FeatureSettings() {
    val app = App.instance
    val s = app.settings
    val scope = rememberCoroutineScope()
    var items by remember { mutableStateOf<List<Triple<String, String, Boolean>>>(emptyList()) }
    var error by remember { mutableStateOf("") }
    LaunchedEffect(Unit) {
        try {
            val a = withContext(Dispatchers.IO) { HubApi.features(s.serverUrl, s.apiKey) }
            items = (0 until a.length()).mapNotNull { a.optJSONObject(it) }
                .map { Triple(it.optString("id"), it.optString("label"), it.optBoolean("on")) }
        } catch (e: Exception) {
            error = app.engine.friendlyError(e)
        }
    }
    if (error.isNotBlank()) Hint(error)
    items.forEach { (id, label, on) ->
        SettingSwitch(label, "", on) { v ->
            items = items.map { if (it.first == id) Triple(id, label, v) else it }
            scope.launch {
                try {
                    withContext(Dispatchers.IO) { HubApi.setFeature(s.serverUrl, s.apiKey, id, v) }
                } catch (e: Exception) {
                    error = app.engine.friendlyError(e)
                    items = items.map { if (it.first == id) Triple(id, label, on) else it }
                }
            }
        }
    }
}

/** A group of settings that folds open when its header is tapped. */
@Composable
private fun SettingsSection(
    title: String,
    icon: ImageVector,
    summary: String,
    startOpen: Boolean = false,
    content: @Composable () -> Unit,
) {
    var open by rememberSaveable(title) { mutableStateOf(startOpen) }
    Column(
        Modifier
            .fillMaxWidth()
            .border(1.dp, Space.Accent.copy(alpha = if (open) 0.45f else 0.2f), RoundedCornerShape(14.dp)),
    ) {
        Row(
            Modifier
                .fillMaxWidth()
                .clickable { open = !open }
                .padding(horizontal = 14.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Icon(icon, contentDescription = null, tint = Space.Accent, modifier = Modifier.size(20.dp))
            Spacer(Modifier.size(12.dp))
            Column(Modifier.weight(1f)) {
                Text(tr(title).uppercase(Locale.getDefault()), style = HudLabel.copy(fontSize = 13.sp, letterSpacing = 2.5.sp), color = Space.Accent)
                if (summary.isNotBlank() && !open) {
                    Text(tr(summary), style = MaterialTheme.typography.bodySmall, color = Space.Muted, maxLines = 1,
                        overflow = TextOverflow.Ellipsis)
                }
            }
            Icon(if (open) LineIcons.Close else LineIcons.Open,
                contentDescription = if (open) "Close" else "Open", tint = Space.Muted)
        }
        if (open) {
            Column(Modifier.padding(start = 14.dp, end = 14.dp, bottom = 14.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                content()
            }
        }
    }
}

@Composable
private fun Hint(text: String) {
    Text(tr(text), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
}

@Composable
private fun SettingSwitch(title: String, detail: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f).padding(end = 12.dp)) {
            Text(tr(title))
            Text(
                tr(detail),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        Switch(checked = checked, onCheckedChange = onChange)
    }
}

/** A round colour chip; the chosen one gets a white ring. Applies instantly. */
@Composable
private fun ColorSwatch(accent: Accent, selected: Boolean, onClick: () -> Unit) {
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        Box(
            Modifier
                .size(38.dp)
                .border(2.dp, if (selected) Color.White else Color.Transparent, CircleShape)
                .padding(4.dp)
                .background(Brush.linearGradient(listOf(accent.main, accent.glow)), CircleShape)
                .clickable(onClick = onClick)
        )
        Text(
            accent.label,
            style = HudLabel.copy(fontSize = 10.sp, letterSpacing = 0.5.sp),
            color = if (selected) Color.White else Space.Muted,
        )
    }
}

/** GitHub access for Stella: a token (kept on your server, never on the phone) and a default repository. */
@Composable
private fun GitHubSettings() {
    val app = App.instance
    val scope = rememberCoroutineScope()
    var status by remember { mutableStateOf("Checking…") }
    var token by remember { mutableStateOf("") }
    var repo by remember { mutableStateOf("") }
    var tokenSet by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }

    fun show(o: org.json.JSONObject) {
        tokenSet = o.optBoolean("token_set")
        repo = o.optString("default_repo")
        status = when {
            o.optString("error").isNotBlank() -> "Token saved, but GitHub said: " + o.optString("error")
            o.optString("user").isNotBlank() -> "Connected as ${o.optString("user")}."
            tokenSet -> "Token saved."
            else -> "Not connected: public repositories only, no commits."
        }
    }

    LaunchedEffect(Unit) {
        try {
            show(withContext(Dispatchers.IO) { HubApi.github(app.settings.serverUrl, app.settings.apiKey) })
        } catch (e: Exception) {
            status = "Couldn't reach the server: ${app.engine.friendlyError(e)}"
        }
    }

    fun save(body: org.json.JSONObject) {
        busy = true
        scope.launch {
            try {
                show(withContext(Dispatchers.IO) { HubApi.saveGithub(app.settings.serverUrl, app.settings.apiKey, body) })
                token = ""
            } catch (e: Exception) {
                status = app.engine.friendlyError(e).removePrefix("HTTP 400: ")
            }
            busy = false
        }
    }

    Text(tr("GitHub"), style = MaterialTheme.typography.labelLarge)
    Hint(
        "Lets ${app.settings.assistantName.ifBlank { "Stella" }} read your repositories, check failed builds and commit fixes " +
            "to a new branch (you approve every commit). Create a fine-grained token on github.com → Settings → Developer settings " +
            "→ Fine-grained tokens, for your repositories, with: Contents read & write, Pull requests read & write, " +
            "Actions read, Issues read. It's stored on your server."
    )
    Text(status, style = MaterialTheme.typography.bodyMedium)
    OutlinedTextField(
        value = token, onValueChange = { token = it.trim() }, singleLine = true,
        label = { Text(if (tokenSet) "New token (leave empty to keep)" else "GitHub token") },
        visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth(),
    )
    OutlinedTextField(
        value = repo, onValueChange = { repo = it.trim() }, singleLine = true,
        label = { Text(tr("Default repository")) }, placeholder = { Text(tr("owner/name, e.g. octocat/hello-world")) },
        modifier = Modifier.fillMaxWidth(),
    )
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedButton(enabled = !busy, onClick = {
            val body = org.json.JSONObject().put("default_repo", repo)
            if (token.isNotBlank()) body.put("token", token)
            save(body)
        }) { Text(tr("Save GitHub settings")) }
        if (tokenSet) TextButton(enabled = !busy, onClick = { save(org.json.JSONObject().put("token", "")) }) { Text(tr("Remove token")) }
    }
}

/**
 * Special access some phone actions need. Each row shows whether it's on and opens Android's page for it.
 */
@Composable
private fun PhoneAccessSettings() {
    val context = LocalContext.current
    var notif by remember { mutableStateOf(PhoneExtras.hasNotificationAccess(context)) }
    var dnd by remember { mutableStateOf(PhoneExtras.hasDndAccess(context)) }
    var write by remember { mutableStateOf(PhoneExtras.hasWriteSettings(context)) }
    var people by remember {
        mutableStateOf(PhoneExtras.has(context, Manifest.permission.READ_CONTACTS) &&
            PhoneExtras.has(context, Manifest.permission.READ_CALENDAR))
    }
    LifecycleResumeEffect(Unit) {
        notif = PhoneExtras.hasNotificationAccess(context)
        dnd = PhoneExtras.hasDndAccess(context)
        write = PhoneExtras.hasWriteSettings(context)
        people = PhoneExtras.has(context, Manifest.permission.READ_CONTACTS) &&
            PhoneExtras.has(context, Manifest.permission.READ_CALENDAR)
        onPauseOrDispose {}
    }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        people = PhoneExtras.has(context, Manifest.permission.READ_CONTACTS) &&
            PhoneExtras.has(context, Manifest.permission.READ_CALENDAR)
    }
    fun open(kind: String) {
        try {
            context.startActivity(PhoneExtras.accessIntent(context, kind))
        } catch (_: Exception) {
            try { context.startActivity(PhoneExtras.accessIntent(context, "app")) } catch (_: Exception) {}
        }
    }

    Hint("What Stella may do on this phone. Everything is off until you allow it, and nothing leaves your own server.")
    AccessRow("Notifications & music",
        "Read your notifications, see what's playing, and control and choose music in apps like Spotify. Without it she can still play, pause and skip.",
        notif) { open("notifications") }
    if (!notif && Build.VERSION.SDK_INT >= 33) {
        Hint("Greyed out or \"restricted setting\"? Android limits this for apps installed from a file: open App info → ⋮ (top right) → Allow restricted settings, then try again.")
        OutlinedButton(onClick = { open("app") }) { Text(tr("Open App info")) }
    }
    AccessRow("Do Not Disturb", "Turn Do Not Disturb on or off and set the phone to silent.", dnd) { open("dnd") }
    AccessRow("Brightness", "Change the screen brightness (Android calls this \"Modify system settings\").", write) { open("write") }
    AccessRow("Contacts & calendar", "Find numbers by name (\"text Mom\") and read what's on your calendar.", people) {
        ask.launch(arrayOf(Manifest.permission.READ_CONTACTS, Manifest.permission.READ_CALENDAR))
    }
}

@Composable
private fun AccessRow(title: String, detail: String, allowed: Boolean, onAllow: () -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f).padding(end = 12.dp)) {
            Text(title)
            Text(detail, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        if (allowed) Text(tr("On"), color = Space.Accent, style = MaterialTheme.typography.labelLarge)
        else OutlinedButton(onClick = onAllow) { Text(tr("Allow")) }
    }
}
