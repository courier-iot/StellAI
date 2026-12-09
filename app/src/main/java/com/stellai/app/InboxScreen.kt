package com.stellai.app

import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.text.DateFormat
import java.util.Date

/** One line of the server's activity timeline. */
private data class TimelineItem(val id: String, val ts: Long, val title: String, val why: String, val detail: String,
                                val canUndo: Boolean, val undone: Boolean, val convId: String)

/**
 * Inbox & activity: approvals waiting for your OK, background tasks, and what Stella did and why (with Undo where
 * it can be taken back; phone actions keep their own Undo button in the chat). Also Report a problem and going
 * back to the previous server version.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun InboxScreen(onDone: () -> Unit, onOpenChat: (String) -> Unit) {
    val app = App.instance
    val inbox = app.inbox
    val scope = rememberCoroutineScope()
    var timeline by remember { mutableStateOf<List<TimelineItem>>(emptyList()) }
    var message by remember { mutableStateOf("") }
    var reportOpen by remember { mutableStateOf(false) }
    var rollback by remember { mutableStateOf<JSONObject?>(null) }
    var confirmRollback by remember { mutableStateOf(false) }
    val fmt = remember { DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT) }

    suspend fun loadTimeline() {
        try {
            val arr = withContext(Dispatchers.IO) { HubApi.timeline(app.settings.serverUrl, app.settings.apiKey) }
            timeline = (0 until arr.length()).mapNotNull { arr.optJSONObject(it) }.map {
                TimelineItem(it.optString("id"), it.optLong("ts"), it.optString("title"), it.optString("why"),
                    it.optString("detail"), it.optBoolean("can_undo"), it.optBoolean("undone"), it.optString("conv_id"))
            }
        } catch (e: Exception) {
            message = "Timeline: ${app.engine.friendlyError(e)}"
        }
    }

    LaunchedEffect(Unit) {
        inbox.refresh()
        loadTimeline()
        rollback = try {
            withContext(Dispatchers.IO) { HubApi.rollbackInfo(app.settings.serverUrl, app.settings.apiKey) }
        } catch (_: Exception) {
            null
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(tr("Inbox & activity")) },
                navigationIcon = { IconButton(onClick = onDone) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back") } },
                actions = {
                    IconButton(onClick = { scope.launch { inbox.refresh(); loadTimeline() } }) {
                        Icon(Icons.Filled.Refresh, contentDescription = "Refresh", tint = Space.Accent)
                    }
                },
            )
        },
    ) { padding ->
        LazyColumn(
            Modifier.fillMaxSize().padding(padding),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            val status = message.ifBlank { inbox.status }
            if (status.isNotBlank()) item { Text(status, color = Space.Red, style = MaterialTheme.typography.bodySmall) }
            if (app.failover.usingBackup.isNotBlank()) item {
                Text("Using the backup server ${app.failover.usingBackup} while your main one is away or busy.",
                    color = Space.Gold, style = MaterialTheme.typography.bodySmall)
            }

            item { SectionLabel("Waiting for your OK") }
            if (inbox.pending.isEmpty()) item { Text(tr("Nothing waiting."), color = Space.Muted) }
            items(inbox.pending, key = { "a-" + it.id }) { a ->
                Column(Modifier.fillMaxWidth().border(1.dp, if (a.highRisk) Space.Gold else Space.Line, RoundedCornerShape(12.dp)).padding(12.dp)) {
                    Text(a.title, color = Space.Text)
                    Text(fmt.format(Date(a.createdAt)) + " · " + a.kind, color = Space.Muted, style = MaterialTheme.typography.bodySmall)
                    if (a.detail.isNotBlank()) Text(a.detail.take(1200), fontFamily = FontFamily.Monospace, fontSize = 12.sp,
                        color = Space.Text, modifier = Modifier.padding(top = 6.dp))
                    Row(Modifier.fillMaxWidth().padding(top = 8.dp), horizontalArrangement = Arrangement.End) {
                        TextButton(onClick = { scope.launch { inbox.decide(a, false); loadTimeline() } }) { Text(tr("Decline"), color = Space.Red) }
                        Button(onClick = { scope.launch { inbox.decide(a, true); loadTimeline() } }) { Text(tr("Approve")) }
                    }
                }
            }

            if (inbox.tasks.isNotEmpty()) {
                item { SectionLabel("Running in the background") }
                items(inbox.tasks, key = { "t-" + it.id }) { t ->
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(t.title)
                            Text(t.status + (t.progress?.let { " · ${(it * 100).toInt()}%" } ?: ""), color = Space.Muted,
                                style = MaterialTheme.typography.bodySmall)
                        }
                        TextButton(onClick = { scope.launch { inbox.cancelTask(t) } }) { Text(tr("Cancel")) }
                    }
                }
            }

            item { SectionLabel("What ${app.settings.assistantName.ifBlank { "Stella" }} did") }
            if (timeline.isEmpty()) item { Text(tr("Nothing yet."), color = Space.Muted) }
            items(timeline, key = { "l-" + it.id }) { x ->
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(x.title, style = MaterialTheme.typography.bodyMedium)
                        Text(fmt.format(Date(x.ts)) + (if (x.why.isNotBlank()) " · " + x.why else ""), color = Space.Muted,
                            style = MaterialTheme.typography.bodySmall)
                    }
                    if (x.canUndo) TextButton(onClick = {
                        scope.launch {
                            try {
                                withContext(Dispatchers.IO) { HubApi.undoTimeline(app.settings.serverUrl, app.settings.apiKey, x.id) }
                                loadTimeline()
                                app.reminders.refresh()
                            } catch (e: Exception) {
                                message = app.engine.friendlyError(e)
                            }
                        }
                    }) { Text(tr("Undo")) }
                    else if (x.undone) Text(tr("undone"), color = Space.Muted, style = MaterialTheme.typography.bodySmall)
                    if (x.convId.isNotBlank()) TextButton(onClick = { onOpenChat(x.convId) }) { Text(tr("Chat")) }
                }
            }

            item { SectionLabel("Something wrong?") }
            item {
                Text(tr("Report a problem bundles the health check, recent log and last build error (keys removed) into a ") +
                    "Programmer chat where ${app.settings.assistantName.ifBlank { "Stella" }} looks for the cause.",
                    color = Space.Muted, style = MaterialTheme.typography.bodySmall)
            }
            item {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { reportOpen = true }) { Text(tr("Report a problem")) }
                    OutlinedButton(onClick = { confirmRollback = true }, enabled = rollback?.optBoolean("possible") == true) {
                        Text(tr("Previous version"))
                    }
                }
            }
            rollback?.optString("note")?.takeIf { it.isNotBlank() }?.let { note ->
                item { Text(note, color = Space.Muted, style = MaterialTheme.typography.bodySmall) }
            }
        }
    }

    if (reportOpen) {
        var note by remember { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { reportOpen = false },
            containerColor = Space.Panel,
            title = { Text(tr("Report a problem")) },
            text = { OutlinedTextField(note, { note = it }, label = { Text(tr("What went wrong? (optional)")) }) },
            confirmButton = {
                TextButton(onClick = {
                    reportOpen = false
                    scope.launch {
                        try {
                            val r = withContext(Dispatchers.IO) {
                                HubApi.reportProblem(app.settings.serverUrl, app.settings.apiKey, note, app.settings.assistantName)
                            }
                            app.sync.syncNow()
                            onOpenChat(r.optString("conversation_id"))
                        } catch (e: Exception) {
                            message = app.engine.friendlyError(e)
                        }
                    }
                }) { Text(tr("Send")) }
            },
            dismissButton = { TextButton(onClick = { reportOpen = false }) { Text(tr("Cancel")) } },
        )
    }
    if (confirmRollback) {
        AlertDialog(
            onDismissRequest = { confirmRollback = false },
            containerColor = Space.Panel,
            title = { Text(tr("Go back to the previous version?")) },
            text = { Text(rollback?.optString("note").orEmpty().ifBlank { "The server goes back to the version it ran before its last update." }) },
            confirmButton = {
                TextButton(onClick = {
                    confirmRollback = false
                    scope.launch {
                        message = try {
                            withContext(Dispatchers.IO) { HubApi.rollback(app.settings.serverUrl, app.settings.apiKey) }
                                .optString("note", "Going back…")
                        } catch (e: Exception) {
                            app.engine.friendlyError(e)
                        }
                    }
                }) { Text(tr("Go back")) }
            },
            dismissButton = { TextButton(onClick = { confirmRollback = false }) { Text(tr("Cancel")) } },
        )
    }
}

@Composable
private fun SectionLabel(text: String) {
    Text(text.uppercase(), style = HudLabel.copy(fontSize = 12.sp, letterSpacing = 2.sp), color = Space.Accent,
        modifier = Modifier.padding(top = 8.dp))
}
