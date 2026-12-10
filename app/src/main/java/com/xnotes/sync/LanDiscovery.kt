package com.xnotes.sync

import org.json.JSONObject
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetSocketAddress

/** Listens briefly on UDP 8421 for XNotes hubs broadcasting on the same Wi-Fi LAN. */
object LanDiscovery {

    const val DISCOVERY_PORT = 8421
    private const val MAGIC = "XNOTES_SYNC_V1"

    data class DiscoveredHub(
        val hubId: String,
        val name: String,
        val port: Int,
        val tailscaleIp: String,
        val lanIp: String,
        val senderIp: String,
    ) {
        val preferredUrl: String
            get() {
                val host = tailscaleIp.ifEmpty { lanIp.ifEmpty { senderIp } }
                return "http://$host:$port"
            }
    }

    /** Listen for up to [timeoutMs] milliseconds and return any unique hubs discovered on Wi-Fi. */
    fun scan(timeoutMs: Int = 4500): List<DiscoveredHub> {
        val found = LinkedHashMap<String, DiscoveredHub>()
        runCatching {
            DatagramSocket(null).use { sock ->
                sock.reuseAddress = true
                sock.bind(InetSocketAddress(DISCOVERY_PORT))
                sock.soTimeout = 900
                val deadline = System.currentTimeMillis() + timeoutMs
                val buf = ByteArray(4096)
                while (System.currentTimeMillis() < deadline) {
                    val pkt = DatagramPacket(buf, buf.size)
                    try {
                        sock.receive(pkt)
                    } catch (_: Exception) {
                        continue
                    }
                    val text = String(pkt.data, pkt.offset, pkt.length, Charsets.UTF_8)
                    val obj = runCatching { JSONObject(text) }.getOrNull() ?: continue
                    if (obj.optString("magic") != MAGIC) continue
                    val hubId = obj.optString("hub_id")
                    val name = obj.optString("name", "XNotes Hub")
                    val port = obj.optInt("port", 8420)
                    val tsIp = obj.optString("tailscale_ip", "")
                    val lanArr = obj.optJSONArray("lan_ips")
                    val lanIp = if (lanArr != null && lanArr.length() > 0) lanArr.optString(0, "") else ""
                    val sender = pkt.address?.hostAddress.orEmpty()
                    val key = hubId.ifEmpty { "$sender:$port" }
                    found[key] = DiscoveredHub(hubId, name, port, tsIp, lanIp, sender)
                }
            }
        }
        return found.values.toList()
    }
}
