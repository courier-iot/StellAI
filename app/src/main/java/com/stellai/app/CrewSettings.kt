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
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject

/**
 * Settings → Crew (0.55): Stella's crew jobs, with a box to start one and the answers she may need from you
 * (start a planned job, accept a check that keeps failing or send it back once more, cancel). Where the crew runs and
 * where it may publish are set in the web chat (Settings → Crew).
 */
@Composable
fun CrewSettings() {
    val s = App.instance.settings
    val scope = rememberCoroutineScope()
    var data by remember { mutableStateOf<JSONObject?>(null) }
    var goal by remember { mutableStateOf("") }
    var status by remember { mutableStateOf("") }
    fun load() {
        scope.launch {
            try {
                data = withContext(Dispatchers.IO) { HubApi.crew(s.serverUrl, s.apiKey) }
            } catch (e: Exception) {
                status = App.instance.engine.friendlyError(e)
            }
        }
    }
    fun act(id: String, what: String) {
        scope.launch {
            try {
                withContext(Dispatchers.IO) { HubApi.crewAction(s.serverUrl, s.apiKey, id, what) }
                load()
            } catch (e: Exception) {
                status = App.instance.engine.friendlyError(e)
            }
        }
    }
    LaunchedEffect(Unit) {
        while (true) {
            load()
            delay(5000)
        }
    }
    Text(tr("For jobs bigger than one answer, Stella plans the steps and hands them to simpler models that check each other's work. Anything she publishes asks you first."),
        style = MaterialTheme.typography.bodySmall)
    val engine = data?.optJSONObject("engine")
    if (engine != null) {
        Text(engine.optString("note") + "  ·  " + engine.optInt("parallel") + " " + tr("at a time"),
            style = MaterialTheme.typography.bodySmall)
    }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedTextField(value = goal, onValueChange = { goal = it }, label = { Text(tr("The whole job, in plain words")) },
            modifier = Modifier.weight(1f))
    }
    OutlinedButton(onClick = {
        val g = goal.trim()
        if (g.isNotEmpty()) scope.launch {
            try {
                withContext(Dispatchers.IO) { HubApi.crewStart(s.serverUrl, s.apiKey, g) }
                goal = ""
                load()
            } catch (e: Exception) {
                status = App.instance.engine.friendlyError(e)
            }
        }
    }) { Text(tr("Start")) }
    val jobs = data?.optJSONArray("jobs")
    if (jobs != null) {
        if (jobs.length() == 0) Text(tr("No crew jobs yet."), style = MaterialTheme.typography.bodySmall)
        for (i in 0 until jobs.length()) {
            val j = jobs.getJSONObject(i)
            val id = j.optString("id")
            val state = j.optString("state")
            Column(Modifier.fillMaxWidth().padding(vertical = 6.dp)) {
                Text(j.optString("goal"), fontWeight = FontWeight.Bold, style = MaterialTheme.typography.bodyMedium)
                val steps = j.optJSONArray("steps")
                val line = StringBuilder(tr(crewStateLabel(state)))
                if (steps != null) {
                    for (k in 0 until steps.length()) {
                        val x = steps.getJSONObject(k)
                        line.append("  ·  ").append(x.optString("id")).append(' ').append(tr(x.optString("role")))
                            .append(": ").append(tr(crewStateLabel(x.optString("state"))))
                    }
                }
                Text(line.toString(), style = MaterialTheme.typography.bodySmall)
                val report = j.optString("report")
                if (report.isNotBlank()) Text(report, style = MaterialTheme.typography.bodySmall)
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    if (state == "proposed") OutlinedButton(onClick = { act(id, "approve") }) { Text(tr("Start it")) }
                    if (state == "needs_you") {
                        OutlinedButton(onClick = { act(id, "accept") }) { Text(tr("Accept as it is")) }
                        OutlinedButton(onClick = { act(id, "send_back") }) { Text(tr("One more round")) }
                    }
                    if (state in listOf("running", "proposed", "needs_you", "planned")) {
                        OutlinedButton(onClick = { act(id, "cancel") }) { Text(tr("Cancel")) }
                    }
                }
            }
        }
    }
    if (status.isNotBlank()) Text(status, style = MaterialTheme.typography.bodySmall)
}

private fun crewStateLabel(state: String): String = when (state) {
    "running" -> "working"
    "needs_you" -> "needs you"
    "asking" -> "asking you"
    "proposed" -> "waiting for your OK"
    else -> state
}
