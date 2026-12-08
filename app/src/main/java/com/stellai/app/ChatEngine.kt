package com.stellai.app

import android.os.Handler
import android.os.Looper
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale
import java.util.UUID
import kotlin.coroutines.cancellation.CancellationException

enum class Role { USER, ASSISTANT, TOOL, ERROR, SUMMARY }

/** A server action waiting for the user's OK (e.g. a GitHub commit). */
class Approval(
    val tool: String, val args: JSONObject, val title: String = "", val detail: String = "", val risk: String = "",
    /** Its id in the server's approval inbox (empty for older servers): a notification can answer it too. */
    val inboxId: String = "",
) {
    /** true = approved, false = declined, null = answered somewhere else (a notification, another device). */
    internal val answer = CompletableDeferred<Boolean?>()
    fun approve() = answer.complete(true)
    fun decline() = answer.complete(false)
    fun dismiss() = answer.complete(null)
}

/** How full Stella's context window is for the open chat, in tokens. */
data class ContextInfo(val used: Int, val limit: Int, val nCtx: Int, val projectTokens: Int) {
    val fraction: Float get() = if (limit <= 0) 0f else (used.toFloat() / limit).coerceIn(0f, 1f)
}

data class UiMessage(
    val id: String,
    val role: Role,
    val text: String,
    val reasoning: String = "",
)

/**
 * The conversation logic, shared by the chat screen, the wake-word service and
 * the assistant gesture. Lives as long as the app process. All state is main-thread.
 */
class ChatEngine(private val app: App) {

    private val client = LlamaClient()
    private val main = Handler(Looper.getMainLooper())

    val conversations = mutableStateListOf<Conversation>()
    var currentId by mutableStateOf<String?>(null)
        private set
    val messages = mutableStateListOf<UiMessage>()
    var busy by mutableStateOf(false)
        private set
    var status by mutableStateOf("")
        private set

    /** Text in the message box. */
    var draft by mutableStateOf("")

    /** Photos waiting to be sent with the next message (ids in MediaCache). */
    val attachments = mutableStateListOf<String>()

    /** Set while editing an earlier message: sending replaces it and everything after it. */
    var editingId by mutableStateOf<String?>(null)
        private set

    /** Project for the next new chat (when no chat is open yet). */
    var pendingProjectId by mutableStateOf("")
        private set

    /** Project of the open chat, or of the chat about to be started. "" = none. */
    val currentProjectId: String
        get() = currentId?.let { id -> conversations.firstOrNull { it.id == id }?.projectId } ?: pendingProjectId

    /** Mode for the next new chat (when no chat is open yet). "" = General. */
    var pendingMode by mutableStateOf("")
        private set

    /** Mindset of the open chat (or of the chat about to be started). */
    val currentMode: Mode
        get() = app.modes.get(currentId?.let { id -> conversations.firstOrNull { it.id == id }?.mode } ?: pendingMode)

    private fun modeOf(convId: String): Mode = app.modes.get(conversations.firstOrNull { it.id == convId }?.mode)

    /** Context window usage for the open chat (null until the server has measured it). */
    var context by mutableStateOf<ContextInfo?>(null)
        private set

    /** Last problem refreshing the context, shown in the chat. */
    var contextNotice by mutableStateOf<String?>(null)

    /** Documents beside the chat: the one to show (set by tapping a document reference or Stella's edit) and a change counter. */
    var openDocId by mutableStateOf<String?>(null)
    var docsChanged by mutableStateOf(0)

    private var meterJob: Job? = null

    /** Auto mode: the mode each General chat is using now, and a mode the user picked for the next reply. */
    private val autoActive = mutableMapOf<String, String>()
    private val forcedMode = mutableMapOf<String, String>()

    /** The mode Auto is using in the open chat (null when the chat has its own mode or Auto is off). */
    val autoModeNow: Mode?
        get() {
            val id = currentId ?: return null
            if (modeOf(id).id != GENERAL_MODE.id || app.settings.autoModes == "off") return null
            return autoActive[id]?.let { app.modes.get(it) }
        }

    /** Redo Stella's last reply in another mode (Auto learns from this). */
    fun redoAs(modeId: String) {
        val id = currentId ?: return
        forcedMode[id] = modeId
        retry()
    }

    /** Keep this chat in one mode from now on (turns Auto off for it). */
    fun pinMode(modeId: String) = setMode(modeId)

    /** Tool names already offered in each chat; kept so the tool list stays stable (see select_tools on the server). */
    private val stickyTools = mutableMapOf<String, MutableSet<String>>()

    /** Shown as a dialog in the chat until the user approves or declines. */
    var pendingApproval by mutableStateOf<Approval?>(null)
        private set

    private suspend fun askApproval(tool: String, args: JSONObject, title: String = "", detail: String = "",
                                    risk: String = "", inboxId: String = ""): Boolean? {
        // e.g. a voice command with the screen off: never approve unseen. With the inbox, the notification asks.
        if (!app.isVisible) return if (inboxId.isNotEmpty()) null else false
        val a = Approval(tool, args, title, detail, risk, inboxId)
        pendingApproval = a
        return try {
            a.answer.await()
        } finally {
            if (pendingApproval === a) pendingApproval = null
        }
    }

    /** The inbox says this request was answered elsewhere (a notification, another device): close its dialog. */
    fun dropAnsweredApproval(stillPending: Set<String>) {
        val a = pendingApproval ?: return
        if (a.inboxId.isNotEmpty() && a.inboxId !in stillPending) a.dismiss()
    }

    /** Title of the open chat, or "" for a new one. */
    val currentTitle: String
        get() = conversations.firstOrNull { it.id == currentId }?.title ?: ""

    private var job: Job? = null
    @Volatile
    private var stopRequested = false
    /** Bumped when switching chats so a cancelled reply can't write into the new one. */
    private var generation = 0
    private var lastTs = 0L

    init {
        reloadConversations()
        val last = app.settings.lastConversation
        if (last.isNotEmpty() && conversations.any { it.id == last }) {
            currentId = last
            loadMessages(last)
        }
    }

    // ---- Conversations -----------------------------------------------------------------
    fun reloadConversations() {
        val list = app.store.conversations()
        conversations.clear()
        conversations.addAll(list)
    }

    private fun loadMessages(id: String) {
        val stored = app.store.messages(id)
        messages.clear()
        messages.addAll(stored.map { it.toUi() })
    }

    /** Called after sync brought in changes from another device. */
    fun onRemoteChanges() {
        reloadConversations()
        val id = currentId ?: return
        if (busy) return
        if (conversations.none { it.id == id }) {
            newChat() // deleted on another device
        } else {
            loadMessages(id)
        }
    }

    fun open(id: String) {
        abandonTurn()
        currentId = id
        pendingProjectId = ""
        pendingMode = ""
        app.settings.lastConversation = id
        loadMessages(id)
        context = null
        updateMeter()
    }

    /**
     * Continue in a new chat: the server starts one from this chat's summary and pinned notes (same project and
     * mode), so a long conversation can go on with a fresh, nearly empty memory. Opens it when it's ready.
     */
    fun continueInNewChat() {
        val id = currentId ?: return
        if (busy) return
        busy = true
        status = "Carrying this chat over…"
        app.scope.launch {
            try {
                val r = withContext(Dispatchers.IO) { HubApi.continueChat(app.settings.serverUrl, app.settings.apiKey, id) }
                app.sync.syncNow()
                reloadConversations()
                busy = false
                status = ""
                open(r.optString("conversation_id"))
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                busy = false
                status = ""
                contextNotice = "Couldn't continue in a new chat: ${friendlyError(e)}"
            }
        }
    }

    /** Starts a new chat, optionally inside a project. */
    fun newChat(projectId: String = "") {
        abandonTurn()
        currentId = null
        pendingProjectId = projectId
        pendingMode = ""
        app.settings.lastConversation = ""
        messages.clear()
        draft = ""
        attachments.clear()
        editingId = null
        context = null
        contextNotice = null
    }

    /** Switches the open chat's mindset (or the next new chat's). Takes effect from the next reply. */
    fun setMode(modeId: String) {
        val id = currentId
        val value = if (modeId == GENERAL_MODE.id) "" else modeId
        if (id == null) {
            pendingMode = value
            return
        }
        app.store.setMode(id, value, nextTs())
        reloadConversations()
        app.sync.request()
        updateMeter()
    }

    /** Moves a chat into a project, or out of one with "". */
    fun moveToProject(convId: String?, projectId: String) {
        if (convId == null) {
            pendingProjectId = projectId
            return
        }
        app.store.setProject(convId, projectId, nextTs())
        reloadConversations()
        app.sync.request()
        if (convId == currentId) updateMeter()
    }

    fun delete(id: String) {
        if (id == currentId) newChat()
        app.store.deleteConversation(id, nextTs())
        reloadConversations()
        app.sync.request()
    }

    private fun abandonTurn() {
        if (busy) stop()
        generation++
        busy = false
        status = ""
        editingId = null
    }

    // ---- Photos ----------------------------------------------------------------------------
    /** Adds a (already resized) JPEG to the next message. */
    fun addPhoto(jpeg: ByteArray) {
        val id = UUID.randomUUID().toString().replace("-", "").take(16)
        MediaCache.saveLocal(app, id, jpeg)
        attachments.add(id)
    }

    fun removePhoto(id: String) {
        attachments.remove(id)
    }

    // ---- Message actions -----------------------------------------------------------------
    /** Removes a message and everything after it (on all devices). */
    private fun truncateFrom(messageId: String) {
        val idx = messages.indexOfFirst { it.id == messageId }
        if (idx < 0) return
        val gone = messages.subList(idx, messages.size).toList()
        app.store.deleteMessages(gone.filter { it.role != Role.ERROR }.map { it.id }, nextTs())
        messages.removeAll(gone)
    }

    /** Asks Stella to answer the last message again. */
    fun retry() {
        if (busy) return
        val convId = currentId ?: return
        val lastUser = messages.indexOfLast { it.role == Role.USER }
        if (lastUser < 0) return
        if (lastUser + 1 < messages.size) truncateFrom(messages[lastUser + 1].id)
        stopRequested = false
        busy = true
        job = app.scope.launch { app.awake { runConversation(convId, fromVoice = false, newPhotos = emptyList()) } }
    }

    /** Puts an earlier message back in the box; sending replaces it and the replies after it. */
    fun startEdit(message: UiMessage) {
        if (busy || message.role != Role.USER) return
        editingId = message.id
        attachments.clear()
        attachments.addAll(PHOTO_REF.findAll(message.text).map { it.groupValues[1] })
        draft = message.text.replace(PHOTO_REF, "").trim()
    }

    fun cancelEdit() {
        editingId = null
        draft = ""
        attachments.clear()
    }

    // ---- Sending -----------------------------------------------------------------------------
    fun send(text: String, fromVoice: Boolean = false) {
        if (BriefingPlayer.handle(text)) return       // "skip", "repeat", "more on that", "stop" while the briefing plays
        val trimmed = text.trim()
        val photos = attachments.toList()
        if ((trimmed.isEmpty() && photos.isEmpty()) || busy) return
        editingId?.let { truncateFrom(it) }
        editingId = null
        val content = buildString {
            append(trimmed)
            photos.forEach { append("\n![photo](image:").append(it).append(")") }
        }.trim()
        attachments.clear()
        val convId = currentId ?: UUID.randomUUID().toString().also { id ->
            val now = nextTs()
            app.store.saveConversation(Conversation(id, titleFrom(trimmed.ifEmpty { "Photo" }), now, now,
                projectId = pendingProjectId, mode = pendingMode))
            pendingProjectId = ""
            pendingMode = ""
            currentId = id
            app.settings.lastConversation = id
            reloadConversations()
        }
        addStored(convId, Role.USER, content)
        stopRequested = false
        busy = true
        job = app.scope.launch { app.awake { runConversation(convId, fromVoice, photos, fresh = true) } }
    }

    fun stop() {
        stopRequested = true
        client.cancel()
        pendingApproval?.decline()   // a waiting OK can't hold up Stop
        replyCall?.cancel()
        val run = replyRunId
        if (run.isNotEmpty()) app.scope.launch(Dispatchers.IO) {
            try {
                HubApi.replyStop(app.settings.serverUrl, app.settings.apiKey, run)
            } catch (_: Exception) {
            }
        }
        job?.cancel()
    }

    // ---- Replies run on the server -------------------------------------------------------------------------
    // The server does the whole reply (instant answers, Auto mode, the model, its tools, continuing a long reply)
    // and streams events. The phone shows them, speaks the reply, runs phone actions when asked, and asks for the
    // user's OK when needed. Older servers (no "server_replies" in /prompts) use runConversation's own loop.
    @Volatile
    private var replyCall: okhttp3.Call? = null
    @Volatile
    private var replyRunId = ""

    private suspend fun runOnServer(convId: String, fromVoice: Boolean, newPhotos: List<String>, fresh: Boolean) {
        val gen = generation
        var memoryChanged = false
        var projectChanged = false
        var remindersChanged = false
        var finalReply = ""
        status = "Contacting server…"
        val projectId = conversations.firstOrNull { it.id == convId }?.projectId.orEmpty()
        val mode = modeOf(convId)
        app.avatarEvent("thinking", voice = fromVoice)
        val speakOut = fromVoice && app.settings.speakReplies && !app.avatarSpeaking
        val feeder = SentenceFeeder { piece -> main.post { app.speaker.enqueue(piece) } }
        if (speakOut) main.post { app.speaker.stop() }
        val streamId = STREAMING_PREFIX + UUID.randomUUID()

        fun noteTool(name: String) {
            if (name == "remember" || name == "forget") memoryChanged = true
            if (name == "project_note") projectChanged = true
            if (name == "set_reminder" || name == "cancel_reminder" || name == "set_wake_alarm") remindersChanged = true
        }

        suspend fun answer(ev: JSONObject, answer: JSONObject) {
            try {
                withContext(Dispatchers.IO) {
                    HubApi.replyAnswer(app.settings.serverUrl, app.settings.apiKey, replyRunId, ev.optString("call_id"), answer)
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
            }
        }

        suspend fun handle(ev: JSONObject) {
            if (gen != generation) return
            when (ev.optString("type")) {
                "run" -> replyRunId = ev.optString("run_id")
                "status" -> status = ev.optString("text")
                "tool" -> {
                    val name = ev.optString("name")
                    noteTool(name)
                    status = (if (ServerTools.has(name)) ServerTools.displayName(name) else PhoneTools.displayName(name)) + "…"
                    messages.removeAll { it.id == streamId }
                    // checking something takes a moment: say so instead of going quiet
                    if (speakOut && !feeder.saidAny) {
                        feeder.saidAny = true
                        app.speaker.enqueue(ACKS.random())
                    }
                }
                "delta" -> {
                    val visible = ev.optString("text")
                    val reasoning = ev.optString("reasoning")
                    if (speakOut) feeder.feed(visible)
                    status = if (visible.isBlank() && reasoning.isNotBlank()) "Thinking…" else "Writing…"
                    if (messages.none { it.id == streamId }) messages.add(UiMessage(streamId, Role.ASSISTANT, ""))
                    updateMessage(streamId) { it.copy(text = visible, reasoning = reasoning) }
                }
                "message" -> {
                    val m = ev.optJSONObject("message")?.let { StoredMessage.fromJson(it) } ?: return
                    app.store.saveMessage(m, dirty = false)   // already on the server
                    lastTs = maxOf(lastTs, m.updatedAt, m.createdAt)
                    messages.removeAll { it.id == streamId }
                    if (convId == currentId) loadMessages(convId)
                    if (m.role == Role.ASSISTANT) {
                        finalReply = m.text
                        if (speakOut) feeder.feed(m.text, finish = true)
                    }
                    if (m.role == Role.TOOL && DOC_REF.containsMatchIn(m.text) && convId == currentId) docsChanged++
                }
                "mode" -> autoActive[convId] = ev.optString("mode")
                "context" -> context = ContextInfo(ev.optInt("used"), ev.optInt("limit"),
                    context?.nCtx ?: ev.optInt("limit"), context?.projectTokens ?: 0)
                "changed" -> remindersChanged = true
                "client_tool" -> {
                    val name = ev.optString("name")
                    noteTool(name)
                    status = PhoneTools.displayName(name) + "…"
                    val o = PhoneTools.execute(app, name, ev.optString("arguments"))
                    answer(ev, JSONObject().put("summary", ActionButtons.attach(o.summary, o.button)).put("result", o.result))
                }
                "approval" -> {
                    val ok = askApproval(ev.optString("name"), ev.optJSONObject("args") ?: JSONObject(),
                        ev.optString("title"), ev.optString("detail"), ev.optString("risk"), ev.optString("approval_id"))
                    if (ok != null) answer(ev, JSONObject().put("approved", ok))   // null: answered elsewhere
                }
                "done" -> if (!ev.isNull("error") && ev.optString("error").isNotBlank() && !ev.optBoolean("stopped") &&
                    !stopRequested) {
                    messages.add(UiMessage(UUID.randomUUID().toString(), Role.ERROR, ev.optString("error")))
                }
            }
        }

        try {
            withContext(Dispatchers.IO) {
                // the server reads the photos from its own folder (and shares them with your other devices)
                for (id in newPhotos) {
                    try {
                        HubApi.uploadImage(app.settings.serverUrl, app.settings.apiKey, id, MediaCache.bytes(app, "image:$id"))
                    } catch (_: Exception) {
                    }
                }
            }
            // the server reads the chat from its own copy, so send it the newest messages first
            try {
                app.sync.syncNow()
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
            }
            val sticky = synchronized(stickyTools) { stickyTools[convId]?.toSet().orEmpty() }
            val lastText = messages.lastOrNull { it.role == Role.USER }?.text.orEmpty()
            val phoneNames = phoneToolsFor(lastText, fromVoice)?.let { it + sticky }
            val phoneTools = toolDefinitions(projectId.isNotEmpty(), mode, selected = emptyList(), phone = phoneNames)
            rememberTools(convId, phoneTools)
            val now = ZonedDateTime.now()
            val body = JSONObject()
                .put("client", "phone")
                .put("name", app.settings.assistantName.ifBlank { "Stella" })
                .put("voice", fromVoice)
                .put("fresh", fresh)
                .put("photos", JSONArray(newPhotos))
                .put("thinking", app.settings.thinkingMode)
                .put("auto_level", app.settings.autoModes)
                .put("forced", forcedMode.remove(convId).orEmpty())
                .put("now", now.format(DateTimeFormatter.ISO_OFFSET_DATE_TIME))
                .put("now_line", "Current time: " +
                    now.format(DateTimeFormatter.ofPattern("EEEE, yyyy-MM-dd HH:mm 'UTC'xxx (VV)", Locale.ENGLISH)))
                .put("client_tools", phoneTools)
            VoiceId.profileFor(fromVoice)?.let { body.put("profile", it) }     // someone else in the home spoke (0.42)
            // the chat itself, so the reply doesn't depend on the sync above having gone through
            val chatMsgs = (app.store.messages(convId) + app.store.dirtyMessages().filter { it.convId == convId })
                .associateBy { it.id }.values.sortedBy { it.createdAt }.takeLast(400)
            app.store.conversations().firstOrNull { it.id == convId }?.let { body.put("conversation", it.toJson()) }
            body.put("messages", JSONArray().apply { chatMsgs.forEach { put(it.toJson()) } })
            feeder.begin()
            withContext(Dispatchers.IO) {
                HubApi.streamReply(app.settings.serverUrl, app.settings.apiKey, convId, body, onCall = { replyCall = it }) { ev ->
                    runBlocking(Dispatchers.Main) { handle(ev) }
                }
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            if (!stopRequested && gen == generation) {
                messages.add(UiMessage(UUID.randomUUID().toString(), Role.ERROR, friendlyError(e)))
            }
            if (fromVoice && !stopRequested && app.settings.speakReplies) {
                app.speaker.speak("Sorry, I couldn't get an answer from the server.")
            }
        } finally {
            replyCall = null
            replyRunId = ""
            if (gen == generation) {
                messages.removeAll { it.id.startsWith(STREAMING_PREFIX) }
                if (stopRequested) messages.add(UiMessage(UUID.randomUUID().toString(), Role.ERROR, "Stopped."))
                busy = false
                status = ""
            }
            app.store.touchConversation(convId, nextTs())
            reloadConversations()
            app.sync.request()
            if (memoryChanged) app.scope.launch { app.memory.refresh() }
            if (projectChanged) app.scope.launch { app.projects.refresh() }
            if (remindersChanged) app.scope.launch { app.reminders.refresh() }
            if (gen == generation) updateMeter()
            if (finalReply.isNotEmpty() && !stopRequested) app.avatarEvent("reply", finalReply, fromVoice)
            app.avatarEvent("idle")
            if (fromVoice && finalReply.isNotEmpty() && !stopRequested && app.settings.followUp) {
                when {
                    speakOut -> main.post { app.speaker.whenDone { app.voice.listenNow(followUp = true) } }
                    app.avatarSpeaking && app.settings.speakReplies ->
                        main.postDelayed({ app.voice.listenNow(followUp = true) },
                            2500L + finalReply.split(Regex("\\s+")).size * 380L)
                    else -> app.voice.listenNow(followUp = true)
                }
            }
        }
    }

    /** fresh: the user just sent this message (not Retry), so the server may answer simple requests at once. */
    private suspend fun runConversation(convId: String, fromVoice: Boolean, newPhotos: List<String>, fresh: Boolean = false) {
        val brain = try {
            pickBrain()
        } catch (e: CancellationException) {
            busy = false   // stopped while checking the server
            status = ""
            throw e
        }
        when (brain) {
            "phone" -> return runOnPhone(convId, fromVoice, fallback = false)
            "fallback" -> return runOnPhone(convId, fromVoice, fallback = true)
        }
        if (app.modes.serverReplies) return runOnServer(convId, fromVoice, newPhotos, fresh)
        val gen = generation
        var memoryChanged = false
        var projectChanged = false
        var remindersChanged = false
        status = "Contacting server…"
        val projectId = conversations.firstOrNull { it.id == convId }?.projectId.orEmpty()
        var mode = modeOf(convId)
        val turn = mutableListOf<JSONObject>() // this turn's tool calls and results, in API format
        var finalReply = ""
        app.avatarEvent("thinking", voice = fromVoice)
        // Spoken replies start as soon as the first phrase arrives (not after the whole answer)
        val speakOut = fromVoice && app.settings.speakReplies && !app.avatarSpeaking
        val feeder = SentenceFeeder { piece -> main.post { app.speaker.enqueue(piece) } }
        if (speakOut) main.post { app.speaker.stop() }
        try {
            // Simple requests (the time, sums, lists, reminders) are answered by the server at once, without the model.
            // (Not in Writer, Tutor, Brainstorm or your own modes, where "what time is it?" may be part of the story.)
            val quick = if (fresh && newPhotos.isEmpty() && mode.id in QUICK_MODES) quickAnswer(convId) else null
            if (quick != null) {
                var reply = quick.optString("reply")
                if (quick.optString("changed").isNotEmpty()) remindersChanged = true
                // Timers and alarms: the server recognised the request, this phone's clock app does the work
                val tool = quick.optJSONObject("phone_tool")
                if (tool != null) {
                    val outcome = PhoneTools.execute(app, tool.optString("name"), (tool.optJSONObject("args") ?: JSONObject()).toString())
                    addStored(convId, Role.TOOL, ActionButtons.attach(outcome.summary, outcome.button))
                    if (outcome.summary.startsWith("✗")) reply = "Sorry, that didn't work: " + outcome.summary.removePrefix("✗").trim()
                }
                addStored(convId, Role.ASSISTANT, reply)
                finalReply = reply
                feeder.begin()
                if (speakOut) main.post { feeder.feed(reply, finish = true) }
                return
            }
            // Auto mode: a General chat picks the mode that fits this message (instant keyword check on the server)
            val auto = mode.id == GENERAL_MODE.id && app.settings.autoModes != "off"
            if (auto) mode = autoMode(convId, fresh)
            withContext(Dispatchers.IO) {
                // Share new photos with your other devices (the model gets them directly below).
                for (id in newPhotos) {
                    try {
                        HubApi.uploadImage(app.settings.serverUrl, app.settings.apiKey, id, MediaCache.bytes(app, "image:$id"))
                    } catch (_: Exception) {
                    }
                }
                ServerTools.followPort(app)
                ServerTools.refresh(app)
            }
            app.memory.refresh()
            // Fit the chat into Stella's context window; when it's nearly full, refresh it with a summary.
            var prepared = prepare(convId, projectId, newPhotos.size, mode, fromVoice, auto)
            var continued = 0
            if (prepared.needsRefresh && !stopRequested && gen == generation) {
                status = "Refreshing context…"
                if (compact(convId, keepUserTurns = 2)) prepared = prepare(convId, projectId, newPhotos.size, mode, fromVoice, auto)
            }
            if (gen == generation && prepared.info != null) context = prepared.info
            rememberTools(convId, prepared.tools)
            var base = prepared.history
            var system = prepared.system
            var tools = prepared.tools
            repeat(MAX_TOOL_ROUNDS) {
                status = "Contacting server…"
                val streamId = STREAMING_PREFIX + UUID.randomUUID()
                messages.add(UiMessage(streamId, Role.ASSISTANT, ""))
                feeder.begin()

                val result = withContext(Dispatchers.IO) {
                    client.streamChat(app.settings.serverUrl, app.settings.apiKey, buildRequest(system, tools, base, turn, mode, prepared.think)) { content, reasoning ->
                        main.post {
                            if (!busy || gen != generation) return@post
                            val visible = stripThink(content)
                            if (speakOut) feeder.feed(visible)
                            status = if (visible.isBlank() && reasoning.isNotBlank()) "Thinking…" else "Writing…"
                            updateMessage(streamId) { it.copy(text = visible, reasoning = reasoning) }
                        }
                    }
                }
                messages.removeAll { it.id == streamId }

                val finalText = stripThink(result.content).trim()
                if (speakOut) main.post { feeder.feed(finalText, finish = true) }
                // Checking something takes a moment: say so instead of going quiet
                if (speakOut && result.toolCalls.isNotEmpty() && !feeder.saidAny) {
                    feeder.saidAny = true
                    main.post { app.speaker.enqueue(ACKS.random()) }
                }
                if (finalText.isNotEmpty() || result.toolCalls.isEmpty()) {
                    val shown = finalText.ifEmpty { "(no reply)" }
                    addStored(convId, Role.ASSISTANT, shown, result.reasoning)
                    if (finalText.isNotEmpty()) finalReply = finalText
                }

                val assistant = JSONObject().put("role", "assistant").put("content", finalText)
                if (result.toolCalls.isNotEmpty()) {
                    val calls = JSONArray()
                    result.toolCalls.forEach { tc ->
                        calls.put(JSONObject()
                            .put("id", tc.id)
                            .put("type", "function")
                            .put("function", JSONObject().put("name", tc.name).put("arguments", tc.arguments)))
                    }
                    assistant.put("tool_calls", calls)
                }
                turn.add(assistant)

                if (result.toolCalls.isEmpty()) {
                    // The reply ran out of room (Stella's memory filled up mid-answer): make room and carry on
                    if (result.finishReason == "length" && finalText.isNotEmpty() && continued < MAX_CONTINUES &&
                        !stopRequested && gen == generation) {
                        continued++
                        addStored(convId, Role.TOOL, "↪ Long reply: making room and continuing")
                        status = "Continuing…"
                        compact(convId, keepUserTurns = 1)
                        prepared = prepare(convId, projectId, 0, mode, fromVoice, auto)
                        base = prepared.history
                        system = prepared.system
                        turn.clear()
                        turn.add(JSONObject().put("role", "user").put("content", CONTINUE_PROMPT))
                        return@repeat
                    }
                    return
                }

                for (tc in result.toolCalls) {
                    val onServer = ServerTools.has(tc.name)
                    if (tc.name == "remember" || tc.name == "forget") memoryChanged = true
                    if (tc.name == "project_note") projectChanged = true
                    if (tc.name == "set_reminder" || tc.name == "cancel_reminder" || tc.name == "set_wake_alarm") remindersChanged = true
                    status = (if (onServer) ServerTools.displayName(tc.name) else PhoneTools.displayName(tc.name)) + "…"
                    val argsJson = try {
                        JSONObject(tc.arguments.ifBlank { "{}" })
                    } catch (_: Exception) {
                        JSONObject()
                    }
                    argsJson.remove("approved")   // only the user can approve, never the model
                    // Project tools act on this chat's project
                    if (tc.name in PROJECT_TOOLS && projectId.isNotEmpty()) argsJson.put("project_id", projectId)
                    if (tc.name == "search_chats") argsJson.put("current_conversation", convId)
                    // chat tools (pinned notes, recall, Auto mode) need to know which chat this is
                    if (!argsJson.has("conversation_id")) argsJson.put("conversation_id", convId)
                    val needsOk = onServer && ServerTools.needsApproval(tc.name)
                    val outcome = if (needsOk && askApproval(tc.name, argsJson) != true) {
                        val why = if (app.isVisible) "The user declined this action." else
                            "This needs the user's approval on screen; ask them to open the app and try again."
                        PhoneTools.Outcome("✗ Not approved: ${ServerTools.displayName(tc.name).lowercase()}",
                            JSONObject().put("ok", false).put("error", why).toString())
                    } else if (onServer) {
                        if (needsOk) argsJson.put("approved", true)
                        // Keep big results (web pages, files) within the space left in Stella's context
                        val left = prepared.info?.let { it.limit - it.used - turn.sumOf { t -> t.toString().length } / 3 }
                        argsJson.put("_max_chars", if (left == null) 12000 else maxOf(1500, (left * 3 * 0.6).toInt()))
                        withContext(Dispatchers.IO) { ServerTools.execute(app, tc.name, argsJson.toString()) }
                    } else {
                        PhoneTools.execute(app, tc.name, tc.arguments)
                    }
                    if (tc.name == "document" && outcome.summary.startsWith("✓") && convId == currentId) docsChanged++
                    if (tc.name == "switch_mode" && outcome.summary.startsWith("✓")) {
                        // Stella switched herself: her next step uses that mode's instructions and tools
                        val to = try { JSONObject(outcome.result).optString("switched_to") } catch (_: Exception) { "" }
                        if (to.isNotEmpty() && auto) {
                            autoActive[convId] = to
                            mode = app.modes.get(to)
                            addStored(convId, Role.TOOL, "⇄ Auto: ${mode.name} (Stella switched)")
                            prepared = prepare(convId, projectId, 0, mode, fromVoice, auto)
                            base = prepared.history
                            system = prepared.system
                            tools = prepared.tools
                            rememberTools(convId, tools)
                        }
                    } else {
                        addStored(convId, Role.TOOL, ActionButtons.attach(outcome.summary, outcome.button))
                    }
                    turn.add(JSONObject()
                        .put("role", "tool")
                        .put("tool_call_id", tc.id)
                        .put("name", tc.name)
                        .put("content", outcome.result))
                }
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            if (!stopRequested && gen == generation) {
                messages.add(UiMessage(UUID.randomUUID().toString(), Role.ERROR, friendlyError(e)))
            }
            if (fromVoice && !stopRequested && app.settings.speakReplies) {
                app.speaker.speak("Sorry, I couldn't get an answer from the server.")
            }
        } finally {
            if (gen == generation) {
                messages.removeAll { it.id.startsWith(STREAMING_PREFIX) }
                if (stopRequested) messages.add(UiMessage(UUID.randomUUID().toString(), Role.ERROR, "Stopped."))
                busy = false
                status = ""
            }
            app.store.touchConversation(convId, nextTs())
            reloadConversations()
            app.sync.request()
            if (memoryChanged) app.scope.launch { app.memory.refresh() }
            if (projectChanged) app.scope.launch { app.projects.refresh() }
            if (remindersChanged) app.scope.launch { app.reminders.refresh() }
            if (gen == generation) updateMeter()
            app.memory.scheduleLearning(convId)
            if (finalReply.isNotEmpty() && !stopRequested) app.avatarEvent("reply", finalReply, fromVoice)
            app.avatarEvent("idle")
            // Keep listening after a spoken answer, so you can reply without the wake word
            if (fromVoice && finalReply.isNotEmpty() && !stopRequested && app.settings.followUp) {
                when {
                    // (posted, so it runs after the last phrase has been queued)
                    speakOut -> main.post { app.speaker.whenDone { app.voice.listenNow(followUp = true) } }
                    // the avatar screen speaks it with the server's voice: wait roughly as long as that takes
                    app.avatarSpeaking && app.settings.speakReplies ->
                        main.postDelayed({ app.voice.listenNow(followUp = true) },
                            2500L + finalReply.split(Regex("\\s+")).size * 380L)
                    else -> app.voice.listenNow(followUp = true)
                }
            }
        }
    }

    // ---- The on-phone brain ------------------------------------------------------------------------------
    // A small model on this phone (OnPhoneBrain) answers when the server can't be reached (Auto), or always (Phone).
    // It has no server tools, only phone actions, and a short set of instructions that fits a small model.

    /** Chats that already say the phone is answering (so the note isn't repeated every message). */
    private val phoneNoted = mutableSetOf<String>()

    /** "server", "phone" (chosen in Settings) or "fallback" (Auto, and the server can't be reached). */
    private suspend fun pickBrain(): String {
        val s = app.settings
        return when (s.brainSource) {
            "phone" -> "phone"
            "server" -> "server"
            else -> {
                if (app.onPhone.installed == null) return "server"
                status = "Contacting server…"
                val noServer = s.serverUrl.isBlank() || s.apiKey.isBlank()
                if (noServer || !withContext(Dispatchers.IO) { HubApi.reachable(s.serverUrl) }) "fallback" else {
                    phoneNoted.clear()
                    "server"
                }
            }
        }
    }

    private suspend fun runOnPhone(convId: String, fromVoice: Boolean, fallback: Boolean) {
        val gen = generation
        var finalReply = ""
        val speakOut = fromVoice && app.settings.speakReplies
        val feeder = SentenceFeeder { piece -> main.post { app.speaker.enqueue(piece) } }
        if (speakOut) main.post { app.speaker.stop() }
        try {
            if (fallback && phoneNoted.add(convId)) {
                addStored(convId, Role.TOOL, "⇄ On this phone: the server can't be reached, so the on-phone brain is answering")
            }
            val list = withContext(Dispatchers.IO) { app.store.messages(convId).map { it.toUi() } }
            // Simple phone commands ("open Spotify", "timer 5 minutes") are done at once, without the model
            val asked = list.lastOrNull { it.role == Role.USER }?.text.orEmpty()
            PhoneCommands.parse(asked, app.settings.assistantName)?.let { cmd ->
                if (cmd.tool.isEmpty()) {
                    addStored(convId, Role.ASSISTANT, cmd.reply)
                    finalReply = cmd.reply
                    if (speakOut) app.speaker.speak(cmd.reply)
                    return
                }
                status = PhoneTools.displayName(cmd.tool) + "…"
                val outcome = PhoneTools.execute(app, cmd.tool, cmd.args)
                addStored(convId, Role.TOOL, ActionButtons.attach(outcome.summary, outcome.button))
                finalReply = outcome.summary
                if (speakOut) app.speaker.speak(outcome.summary.removePrefix("✓").removePrefix("✗").trim())
                return
            }
            status = if (app.onPhone.engineState == "ready") "Thinking on this phone…" else "Waking the on-phone brain…"
            val base = app.onPhone.ensureRunning()
            val key = app.onPhone.engineKey
            status = "Thinking on this phone…"
            val mode = modeOf(convId)
            val lastSummary = list.indexOfLast { it.role == Role.SUMMARY }
            val summary = if (lastSummary >= 0) list[lastSummary].text else ""
            // the on-phone brain can't see photos: they're mentioned instead
            val plain = list.drop(lastSummary + 1).map { it.copy(text = it.text.replace(PHOTO_REF, "(a photo, which can't be seen offline)")) }
            val lastText = plain.lastOrNull { it.role == Role.USER }?.text.orEmpty()
            val picked = PhoneToolPicker.pick(lastText, fromVoice = false).orEmpty()
            val tools = JSONArray()
            val defs = PhoneTools.definitions()
            for (i in 0 until defs.length()) {
                val name = defs.optJSONObject(i)?.optJSONObject("function")?.optString("name").orEmpty()
                if (name in picked && name != "web_search") tools.put(defs.get(i))
            }
            val system = onPhoneSystemPrompt(mode, summary)
            // as much of the chat as fits (about 3 characters a token, keeping room for the reply)
            val room = (app.onPhone.contextSize - 1024) * 3 - system.length - tools.toString().length
            var history = buildHistory(plain)
            while (history.size > 1 && history.sumOf { textOf(it).length } > room) {
                history = history.drop(1)
                while (history.size > 1 && history[0].optString("role") != "user") history = history.drop(1)
            }
            history = withTurnContext(history, if (fromVoice) app.modes.prompts.voiceStyle else "")
            val turn = mutableListOf<JSONObject>()
            repeat(PHONE_TOOL_ROUNDS) { round ->
                val streamId = STREAMING_PREFIX + UUID.randomUUID()
                messages.add(UiMessage(streamId, Role.ASSISTANT, ""))
                feeder.begin()
                val body = JSONObject()
                    .put("model", "local")
                    .put("messages", JSONArray().apply {
                        put(JSONObject().put("role", "system").put("content", system))
                        history.forEach { put(it) }
                        turn.forEach { put(it) }
                    })
                    .put("chat_template_kwargs", JSONObject().put("enable_thinking", false))
                    .put("temperature", mode.temperature ?: 0.7)
                    .put("top_p", 0.8)
                    .put("top_k", 20)
                    .put("min_p", 0.0)
                    .put("presence_penalty", 0.5)
                // the last round gets no actions, so it has to answer in words
                if (tools.length() > 0 && round < PHONE_TOOL_ROUNDS - 1) body.put("tools", tools)
                val result = withContext(Dispatchers.IO) {
                    client.streamChat(base, key, body) { content, reasoning ->
                        main.post {
                            if (!busy || gen != generation) return@post
                            val visible = stripThink(content)
                            if (speakOut) feeder.feed(visible)
                            status = if (visible.isBlank() && reasoning.isNotBlank()) "Thinking on this phone…" else "Writing…"
                            updateMessage(streamId) { it.copy(text = visible, reasoning = reasoning) }
                        }
                    }
                }
                messages.removeAll { it.id == streamId }
                // a small model sometimes writes its action as text instead of calling it: use it anyway
                val written = if (result.toolCalls.isEmpty() && tools.length() > 0) writtenToolCalls(result.content) else emptyList()
                val calls = result.toolCalls.ifEmpty { written }
                val finalText = (if (written.isNotEmpty()) stripWrittenCalls(stripThink(result.content)) else stripThink(result.content)).trim()
                if (speakOut) main.post { feeder.feed(finalText, finish = true) }
                if (finalText.isNotEmpty() || calls.isEmpty()) {
                    addStored(convId, Role.ASSISTANT, finalText.ifEmpty { "(no reply)" }, result.reasoning)
                    if (finalText.isNotEmpty()) finalReply = finalText
                }
                if (calls.isEmpty()) return
                val assistant = JSONObject().put("role", "assistant").put("content", finalText)
                assistant.put("tool_calls", JSONArray().apply {
                    calls.forEach { tc ->
                        put(JSONObject().put("id", tc.id).put("type", "function")
                            .put("function", JSONObject().put("name", tc.name).put("arguments", tc.arguments)))
                    }
                })
                turn.add(assistant)
                for (tc in calls) {
                    status = PhoneTools.displayName(tc.name) + "…"
                    val outcome = if (PhoneTools.definitions().toString().contains("\"${tc.name}\"")) {
                        PhoneTools.execute(app, tc.name, tc.arguments)
                    } else {
                        PhoneTools.Outcome("✗ ${tc.name} isn't available offline",
                            JSONObject().put("ok", false).put("error", "Not available on the phone").toString())
                    }
                    addStored(convId, Role.TOOL, ActionButtons.attach(outcome.summary, outcome.button))
                    turn.add(JSONObject().put("role", "tool").put("tool_call_id", tc.id).put("name", tc.name)
                        .put("content", outcome.result))
                }
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            if (!stopRequested && gen == generation) {
                val why = if (e is java.io.IOException && e.message?.contains("brain") == true) e.message.orEmpty()
                    else "On-phone brain: " + (e.message ?: e.javaClass.simpleName)
                messages.add(UiMessage(UUID.randomUUID().toString(), Role.ERROR, why))
            }
            if (fromVoice && !stopRequested && app.settings.speakReplies) {
                app.speaker.speak("Sorry, my on-phone brain couldn't answer.")
            }
        } finally {
            if (gen == generation) {
                messages.removeAll { it.id.startsWith(STREAMING_PREFIX) }
                if (stopRequested) messages.add(UiMessage(UUID.randomUUID().toString(), Role.ERROR, "Stopped."))
                busy = false
                status = ""
            }
            app.store.touchConversation(convId, nextTs())
            reloadConversations()
            app.sync.request()   // goes through once the server is back
            if (fromVoice && finalReply.isNotEmpty() && !stopRequested && app.settings.followUp) {
                if (speakOut) main.post { app.speaker.whenDone { app.voice.listenNow(followUp = true) } }
                else app.voice.listenNow(followUp = true)
            }
        }
    }

    /**
     * Actions a small model wrote as text: <tool_call>{"name": …, "arguments": {…}}</tool_call>, or the
     * <function=name><parameter=x>…</parameter></function> form. Only phone actions are taken.
     */
    private fun writtenToolCalls(content: String): List<LlamaClient.ToolCall> {
        val phone = PhoneTools.definitions().let { d ->
            (0 until d.length()).mapNotNull { d.optJSONObject(it)?.optJSONObject("function")?.optString("name") }.toSet()
        }
        val out = mutableListOf<LlamaClient.ToolCall>()
        for (m in Regex("(?s)<tool_call>\\s*(\\{.*?\\})\\s*</tool_call>").findAll(content)) {
            try {
                val o = JSONObject(m.groupValues[1])
                val name = o.optString("name")
                val args = o.optJSONObject("arguments") ?: o.optJSONObject("parameters") ?: JSONObject()
                if (name in phone) out.add(LlamaClient.ToolCall("written-${out.size}", name, args.toString()))
            } catch (_: Exception) {
            }
        }
        for (m in Regex("(?s)<function=([\\w-]+)>(.*?)</function>").findAll(content)) {
            val name = m.groupValues[1]
            if (name !in phone) continue
            val args = JSONObject()
            for (pm in Regex("(?s)<parameter=([\\w-]+)>\\s*(.*?)\\s*</parameter>").findAll(m.groupValues[2])) {
                val v = pm.groupValues[2]
                args.put(pm.groupValues[1], v.toLongOrNull() ?: v.toBooleanStrictOrNull() ?: v)
            }
            out.add(LlamaClient.ToolCall("written-${out.size}", name, args.toString()))
        }
        return out
    }

    private fun stripWrittenCalls(text: String) = text
        .replace(Regex("(?s)<tool_call>.*?</tool_call>"), "")
        .replace(Regex("(?s)<function=[\\w-]+>.*?</function>"), "")
        .trim()

    /** Short instructions for the small on-phone model (the server's full instructions are too long for it). */
    private fun onPhoneSystemPrompt(mode: Mode, summary: String): String {
        val name = app.settings.assistantName.ifBlank { "Stella" }
        val memory = app.memory.promptSection().take(1500)
        return buildString {
            append("You are $name, the user's personal assistant, running as a small model on the user's phone. ")
            append("You CAN control this phone: when the user asks you to do something on it (open an app, set an ")
            append("alarm or timer, play music, call or text someone…), call the matching action you are given. Never ")
            append("say you can't do something an action does. You can't search the web or open the user's projects ")
            append("right now. Answer clearly and briefly; if you aren't sure about something, say so instead of guessing.")
            if (mode.id != GENERAL_MODE.id && mode.prompt.isNotBlank()) {
                append("\n\n## Current mode: ").append(mode.name).append('\n').append(mode.prompt.take(800))
            }
            if (memory.isNotBlank()) append("\n\n").append(memory)
            if (summary.isNotBlank()) append("\n\n## Earlier in this chat\n").append(summary.take(1500))
        }
    }

    private fun addStored(convId: String, role: Role, text: String, reasoning: String = "") {
        val ts = nextTs()
        val m = StoredMessage(UUID.randomUUID().toString(), convId, role, text, reasoning, ts, ts)
        app.store.saveMessage(m)
        if (convId == currentId) messages.add(m.toUi())
    }

    /** The Cancel/Undo button under a phone action: runs it, then notes on the line what happened (synced). */
    fun pressAction(messageId: String) {
        val convId = currentId ?: return
        val stored = app.store.messages(convId).firstOrNull { it.id == messageId } ?: return
        val (_, button) = ActionButtons.split(stored.text)
        if (button == null) return
        val outcome = PhoneTools.execute(app, button.tool, button.args)
        val text = ActionButtons.afterPress(stored.text, button, outcome.summary)
        app.store.saveMessage(stored.copy(text = text, updatedAt = nextTs()))
        updateMessage(messageId) { it.copy(text = text) }
        app.sync.request()
    }

    private fun updateMessage(id: String, change: (UiMessage) -> UiMessage) {
        val i = messages.indexOfFirst { it.id == id }
        if (i >= 0) messages[i] = change(messages[i])
    }

    /** Strictly increasing timestamps, so messages keep their order across devices. */
    private fun nextTs(): Long {
        val now = System.currentTimeMillis()
        lastTs = if (now > lastTs) now else lastTs + 1
        return lastTs
    }

    // ---- Prompt building ---------------------------------------------------------------------
    /**
     * Turns the stored chat into API messages. Past phone actions are folded into the
     * assistant's turn as notes, so a chat continued on another device keeps its context.
     */
    private fun buildHistory(list: List<UiMessage>): List<JSONObject> {
        val lastUserId = list.lastOrNull { it.role == Role.USER }?.id
        val out = mutableListOf<JSONObject>()
        val pending = StringBuilder()
        fun flush() {
            if (pending.isNotBlank()) {
                out.add(JSONObject().put("role", "assistant").put("content", pending.toString().trim()))
            }
            pending.clear()
        }
        for (m in list) {
            when (m.role) {
                Role.USER -> {
                    flush()
                    out.add(JSONObject().put("role", "user").put("content", userContent(m, m.id == lastUserId)))
                }
                Role.ASSISTANT -> if (m.text.isNotBlank() && !m.id.startsWith(STREAMING_PREFIX)) {
                    pending.append(m.text).append('\n')
                }
                Role.TOOL -> if (!m.text.startsWith("⇄")) pending.append("(action result: ")
                    .append(ActionButtons.strip(m.text).replace(DIAGRAM_REF, "[diagram shown]").trim())
                    .append(")\n")
                Role.ERROR, Role.SUMMARY -> {}
            }
        }
        flush()
        return out
    }

    /** Fallback for older servers without token counting: keep the last messages by count. */
    private fun trimByCount(out: List<JSONObject>): List<JSONObject> {
        if (out.size <= MAX_HISTORY) return out
        var start = out.size - MAX_HISTORY
        while (start < out.size && out[start].optString("role") != "user") start++
        return out.subList(start, out.size)
    }

    // ---- Context window ----------------------------------------------------------------------
    private class Prepared(
        val system: String,
        val history: List<JSONObject>,
        val needsRefresh: Boolean,
        val info: ContextInfo?,
        val tools: JSONArray,
        val think: Boolean,
    )

    private fun textOf(o: JSONObject): String {
        val c = o.opt("content")
        if (c is JSONArray) {
            return (0 until c.length()).joinToString(" ") { i ->
                c.optJSONObject(i)?.let { if (it.optString("type") == "text") it.optString("text") else "" }.orEmpty()
            }.trim()
        }
        return c?.toString().orEmpty()
    }

    /** The server's instant answer to the newest message, or null when the model should answer (or on any problem). */
    private suspend fun quickAnswer(convId: String): JSONObject? = withContext(Dispatchers.IO) {
        val text = app.store.messages(convId).lastOrNull { it.role == Role.USER }?.text?.trim().orEmpty()
        if (text.isEmpty() || text.length > 140 || text.contains('\n') || PHOTO_REF.containsMatchIn(text)) return@withContext null
        try {
            val now = ZonedDateTime.now().format(DateTimeFormatter.ISO_OFFSET_DATE_TIME)
            HubApi.quick(app.settings.serverUrl, app.settings.apiKey, text, now)
        } catch (_: Exception) {
            null   // older server, or no connection: the normal path reports any real problem
        }
    }

    /**
     * Builds what Stella will see: instructions (with the project and any earlier summary) and as
     * much recent history as fits. The server counts tokens exactly and picks relevant project files.
     */
    /**
     * Auto mode for a General chat: asks the server which mode fits the newest message, shows a chip when it
     * switches or suggests, and remembers the choice for follow-ups. Falls back to the last mode if the server
     * can't be reached.
     */
    private suspend fun autoMode(convId: String, fresh: Boolean): Mode {
        val forced = forcedMode.remove(convId).orEmpty()
        if (!fresh && forced.isEmpty()) return app.modes.get(autoActive[convId])
        val text = withContext(Dispatchers.IO) {
            app.store.messages(convId).map { it.toUi() }.lastOrNull { it.role == Role.USER }?.text
        }?.replace(PHOTO_REF, "")?.trim().orEmpty()
        val r = try {
            withContext(Dispatchers.IO) {
                HubApi.route(app.settings.serverUrl, app.settings.apiKey, JSONObject()
                    .put("chat_id", convId).put("text", text).put("level", app.settings.autoModes)
                    .put("forced", forced).put("current", autoActive[convId] ?: JSONObject.NULL))
            }
        } catch (_: Exception) {
            return app.modes.get(autoActive[convId])
        }
        val id = r.optString("mode", "general")
        autoActive[convId] = id
        val mode = app.modes.get(id)
        val why = r.optString("reason")
        if (r.optBoolean("switched") || forced.isNotEmpty()) {
            addStored(convId, Role.TOOL, "⇄ Auto: ${mode.name}" + if (why.isNotEmpty()) " ($why)" else "")
        } else if (!r.isNull("suggest") && r.optString("suggest").isNotEmpty()) {
            addStored(convId, Role.TOOL, "⇄ Suggest: ${r.optString("suggest_name")} (tap to redo in it)")
        }
        return mode
    }

    private suspend fun prepare(
        convId: String,
        projectId: String,
        images: Int,
        mode: Mode = modeOf(convId),
        fromVoice: Boolean = false,
        auto: Boolean = false,
    ): Prepared = withContext(Dispatchers.IO) {
        val list = app.store.messages(convId).map { it.toUi() }
        val lastSummary = list.indexOfLast { it.role == Role.SUMMARY }
        val summary = if (lastSummary >= 0) list[lastSummary].text else ""
        val history = buildHistory(list.drop(lastSummary + 1))
        val lastText = list.lastOrNull { it.role == Role.USER }?.text?.replace(PHOTO_REF, "").orEmpty()
        val sticky = synchronized(stickyTools) { stickyTools[convId]?.toSet().orEmpty() }
        val phoneNames = phoneToolsFor(lastText, fromVoice)?.let { it + sticky }
        val phoneTools = toolDefinitions(projectId.isNotEmpty(), mode, selected = emptyList(), phone = phoneNames)
        val baseSystem = systemPrompt("", summary, mode, "")
        val query = list.filter { it.role == Role.USER }.takeLast(2)
            .joinToString("\n") { it.text.replace(PHOTO_REF, "") }
        val plan = try {
            HubApi.context(app.settings.serverUrl, app.settings.apiKey, JSONObject()
                .put("project_id", projectId)
                .put("query", query)
                .put("fixed", baseSystem + phoneTools.toString())
                .put("images", images)
                .put("mode", mode.id)
                .put("mode_tools", mode.tools)
                .put("split", true)
                .put("sticky", JSONArray(sticky.toList()))
                .put("thinking", if (fromVoice) "auto" else thinkingPref(mode))
                .put("last", lastText)
                .put("chat_id", convId)
                .put("auto", auto)
                .put("messages", JSONArray().apply {
                    history.forEach { put(JSONObject().put("role", it.optString("role")).put("content", textOf(it))) }
                }))
        } catch (_: Exception) {
            null
        }
        if (plan == null) {
            return@withContext Prepared(systemPrompt("", summary, mode, app.memory.promptSection()),
                withTurnContext(trimByCount(history), if (fromVoice) app.modes.prompts.voiceStyle else ""), false, null,
                toolDefinitions(projectId.isNotEmpty(), mode, selected = null, phone = phoneNames),
                think = !fromVoice && thinkingPref(mode) == "on")
        }
        // The server picks which of its tools fit this message (each tool costs context space)
        val chosen = plan.optJSONArray("tools")?.let { arr -> (0 until arr.length()).map { arr.optString(it) } }

        val nCtx = plan.optInt("n_ctx", 8192)
        val limit = nCtx - plan.optInt("reply_reserve", 1024)
        val projectTokens = plan.optInt("project_tokens")
        val used = plan.optInt("fixed_tokens") + projectTokens + plan.optInt("history_tokens")
        // Auto mode: earlier topics in other modes are left out (the server sends a short note about them)
        val drop = plan.optJSONArray("drop")?.let { arr -> (0 until arr.length()).map { arr.optInt(it) }.toSet() }.orEmpty()
        val kept = if (drop.isEmpty()) history else history.filterIndexed { i, _ -> i !in drop }
        var start = plan.optInt("keep_from", 0).coerceIn(0, kept.size)
        while (start < kept.size && kept[start].optString("role") != "user") start++
        if (start >= kept.size) start = kept.indexOfLast { it.optString("role") == "user" }.coerceAtLeast(0)
        val userTurns = kept.count { it.optString("role") == "user" }
        // Newer servers keep the instructions stable (so the model server can reuse its work on them) and
        // send what changes per message (relevant memories, file excerpts) to attach to the newest message.
        val memory = if (plan.has("memory_context")) plan.optString("memory_context") else app.memory.promptSection()
        Prepared(
            system = systemPrompt(plan.optString("project_context"), summary, mode, memory),
            history = withTurnContext(kept.subList(start, kept.size),
                plan.optString("turn_context") + if (fromVoice) "\n" + app.modes.prompts.voiceStyle else ""),
            needsRefresh = userTurns >= 2 && (start > 0 || used > limit * REFRESH_AT),
            info = ContextInfo(used, limit, nCtx, projectTokens),
            tools = toolDefinitions(projectId.isNotEmpty(), mode, selected = chosen, phone = phoneNames),
            think = if (plan.has("think")) plan.optBoolean("think") else thinkingPref(mode) == "on",
        )
    }

    /**
     * Puts the current time and per-message context in front of the newest user message only. Keeping these
     * out of the instructions means the start of the prompt stays the same between messages, so the model
     * server doesn't have to re-read the whole chat each time (much faster on a CPU).
     */
    private fun withTurnContext(history: List<JSONObject>, extra: String): List<JSONObject> {
        val i = history.indexOfLast { it.optString("role") == "user" }
        if (i < 0) return history
        val now = ZonedDateTime.now().format(DateTimeFormatter.ofPattern("EEEE, yyyy-MM-dd HH:mm 'UTC'xxx (VV)", Locale.ENGLISH))
        val block = buildString {
            append("[Automatic context, not written by the user]\nCurrent time: ").append(now)
            if (extra.isNotBlank()) append("\n").append(extra.trim())
            append("\n[End of context]\n\n")
        }
        val msg = JSONObject(history[i].toString())
        when (val c = msg.opt("content")) {
            is JSONArray -> {
                val first = (0 until c.length()).firstOrNull { c.optJSONObject(it)?.optString("type") == "text" }
                if (first != null) c.getJSONObject(first).put("text", block + c.getJSONObject(first).optString("text"))
            }
            else -> msg.put("content", block + (c?.toString() ?: ""))
        }
        return history.toMutableList().also { it[i] = msg }
    }

    /**
     * Phone actions this message might need. Voice commands get all of them (they're usually actions);
     * typed messages only the ones whose keywords appear, since every tool description costs context.
     */
    private fun phoneToolsFor(text: String, fromVoice: Boolean): Set<String>? = PhoneToolPicker.pick(text, fromVoice)

    private fun rememberTools(convId: String, tools: JSONArray) {
        val names = (0 until tools.length()).mapNotNull { tools.optJSONObject(it)?.optJSONObject("function")?.optString("name") }
        synchronized(stickyTools) { stickyTools.getOrPut(convId) { mutableSetOf() }.addAll(names) }
    }

    /** Re-measures the open chat's context use (for the meter). */
    fun updateMeter() {
        val id = currentId ?: return
        if (app.settings.apiKey.isBlank()) return
        meterJob?.cancel()
        meterJob = app.scope.launch {
            val projectId = conversations.firstOrNull { it.id == id }?.projectId.orEmpty()
            val p = prepare(id, projectId, 0)
            if (id == currentId && !busy && p.info != null) context = p.info
        }
    }

    /**
     * Refresh: Stella summarizes the chat so far and continues from the summary, freeing her memory.
     * All messages stay visible and synced; only what's sent to the model shrinks.
     */
    fun refreshContext() {
        if (busy) return
        val convId = currentId ?: return
        stopRequested = false
        busy = true
        status = "Refreshing context…"
        val gen = generation
        job = app.scope.launch {
            try {
                if (!compact(convId, keepUserTurns = 0) && contextNotice == null) {
                    contextNotice = "Nothing new to summarize yet."
                }
            } finally {
                if (gen == generation) {
                    busy = false
                    status = ""
                    updateMeter()
                }
            }
        }
    }

    /**
     * Summarizes everything since the last summary, except the last [keepUserTurns] exchanges, and
     * stores the summary as a message placed just before the part that's kept (synced like any message).
     */
    private suspend fun compact(convId: String, keepUserTurns: Int): Boolean {
        val stored = withContext(Dispatchers.IO) { app.store.messages(convId) }
        val last = stored.indexOfLast { it.role == Role.SUMMARY }
        val after = stored.drop(last + 1)
        val userIdx = after.indices.filter { after[it].role == Role.USER }
        var k = minOf(keepUserTurns, userIdx.size)
        while (k > 1 && userIdx[userIdx.size - k] == 0) k--
        val cut = if (k == 0) after.size else userIdx[userIdx.size - k]
        val part = after.take(cut)
        if (part.none { it.role == Role.USER || it.role == Role.ASSISTANT }) return false
        val arr = JSONArray()
        part.forEach { m ->
            arr.put(JSONObject()
                .put("role", StoredMessage.roleName(m.role))
                .put("content", m.text.replace(PHOTO_REF, "[photo]").replace(DIAGRAM_REF, "[diagram]")))
        }
        val previous = if (last >= 0) stored[last].text else ""
        val summary = try {
            withContext(Dispatchers.IO) {
                HubApi.summarize(app.settings.serverUrl, app.settings.apiKey, previous, arr, modeOf(convId).style)
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            contextNotice = "Couldn't refresh the context: ${friendlyError(e)}"
            return false
        }
        if (summary.isBlank()) return false
        val created = if (cut < after.size) {
            val next = after[cut].createdAt
            val prev = part.last().createdAt
            if (next - prev >= 2) (prev + next) / 2 else next - 1
        } else nextTs()
        val m = StoredMessage(UUID.randomUUID().toString(), convId, Role.SUMMARY, summary.trim(), "", created, nextTs())
        withContext(Dispatchers.IO) { app.store.saveMessage(m) }
        if (convId == currentId) loadMessages(convId)
        contextNotice = null
        app.sync.request()
        return true
    }

    /**
     * Phone tools plus server tools. [selected] = the server tools the server chose for this message
     * (empty = phone tools only, null = older server: all, filtered here by project and mode).
     */
    private fun toolDefinitions(inProject: Boolean, mode: Mode, selected: List<String>?, phone: Set<String>? = null): JSONArray =
        JSONArray().apply {
        val server = ServerTools.definitions()
        val serverPicked = mutableListOf<Any>()
        val serverNames = mutableSetOf<String>()
        for (i in 0 until server.length()) {
            val name = server.optJSONObject(i)?.optJSONObject("function")?.optString("name").orEmpty()
            val keep = if (selected != null) name in selected else
                !(!inProject && name in PROJECT_TOOLS) && !(mode.tools == "minimal" && name !in MINIMAL_SERVER_TOOLS)
            if (keep) {
                serverPicked.add(server.get(i))
                serverNames.add(name)
            }
        }
        val phoneFilter = phone
        val phoneDefs = PhoneTools.definitions()
        for (i in 0 until phoneDefs.length()) {
            val name = phoneDefs.optJSONObject(i)?.optJSONObject("function")?.optString("name").orEmpty()
            // The server's real web search replaces the phone's "open a search in the browser"
            if (name in serverNames || (name == "web_search" && ServerTools.has("web_search"))) continue
            if (mode.tools == "minimal" && name !in MINIMAL_PHONE_TOOLS) continue
            if (phoneFilter != null && name !in phoneFilter) continue
            put(phoneDefs.get(i))
        }
        serverPicked.forEach { put(it) }
    }

    /** Text, or text + images (OpenAI format) for the newest message with photos. */
    private fun userContent(m: UiMessage, withImages: Boolean): Any {
        val ids = PHOTO_REF.findAll(m.text).map { it.groupValues[1] }.toList()
        val text = m.text.replace(PHOTO_REF, "").trim()
        if (ids.isEmpty()) return text
        // The id lets server tools use the photo (the 3D Modeler's reference pictures and photo-to-3D).
        val tags = ids.joinToString(" ") { "[photo $it]" }
        if (!withImages) return "$text $tags".trim()
        val parts = JSONArray()
        parts.put(JSONObject().put("type", "text").put("text", (text.ifEmpty { "(The user sent a photo.)" } + " " + tags).trim()))
        for (id in ids) {
            val bytes = try {
                MediaCache.bytes(app, "image:$id")
            } catch (_: Exception) {
                null
            } ?: continue
            val b64 = android.util.Base64.encodeToString(bytes, android.util.Base64.NO_WRAP)
            parts.put(JSONObject().put("type", "image_url")
                .put("image_url", JSONObject().put("url", "data:image/jpeg;base64,$b64")))
        }
        return parts
    }

    private fun buildRequest(
        system: String,
        tools: JSONArray,
        base: List<JSONObject>,
        turn: List<JSONObject>,
        mode: Mode,
        thinking: Boolean,
    ): JSONObject {
        val all = JSONArray()
        all.put(JSONObject().put("role", "system").put("content", system))
        base.forEach { all.put(it) }
        turn.forEach { all.put(it) }
        // Qwen's recommended sampling for Qwen3.5 (model card): precise for code, a presence penalty elsewhere
        // to avoid the repetition loops quantized models can fall into. A mode's creativity overrides temperature.
        val code = mode.id in setOf("programmer", "electronics", "modeler", "cad", "pcb", "reverse")
        val temperature = mode.temperature ?: if (thinking) (if (code) 0.6 else 1.0) else 0.7
        return JSONObject()
            .put("model", "local")
            .put("messages", all)
            .put("tools", tools)
            .put("chat_template_kwargs", JSONObject().put("enable_thinking", thinking))
            .put("temperature", temperature)
            .put("top_p", if (thinking) 0.95 else 0.8)
            .put("top_k", 20)
            .put("min_p", 0.0)
            .put("presence_penalty", if (code) 0.0 else 1.5)
    }

    /** "on"/"off"/"auto": the chat's mode decides first, then the Settings choice. */
    private fun thinkingPref(mode: Mode): String = when (mode.thinking) {
        "on", "off" -> mode.thinking
        else -> app.settings.thinkingMode
    }

    /** Stella's instructions: the server's shared text (see Prompts) plus this chat's mode, memories, project and summary. */
    private fun systemPrompt(project: String, summary: String, mode: Mode, memory: String): String {
        val name = app.settings.assistantName.ifBlank { "Stella" }
        val p = app.modes.prompts
        return p.instructions.replace("{name}", name) +
            (if (mode.prompt.isBlank()) "" else "\n\n## Current mode: ${mode.name}\n${mode.prompt}" +
                (if (p.modeNote.isBlank()) "" else "\n${p.modeNote}")) +
            (if (memory.isBlank()) "" else "\n\n$memory") +
            (if (project.isBlank()) "" else "\n\n$project") +
            (if (summary.isBlank()) "" else "\n\n## Earlier in this chat\n${p.summaryIntro}\n$summary")
    }

    private fun stripThink(text: String): String =
        text.replace(Regex("<think>[\\s\\S]*?(</think>|$)"), "").trimStart()

    private fun titleFrom(text: String): String {
        val oneLine = text.replace(Regex("\\s+"), " ").trim()
        return if (oneLine.length <= 48) oneLine else oneLine.take(47).trimEnd() + "…"
    }

    fun friendlyError(e: Exception): String = friendlyErrorText(e, app.settings.serverUrl)

    companion object {
        private val ACKS = listOf("One sec, let me check.", "Let me look that up.", "On it, one moment.", "Just a moment.")
        val PHOTO_REF = Regex("!\\[[^\\]]*\\]\\(image:([0-9a-f]{16})\\)")
        val DIAGRAM_REF = Regex("!\\[[^\\]]*\\]\\(diagram:[0-9a-f]+\\)")
        private const val MAX_TOOL_ROUNDS = 6
        /** Rounds of phone actions the on-phone brain may take before it must answer. */
        private const val PHONE_TOOL_ROUNDS = 3
        /** A reply that runs out of room is continued at most this many times. */
        private const val MAX_CONTINUES = 2
        private const val CONTINUE_PROMPT = "(Automatic: your previous reply was cut off because your memory filled " +
            "up. Continue it exactly where it stopped, without repeating anything or adding a preamble.)"
        private const val MAX_HISTORY = 24
        /** Modes where the server may answer simple requests itself. */
        private val QUICK_MODES = setOf("general", "programmer", "electronics")

        /** Refresh the context automatically once it is this full. */
        private const val REFRESH_AT = 0.85f
        val PROJECT_TOOLS = setOf("project_note", "project_search")
        /** Server tools kept in "minimal" modes such as Writer. */
        private val MINIMAL_SERVER_TOOLS = setOf("remember", "forget", "project_note", "project_search", "library_search",
            "set_reminder", "add_to_list", "web_search", "fetch_page")
        private val MINIMAL_PHONE_TOOLS = setOf("set_alarm", "set_timer", "open_app", "open_url", "cancel_alarm",
            "media_control", "play_music")
        private const val STREAMING_PREFIX = "streaming-"
    }
}
