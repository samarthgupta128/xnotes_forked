package com.xnotes.sync

import android.content.ContentResolver
import android.content.Context
import android.net.Uri
import android.provider.DocumentsContract
import android.provider.DocumentsContract.Document
import org.json.JSONObject
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.io.RandomAccessFile
import java.util.zip.ZipInputStream

/**
 * Reads, validates, and writes notes inside the app's active SAF folder tree
 * ([Settings.browseRoot] — works identically for external folders and [AppStorageDocumentsProvider]).
 */
class SafWorkspace(private val context: Context, private val rootTreeUriString: String) {

    data class Entry(
        val relPath: String,
        val docId: String,
        val uri: Uri,
        val name: String,
        val size: Long,
        val modified: Long,
    )

    private val resolver: ContentResolver = context.contentResolver
    private val treeUri: Uri = Uri.parse(rootTreeUriString)
    private val rootDocId: String = DocumentsContract.getTreeDocumentId(treeUri)

    private val syncableExts = setOf("xnote", "xcanvas", "pdf", "xtemplate")

    fun isSyncableName(name: String): Boolean {
        if (name.startsWith(".") || name.startsWith("~$")) return false
        val low = name.lowercase()
        if (low.endsWith(".tmp") || low.endsWith(".part") || low.endsWith(".lock")) return false
        val ext = low.substringAfterLast('.', "")
        return ext in syncableExts
    }

    /** Recursively walk [treeUri] and return all syncable files keyed by POSIX relative path. */
    fun listFiles(): Map<String, Entry> {
        val out = LinkedHashMap<String, Entry>()
        val seenDirs = HashSet<String>()

        fun walk(parentDocId: String, prefix: String) {
            if (!seenDirs.add(parentDocId)) return
            val childrenUri = DocumentsContract.buildChildDocumentsUriUsingTree(treeUri, parentDocId)
            val projection = arrayOf(
                Document.COLUMN_DOCUMENT_ID,
                Document.COLUMN_DISPLAY_NAME,
                Document.COLUMN_MIME_TYPE,
                Document.COLUMN_SIZE,
                Document.COLUMN_LAST_MODIFIED,
            )
            runCatching {
                resolver.query(childrenUri, projection, null, null, null)?.use { c ->
                    while (c.moveToNext()) {
                        val docId = c.getString(0) ?: continue
                        val name = c.getString(1) ?: continue
                        val mime = c.getString(2) ?: ""
                        val size = if (c.isNull(3)) 0L else c.getLong(3)
                        val mod = if (c.isNull(4)) 0L else c.getLong(4)
                        if (name.startsWith(".")) continue
                        val rel = if (prefix.isEmpty()) name else "$prefix/$name"
                        if (mime == Document.MIME_TYPE_DIR) {
                            walk(docId, rel)
                        } else if (isSyncableName(name)) {
                            val docUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, docId)
                            out[rel] = Entry(rel, docId, docUri, name, size, mod)
                        }
                    }
                }
            }
        }

        walk(rootDocId, "")
        return out
    }

    fun copyToTemp(uri: Uri, dest: File): Boolean = runCatching {
        resolver.openInputStream(uri)?.use { input ->
            FileOutputStream(dest).use { output ->
                val buf = ByteArray(64 * 1024)
                while (true) {
                    val n = input.read(buf)
                    if (n < 0) break
                    output.write(buf, 0, n)
                }
            }
            true
        } ?: false
    }.getOrDefault(false)

    fun validateFile(file: File, relPath: String): Boolean {
        if (!file.isFile || file.length() == 0L) return false
        val low = relPath.lowercase()
        return when {
            low.endsWith(".xnote") || low.endsWith(".xcanvas") -> runCatching {
                var ok = false
                val expected = if (low.endsWith(".xnote")) "xnote" else "xcanvas"
                ZipInputStream(FileInputStream(file)).use { zis ->
                    var e = zis.nextEntry
                    while (e != null) {
                        if (!e.isDirectory && e.name == "manifest.json") {
                            val bytes = zis.readBytes()
                            val obj = JSONObject(String(bytes, Charsets.UTF_8))
                            ok = obj.optString("format") == expected
                            break
                        }
                        e = zis.nextEntry
                    }
                }
                ok
            }.getOrDefault(false)
            low.endsWith(".pdf") -> runCatching {
                RandomAccessFile(file, "r").use { raf ->
                    if (raf.length() < 16) return@use false
                    val head = ByteArray(5)
                    raf.readFully(head)
                    if (String(head, Charsets.US_ASCII) != "%PDF-") return@use false
                    val tailLen = minOf(raf.length(), 4096L).toInt()
                    raf.seek(raf.length() - tailLen)
                    val tail = ByteArray(tailLen)
                    raf.readFully(tail)
                    String(tail, Charsets.ISO_8859_1).contains("%%EOF")
                }
            }.getOrDefault(false)
            low.endsWith(".xtemplate") -> runCatching {
                JSONObject(file.readText(Charsets.UTF_8)).has("xtemplate")
            }.getOrDefault(false)
            else -> true
        }
    }

    private fun findChild(parentDocId: String, name: String, wantDir: Boolean): Entry? {
        val childrenUri = DocumentsContract.buildChildDocumentsUriUsingTree(treeUri, parentDocId)
        val projection = arrayOf(
            Document.COLUMN_DOCUMENT_ID,
            Document.COLUMN_DISPLAY_NAME,
            Document.COLUMN_MIME_TYPE,
            Document.COLUMN_SIZE,
            Document.COLUMN_LAST_MODIFIED,
        )
        return runCatching {
            resolver.query(childrenUri, projection, null, null, null)?.use { c ->
                while (c.moveToNext()) {
                    val docId = c.getString(0) ?: continue
                    val dName = c.getString(1) ?: continue
                    val mime = c.getString(2) ?: ""
                    val isDir = mime == Document.MIME_TYPE_DIR
                    if (dName == name && isDir == wantDir) {
                        val size = if (c.isNull(3)) 0L else c.getLong(3)
                        val mod = if (c.isNull(4)) 0L else c.getLong(4)
                        return@use Entry(name, docId, DocumentsContract.buildDocumentUriUsingTree(treeUri, docId), dName, size, mod)
                    }
                }
                null
            }
        }.getOrNull()
    }

    private fun ensureParentDir(parts: List<String>): String {
        var curId = rootDocId
        for (i in 0 until parts.size - 1) {
            val dirName = parts[i]
            val existing = findChild(curId, dirName, wantDir = true)
            if (existing != null) {
                curId = existing.docId
            } else {
                val parentUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, curId)
                val created = DocumentsContract.createDocument(resolver, parentUri, Document.MIME_TYPE_DIR, dirName)
                    ?: throw IllegalStateException("Could not create folder $dirName")
                curId = DocumentsContract.getDocumentId(created)
            }
        }
        return curId
    }

    private fun mimeFor(name: String): String = when {
        name.endsWith(".pdf", ignoreCase = true) -> "application/pdf"
        name.endsWith(".xtemplate", ignoreCase = true) -> "application/json"
        else -> "application/octet-stream"
    }

    /** Atomically write [sourceFile] into [relPath], creating parent dirs or file if missing. */
    fun writeFile(relPath: String, sourceFile: File): Entry {
        val parts = relPath.split('/').filter { it.isNotEmpty() }
        require(parts.isNotEmpty()) { "Empty relPath" }
        val fileName = parts.last()
        val parentDocId = ensureParentDir(parts)
        val existing = findChild(parentDocId, fileName, wantDir = false)
        val targetUri = existing?.uri ?: run {
            val parentUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, parentDocId)
            DocumentsContract.createDocument(resolver, parentUri, mimeFor(fileName), fileName)
                ?: throw IllegalStateException("Could not create $relPath")
        }

        val ok = resolver.openOutputStream(targetUri, "wt")?.use { out ->
            FileInputStream(sourceFile).use { input ->
                val buf = ByteArray(64 * 1024)
                while (true) {
                    val n = input.read(buf)
                    if (n < 0) break
                    out.write(buf, 0, n)
                }
            }
            out.flush()
            true
        } ?: false
        if (!ok) throw IllegalStateException("Failed writing SAF target $relPath")

        return findChild(parentDocId, fileName, wantDir = false)
            ?: Entry(relPath, DocumentsContract.getDocumentId(targetUri), targetUri, fileName, sourceFile.length(), System.currentTimeMillis())
    }

    fun deleteEntry(entry: Entry): Boolean = runCatching {
        DocumentsContract.deleteDocument(resolver, entry.uri)
    }.getOrDefault(false)
}
