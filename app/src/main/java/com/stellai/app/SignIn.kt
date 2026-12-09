package com.stellai.app

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Settings → Connection (0.49): sign in with a user name and password instead of typing the API key. The server
 * gives this phone a key of its own, tied to that person; signing out turns it off on the server too.
 */
@Composable
fun SignInBox(serverUrl: String, onKey: (String) -> Unit) {
    val s = App.instance.settings
    val scope = rememberCoroutineScope()
    var who by remember { mutableStateOf(s.signedInAs) }
    var user by remember { mutableStateOf("") }
    var pass by remember { mutableStateOf("") }
    var open by remember { mutableStateOf(false) }
    var msg by remember { mutableStateOf("") }
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        if (who.isNotBlank()) {
            Text(tr("Signed in as") + " " + who, style = MaterialTheme.typography.bodyMedium)
            OutlinedButton(onClick = {
                scope.launch {
                    try {
                        withContext(Dispatchers.IO) { HubApi.logout(s.serverUrl, s.apiKey) }
                    } catch (e: Exception) {
                        // already signed out on the server: forget it here anyway
                    }
                    s.signedInAs = ""
                    who = ""
                    onKey("")
                }
            }) { Text(tr("Sign out here")) }
        } else if (!open) {
            TextButton(onClick = { open = true }) { Text(tr("Sign in with a user name and password instead")) }
        } else {
            OutlinedTextField(value = user, onValueChange = { user = it.trim() }, label = { Text(tr("User name")) },
                singleLine = true, modifier = Modifier.fillMaxWidth())
            OutlinedTextField(value = pass, onValueChange = { pass = it }, label = { Text(tr("Password")) },
                singleLine = true, visualTransformation = PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password), modifier = Modifier.fillMaxWidth())
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = {
                    msg = tr("Signing in…")
                    scope.launch {
                        msg = try {
                            val r = withContext(Dispatchers.IO) {
                                HubApi.login(AppSettings.normalizeUrl(serverUrl), user, pass,
                                    "Phone · " + android.os.Build.MODEL)
                            }
                            val p = r.getJSONObject("person")
                            s.signedInAs = p.optString("name")
                            who = s.signedInAs
                            pass = ""
                            open = false
                            onKey(r.getString("key"))
                            ""
                        } catch (e: Exception) {
                            App.instance.engine.friendlyError(e)
                        }
                    }
                }) { Text(tr("Sign in")) }
                TextButton(onClick = { open = false; msg = "" }) { Text(tr("Cancel")) }
            }
        }
        if (msg.isNotBlank()) Text(msg, style = MaterialTheme.typography.bodySmall)
    }
}
