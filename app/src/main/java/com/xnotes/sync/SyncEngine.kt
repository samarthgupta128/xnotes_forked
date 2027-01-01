package com.xnotes.sync

import android.content.Context
import android.net.Uri
import android.os.Build
import android.util.Base64
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.io.RandomAccessFile
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.security.MessageDigest
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.zip.GZIPInputStream
import java.util.zip.GZIPOutputStream

/**
 * Coordinates bidirectional FastCDC delta sync between this Android device's
 * active notes folder and the XNotes Private Cloud Hub (Linux / Windows).
 *
 * Non-blocking and purely opt-in: does nothing until paired by the user.
 */
class SyncEngine private constructor(private val appContext: Context) {

    data class SyncReport(
        val pulled: Int = 0,
        val pushed: Int = 0,
        val deletedLocal: Int = 0,
        val deletedRemote: Int = 0,
        val conflicts: Int = 0,
        val bytesTransferred: Long = 0L,
        val bytesSaved: Long = 0L,
    )

    private val store = SyncStore(appContext)
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val syncLock = Any()
    private val tmpDir = File(appContext.cacheDir, "xnotes_sync_tmp").apply { mkdirs() }

    private var debounceJob: Job? = null
    private var lastAutoPullMs = 0L

    var isPaired by mutableStateOf(store.getMeta("token").isNotEmpty())
        private set
    var hubUrl by mutableStateOf(store.getMeta("hub_url"))
        private set
    var hubName by mutableStateOf(store.getMeta("hub_name"))
        private set
    var autoSync by mutableStateOf(store.getMeta("auto_sync", "true") != "false")
        private set
    var mirrorMode by mutableStateOf(store.getMeta("mirror_mode", "true") != "false")
        private set
    var isSyncing by mutableStateOf(false)
        private set
    var lastSummary by mutableStateOf(store.getMeta("last_summary"))
        private set
    var lastError by mutableStateOf<String?>(null)
        private set
    var discoveredHubs by mutableStateOf<List<LanDiscovery.DiscoveredHub>>(emptyList())
        private set

    /** Callback on Main thread whenever remote changes modified the local SAF folder. */
    var onWorkspaceUpdated: (() -> Unit)? = null

    fun setAutoSyncEnabled(enabled: Boolean) {
        autoSync = enabled
        store.setMeta("auto_sync", if (enabled) "true" else "false")
    }

    fun setMirrorModeEnabled(enabled: Boolean) {
        mirrorMode = enabled
        store.setMeta("mirror_mode", if (enabled) "true" else "false")
    }

    fun scanWifiHubs() {
        scope.launch {
            val found = LanDiscovery.scan(timeoutMs = 3500)
            withContext(Dispatchers.Main) {
                discoveredHubs = found
            }
        }
    }

    fun disconnect() {
        debounceJob?.cancel()
        store.setMeta("token", "")
        store.setMeta("hub_url", "")
        store.setMeta("fallback_lan_url", "")
        store.setMeta("hub_name", "")
        store.setMeta("last_summary", "")
        store.clearSyncProgress()
        isPaired = false
        hubUrl = ""
        hubName = ""
        lastSummary = ""
        lastError = null
    }

    /**
     * Pair using either (hubUrl, 6-digit code) OR a pasted `xnotes://pair?...` URI,
     * then immediately perform an initial bidirectional sync if [browseRoot] is set.
     */
    fun pairAndSync(rawUrl: String, rawCodeOrUri: String, browseRoot: String?) {
        scope.launch {
            withContext(Dispatchers.Main) {
                isSyncing = true
                lastError = null
            }
            try {
                val (primaryUrl, fallbackLan, code) = parsePairInput(rawUrl, rawCodeOrUri)
                require(primaryUrl.isNotEmpty()) { "Enter a Hub URL or xnotes://pair URI" }
                require(code.isNotEmpty()) { "Enter the 6-digit pairing code" }

                val deviceName = "${Build.MANUFACTURER} ${Build.MODEL}".trim().ifEmpty { "Android" }
                val body = JSONObject()
                    .put("code", code)
                    .put("device_id", store.deviceId())
                    .put("device_name", deviceName)
                    .put("platform", "android")

                val targetUrl = tryReachableUrl(primaryUrl, fallbackLan)
                    ?: throw IllegalStateException("Cannot reach $primaryUrl (check Tailscale or Wi-Fi)")

                val (status, respRaw) = httpRequest("POST", "$targetUrl/api/v1/pair", body.toString().toByteArray(Charsets.UTF_8), auth = false)
                val resp = JSONObject(String(respRaw, Charsets.UTF_8))
                if (status != 200) {
                    throw IllegalStateException(resp.optString("error", "Pairing failed ($status)"))
                }

                val token = resp.getString("token")
                val pairedName = resp.optString("hub_name", "XNotes Hub")
                store.setMeta("hub_url", primaryUrl)
                store.setMeta("fallback_lan_url", fallbackLan)
                store.setMeta("token", token)
                store.setMeta("hub_name", pairedName)
                store.clearSyncProgress()

                withContext(Dispatchers.Main) {
                    hubUrl = primaryUrl
                    hubName = pairedName
                    isPaired = true
                }

                if (!browseRoot.isNullOrEmpty()) {
                    val report = runSyncBlocking(browseRoot)
                    publishSuccess(report)
                } else {
                    withContext(Dispatchers.Main) {
                        lastSummary = "Paired (choose a notes folder to sync)"
                        isSyncing = false
                    }
                }
            } catch (t: Throwable) {
                if (t is kotlinx.coroutines.CancellationException) throw t
                withContext(Dispatchers.Main) {
                    lastError = t.message ?: "Pairing failed"
                    isSyncing = false
                }
            }
        }
    }

    fun syncNow(browseRoot: String?) {
        if (!isPaired || browseRoot.isNullOrEmpty()) return
        scope.launch {
            withContext(Dispatchers.Main) {
                isSyncing = true
                lastError = null
            }
            try {
                val report = runSyncBlocking(browseRoot)
                publishSuccess(report)
            } catch (t: Throwable) {
                if (t is kotlinx.coroutines.CancellationException) throw t
                withContext(Dispatchers.Main) {
                    lastError = t.message ?: "Sync failed"
                    isSyncing = false
                }
            }
        }
    }

    /** Called after saving/deleting/renaming a note in [Editor]. Debounced & non-blocking. */
    fun schedulePush(browseRoot: String?) {
        if (!isPaired || !autoSync || browseRoot.isNullOrEmpty()) return
        debounceJob?.cancel()
        debounceJob = scope.launch {
            delay(1800L)
            try {
                withContext(Dispatchers.Main) {
                    isSyncing = true
                    lastError = null
                }
                val report = runSyncBlocking(browseRoot)
                publishSuccess(report)
            } catch (t: Throwable) {
                if (t is kotlinx.coroutines.CancellationException) throw t
                withContext(Dispatchers.Main) {
                    lastError = t.message
                    isSyncing = false
                }
            }
        }
    }

    /** Called when Home Explorer opens; throttled to avoid redundant network hits. */
    fun maybeAutoPull(browseRoot: String?) {
        if (!isPaired || !autoSync || browseRoot.isNullOrEmpty()) return
        val now = System.currentTimeMillis()
        if (now - lastAutoPullMs < 8_000L) return
        lastAutoPullMs = now
        syncNow(browseRoot)
    }

    private suspend fun publishSuccess(report: SyncReport) {
        val summary = buildString {
            if (mirrorMode) {
                append("Mirrored ↑${report.pushed}")
                if (report.deletedRemote > 0) append(" 🗑${report.deletedRemote}")
            } else {
                append("↓${report.pulled} ↑${report.pushed}")
                if (report.deletedLocal + report.deletedRemote > 0) {
                    append(" 🗑${report.deletedLocal + report.deletedRemote}")
                }
                if (report.conflicts > 0) append(" ⚠${report.conflicts}")
            }
            if (report.bytesSaved > 0L) append(" · saved ${formatBytes(report.bytesSaved)}")
        }
        store.setMeta("last_summary", summary)
        withContext(Dispatchers.Main) {
            lastSummary = summary
            lastError = null
            isSyncing = false
            if (report.pulled > 0 || report.deletedLocal > 0 || report.conflicts > 0) {
                onWorkspaceUpdated?.invoke()
            }
        }
    }

    private fun runSyncBlocking(browseRoot: String): SyncReport = synchronized(syncLock) {
        val token = store.getMeta("token")
        val primary = store.getMeta("hub_url")
        val fallback = store.getMeta("fallback_lan_url")
        require(token.isNotEmpty() && primary.isNotEmpty()) { "Not paired" }

        val activeBase = tryReachableUrl(primary, fallback)
            ?: throw IllegalStateException("Hub unreachable over Tailscale or Wi-Fi")

        val ws = SafWorkspace(appContext, browseRoot)
        if (store.getMeta("mirror_mode", "true") != "false") {
            return@synchronized runMirrorPushBlocking(activeBase, token, ws)
        }
        var localMap = ws.listFiles()
        val lastSeq = store.getMeta("remote_last_seq", "0").toLongOrNull() ?: 0L

        var pulled = 0
        var pushed = 0
        var deletedLocal = 0
        var deletedRemote = 0
        var conflicts = 0
        var bytesTransferred = 0L
        var bytesSaved = 0L

        // 1. Pull remote changes since lastSeq
        val (stChg, rawChg) = httpRequest("GET", "$activeBase/api/v1/changes?since=$lastSeq", token = token)
        if (stChg != 200) throw IllegalStateException("Sync failed (HTTP $stChg)")
        val chgObj = JSONObject(String(rawChg, Charsets.UTF_8))
        val remoteSeq = chgObj.optLong("current_seq", lastSeq)
        val changes = chgObj.optJSONArray("changes") ?: JSONArray()

        for (i in 0 until changes.length()) {
            val item = changes.getJSONObject(i)
            val relPath = item.getString("path")
            if (!ws.isSyncableName(relPath.substringAfterLast('/'))) continue
            val seq = item.optLong("seq", remoteSeq)
            val deleted = item.optBoolean("deleted", false)
            val remoteSha = item.optString("sha256", "")

            val localEntry = localMap[relPath]
            val fState = store.getFileState(relPath)

            if (deleted) {
                if (localEntry != null) {
                    val localSha = computeSafSha256(ws, localEntry)
                    if (fState != null && fState.syncedSha256 == localSha) {
                        if (ws.deleteEntry(localEntry)) deletedLocal++
                        store.putFileState(SyncStore.FileState(relPath, "", seq, 0L, 0L, emptyList(), true))
                    }
                } else {
                    store.putFileState(SyncStore.FileState(relPath, "", seq, 0L, 0L, emptyList(), true))
                }
                continue
            }

            // Copy existing local file to temp once if present (used for SHA check, conflict check, & delta chunk reuse)
            val localTmp = File.createTempFile("local", ".bin", tmpDir)
            try {
                var localHasFile = false
                var localSha = ""
                var localChunks: List<FastCdc.ChunkMeta> = emptyList()
                if (localEntry != null && ws.copyToTemp(localEntry.uri, localTmp)) {
                    localHasFile = true
                    val fc = localTmp.inputStream().use { FastCdc.chunkStream(it) }
                    localSha = fc.fullSha256
                    localChunks = fc.chunks
                    if (localSha == remoteSha) {
                        store.putFileState(
                            SyncStore.FileState(relPath, remoteSha, seq, localEntry.modified, localEntry.size, localChunks, false),
                        )
                        continue
                    }
                    if (fState == null || (fState.syncedSha256.isNotEmpty() && fState.syncedSha256 != localSha)) {
                        // Offline edit on both sides: preserve local file as conflict sibling!
                        val conflictPath = conflictPathFor(relPath)
                        ws.writeFile(conflictPath, localTmp)
                        conflicts++
                    }
                }

                // Fetch remote chunk manifest
                val qPath = URLEncoder.encode(relPath, "UTF-8")
                val (stMan, rawMan) = httpRequest("GET", "$activeBase/api/v1/files/chunks?path=$qPath", token = token)
                if (stMan != 200) throw IllegalStateException("Fetch manifest failed ($stMan)")
                val man = JSONObject(String(rawMan, Charsets.UTF_8))
                val totalSize = man.optLong("size", 0L)
                val rChunksArr = man.getJSONArray("chunks")
                val rChunks = ArrayList<FastCdc.ChunkMeta>(rChunksArr.length())
                for (j in 0 until rChunksArr.length()) {
                    val o = rChunksArr.getJSONObject(j)
                    rChunks.add(FastCdc.ChunkMeta(o.getString("sha256"), o.getLong("offset"), o.getInt("length")))
                }

                val localChunkLookup = HashMap<String, FastCdc.ChunkMeta>()
                if (localHasFile) {
                    for (lc in localChunks) localChunkLookup[lc.sha256] = lc
                }

                val missing = ArrayList<String>()
                val seenMissing = HashSet<String>()
                for (rc in rChunks) {
                    if (!localChunkLookup.containsKey(rc.sha256) && seenMissing.add(rc.sha256)) {
                        missing.add(rc.sha256)
                    }
                }

                val fetched = HashMap<String, ByteArray>()
                var batchIdx = 0
                while (batchIdx < missing.size) {
                    val end = minOf(batchIdx + 48, missing.size)
                    val arr = JSONArray()
                    for (k in batchIdx until end) arr.put(missing[k])
                    val (stF, rawF) = httpRequest(
                        "POST",
                        "$activeBase/api/v1/chunks/fetch",
                        JSONObject().put("hashes", arr).toString().toByteArray(Charsets.UTF_8),
                        token = token,
                    )
                    if (stF != 200) throw IllegalStateException("Fetch chunks failed ($stF)")
                    val respF = JSONObject(String(rawF, Charsets.UTF_8)).getJSONObject("chunks")
                    val keys = respF.keys()
                    while (keys.hasNext()) {
                        val h = keys.next()
                        val gz = Base64.decode(respF.getString(h), Base64.DEFAULT)
                        val bytes = gunzip(gz)
                        if (FastCdc.sha256Hex(bytes) != h) throw IllegalStateException("Downloaded chunk hash mismatch")
                        fetched[h] = bytes
                        bytesTransferred += bytes.size
                    }
                    batchIdx = end
                }

                // Assemble new file atomically into temp, verify full SHA-256, then write to SAF
                val assembled = File.createTempFile("pull", ".bin", tmpDir)
                try {
                    val fullMd = MessageDigest.getInstance("SHA-256")
                    val raf = if (localHasFile) RandomAccessFile(localTmp, "r") else null
                    try {
                        FileOutputStream(assembled).use { out ->
                            for (rc in rChunks) {
                                val data = fetched[rc.sha256] ?: run {
                                    val lc = localChunkLookup[rc.sha256]
                                        ?: throw IllegalStateException("Missing chunk ${rc.sha256}")
                                    val buf = ByteArray(lc.length)
                                    raf!!.seek(lc.offset)
                                    raf.readFully(buf)
                                    buf
                                }
                                out.write(data)
                                fullMd.update(data)
                            }
                            out.flush()
                        }
                    } finally {
                        raf?.close()
                    }
                    val actualSha = FastCdc.toHex(fullMd.digest())
                    if (actualSha != remoteSha) throw IllegalStateException("Assembled SHA-256 mismatch for $relPath")
                    if (!ws.validateFile(assembled, relPath)) throw IllegalStateException("Pulled file invalid: $relPath")

                    val writtenEntry = ws.writeFile(relPath, assembled)
                    store.putFileState(
                        SyncStore.FileState(relPath, remoteSha, seq, writtenEntry.modified, writtenEntry.size, rChunks, false),
                    )
                    pulled++
                    bytesSaved += maxOf(0L, totalSize - fetched.values.sumOf { it.size.toLong() })
                } finally {
                    assembled.delete()
                }
            } finally {
                localTmp.delete()
            }
        }

        // 2. Push local creations/modifications/deletions
        localMap = ws.listFiles()
        val states = store.listFileStates()
        val allPaths = (localMap.keys + states.keys).toSortedSet()

        for (relPath in allPaths) {
            val entry = localMap[relPath]
            val fState = states[relPath]

            if (entry == null) {
                if (fState != null && !fState.deleted && fState.syncedSha256.isNotEmpty()) {
                    val delBody = JSONObject()
                        .put("path", relPath)
                        .put("parent_sha256", fState.syncedSha256)
                        .put("origin_device", Build.MODEL ?: "android")
                    val (stD, rawD) = httpRequest("POST", "$activeBase/api/v1/files/delete", delBody.toString().toByteArray(Charsets.UTF_8), token = token)
                    if (stD == 200) {
                        val resD = JSONObject(String(rawD, Charsets.UTF_8))
                        val seqD = resD.optJSONObject("entry")?.optLong("seq", remoteSeq) ?: remoteSeq
                        store.putFileState(SyncStore.FileState(relPath, "", seqD, 0L, 0L, emptyList(), true))
                        if (resD.optString("status") == "deleted") deletedRemote++
                    }
                }
                continue
            }

            if (fState != null && !fState.deleted && fState.localModified == entry.modified && fState.localSize == entry.size && entry.modified > 0L) {
                continue
            }

            val tmp = File.createTempFile("push", ".bin", tmpDir)
            try {
                if (!ws.copyToTemp(entry.uri, tmp)) continue
                if (!ws.validateFile(tmp, relPath)) continue
                val fc = tmp.inputStream().use { FastCdc.chunkStream(it) }

                if (fState != null && !fState.deleted && fState.syncedSha256 == fc.fullSha256) {
                    store.putFileState(fState.copy(localModified = entry.modified, localSize = entry.size, chunks = fc.chunks))
                    continue
                }

                val parentSha = if (fState != null && !fState.deleted) fState.syncedSha256 else ""
                val chunksJson = JSONArray().apply {
                    for (c in fc.chunks) {
                        put(JSONObject().put("sha256", c.sha256).put("offset", c.offset).put("length", c.length))
                    }
                }
                val planBody = JSONObject()
                    .put("path", relPath)
                    .put("parent_sha256", parentSha)
                    .put("new_sha256", fc.fullSha256)
                    .put("chunks", chunksJson)
                val (stP, rawP) = httpRequest("POST", "$activeBase/api/v1/sync/plan", planBody.toString().toByteArray(Charsets.UTF_8), token = token)
                if (stP != 200) throw IllegalStateException("sync/plan failed ($stP)")
                val plan = JSONObject(String(rawP, Charsets.UTF_8))
                if (plan.optString("status") == "up_to_date") {
                    val seqU = plan.optJSONObject("entry")?.optLong("seq", remoteSeq) ?: remoteSeq
                    store.putFileState(SyncStore.FileState(relPath, fc.fullSha256, seqU, entry.modified, entry.size, fc.chunks, false))
                    continue
                }

                val missingArr = plan.optJSONArray("missing_hashes") ?: JSONArray()
                val byHash = fc.chunks.associateBy { it.sha256 }
                var uploadedThisFile = 0L
                val missingList = ArrayList<String>(missingArr.length()).apply {
                    for (k in 0 until missingArr.length()) add(missingArr.getString(k))
                }

                if (missingList.isNotEmpty()) {
                    RandomAccessFile(tmp, "r").use { raf ->
                        var idx = 0
                        while (idx < missingList.size) {
                            val end = minOf(idx + 24, missingList.size)
                            val chunkMap = JSONObject()
                            for (k in idx until end) {
                                val h = missingList[k]
                                val cm = byHash[h] ?: continue
                                val raw = ByteArray(cm.length)
                                raf.seek(cm.offset)
                                raf.readFully(raw)
                                uploadedThisFile += raw.size
                                chunkMap.put(h, Base64.encodeToString(gzip(raw), Base64.NO_WRAP))
                            }
                            val (stU, _) = httpRequest(
                                "POST",
                                "$activeBase/api/v1/chunks/batch",
                                JSONObject().put("chunks", chunkMap).toString().toByteArray(Charsets.UTF_8),
                                token = token,
                            )
                            if (stU != 200) throw IllegalStateException("chunks/batch failed ($stU)")
                            idx = end
                        }
                    }
                }

                val commitBody = JSONObject()
                    .put("path", relPath)
                    .put("parent_sha256", parentSha)
                    .put("new_sha256", fc.fullSha256)
                    .put("chunks", chunksJson)
                    .put("origin_device", Build.MODEL ?: "android")
                val (stC, rawC) = httpRequest("POST", "$activeBase/api/v1/sync/commit", commitBody.toString().toByteArray(Charsets.UTF_8), token = token)
                if (stC != 200) throw IllegalStateException("sync/commit failed ($stC)")
                val commitRes = JSONObject(String(rawC, Charsets.UTF_8))
                val newSeq = commitRes.optJSONObject("entry")?.optLong("seq", remoteSeq) ?: remoteSeq
                if (commitRes.optString("status") == "conflict") {
                    conflicts++
                } else {
                    store.putFileState(SyncStore.FileState(relPath, fc.fullSha256, newSeq, entry.modified, entry.size, fc.chunks, false))
                }
                pushed++
                bytesTransferred += uploadedThisFile
                bytesSaved += maxOf(0L, fc.totalSize - uploadedThisFile)
            } finally {
                tmp.delete()
            }
        }

        val finalSeq = maxOf(lastSeq, remoteSeq)
        store.setMeta("remote_last_seq", finalSeq.toString())

        SyncReport(pulled, pushed, deletedLocal, deletedRemote, conflicts, bytesTransferred, bytesSaved)
    }

    /**
     * One-way Tablet -> PC mirror: NEVER downloads, modifies, or creates conflict copies on Tablet.
     * Clones Tablet's exact notes folder onto PC, using FastCDC delta chunks and deleting any extra
     * or conflicting files on PC.
     */
    private fun runMirrorPushBlocking(activeBase: String, token: String, ws: SafWorkspace): SyncReport {
        val (stFiles, rawFiles) = httpRequest("GET", "$activeBase/api/v1/files", token = token)
        if (stFiles != 200) throw IllegalStateException("Fetch PC file list failed (HTTP $stFiles)")
        val filesObj = JSONObject(String(rawFiles, Charsets.UTF_8))
        var remoteSeq = filesObj.optLong("current_seq", 0L)
        val remoteArr = filesObj.optJSONArray("files") ?: JSONArray()
        val remoteShaByPath = HashMap<String, String>(remoteArr.length())
        for (i in 0 until remoteArr.length()) {
            val o = remoteArr.getJSONObject(i)
            val p = o.getString("path")
            if (ws.isSyncableName(p.substringAfterLast('/'))) {
                remoteShaByPath[p] = o.optString("sha256", "")
            }
        }

        val localMap = ws.listFiles()
        var pushed = 0
        var deletedRemote = 0
        var bytesTransferred = 0L
        var bytesSaved = 0L

        for ((relPath, entry) in localMap) {
            val fState = store.getFileState(relPath)
            val remoteSha = remoteShaByPath[relPath]
            if (
                fState != null &&
                !fState.deleted &&
                fState.localModified == entry.modified &&
                fState.localSize == entry.size &&
                entry.modified > 0L &&
                remoteSha != null &&
                remoteSha == fState.syncedSha256
            ) {
                continue
            }

            val tmp = File.createTempFile("mirror", ".bin", tmpDir)
            try {
                if (!ws.copyToTemp(entry.uri, tmp)) continue
                if (!ws.validateFile(tmp, relPath)) continue
                val fc = tmp.inputStream().use { FastCdc.chunkStream(it) }

                if (remoteSha != null && remoteSha == fc.fullSha256) {
                    store.putFileState(SyncStore.FileState(relPath, fc.fullSha256, remoteSeq, entry.modified, entry.size, fc.chunks, false))
                    continue
                }

                val chunksJson = JSONArray().apply {
                    for (c in fc.chunks) {
                        put(JSONObject().put("sha256", c.sha256).put("offset", c.offset).put("length", c.length))
                    }
                }
                val planBody = JSONObject()
                    .put("path", relPath)
                    .put("parent_sha256", remoteSha ?: "")
                    .put("new_sha256", fc.fullSha256)
                    .put("chunks", chunksJson)
                    .put("force_mirror", true)
                val (stP, rawP) = httpRequest("POST", "$activeBase/api/v1/sync/plan", planBody.toString().toByteArray(Charsets.UTF_8), token = token)
                if (stP != 200) throw IllegalStateException("sync/plan failed ($stP)")
                val plan = JSONObject(String(rawP, Charsets.UTF_8))
                if (plan.optString("status") == "up_to_date") {
                    val seqU = plan.optJSONObject("entry")?.optLong("seq", remoteSeq) ?: remoteSeq
                    remoteSeq = maxOf(remoteSeq, seqU)
                    store.putFileState(SyncStore.FileState(relPath, fc.fullSha256, seqU, entry.modified, entry.size, fc.chunks, false))
                    continue
                }

                val missingArr = plan.optJSONArray("missing_hashes") ?: JSONArray()
                val byHash = fc.chunks.associateBy { it.sha256 }
                var uploadedThisFile = 0L
                val missingList = ArrayList<String>(missingArr.length()).apply {
                    for (k in 0 until missingArr.length()) add(missingArr.getString(k))
                }

                if (missingList.isNotEmpty()) {
                    RandomAccessFile(tmp, "r").use { raf ->
                        var idx = 0
                        while (idx < missingList.size) {
                            val end = minOf(idx + 24, missingList.size)
                            val chunkMap = JSONObject()
                            for (k in idx until end) {
                                val h = missingList[k]
                                val cm = byHash[h] ?: continue
                                val raw = ByteArray(cm.length)
                                raf.seek(cm.offset)
                                raf.readFully(raw)
                                uploadedThisFile += raw.size
                                chunkMap.put(h, Base64.encodeToString(gzip(raw), Base64.NO_WRAP))
                            }
                            val (stU, _) = httpRequest(
                                "POST",
                                "$activeBase/api/v1/chunks/batch",
                                JSONObject().put("chunks", chunkMap).toString().toByteArray(Charsets.UTF_8),
                                token = token,
                            )
                            if (stU != 200) throw IllegalStateException("chunks/batch failed ($stU)")
                            idx = end
                        }
                    }
                }

                val commitBody = JSONObject()
                    .put("path", relPath)
                    .put("parent_sha256", remoteSha ?: "")
                    .put("new_sha256", fc.fullSha256)
                    .put("chunks", chunksJson)
                    .put("origin_device", Build.MODEL ?: "android")
                    .put("force_mirror", true)
                val (stC, rawC) = httpRequest("POST", "$activeBase/api/v1/sync/commit", commitBody.toString().toByteArray(Charsets.UTF_8), token = token)
                if (stC != 200) throw IllegalStateException("sync/commit failed ($stC)")
                val commitRes = JSONObject(String(rawC, Charsets.UTF_8))
                val newSeq = commitRes.optJSONObject("entry")?.optLong("seq", remoteSeq) ?: remoteSeq
                remoteSeq = maxOf(remoteSeq, newSeq)
                store.putFileState(SyncStore.FileState(relPath, fc.fullSha256, newSeq, entry.modified, entry.size, fc.chunks, false))
                pushed++
                bytesTransferred += uploadedThisFile
                bytesSaved += maxOf(0L, fc.totalSize - uploadedThisFile)
            } finally {
                tmp.delete()
            }
        }

        // Delete any extra or conflicting files on PC that no longer exist on Tablet
        for ((remotePath, remoteSha) in remoteShaByPath) {
            if (localMap.containsKey(remotePath)) continue
            val delBody = JSONObject()
                .put("path", remotePath)
                .put("parent_sha256", remoteSha)
                .put("origin_device", Build.MODEL ?: "android")
                .put("force_mirror", true)
            val (stD, rawD) = httpRequest("POST", "$activeBase/api/v1/files/delete", delBody.toString().toByteArray(Charsets.UTF_8), token = token)
            if (stD == 200) {
                val resD = JSONObject(String(rawD, Charsets.UTF_8))
                val seqD = resD.optJSONObject("entry")?.optLong("seq", remoteSeq) ?: remoteSeq
                remoteSeq = maxOf(remoteSeq, seqD)
                store.putFileState(SyncStore.FileState(remotePath, "", seqD, 0L, 0L, emptyList(), true))
                if (resD.optString("status") == "deleted") deletedRemote++
            }
        }

        store.setMeta("remote_last_seq", remoteSeq.toString())
        return SyncReport(
            pulled = 0,
            pushed = pushed,
            deletedLocal = 0,
            deletedRemote = deletedRemote,
            conflicts = 0,
            bytesTransferred = bytesTransferred,
            bytesSaved = bytesSaved,
        )
    }

    private fun computeSafSha256(ws: SafWorkspace, entry: SafWorkspace.Entry): String {
        val tmp = File.createTempFile("sha", ".bin", tmpDir)
        return try {
            if (!ws.copyToTemp(entry.uri, tmp)) "" else tmp.inputStream().use { FastCdc.chunkStream(it).fullSha256 }
        } finally {
            tmp.delete()
        }
    }

    private fun conflictPathFor(relPath: String): String {
        val slash = relPath.lastIndexOf('/')
        val dir = if (slash >= 0) relPath.substring(0, slash + 1) else ""
        val file = if (slash >= 0) relPath.substring(slash + 1) else relPath
        val dot = file.lastIndexOf('.')
        val stem = if (dot > 0) file.substring(0, dot) else file
        val ext = if (dot > 0) file.substring(dot) else ""
        val stamp = SimpleDateFormat("yyyy-MM-dd_HH-mm-ss", Locale.US).format(Date())
        val dev = (Build.MODEL ?: "android").replace(Regex("[^A-Za-z0-9_-]"), "-").trim('-').ifEmpty { "android" }
        return "$dir$stem (conflict $dev $stamp)$ext"
    }

    private fun parsePairInput(rawUrl: String, rawCodeOrUri: String): Triple<String, String, String> {
        val uriText = when {
            rawCodeOrUri.trim().startsWith("xnotes://") -> rawCodeOrUri.trim()
            rawUrl.trim().startsWith("xnotes://") -> rawUrl.trim()
            else -> ""
        }
        if (uriText.isNotEmpty()) {
            val u = Uri.parse(uriText)
            val port = u.getQueryParameter("port")?.toIntOrNull() ?: 8420
            val ts = u.getQueryParameter("ts").orEmpty()
            val lan = u.getQueryParameter("lan").orEmpty()
            val code = u.getQueryParameter("code").orEmpty()
            val primary = if (ts.isNotEmpty()) "http://$ts:$port" else if (lan.isNotEmpty()) "http://$lan:$port" else ""
            val fallback = if (ts.isNotEmpty() && lan.isNotEmpty()) "http://$lan:$port" else ""
            return Triple(primary, fallback, code)
        }
        var cleanUrl = rawUrl.trim().trimEnd('/')
        if (cleanUrl.isNotEmpty() && !cleanUrl.startsWith("http://") && !cleanUrl.startsWith("https://")) {
            cleanUrl = "http://$cleanUrl"
        }
        if (cleanUrl.isNotEmpty() && !Regex(":\\d+$").containsMatchIn(cleanUrl)) {
            cleanUrl = "$cleanUrl:8420"
        }
        return Triple(cleanUrl, "", rawCodeOrUri.trim())
    }

    private fun tryReachableUrl(primary: String, fallback: String): String? {
        if (isReachable("$primary/api/v1/health")) return primary
        if (fallback.isNotEmpty() && isReachable("$fallback/api/v1/health")) return fallback
        return null
    }

    private fun isReachable(healthUrl: String): Boolean = runCatching {
        val conn = (URL(healthUrl).openConnection() as HttpURLConnection).apply {
            requestMethod = "GET"
            connectTimeout = 2500
            readTimeout = 2500
        }
        try {
            conn.responseCode == 200
        } finally {
            conn.disconnect()
        }
    }.getOrDefault(false)

    private fun httpRequest(
        method: String,
        urlStr: String,
        body: ByteArray? = null,
        token: String = "",
        auth: Boolean = true,
    ): Pair<Int, ByteArray> {
        val conn = (URL(urlStr).openConnection() as HttpURLConnection).apply {
            requestMethod = method
            connectTimeout = 10_000
            readTimeout = 30_000
            setRequestProperty("User-Agent", "XNotes-Android/0.1")
            if (auth && token.isNotEmpty()) {
                setRequestProperty("Authorization", "Bearer $token")
            }
            if (body != null) {
                doOutput = true
                setRequestProperty("Content-Type", "application/json")
            }
        }
        return try {
            if (body != null) {
                conn.outputStream.use { it.write(body) }
            }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val bytes = stream?.use { it.readBytes() } ?: ByteArray(0)
            code to bytes
        } finally {
            conn.disconnect()
        }
    }

    private fun gzip(data: ByteArray): ByteArray {
        val bos = ByteArrayOutputStream()
        GZIPOutputStream(bos).use { it.write(data) }
        return bos.toByteArray()
    }

    private fun gunzip(data: ByteArray): ByteArray =
        GZIPInputStream(ByteArrayInputStream(data)).use { it.readBytes() }

    private fun formatBytes(b: Long): String = when {
        b < 1024L -> "${b}B"
        b < 1024L * 1024L -> "${b / 1024L}KB"
        else -> String.format(Locale.US, "%.1fMB", b / (1024.0 * 1024.0))
    }

    companion object {
        @Volatile
        private var instance: SyncEngine? = null

        fun get(context: Context): SyncEngine =
            instance ?: synchronized(this) {
                instance ?: SyncEngine(context.applicationContext).also { instance = it }
            }
    }
}
