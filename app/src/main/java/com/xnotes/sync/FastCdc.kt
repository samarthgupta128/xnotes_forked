package com.xnotes.sync

import java.io.InputStream
import java.security.MessageDigest

/**
 * Deterministic FastCDC content-defined chunker matching `desktop/xnotes_sync/fastcdc.py`
 * bit-for-bit, so Android, Linux, and Windows produce identical chunk boundaries.
 */
@OptIn(ExperimentalUnsignedTypes::class)
object FastCdc {
    const val MIN_SIZE = 16 * 1024
    const val AVG_SIZE = 64 * 1024
    const val MAX_SIZE = 256 * 1024

    private const val MASK_S = 0x0000D90003530000UL
    private const val MASK_L = 0x0000D90003500000UL

    private val GEAR_TABLE: ULongArray = ULongArray(256).also { table ->
        var state = 0x584E4F5445534344UL // "XNOTESCD"
        for (i in 0 until 256) {
            state += 0x9E3779B97F4A7C15UL
            var z = state
            z = (z xor (z shr 30)) * 0xBF58476D1CE4E5B9UL
            z = (z xor (z shr 27)) * 0x94D049BB133111EBUL
            z = z xor (z shr 31)
            table[i] = z
        }
    }

    data class ChunkMeta(
        val sha256: String,
        val offset: Long,
        val length: Int,
    )

    data class FileChunks(
        val fullSha256: String,
        val totalSize: Long,
        val chunks: List<ChunkMeta>,
    )

    private fun findCutPoint(buf: ByteArray, start: Int, end: Int): Int {
        val n = end - start
        if (n <= MIN_SIZE) return end

        val maxEnd = start + minOf(n, MAX_SIZE)
        val normalEnd = start + minOf(n, AVG_SIZE)

        var fp = 0UL
        var pos = start + MIN_SIZE
        while (pos < normalEnd) {
            fp = (fp shl 1) + GEAR_TABLE[buf[pos].toInt() and 0xFF]
            if ((fp and MASK_S) == 0UL) return pos + 1
            pos++
        }
        while (pos < maxEnd) {
            fp = (fp shl 1) + GEAR_TABLE[buf[pos].toInt() and 0xFF]
            if ((fp and MASK_L) == 0UL) return pos + 1
            pos++
        }
        return maxEnd
    }

    fun chunkStream(input: InputStream): FileChunks {
        val fullDigest = MessageDigest.getInstance("SHA-256")
        val chunkDigest = MessageDigest.getInstance("SHA-256")
        val chunks = ArrayList<ChunkMeta>()
        val buf = ByteArray(MAX_SIZE * 2)
        val readTmp = ByteArray(64 * 1024)
        var avail = 0
        var globalOffset = 0L
        var eof = false

        while (!eof || avail > 0) {
            while (!eof && avail < MAX_SIZE * 2) {
                val space = buf.size - avail
                val toRead = minOf(readTmp.size, space)
                val n = input.read(readTmp, 0, toRead)
                if (n < 0) {
                    eof = true
                    break
                }
                if (n > 0) {
                    fullDigest.update(readTmp, 0, n)
                    System.arraycopy(readTmp, 0, buf, avail, n)
                    avail += n
                }
            }
            if (avail == 0) break
            if (!eof && avail < MAX_SIZE) continue

            val limit = if (eof) avail else minOf(avail, MAX_SIZE)
            val cut = if (eof && avail <= MIN_SIZE) avail else findCutPoint(buf, 0, limit)

            chunkDigest.reset()
            chunkDigest.update(buf, 0, cut)
            val sha = toHex(chunkDigest.digest())
            chunks.add(ChunkMeta(sha256 = sha, offset = globalOffset, length = cut))
            globalOffset += cut

            val rem = avail - cut
            if (rem > 0) {
                System.arraycopy(buf, cut, buf, 0, rem)
            }
            avail = rem
        }

        return FileChunks(
            fullSha256 = toHex(fullDigest.digest()),
            totalSize = globalOffset,
            chunks = chunks,
        )
    }

    fun sha256Hex(bytes: ByteArray, offset: Int = 0, length: Int = bytes.size): String {
        val md = MessageDigest.getInstance("SHA-256")
        md.update(bytes, offset, length)
        return toHex(md.digest())
    }

    private val HEX_CHARS = "0123456789abcdef".toCharArray()

    fun toHex(bytes: ByteArray): String {
        val out = CharArray(bytes.size * 2)
        for (i in bytes.indices) {
            val v = bytes[i].toInt() and 0xFF
            out[i * 2] = HEX_CHARS[v ushr 4]
            out[i * 2 + 1] = HEX_CHARS[v and 0x0F]
        }
        return String(out)
    }
}
