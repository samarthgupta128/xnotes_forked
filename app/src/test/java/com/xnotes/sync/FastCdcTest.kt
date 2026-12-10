package com.xnotes.sync

import org.junit.Assert.assertEquals
import org.junit.Test
import java.io.ByteArrayInputStream

/** Pins Kotlin [FastCdc] chunk boundaries and hashes to match `desktop/xnotes_sync/fastcdc.py`. */
class FastCdcTest {

    @Test
    fun matchesPythonGearFastCdcVectors() {
        var x = 0x12345678L
        val data = ByteArray(120_000) {
            x = (x * 1664525L + 1013904223L) and 0xFFFFFFFFL
            ((x ushr 24) and 0xFFL).toByte()
        }
        val res = FastCdc.chunkStream(ByteArrayInputStream(data))
        assertEquals("c5b2d7eee665304387689625bf6b72f47f31cf6167ba33f5069ff349b0407fb4", res.fullSha256)
        assertEquals(120_000L, res.totalSize)
        assertEquals(7, res.chunks.size)
        assertEquals(
            listOf(19001, 16463, 16740, 16770, 17250, 18937, 14839),
            res.chunks.map { it.length },
        )
        assertEquals("20c2ccade9c623f0790f5784bce9a913c80ad2d5eb8909f5c748abbb83c5f367", res.chunks[0].sha256)
        assertEquals("0a6c7ee430868fdcc2ae42f492487b5bb4d2f58c1943da0a060a49e0b8144f80", res.chunks[6].sha256)
    }
}
