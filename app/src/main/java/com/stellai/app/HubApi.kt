package com.stellai.app

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.net.URI
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.TimeUnit

/** Calls to the laptop hub (laptop_hub.py): speech-to-text and chat sync. Blocking: use off the main thread. */
object HubApi {
    const val PORT = 8092

    private val http = OkHttpClient.Builder()
        .connectTimeout(5, TimeUnit.SECONDS)
        .readTimeout(90, TimeUnit.SECONDS)
        .build()

    /** Same host as the AI server, on the hub's port. */
    fun url(serverUrl: String): String {
        val uri = URI(serverUrl.trim())
        val scheme = uri.scheme ?: "http"
        val host = uri.host ?: throw IOException("Bad server address")
        val hostPart = if (host.contains(':')) "[$host]" else host
        // HTTPS over Tailscale (0.43): https://<computer>.<tailnet>.ts.net is the server itself (port 443, or the
        // one given); plain addresses keep the server's own port 8092
        if (scheme == "https") return if (uri.port > 0) "https://$hostPart:${uri.port}" else "https://$hostPart"
        return "$scheme://$hostPart:$PORT"
    }

    /** Sends 16 kHz mono 16-bit audio to Whisper on the laptop; returns the text. */
    fun transcribe(serverUrl: String, apiKey: String, pcm: ShortArray, sampleRate: Int = 16000): String {
        val bytes = ByteBuffer.allocate(pcm.size * 2).order(ByteOrder.LITTLE_ENDIAN)
            .also { it.asShortBuffer().put(pcm) }
            .array()
        val request = Request.Builder()
            .url("${url(serverUrl)}/transcribe")
            .header("Authorization", "Bearer ${apiKey.trim()}")
            .header("X-Sample-Rate", sampleRate.toString())
            .post(bytes.toRequestBody("application/octet-stream".toMediaType()))
            .build()
        val out = JSONObject(execute(request))
        VoiceId.heard(out.optJSONObject("speaker"))     // voice ID (0.42): who said it, when the server knows
        return out.optString("text").trim()
    }

    fun sync(serverUrl: String, apiKey: String, body: JSONObject): JSONObject {
        val request = Request.Builder()
            .url("${url(serverUrl)}/sync")
            .header("Authorization", "Bearer ${apiKey.trim()}")
            .post(body.toString().toRequestBody("application/json".toMediaType()))
            .build()
        return JSONObject(execute(request))
    }

    /** Tools that run on the server, in OpenAI tool format, plus the names that need the user's approval. */
    fun tools(serverUrl: String, apiKey: String): JSONObject {
        val request = Request.Builder()
            .url("${url(serverUrl)}/tools")
            .header("Authorization", "Bearer ${apiKey.trim()}")
            .get()
            .build()
        return JSONObject(execute(request))
    }

    /** Runs one server tool. Returns {"result": {...}, "summary": "..."}. */
    fun callTool(serverUrl: String, apiKey: String, name: String, argsJson: String): JSONObject {
        val request = Request.Builder()
            .url("${url(serverUrl)}/tools/${java.net.URLEncoder.encode(name, "UTF-8")}")
            .header("Authorization", "Bearer ${apiKey.trim()}")
            .post(argsJson.ifBlank { "{}" }.toRequestBody("application/json".toMediaType()))
            .build()
        // Blender steps render, measure and have the vision add-on look at the result: minutes, not seconds.
        val slow = name.startsWith("blender_") || name.startsWith("cad_") || name.startsWith("pcb_")
        return JSONObject(execute(request, if (slow) modeling else http))
    }

    // 35 minutes: a photo-to-3D job can take up to 25, plus importing, rendering and checking it.
    private val modeling by lazy { http.newBuilder().readTimeout(35, TimeUnit.MINUTES).build() }

    /** PNG bytes of a rendered diagram. */
    fun diagram(serverUrl: String, apiKey: String, id: String): ByteArray {
        val request = Request.Builder()
            .url("${url(serverUrl)}/diagrams/$id.png")
            .header("Authorization", "Bearer ${apiKey.trim()}")
            .get()
            .build()
        http.newCall(request).execute().use { response ->
            if (!response.isSuccessful) throw IOException("HTTP ${response.code}")
            return response.body?.bytes() ?: throw IOException("Empty image")
        }
    }

    // ---- Long-term memory -----------------------------------------------------------------
    private fun authed(serverUrl: String, apiKey: String, path: String) = Request.Builder()
        .url("${url(serverUrl)}$path")
        .header("Authorization", "Bearer ${apiKey.trim()}")

    // ---- Replies run on the server ------------------------------------------------------------------------------
    /** Long-lived: a reply streams for as long as Stella writes, runs tools or waits for a phone action. */
    private val replyHttp = OkHttpClient.Builder()
        .connectTimeout(5, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.MINUTES)
        .build()

    /**
     * Runs one reply on the server (POST /chats/<id>/reply): calls [onEvent] for each event it streams back
     * (status, delta, message, client_tool, approval, done …), on this thread. [onCall] gets the request so Stop
     * can cancel it.
     */
    fun streamReply(serverUrl: String, apiKey: String, convId: String, body: JSONObject,
                    onCall: (okhttp3.Call) -> Unit, onEvent: (JSONObject) -> Unit) {
        val request = authed(serverUrl, apiKey, "/chats/$convId/reply")
            .post(body.toString().toRequestBody(JSON)).build()
        val call = replyHttp.newCall(request)
        onCall(call)
        call.execute().use { response ->
            if (!response.isSuccessful) throw IOException("HTTP ${response.code}: ${response.body?.string().orEmpty().take(300)}")
            val source = response.body?.source() ?: throw IOException("The server sent nothing")
            while (true) {
                val line = source.readUtf8Line() ?: break
                if (line.isBlank()) continue
                val event = try {
                    JSONObject(line)
                } catch (_: Exception) {
                    continue
                }
                onEvent(event)
            }
        }
    }

    /** The app's answer to a reply's question (a phone action's result, or the user's OK). */
    fun replyAnswer(serverUrl: String, apiKey: String, runId: String, callId: String, answer: JSONObject): JSONObject =
        postJson(serverUrl, apiKey, "/replies/$runId/answer", JSONObject().put("call_id", callId).put("answer", answer))

    fun replyStop(serverUrl: String, apiKey: String, runId: String): JSONObject =
        postJson(serverUrl, apiKey, "/replies/$runId/stop", JSONObject())

    /** A chat's pinned notes: {"notes": [{id, text, source}]}. */
    fun chatNotes(serverUrl: String, apiKey: String, convId: String): JSONObject =
        getJson(serverUrl, apiKey, "/chats/$convId/notes")

    fun addChatNote(serverUrl: String, apiKey: String, convId: String, text: String): JSONObject =
        postJson(serverUrl, apiKey, "/chats/$convId/notes", JSONObject().put("text", text))

    fun deleteChatNote(serverUrl: String, apiKey: String, convId: String, id: String): JSONObject =
        JSONObject(execute(authed(serverUrl, apiKey, "/chats/$convId/notes/$id").delete().build()))

    /** Documents beside a chat: {"docs": [{id, title, kind, language, version, chars, updated_at}]}. */
    fun chatDocs(serverUrl: String, apiKey: String, convId: String): JSONObject =
        getJson(serverUrl, apiKey, "/chats/$convId/docs")

    /** One document: {id, title, kind, language, version, text, versions: [{version, by, note, at}]}. */
    fun doc(serverUrl: String, apiKey: String, id: String): JSONObject = getJson(serverUrl, apiKey, "/docs/$id")

    /** Saves the user's edit; fails with "changed meanwhile" if Stella changed it after baseVersion. */
    fun saveDoc(serverUrl: String, apiKey: String, id: String, text: String, baseVersion: Int): JSONObject =
        postJson(serverUrl, apiKey, "/docs/$id", JSONObject().put("text", text).put("base_version", baseVersion))

    fun revertDoc(serverUrl: String, apiKey: String, id: String, version: Int): JSONObject =
        postJson(serverUrl, apiKey, "/docs/$id", JSONObject().put("revert", version))

    fun createDoc(serverUrl: String, apiKey: String, convId: String, title: String, language: String): JSONObject =
        postJson(serverUrl, apiKey, "/chats/$convId/docs", JSONObject().put("title", title).put("text", "").put("language", language))

    /** Memories the server suggests from quiet chats, waiting to be kept or dropped: {"mode", "suggestions"}. */
    fun memorySuggestions(serverUrl: String, apiKey: String): JSONObject = getJson(serverUrl, apiKey, "/memories/suggestions")

    fun resolveSuggestion(serverUrl: String, apiKey: String, id: String, accept: Boolean): JSONObject =
        postJson(serverUrl, apiKey, "/memories/suggestions/$id", JSONObject().put("accept", accept))

    /** "review" (suggestions to keep or drop), "auto" (saved straight away) or "off". */
    fun setMemoryMode(serverUrl: String, apiKey: String, mode: String): JSONObject =
        postJson(serverUrl, apiKey, "/memories/settings", JSONObject().put("mode", mode))

    /** A new chat that starts from this one's summary and pinned notes: {"conversation_id", "title"}. */
    fun continueChat(serverUrl: String, apiKey: String, convId: String): JSONObject =
        JSONObject(execute(authed(serverUrl, apiKey, "/chats/$convId/continue").post("{}".toRequestBody(JSON)).build(), slow))

    fun memories(serverUrl: String, apiKey: String): JSONArray =
        JSONObject(execute(authed(serverUrl, apiKey, "/memories").get().build())).optJSONArray("memories") ?: JSONArray()

    fun addMemory(serverUrl: String, apiKey: String, text: String) {
        val body = JSONObject().put("text", text).toString().toRequestBody("application/json".toMediaType())
        execute(authed(serverUrl, apiKey, "/memories").post(body).build())
    }

    fun deleteMemory(serverUrl: String, apiKey: String, id: String) {
        execute(authed(serverUrl, apiKey, "/memories/$id").delete().build())
    }

    /** Asks the server to pick out facts worth remembering from recent messages. */
    fun learn(serverUrl: String, apiKey: String, messages: JSONArray): JSONObject {
        val body = JSONObject().put("messages", messages).toString().toRequestBody("application/json".toMediaType())
        return JSONObject(execute(authed(serverUrl, apiKey, "/memories/learn").post(body).build()))
    }

    // ---- Projects and context ---------------------------------------------------------------
    /** Longer timeouts: reading a big PDF or describing an image can take a while. */
    private val slow = http.newBuilder().readTimeout(5, TimeUnit.MINUTES).writeTimeout(2, TimeUnit.MINUTES).build()
    private val JSON = "application/json".toMediaType()

    fun projects(serverUrl: String, apiKey: String): JSONArray =
        JSONObject(execute(authed(serverUrl, apiKey, "/projects").get().build())).optJSONArray("projects") ?: JSONArray()

    /** Creates (no id) or updates a project. Returns the saved project. */
    fun saveProject(serverUrl: String, apiKey: String, project: JSONObject): JSONObject =
        JSONObject(execute(authed(serverUrl, apiKey, "/projects").post(project.toString().toRequestBody(JSON)).build()))

    fun deleteProject(serverUrl: String, apiKey: String, id: String) {
        execute(authed(serverUrl, apiKey, "/projects/$id").delete().build())
    }

    fun addProjectNote(serverUrl: String, apiKey: String, projectId: String, text: String) {
        val body = JSONObject().put("text", text).toString().toRequestBody(JSON)
        execute(authed(serverUrl, apiKey, "/projects/$projectId/notes").post(body).build())
    }

    fun deleteProjectNote(serverUrl: String, apiKey: String, projectId: String, noteId: String) {
        execute(authed(serverUrl, apiKey, "/projects/$projectId/notes/$noteId").delete().build())
    }

    fun uploadProjectFile(serverUrl: String, apiKey: String, projectId: String, name: String, bytes: ByteArray) {
        val q = java.net.URLEncoder.encode(name, "UTF-8")
        val request = authed(serverUrl, apiKey, "/projects/$projectId/files?name=$q")
            .put(bytes.toRequestBody("application/octet-stream".toMediaType())).build()
        execute(request, slow)
    }

    fun deleteProjectFile(serverUrl: String, apiKey: String, projectId: String, fileId: String) {
        execute(authed(serverUrl, apiKey, "/projects/$projectId/files/$fileId").delete().build())
    }

    /** The text Stella sees from a project file. */
    fun projectFileText(serverUrl: String, apiKey: String, projectId: String, fileId: String): String =
        execute(authed(serverUrl, apiKey, "/projects/$projectId/files/$fileId.txt").get().build())

    // ---- Reminders, lists, library, GitHub ------------------------------------------------
    private fun getJson(serverUrl: String, apiKey: String, path: String): JSONObject =
        JSONObject(execute(authed(serverUrl, apiKey, path).get().build()))

    private fun postJson(serverUrl: String, apiKey: String, path: String, body: JSONObject): JSONObject =
        JSONObject(execute(authed(serverUrl, apiKey, path).post(body.toString().toRequestBody(JSON)).build()))

    fun reminders(serverUrl: String, apiKey: String): JSONArray =
        getJson(serverUrl, apiKey, "/reminders").optJSONArray("reminders") ?: JSONArray()

    fun addReminder(serverUrl: String, apiKey: String, text: String, dueAt: Long, repeat: String) {
        postJson(serverUrl, apiKey, "/reminders", JSONObject().put("text", text).put("due_at", dueAt).put("repeat", repeat))
    }

    /** action: {"done": true} | {"snooze_minutes": 10} | {"cancel": true} */
    fun reminderAction(serverUrl: String, apiKey: String, id: String, action: JSONObject) {
        postJson(serverUrl, apiKey, "/reminders/$id", action)
    }

    fun lists(serverUrl: String, apiKey: String): JSONObject =
        getJson(serverUrl, apiKey, "/lists").optJSONObject("lists") ?: JSONObject()

    fun addToList(serverUrl: String, apiKey: String, list: String, item: String) {
        postJson(serverUrl, apiKey, "/lists/" + java.net.URLEncoder.encode(list, "UTF-8").replace("+", "%20"),
            JSONObject().put("items", JSONArray().put(item)))
    }

    fun setListItem(serverUrl: String, apiKey: String, id: String, done: Boolean) {
        postJson(serverUrl, apiKey, "/lists/items/$id", JSONObject().put("done", done))
    }

    fun deleteListItem(serverUrl: String, apiKey: String, id: String) {
        execute(authed(serverUrl, apiKey, "/lists/items/$id").delete().build())
    }

    fun clearList(serverUrl: String, apiKey: String, list: String) {
        postJson(serverUrl, apiKey, "/lists/" + java.net.URLEncoder.encode(list, "UTF-8").replace("+", "%20") + "/clear", JSONObject())
    }

    fun library(serverUrl: String, apiKey: String): JSONObject = getJson(serverUrl, apiKey, "/library")

    fun github(serverUrl: String, apiKey: String): JSONObject = getJson(serverUrl, apiKey, "/github")

    // ---- Server status, models, health check, backups, chat search --------------------------
    fun server(serverUrl: String, apiKey: String): JSONObject = getJson(serverUrl, apiKey, "/server")

    /** "Check for updates": {started, message}. The server restarts by itself if it finds a new version. */
    fun checkForUpdate(serverUrl: String, apiKey: String): JSONObject =
        postJson(serverUrl, apiKey, "/server/update", JSONObject())

    fun switchModel(serverUrl: String, apiKey: String, key: String): String =
        postJson(serverUrl, apiKey, "/server/model", JSONObject().put("key", key)).optString("message")

    fun downloadModel(serverUrl: String, apiKey: String, key: String): String =
        postJson(serverUrl, apiKey, "/server/download", JSONObject().put("key", key)).optString("message")

    fun doctor(serverUrl: String, apiKey: String): JSONObject =
        JSONObject(execute(authed(serverUrl, apiKey, "/doctor").get().build(), slow))

    fun backups(serverUrl: String, apiKey: String): JSONObject = getJson(serverUrl, apiKey, "/backups")

    fun backupNow(serverUrl: String, apiKey: String): JSONObject =
        JSONObject(execute(authed(serverUrl, apiKey, "/backups").post("{}".toRequestBody(JSON)).build(), slow))

    fun backupConfig(serverUrl: String, apiKey: String, copyTo: String, keep: Int): JSONObject =
        postJson(serverUrl, apiKey, "/backups/config", JSONObject().put("copy_to", copyTo).put("keep", keep))

    /** Earlier chats matching a question, by keywords and meaning. */
    fun searchChats(serverUrl: String, apiKey: String, query: String, exclude: String = ""): JSONArray {
        val q = java.net.URLEncoder.encode(query, "UTF-8")
        val ex = java.net.URLEncoder.encode(exclude, "UTF-8")
        return getJson(serverUrl, apiKey, "/search?q=$q&exclude=$ex").optJSONArray("results") ?: JSONArray()
    }

    /** Avatar screens show what Stella is doing on any device. */
    fun avatarEvent(serverUrl: String, apiKey: String, event: JSONObject) {
        postJson(serverUrl, apiKey, "/avatar/event", event)
    }

    /** Avatar settings; also tells whether the server is new enough to have an avatar screen at all. */
    fun avatarConfig(serverUrl: String, apiKey: String): JSONObject = getJson(serverUrl, apiKey, "/avatar/config")

    /** The avatar screen page on the server (key in the #fragment so it isn't logged). */
    fun avatarPageUrl(serverUrl: String, apiKey: String): String =
        url(serverUrl) + "/avatar?app=1&src=" + java.net.URLEncoder.encode("phone-" + android.os.Build.MODEL, "UTF-8") +
            "#key=" + java.net.URLEncoder.encode(apiKey.trim(), "UTF-8")

    fun saveGithub(serverUrl: String, apiKey: String, body: JSONObject): JSONObject = postJson(serverUrl, apiKey, "/github", body)

    /** Stella's instructions and the built-in modes: {instructions: {phone, web}, mode_note, summary_intro, voice_style, modes}. */
    fun prompts(serverUrl: String, apiKey: String): JSONObject = getJson(serverUrl, apiKey, "/prompts")

    /** Stella's personality in the user's own words (empty = the default): {"text", "default", "max"}. */
    fun personality(serverUrl: String, apiKey: String): JSONObject = getJson(serverUrl, apiKey, "/personality")

    fun savePersonality(serverUrl: String, apiKey: String, text: String): JSONObject =
        postJson(serverUrl, apiKey, "/personality", JSONObject().put("text", text))

    /** Example exchanges that show her tone, 0.57: [{"user", "stella"}] (the text is kept as it is). */
    fun savePersonalityExamples(serverUrl: String, apiKey: String, examples: JSONArray): JSONObject =
        postJson(serverUrl, apiKey, "/personality", JSONObject().put("examples", examples))

    /** Her training set as a file's text, 0.57. format: "starseed" (.txt), "chat" or "pairs" (.jsonl). */
    fun trainingExport(serverUrl: String, apiKey: String, format: String): String =
        execute(authed(serverUrl, apiKey, "/training/export?format=$format").get().build(), slow)

    /** Skills: Stella's how-to guides, built-in and the user's own ({name, description, source, triggers, body}). */
    fun skills(serverUrl: String, apiKey: String): JSONArray =
        getJson(serverUrl, apiKey, "/skills").optJSONArray("skills") ?: JSONArray()

    fun saveSkill(serverUrl: String, apiKey: String, skill: JSONObject): JSONArray =
        postJson(serverUrl, apiKey, "/skills", skill).optJSONArray("skills") ?: JSONArray()

    fun deleteSkill(serverUrl: String, apiKey: String, name: String): JSONArray =
        JSONObject(execute(authed(serverUrl, apiKey, "/skills/$name").delete().build())).optJSONArray("skills") ?: JSONArray()

    /** Thumbs up (1), down (-1) or none (0) on one of Stella's replies; a note says what was wrong. */
    fun rate(serverUrl: String, apiKey: String, messageId: String, rating: Int, note: String): JSONObject =
        postJson(serverUrl, apiKey, "/messages/${java.net.URLEncoder.encode(messageId, "UTF-8")}/rate",
            JSONObject().put("rating", rating).put("note", note))

    fun lessons(serverUrl: String, apiKey: String): JSONArray =
        getJson(serverUrl, apiKey, "/lessons").optJSONArray("lessons") ?: JSONArray()

    fun deleteLesson(serverUrl: String, apiKey: String, id: String): JSONArray =
        JSONObject(execute(authed(serverUrl, apiKey, "/lessons/$id").delete().build())).optJSONArray("lessons") ?: JSONArray()

    /** The bigger model: {enabled, lane, label, tok_s, available, running, free_ram_gb, finding, ...}. */
    fun deep(serverUrl: String, apiKey: String): JSONObject = getJson(serverUrl, apiKey, "/deep")

    fun saveDeep(serverUrl: String, apiKey: String, body: JSONObject): JSONObject = postJson(serverUrl, apiKey, "/deep", body)

    fun findDeep(serverUrl: String, apiKey: String): JSONObject = postJson(serverUrl, apiKey, "/deep/find", JSONObject())

    /** The test set: {cases, runs, running}. */
    fun evals(serverUrl: String, apiKey: String): JSONObject = getJson(serverUrl, apiKey, "/evals")

    fun runEvals(serverUrl: String, apiKey: String, lane: String): JSONObject =
        postJson(serverUrl, apiKey, "/evals/run", JSONObject().put("lane", lane))

    fun selfCheck(serverUrl: String, apiKey: String): JSONObject = getJson(serverUrl, apiKey, "/self-check")

    fun saveSelfCheck(serverUrl: String, apiKey: String, enabled: Boolean): JSONObject =
        postJson(serverUrl, apiKey, "/self-check", JSONObject().put("enabled", enabled))

    /** Background jobs: [{id, name, prompt, repeat, time, next_run, last_result, running, conv_id}]. */
    fun jobs(serverUrl: String, apiKey: String): JSONArray =
        getJson(serverUrl, apiKey, "/jobs").optJSONArray("jobs") ?: JSONArray()

    fun runJob(serverUrl: String, apiKey: String, id: String): JSONObject =
        postJson(serverUrl, apiKey, "/jobs/$id/run", JSONObject())

    fun deleteJob(serverUrl: String, apiKey: String, id: String): JSONArray =
        JSONObject(execute(authed(serverUrl, apiKey, "/jobs/$id").delete().build())).optJSONArray("jobs") ?: JSONArray()

    fun modes(serverUrl: String, apiKey: String): JSONArray =
        JSONObject(execute(authed(serverUrl, apiKey, "/modes").get().build())).optJSONArray("modes") ?: JSONArray()

    fun saveMode(serverUrl: String, apiKey: String, mode: JSONObject) {
        execute(authed(serverUrl, apiKey, "/modes").post(mode.toString().toRequestBody(JSON)).build())
    }

    fun deleteMode(serverUrl: String, apiKey: String, id: String) {
        execute(authed(serverUrl, apiKey, "/modes/$id").delete().build())
    }

    private val quickHttp = http.newBuilder().connectTimeout(3, TimeUnit.SECONDS).readTimeout(5, TimeUnit.SECONDS).build()

    /**
     * An instant answer for a simple request (the time, a sum, a list, a reminder, a timer or alarm) worked out by
     * the server without the AI model: "reply", "changed" ("", "reminders" or "lists") and, for timers and alarms,
     * "phone_tool" {name, args} for this phone to run. Null means: ask the model as usual.
     */
    fun quick(serverUrl: String, apiKey: String, text: String, now: String): JSONObject? {
        val body = JSONObject().put("text", text).put("now", now).put("phone", true).toString().toRequestBody(JSON)
        val o = JSONObject(execute(authed(serverUrl, apiKey, "/quick").post(body).build(), quickHttp))
        return if (o.isNull("reply") || o.optString("reply").isBlank()) null else o
    }

    /** Runs the server's speed test (10-60 s) and returns the results as plain text. */
    fun speedTest(serverUrl: String, apiKey: String): String =
        execute(authed(serverUrl, apiKey, "/speedtest?format=text").post("{}".toRequestBody(JSON)).build(), slow)

    /** Token budget for the next request: project context, counts and how much history fits. */
    /** Auto mode: which mode the next reply in a General chat should use. */
    fun route(serverUrl: String, apiKey: String, body: JSONObject): JSONObject =
        JSONObject(execute(authed(serverUrl, apiKey, "/route").post(body.toString().toRequestBody(JSON)).build()))

    fun context(serverUrl: String, apiKey: String, body: JSONObject): JSONObject =
        JSONObject(execute(authed(serverUrl, apiKey, "/context").post(body.toString().toRequestBody(JSON)).build()))

    /** Summarizes chat messages (plus an earlier summary) so the chat can continue with a fresh context. */
    fun summarize(serverUrl: String, apiKey: String, previous: String, messages: JSONArray, style: String = "work"): String {
        val body = JSONObject().put("previous", previous).put("messages", messages).put("style", style)
            .toString().toRequestBody(JSON)
        return JSONObject(execute(authed(serverUrl, apiKey, "/summarize").post(body).build(), slow)).optString("summary")
    }

    // ---- Photos and custom wake words ------------------------------------------------------
    fun uploadImage(serverUrl: String, apiKey: String, id: String, jpeg: ByteArray) {
        execute(authed(serverUrl, apiKey, "/images/$id.jpg").put(jpeg.toRequestBody("image/jpeg".toMediaType())).build())
    }

    /** Raw bytes of a server file such as /images/ID.jpg or /diagrams/ID.png. */
    fun download(serverUrl: String, apiKey: String, path: String): ByteArray {
        http.newCall(authed(serverUrl, apiKey, path).get().build()).execute().use { response ->
            if (!response.isSuccessful) throw IOException("HTTP ${response.code}")
            return response.body?.bytes() ?: throw IOException("Empty file")
        }
    }

    /** Custom wake words on the server: list of (id, label). */
    fun wakeWords(serverUrl: String, apiKey: String): List<Pair<String, String>> {
        val arr = JSONObject(execute(authed(serverUrl, apiKey, "/wakewords").get().build())).optJSONArray("wakewords")
            ?: return emptyList()
        return (0 until arr.length()).mapNotNull { i ->
            arr.optJSONObject(i)?.let { it.optString("id") to it.optString("label") }
        }.filter { it.first.isNotBlank() }
    }

    /**
     * The model's port on the server, from the hub (which never moves): it changes when another program took the
     * old one. Returns the address to use instead of [serverUrl], or null to keep it. Only switches when the model
     * really answers on the new port and doesn't on the old one, so proxies and port forwarding aren't disturbed.
     */
    fun followModelPort(serverUrl: String): String? = try {
        val uri = URI(serverUrl.trim())
        val cur = uri.port
        val req = Request.Builder().url("${url(serverUrl)}/health").get().build()
        val want = reachHttp.newCall(req).execute().use { r ->
            if (r.isSuccessful) JSONObject(r.body?.string().orEmpty()).optInt("llama_port", 0) else 0
        }
        if (cur <= 0 || want !in 1..65535 || want == cur || want == PORT) null
        else {
            val moved = URI(uri.scheme ?: "http", uri.userInfo, uri.host, want, uri.path, uri.query, uri.fragment).toString()
            if (modelAnswers(moved) && !modelAnswers(serverUrl)) moved else null
        }
    } catch (e: Exception) {
        null
    }

    /** llama-server's /health (no key needed) answers 200 when it's the model, 503 while it loads. */
    private fun modelAnswers(base: String): Boolean = try {
        val req = Request.Builder().url("${base.trim().trimEnd('/')}/health").get().build()
        reachHttp.newCall(req).execute().use { r -> (r.code == 200 || r.code == 503) && r.body?.string().orEmpty().contains("\"status\"") }
    } catch (e: Exception) {
        false
    }

    /** True if the hub (sync + voice) answers. */
    fun health(serverUrl: String): Boolean = try {
        val request = Request.Builder().url("${url(serverUrl)}/health").get().build()
        http.newCall(request).execute().use { it.isSuccessful }
    } catch (e: Exception) {
        false
    }

    private val reachHttp = OkHttpClient.Builder()
        .connectTimeout(3, TimeUnit.SECONDS)
        .readTimeout(4, TimeUnit.SECONDS)
        .build()

    /** Fast check (a few seconds at most) that the server answers, used to decide when the phone answers instead. */
    fun reachable(serverUrl: String): Boolean = try {
        val request = Request.Builder().url("${url(serverUrl)}/health").get().build()
        reachHttp.newCall(request).execute().use { it.isSuccessful }
    } catch (e: Exception) {
        false
    }

    // ---- 0.40: approval inbox, alerts, background tasks, timeline, backup servers, sharing, reports ------------
    /** Long poll (up to [waitS] seconds): pending approvals, alerts newer than [since], running tasks, and `seq`. */
    private val inboxHttp = OkHttpClient.Builder()
        .connectTimeout(5, TimeUnit.SECONDS)
        .readTimeout(75, TimeUnit.SECONDS)
        .build()

    fun inbox(serverUrl: String, apiKey: String, since: Long, waitS: Int = 0, seq: Int = -1): JSONObject {
        val q = "/inbox?since=$since&wait=$waitS" + (if (seq >= 0) "&seq=$seq" else "")
        return JSONObject(execute(authed(serverUrl, apiKey, q).get().build(), inboxHttp))
    }

    /** Answers an approval (from a notification button or the inbox screen). False if it was already answered. */
    fun decideApproval(serverUrl: String, apiKey: String, id: String, approved: Boolean): Boolean = try {
        postJson(serverUrl, apiKey, "/approvals/$id", JSONObject().put("approved", approved).put("by", "phone"))
            .optBoolean("ok")
    } catch (e: IOException) {
        if (e.message.orEmpty().startsWith("HTTP 409")) false else throw e
    }

    fun timeline(serverUrl: String, apiKey: String, before: Long = 0): JSONArray =
        getJson(serverUrl, apiKey, "/timeline?limit=60" + (if (before > 0) "&before=$before" else ""))
            .optJSONArray("items") ?: JSONArray()

    fun undoTimeline(serverUrl: String, apiKey: String, id: String): JSONObject =
        postJson(serverUrl, apiKey, "/timeline/$id/undo", JSONObject())

    fun cancelTask(serverUrl: String, apiKey: String, id: String) {
        postJson(serverUrl, apiKey, "/tasks/$id/cancel", JSONObject())
    }

    /** The backup servers set up on this server: [{name, url, key}]. */
    fun failover(serverUrl: String, apiKey: String): JSONArray =
        getJson(serverUrl, apiKey, "/failover").optJSONArray("servers") ?: JSONArray()

    /** {"ok": true, "busy": "game"} when a server is up but busy, or throws. Quick (a few seconds). */
    fun healthInfo(serverUrl: String): JSONObject {
        val request = Request.Builder().url("${url(serverUrl)}/health").get().build()
        reachHttp.newCall(request).execute().use { r ->
            if (!r.isSuccessful) throw IOException("HTTP ${r.code}")
            return JSONObject(r.body?.string().orEmpty().ifBlank { "{}" })
        }
    }

    /** A file for Reverse Engineer mode: goes into the server's sandbox (never run). Returns {path, file}. */
    fun uploadReverseFile(serverUrl: String, apiKey: String, name: String, body: okhttp3.RequestBody): JSONObject {
        val q = java.net.URLEncoder.encode(name, "UTF-8")
        val long = http.newBuilder().writeTimeout(30, TimeUnit.MINUTES).readTimeout(5, TimeUnit.MINUTES).build()
        return JSONObject(execute(authed(serverUrl, apiKey, "/reverse/files?name=$q").put(body).build(), long))
    }

    /** Report a problem: the server makes a Programmer chat with the report. Returns {conversation_id}. */
    fun reportProblem(serverUrl: String, apiKey: String, note: String, name: String): JSONObject =
        postJson(serverUrl, apiKey, "/report", JSONObject().put("note", note).put("name", name))

    fun rollbackInfo(serverUrl: String, apiKey: String): JSONObject = getJson(serverUrl, apiKey, "/rollback")

    fun rollback(serverUrl: String, apiKey: String): JSONObject = postJson(serverUrl, apiKey, "/rollback", JSONObject())

    // ---- Home (0.41): presence, the morning briefing's calendar, private chats, the widget ----------------
    fun presence(serverUrl: String, apiKey: String): JSONObject = getJson(serverUrl, apiKey, "/presence")

    fun reportPresence(serverUrl: String, apiKey: String, device: String, home: Boolean): JSONObject =
        postJson(serverUrl, apiKey, "/presence", JSONObject().put("device", device).put("home", home))

    fun uploadCalendar(serverUrl: String, apiKey: String, date: String, events: JSONArray) {
        postJson(serverUrl, apiKey, "/briefing/calendar", JSONObject().put("date", date).put("events", events))
    }

    fun privateChats(serverUrl: String, apiKey: String): Set<String> {
        val a = getJson(serverUrl, apiKey, "/private").optJSONArray("private") ?: JSONArray()
        return (0 until a.length()).map { a.optString(it) }.toSet()
    }

    fun setChatPrivate(serverUrl: String, apiKey: String, convId: String, private: Boolean) {
        postJson(serverUrl, apiKey, "/chats/$convId/private", JSONObject().put("private", private))
    }

    fun energy(serverUrl: String, apiKey: String): JSONObject = getJson(serverUrl, apiKey, "/energy")

    // ---- 0.42: people, the briefing on the phone, feature switches -------------------------------------------
    fun people(serverUrl: String, apiKey: String): JSONObject = getJson(serverUrl, apiKey, "/people")

    fun enrollVoice(serverUrl: String, apiKey: String, profileId: String, pcm: ShortArray): JSONObject {
        val bytes = ByteBuffer.allocate(pcm.size * 2).order(ByteOrder.LITTLE_ENDIAN).also { it.asShortBuffer().put(pcm) }.array()
        val request = authed(serverUrl, apiKey, "/people/$profileId/voice").header("X-Sample-Rate", "16000")
            .post(bytes.toRequestBody("application/octet-stream".toMediaType())).build()
        return JSONObject(execute(request))
    }

    fun briefing(serverUrl: String, apiKey: String): JSONObject = getJson(serverUrl, apiKey, "/briefing")

    fun features(serverUrl: String, apiKey: String): JSONArray =
        getJson(serverUrl, apiKey, "/features").optJSONArray("features") ?: JSONArray()

    fun setFeature(serverUrl: String, apiKey: String, id: String, on: Boolean) {
        postJson(serverUrl, apiKey, "/features", JSONObject().put(id, on))
    }

    // ---- 0.45: hardware (robot arms and other devices) and the emergency stop --------------------------------------
    fun peripherals(serverUrl: String, apiKey: String): JSONObject = getJson(serverUrl, apiKey, "/peripherals")

    fun emergencyStop(serverUrl: String, apiKey: String) {
        postJson(serverUrl, apiKey, "/peripherals/stop", JSONObject())
    }

    fun releaseStop(serverUrl: String, apiKey: String, by: String) {
        postJson(serverUrl, apiKey, "/peripherals/release", JSONObject().put("by", by))
    }

    fun peripheralCommand(serverUrl: String, apiKey: String, id: String, cmd: String, body: JSONObject = JSONObject()) {
        postJson(serverUrl, apiKey, "/peripherals/$id/$cmd", body)
    }

    fun showOnScreen(serverUrl: String, apiKey: String, body: JSONObject) {
        postJson(serverUrl, apiKey, "/screens/show", body)
    }

    fun screensBack(serverUrl: String, apiKey: String, room: String) {
        postJson(serverUrl, apiKey, "/screens/back", JSONObject().put("room", room))
    }

    // ---- 0.46: ntfy notifications -----------------------------------------------------------------------------
    fun ntfyInfo(serverUrl: String, apiKey: String): JSONObject = getJson(serverUrl, apiKey, "/integrations/ntfy")

    fun ntfySet(serverUrl: String, apiKey: String, body: JSONObject): JSONObject =
        postJson(serverUrl, apiKey, "/integrations/ntfy", body)

    // ---- 0.49: signing in with a user name and password ------------------------------------------------------------
    /** Returns {key, person: {id, name, role}}: the key is this phone's own, tied to that person. */
    fun login(serverUrl: String, username: String, password: String, device: String): JSONObject =
        postJson(serverUrl, "", "/auth/login",
            JSONObject().put("username", username).put("password", password).put("device", device))

    fun logout(serverUrl: String, apiKey: String): JSONObject = postJson(serverUrl, apiKey, "/auth/logout", JSONObject())

    fun me(serverUrl: String, apiKey: String): JSONObject = getJson(serverUrl, apiKey, "/auth/me")

    fun changePassword(serverUrl: String, apiKey: String, old: String, new: String): JSONObject =
        postJson(serverUrl, apiKey, "/auth/password", JSONObject().put("old", old).put("new", new))

    // ---- 0.48: every integration, from the server's list ----------------------------------------------------------
    fun integrations(serverUrl: String, apiKey: String): JSONObject = getJson(serverUrl, apiKey, "/integrations")

    /** 0.67: What do I have? {running, last: {found, unsupported, could_add, …}}; [programsLook] starts a new look. */
    fun programsFound(serverUrl: String, apiKey: String): JSONObject = getJson(serverUrl, apiKey, "/integrations/scan")

    fun programsLook(serverUrl: String, apiKey: String): JSONObject = postJson(serverUrl, apiKey, "/integrations/scan", JSONObject())

    /** Tests and saves one integration ({field: value}), or forgets it ({"forget": true}). */
    fun integrationSave(serverUrl: String, apiKey: String, id: String, body: JSONObject): JSONObject =
        postJson(serverUrl, apiKey, "/integrations/" + java.net.URLEncoder.encode(id, "UTF-8"), body)

    // ---- 0.55: the crew ------------------------------------------------------------------------------------------
    fun crew(serverUrl: String, apiKey: String): JSONObject = getJson(serverUrl, apiKey, "/crew")

    fun crewStart(serverUrl: String, apiKey: String, goal: String): JSONObject =
        postJson(serverUrl, apiKey, "/crew", JSONObject().put("goal", goal))

    /** what: cancel, approve, accept or send_back */
    fun crewAction(serverUrl: String, apiKey: String, id: String, what: String): JSONObject =
        postJson(serverUrl, apiKey, "/crew/$id/$what", JSONObject())

    // ---- 0.44: bug reports, the server's language -------------------------------------------------------------
    /** The report as {zip (base64), subject, body, email}: description, screenshots and the server's diagnostics. */
    fun bugReport(serverUrl: String, apiKey: String, body: JSONObject): JSONObject =
        JSONObject(execute(authed(serverUrl, apiKey, "/support/report")
            .post(body.put("format", "json").toString().toRequestBody(JSON)).build(), slow))

    fun setServerLanguage(serverUrl: String, apiKey: String, lang: String) {
        postJson(serverUrl, apiKey, "/language", JSONObject().put("lang", lang))
    }

    // ---- 0.43: crash reports, devices -----------------------------------------------------------------------
    fun reportCrash(serverUrl: String, apiKey: String, crash: JSONObject) {
        postJson(serverUrl, apiKey, "/problems/crash", crash)
    }

    /**
     * Set by the app: Stella moved to another server ("move yourself to the server"). The old server answers
     * 410 with her new address; this is called with the new AI server address (http://HOST:8080) and its name.
     */
    @Volatile
    var onMoved: ((String, String) -> Unit)? = null

    private fun execute(request: Request, client: OkHttpClient = http): String =
        client.newCall(request).execute().use { response ->
            val text = response.body?.string().orEmpty()
            if (response.code == 410) {
                try {
                    val to = JSONObject(text).optJSONObject("moved_to")
                    val url = to?.optString("llama_url").orEmpty()
                    if (url.startsWith("http")) onMoved?.invoke(url, to?.optString("name").orEmpty())
                } catch (_: Exception) {
                }
            }
            if (!response.isSuccessful) {
                val msg = try {
                    JSONObject(text).optString("error")
                } catch (e: Exception) {
                    ""
                }
                throw IOException("HTTP ${response.code}${if (msg.isNotBlank()) ": $msg" else ""}")
            }
            text
        }
}
