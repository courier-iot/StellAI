package com.stellai.app

import android.app.Activity
import android.content.ClipData
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.util.Base64
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

/** Where bug reports go (0.44): the phone's own email app sends them; StellAI never sends anything itself. */
const val SUPPORT_EMAIL = "stellai.blank036@passfwd.com"

/** Settings → Language: the app's menus and the language Stella answers this phone in. */
@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
fun LanguageSettings() {
    val app = App.instance
    val s = app.settings
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var choice by remember { mutableStateOf(s.language) }
    Text(tr("Language of the menus and of Stella's replies"), style = MaterialTheme.typography.bodySmall)
    androidx.compose.foundation.layout.FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        FilterChip(selected = choice.isBlank(), onClick = { choice = "" }, label = { Text(tr("Follow the phone")) })
        I18n.SUPPORTED.forEach { (code, name) ->
            FilterChip(selected = choice == code, onClick = { choice = code }, label = { Text(name) })
        }
    }
    Button(enabled = choice != s.language, onClick = {
        s.language = choice
        I18n.init(context, choice)
        val code = I18n.lang
        if (s.serverUrl.isNotBlank() && s.apiKey.isNotBlank()) {
            scope.launch(Dispatchers.IO) { runCatching { HubApi.setServerLanguage(s.serverUrl, s.apiKey, code) } }
        }
        (context as? Activity)?.recreate()
    }) { Text(tr("Save")) }
}

/** Settings → Help and legal: report a bug, the privacy note, the terms and the third-party licences. */
@Composable
fun HelpSettings() {
    var legal by remember { mutableStateOf("") }
    var reporting by remember { mutableStateOf(false) }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Button(onClick = { reporting = true }) { Text(tr("Report a bug")) }
    }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedButton(onClick = { legal = "PRIVACY.md" }) { Text(tr("Privacy")) }
        OutlinedButton(onClick = { legal = "TERMS.md" }) { Text(tr("Terms")) }
    }
    OutlinedButton(onClick = { legal = "THIRD_PARTY_NOTICES.md" }) { Text(tr("Third-party licences")) }
    if (reporting) BugReportDialog { reporting = false }
    if (legal.isNotBlank()) LegalDialog(legal) { legal = "" }
}

@Composable
private fun LegalDialog(file: String, onClose: () -> Unit) {
    val context = LocalContext.current
    val text = remember(file) {
        runCatching { context.assets.open("legal/$file").bufferedReader().use { it.readText() } }
            .getOrDefault("($file isn't in this build of the app; it's also at /legal on your StellAI server.)")
    }
    AlertDialog(
        onDismissRequest = onClose,
        confirmButton = { TextButton(onClick = onClose) { Text(tr("Close")) } },
        text = {
            Column(Modifier.heightIn(max = 520.dp).verticalScroll(rememberScrollState())) {
                MarkdownContent(text, MaterialTheme.colorScheme.onSurface)
            }
        },
    )
}

@Composable
private fun BugReportDialog(onClose: () -> Unit) {
    val app = App.instance
    val s = app.settings
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var text by remember { mutableStateOf("") }
    var diagnostics by remember { mutableStateOf(true) }
    var status by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    val shots = remember { mutableStateListOf<Uri>() }
    // the system photo picker (no Google services; older phones get the file picker)
    val pick = rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia(6)) { uris ->
        uris.forEach { if (shots.size < 6 && it !in shots) shots.add(it) }
    }
    AlertDialog(
        onDismissRequest = { if (!busy) onClose() },
        title = { Text(tr("Report a bug")) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(value = text, onValueChange = { text = it }, label = { Text(tr("What happened?")) },
                    placeholder = { Text(tr("What did you do, what did you expect, and what happened instead?")) },
                    minLines = 4, modifier = Modifier.fillMaxWidth())
                OutlinedButton(onClick = {
                    pick.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
                }) { Text(tr("Add screenshots") + if (shots.isEmpty()) "" else " (${shots.size})") }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Checkbox(checked = diagnostics, onCheckedChange = { diagnostics = it })
                    Text(tr("Include diagnostics (health check and recent log, keys removed)"),
                        style = MaterialTheme.typography.bodySmall)
                }
                Text(tr("Nothing is sent until you press Send in your email app."), style = MaterialTheme.typography.bodySmall)
                if (status.isNotBlank()) Text(status, color = MaterialTheme.colorScheme.error,
                    style = MaterialTheme.typography.bodySmall)
            }
        },
        confirmButton = {
            Button(enabled = !busy && (text.isNotBlank() || shots.isNotEmpty()), onClick = {
                busy = true
                scope.launch {
                    try {
                        val report = withContext(Dispatchers.IO) {
                            BugReports.make(context, text, shots.toList(), diagnostics, s.serverUrl, s.apiKey)
                        }
                        BugReports.openEmail(context, report)
                        onClose()
                    } catch (e: Exception) {
                        status = app.engine.friendlyError(e)
                    } finally {
                        busy = false
                    }
                }
            }) { Text(tr("Send by email")) }
        },
        dismissButton = { TextButton(enabled = !busy, onClick = onClose) { Text(tr("Cancel")) } },
    )
}

object BugReports {
    data class Report(val zip: File, val subject: String, val body: String, val to: String)

    fun phoneInfo(context: Context): String =
        "StellAI app ${BuildConfigVersion.name(context)} on ${Build.MANUFACTURER} ${Build.MODEL}, Android ${Build.VERSION.RELEASE}"

    /** The server makes the report (with its health check and log, keys removed); without it, the phone does. */
    fun make(context: Context, description: String, shots: List<Uri>, diagnostics: Boolean,
             serverUrl: String, apiKey: String): Report {
        val images = shots.mapIndexedNotNull { i, uri ->
            runCatching { context.contentResolver.openInputStream(uri)?.use { it.readBytes() } }.getOrNull()
                ?.takeIf { it.size < 8_000_000 }?.let { "screenshot-${i + 1}.jpg" to it }
        }
        val dir = File(context.cacheDir, "reports").apply { mkdirs() }
        dir.listFiles()?.forEach { if (System.currentTimeMillis() - it.lastModified() > 86_400_000) it.delete() }
        val stamp = SimpleDateFormat("yyyyMMdd-HHmmss", Locale.ROOT).format(Date())
        val file = File(dir, "stellai-report-$stamp.zip")
        if (serverUrl.isNotBlank() && apiKey.isNotBlank()) {
            try {
                val body = JSONObject().put("description", description).put("diagnostics", diagnostics)
                    .put("device", phoneInfo(context)).put("version", BuildConfigVersion.name(context))
                    .put("shots", JSONArray().apply {
                        images.forEach { (n, b) -> put(JSONObject().put("name", n).put("data", Base64.encodeToString(b, Base64.NO_WRAP))) }
                    })
                val r = HubApi.bugReport(serverUrl, apiKey, body)
                file.writeBytes(Base64.decode(r.getString("zip"), Base64.DEFAULT))
                return Report(file, r.optString("subject"), r.optString("body"), r.optString("email", SUPPORT_EMAIL))
            } catch (e: Exception) {
                // the server can't be reached: the report is made here, without its diagnostics
            }
        }
        val head = "StellAI bug report, ${SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.ROOT).format(Date())}\n" +
            "Device: ${phoneInfo(context)}\nLanguage: ${I18n.lang}\n(made on the phone: the server couldn't be reached)\n"
        file.writeBytes(localZip(head + "\n" + description + "\n", images))
        val first = description.lineSequence().firstOrNull().orEmpty().take(70).ifBlank { "screenshots" }
        return Report(file, "StellAI bug: $first", head + "\n" + description.take(1500), SUPPORT_EMAIL)
    }

    fun localZip(description: String, images: List<Pair<String, ByteArray>>): ByteArray {
        val out = ByteArrayOutputStream()
        ZipOutputStream(out).use { z ->
            z.putNextEntry(ZipEntry("description.txt")); z.write(description.toByteArray()); z.closeEntry()
            images.forEach { (name, bytes) -> z.putNextEntry(ZipEntry("screenshots/$name")); z.write(bytes); z.closeEntry() }
        }
        return out.toByteArray()
    }

    /** The phone's email app, addressed and filled in, with the report attached. */
    fun openEmail(context: Context, r: Report) {
        val uri = FileProvider.getUriForFile(context, context.packageName + ".files", r.zip)
        val send = Intent(Intent.ACTION_SEND).apply {
            type = "application/zip"
            putExtra(Intent.EXTRA_EMAIL, arrayOf(r.to))
            putExtra(Intent.EXTRA_SUBJECT, r.subject)
            putExtra(Intent.EXTRA_TEXT, r.body)
            putExtra(Intent.EXTRA_STREAM, uri)
            clipData = ClipData.newRawUri("stellai-report.zip", uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        context.startActivity(Intent.createChooser(send, tr("Send by email")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }
}
