package com.stellai.app

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject

/**
 * Settings → Integrations (0.48): one card per service, made from the server's list (GET /integrations), so a
 * service added on the server shows up here without a new app. ntfy keeps its own card (Notifications).
 * Secrets are never sent back by the server: a saved one shows as "saved", and leaving it empty keeps it.
 */
@Composable
fun IntegrationsSettings() {
    val s = App.instance.settings
    val scope = rememberCoroutineScope()
    var list by remember { mutableStateOf<JSONArray?>(null) }
    var open by remember { mutableStateOf("") }
    var status by remember { mutableStateOf("") }
    fun load() {
        scope.launch {
            try {
                list = withContext(Dispatchers.IO) { HubApi.integrations(s.serverUrl, s.apiKey) }.optJSONArray("services")
            } catch (e: Exception) {
                status = App.instance.engine.friendlyError(e)
            }
        }
    }
    LaunchedEffect(Unit) { load() }
    Text(tr("Outside services Stella can use. Keys are tested before they're saved, stored encrypted on the server, and never shown again."),
        style = MaterialTheme.typography.bodySmall)
    val items = list
    if (items != null) {
        for (i in 0 until items.length()) {
            val x = items.getJSONObject(i)
            if (x.optString("card").isNotBlank()) continue
            val id = x.optString("id")
            val connected = x.optBoolean("configured")
            TextButton(onClick = { open = if (open == id) "" else id; status = "" }) {
                Text(tr(x.optString("label")) + if (connected) "  ·  " + tr("connected") else "",
                    fontWeight = if (connected) FontWeight.Bold else FontWeight.Normal)
            }
            if (open == id) {
                ServiceCard(x, onDone = { msg -> status = msg; load() })
            }
        }
    }
    if (status.isNotBlank()) Text(status, style = MaterialTheme.typography.bodySmall)
}

@Composable
private fun ServiceCard(x: JSONObject, onDone: (String) -> Unit) {
    val s = App.instance.settings
    val scope = rememberCoroutineScope()
    val fields = x.optJSONArray("fields") ?: JSONArray()
    val values = remember(x.optString("id")) {
        mutableStateMapOf<String, String>().apply {
            for (i in 0 until fields.length()) {
                val f = fields.getJSONObject(i)
                put(f.optString("name"), f.optString("value"))
            }
        }
    }
    var busy by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth().padding(start = 12.dp, bottom = 8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(tr(x.optString("about")), style = MaterialTheme.typography.bodySmall)
        for (i in 0 until fields.length()) {
            val f = fields.getJSONObject(i)
            val name = f.optString("name")
            val options = f.optJSONArray("options")
            if (options != null) {
                Text(tr(f.optString("label")), style = MaterialTheme.typography.bodySmall)
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    for (j in 0 until options.length()) {
                        val o = options.getString(j)
                        if (values[name] == o) {
                            OutlinedButton(onClick = {}) { Text("✓ $o") }
                        } else {
                            TextButton(onClick = { values[name] = o }) { Text(o) }
                        }
                    }
                }
            } else {
                val secret = f.optBoolean("secret")
                OutlinedTextField(
                    value = values[name].orEmpty(),
                    onValueChange = { values[name] = it },
                    label = { Text(tr(f.optString("label"))) },
                    placeholder = { Text(if (secret && f.optBoolean("saved")) tr("saved") else f.optString("placeholder")) },
                    singleLine = true,
                    visualTransformation = if (secret) PasswordVisualTransformation()
                    else androidx.compose.ui.text.input.VisualTransformation.None,
                    modifier = Modifier.fillMaxWidth())
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(enabled = !busy, onClick = {
                busy = true
                scope.launch {
                    val body = JSONObject()
                    for ((k, v) in values) body.put(k, v)
                    val msg = try {
                        withContext(Dispatchers.IO) { HubApi.integrationSave(s.serverUrl, s.apiKey, x.optString("id"), body) }
                        tr("Saved.")
                    } catch (e: Exception) {
                        App.instance.engine.friendlyError(e)
                    }
                    busy = false
                    onDone(msg)
                }
            }) { Text(tr("Test and save")) }
            if (x.optBoolean("configured")) {
                TextButton(onClick = {
                    scope.launch {
                        try {
                            withContext(Dispatchers.IO) {
                                HubApi.integrationSave(s.serverUrl, s.apiKey, x.optString("id"), JSONObject().put("forget", true))
                            }
                        } catch (e: Exception) {   // already gone: nothing to do
                        }
                        onDone("")
                    }
                }) { Text(tr("Forget")) }
            }
        }
    }
}
