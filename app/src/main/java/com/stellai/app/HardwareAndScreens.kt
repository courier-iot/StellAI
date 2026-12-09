package com.stellai.app

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject

/** One connected device as the server lists it (0.45). */
data class Peripheral(val id: String, val name: String, val kind: String, val connected: Boolean,
                      val hasJoints: Boolean, val hasGripper: Boolean, val poses: List<String>) {
    companion object {
        fun parse(o: JSONObject): Peripheral {
            val info = o.optJSONObject("info") ?: JSONObject()
            val poses = o.optJSONObject("poses")?.keys()?.asSequence()?.toList().orEmpty()
            return Peripheral(o.optString("id"), o.optString("name"), o.optString("kind"), o.optBoolean("connected"),
                (info.optJSONArray("joints")?.length() ?: 0) > 0, info.has("gripper") && !info.isNull("gripper"), poses)
        }
    }
}

/**
 * Settings → Hardware: the emergency stop (works from any paired phone, even a kid's), what's connected, and quick
 * moves. Limits and poses are set in the web chat (Settings → Hardware).
 */
@Composable
fun HardwareSettings() {
    val s = App.instance.settings
    val scope = rememberCoroutineScope()
    var devices by remember { mutableStateOf<List<Peripheral>>(emptyList()) }
    var estop by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf("") }
    var confirmRelease by remember { mutableStateOf(false) }
    fun refresh() {
        scope.launch {
            try {
                val r = withContext(Dispatchers.IO) { HubApi.peripherals(s.serverUrl, s.apiKey) }
                val arr = r.optJSONArray("devices")
                devices = (0 until (arr?.length() ?: 0)).map { Peripheral.parse(arr!!.getJSONObject(it)) }
                estop = r.optBoolean("estop")
                status = ""
            } catch (e: Exception) {
                status = App.instance.engine.friendlyError(e)
            }
        }
    }
    fun run(block: suspend () -> Unit) {
        scope.launch {
            try { withContext(Dispatchers.IO) { block() }; refresh() } catch (e: Exception) { status = App.instance.engine.friendlyError(e) }
        }
    }
    LaunchedEffect(Unit) { while (true) { refresh(); delay(5000) } }

    Button(
        onClick = { if (estop) confirmRelease = true else run { HubApi.emergencyStop(s.serverUrl, s.apiKey) } },
        colors = ButtonDefaults.buttonColors(containerColor = if (estop) Color(0xFF4A4A4A) else Color(0xFFD81F2A),
            contentColor = Color.White),
        modifier = Modifier.fillMaxWidth().height(64.dp),
    ) { Text(if (estop) tr("Stopped · Release") else tr("STOP"), fontWeight = FontWeight.Bold) }
    Text(tr("Stops every arm and device at once. Only a person can release it, never Stella."),
        style = MaterialTheme.typography.bodySmall)
    if (status.isNotBlank()) Text(status, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
    if (devices.isEmpty()) Text(tr("Nothing connected yet."), style = MaterialTheme.typography.bodySmall)
    devices.forEach { d ->
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text("${d.name} · ${d.kind} · " + tr(if (d.connected) "connected" else "not connected"),
                style = MaterialTheme.typography.bodyMedium)
            if (d.connected && (d.hasJoints || d.hasGripper)) {
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    if (d.hasJoints) OutlinedButton(onClick = {
                        run { HubApi.peripheralCommand(s.serverUrl, s.apiKey, d.id, "home") }
                    }) { Text(tr("Home")) }
                    if (d.hasGripper) {
                        OutlinedButton(onClick = {
                            run { HubApi.peripheralCommand(s.serverUrl, s.apiKey, d.id, "grip", JSONObject().put("value", "open")) }
                        }) { Text(tr("Open")) }
                        OutlinedButton(onClick = {
                            run { HubApi.peripheralCommand(s.serverUrl, s.apiKey, d.id, "grip", JSONObject().put("value", "close")) }
                        }) { Text(tr("Close")) }
                    }
                }
            }
        }
    }
    Text(tr("Limits, poses and moving each joint: the web chat → Settings → Hardware."),
        style = MaterialTheme.typography.bodySmall)
    if (confirmRelease) AlertDialog(
        onDismissRequest = { confirmRelease = false },
        text = { Text(tr("Release the emergency stop? Make sure nothing and no one is in the arm's way.")) },
        confirmButton = {
            TextButton(onClick = {
                confirmRelease = false
                run { HubApi.releaseStop(s.serverUrl, s.apiKey, "phone (${android.os.Build.MODEL})") }
            }) { Text(tr("Release")) }
        },
        dismissButton = { TextButton(onClick = { confirmRelease = false }) { Text(tr("Cancel")) } },
    )
}

/** Settings → Screens: put the dashboard or a page on the TVs and projectors (the same as asking Stella). */
@Composable
fun ScreensSettings() {
    val s = App.instance.settings
    val scope = rememberCoroutineScope()
    var room by remember { mutableStateOf("") }
    var url by remember { mutableStateOf("") }
    var status by remember { mutableStateOf("") }
    fun run(block: () -> Unit) {
        scope.launch {
            status = try { withContext(Dispatchers.IO) { block() }; tr("Saved.") } catch (e: Exception) {
                App.instance.engine.friendlyError(e)
            }
        }
    }
    Text(tr("Put something on the avatar screens (TVs, projectors, displays). You can also just ask Stella."),
        style = MaterialTheme.typography.bodySmall)
    OutlinedTextField(room, { room = it }, label = { Text(tr("Room (empty = every screen)")) }, singleLine = true,
        modifier = Modifier.fillMaxWidth())
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedButton(onClick = {
            run { HubApi.showOnScreen(s.serverUrl, s.apiKey, JSONObject().put("what", "dashboard").put("room", room)) }
        }) { Text(tr("Dashboard")) }
        OutlinedButton(onClick = { run { HubApi.screensBack(s.serverUrl, s.apiKey, room) } }) { Text(tr("Back to Stella")) }
    }
    OutlinedTextField(url, { url = it }, label = { Text(tr("A web page or video address")) }, singleLine = true,
        modifier = Modifier.fillMaxWidth())
    OutlinedButton(enabled = url.startsWith("http"), onClick = {
        val what = if (Regex("youtu|\\.(mp4|webm)", RegexOption.IGNORE_CASE).containsMatchIn(url)) "video" else "web"
        run { HubApi.showOnScreen(s.serverUrl, s.apiKey, JSONObject().put("what", what).put("url", url).put("room", room)) }
    }) { Text(tr("Show the page")) }
    if (status.isNotBlank()) Text(status, style = MaterialTheme.typography.bodySmall)
}

/**
 * Settings → Notifications (ntfy), 0.46: Stella's alerts, requests for your OK and reminders ring through the ntfy
 * app even when StellAI is closed, without Google's push service. The topic is made by the server.
 */
@Composable
fun NtfySettings() {
    val s = App.instance.settings
    val context = androidx.compose.ui.platform.LocalContext.current
    val scope = rememberCoroutineScope()
    var info by remember { mutableStateOf<JSONObject?>(null) }
    var status by remember { mutableStateOf("") }
    fun load(body: JSONObject? = null) {
        scope.launch {
            try {
                info = withContext(Dispatchers.IO) {
                    if (body == null) HubApi.ntfyInfo(s.serverUrl, s.apiKey) else HubApi.ntfySet(s.serverUrl, s.apiKey, body)
                }
                status = if (body?.optBoolean("test") == true) tr("Saved.") else ""
            } catch (e: Exception) {
                status = App.instance.engine.friendlyError(e)
            }
        }
    }
    LaunchedEffect(Unit) { load() }
    Text(tr("Alerts, requests for your OK and reminders ring on this phone even when StellAI is closed, through the ntfy app (no Google push service)."),
        style = MaterialTheme.typography.bodySmall)
    val i = info
    if (i != null) {
        val sub = i.optJSONObject("subscribe")
        Text(sub?.optString("web").orEmpty(), style = MaterialTheme.typography.bodySmall)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = { load(JSONObject().put("on", !i.optBoolean("on"))) }) {
                Text(tr(if (i.optBoolean("on")) "Turn off" else "Turn on"))
            }
            OutlinedButton(onClick = {
                val app = android.content.Intent(android.content.Intent.ACTION_VIEW, android.net.Uri.parse(sub?.optString("app")))
                try {
                    context.startActivity(app)
                } catch (e: Exception) {      // no ntfy app yet: its page on F-Droid
                    context.startActivity(android.content.Intent(android.content.Intent.ACTION_VIEW,
                        android.net.Uri.parse("https://f-droid.org/packages/io.heckel.ntfy/")))
                }
            }) { Text(tr("Subscribe in ntfy")) }
        }
        OutlinedButton(onClick = { load(JSONObject().put("test", true)) }) { Text(tr("Send a test")) }
    }
    if (status.isNotBlank()) Text(status, style = MaterialTheme.typography.bodySmall)
}
