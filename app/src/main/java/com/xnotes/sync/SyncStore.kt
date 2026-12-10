package com.xnotes.sync

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID

/**
 * Local SQLite persistence for XNotes Private Cloud Sync state (pairing token,
 * remote cursor sequence, per-file last synced SHA-256 & FastCDC chunk table).
 */
class SyncStore(context: Context) : SQLiteOpenHelper(context.applicationContext, "xnotes_sync.db", null, 1) {

    data class FileState(
        val relPath: String,
        val syncedSha256: String,
        val syncedSeq: Long,
        val localModified: Long,
        val localSize: Long,
        val chunks: List<FastCdc.ChunkMeta>,
        val deleted: Boolean,
    )

    private val lock = Any()

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """.trimIndent(),
        )
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS file_state (
                rel_path TEXT PRIMARY KEY,
                synced_sha256 TEXT NOT NULL,
                synced_seq INTEGER NOT NULL,
                local_modified INTEGER NOT NULL,
                local_size INTEGER NOT NULL,
                chunks_json TEXT NOT NULL,
                deleted INTEGER NOT NULL DEFAULT 0
            )
            """.trimIndent(),
        )
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) = Unit

    fun getMeta(key: String, default: String = ""): String = synchronized(lock) {
        readableDatabase.rawQuery("SELECT value FROM meta WHERE key = ?", arrayOf(key)).use { c ->
            if (c.moveToFirst()) c.getString(0) else default
        }
    }

    fun setMeta(key: String, value: String) = synchronized(lock) {
        val cv = ContentValues().apply {
            put("key", key)
            put("value", value)
        }
        writableDatabase.insertWithOnConflict("meta", null, cv, SQLiteDatabase.CONFLICT_REPLACE)
    }

    fun deviceId(): String {
        val existing = getMeta("device_id")
        if (existing.isNotEmpty()) return existing
        val created = UUID.randomUUID().toString().replace("-", "")
        setMeta("device_id", created)
        return created
    }

    fun getFileState(relPath: String): FileState? = synchronized(lock) {
        readableDatabase.rawQuery(
            "SELECT rel_path, synced_sha256, synced_seq, local_modified, local_size, chunks_json, deleted FROM file_state WHERE rel_path = ?",
            arrayOf(relPath),
        ).use { c ->
            if (!c.moveToFirst()) return null
            FileState(
                relPath = c.getString(0),
                syncedSha256 = c.getString(1),
                syncedSeq = c.getLong(2),
                localModified = c.getLong(3),
                localSize = c.getLong(4),
                chunks = decodeChunks(c.getString(5)),
                deleted = c.getInt(6) != 0,
            )
        }
    }

    fun listFileStates(): Map<String, FileState> = synchronized(lock) {
        val out = HashMap<String, FileState>()
        readableDatabase.rawQuery(
            "SELECT rel_path, synced_sha256, synced_seq, local_modified, local_size, chunks_json, deleted FROM file_state",
            null,
        ).use { c ->
            while (c.moveToNext()) {
                val fs = FileState(
                    relPath = c.getString(0),
                    syncedSha256 = c.getString(1),
                    syncedSeq = c.getLong(2),
                    localModified = c.getLong(3),
                    localSize = c.getLong(4),
                    chunks = decodeChunks(c.getString(5)),
                    deleted = c.getInt(6) != 0,
                )
                out[fs.relPath] = fs
            }
        }
        out
    }

    fun putFileState(state: FileState) = synchronized(lock) {
        val cv = ContentValues().apply {
            put("rel_path", state.relPath)
            put("synced_sha256", state.syncedSha256)
            put("synced_seq", state.syncedSeq)
            put("local_modified", state.localModified)
            put("local_size", state.localSize)
            put("chunks_json", encodeChunks(state.chunks))
            put("deleted", if (state.deleted) 1 else 0)
        }
        writableDatabase.insertWithOnConflict("file_state", null, cv, SQLiteDatabase.CONFLICT_REPLACE)
    }

    fun clearSyncProgress() = synchronized(lock) {
        writableDatabase.delete("file_state", null, null)
        setMeta("remote_last_seq", "0")
    }

    private fun encodeChunks(chunks: List<FastCdc.ChunkMeta>): String {
        val arr = JSONArray()
        for (ch in chunks) {
            arr.put(
                JSONObject()
                    .put("sha256", ch.sha256)
                    .put("offset", ch.offset)
                    .put("length", ch.length),
            )
        }
        return arr.toString()
    }

    private fun decodeChunks(raw: String): List<FastCdc.ChunkMeta> {
        if (raw.isEmpty()) return emptyList()
        return runCatching {
            val arr = JSONArray(raw)
            ArrayList<FastCdc.ChunkMeta>(arr.length()).apply {
                for (i in 0 until arr.length()) {
                    val o = arr.getJSONObject(i)
                    add(FastCdc.ChunkMeta(o.getString("sha256"), o.getLong("offset"), o.getInt("length")))
                }
            }
        }.getOrDefault(emptyList())
    }
}
