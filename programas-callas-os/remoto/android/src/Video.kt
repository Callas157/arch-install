package io.github.callas157.remoto

import android.media.MediaCodec
import android.media.MediaFormat
import android.os.Build
import android.view.Surface
import java.nio.ByteBuffer
import java.util.concurrent.ArrayBlockingQueue

/** Transforma o vídeo H.264 do computador em imagem, com a peça do celular feita para isso. */
class Video(private val destino: Surface, private val largura: Int, private val altura: Int, private val apareceu: () -> Unit) : Thread("video") {
    private class Quadro(val inteiro: Boolean, val dados: ByteArray)

    private val fila = ArrayBlockingQueue<Quadro>(60)
    @Volatile private var vivo = true
    private var perdeu = true

    fun receber(inteiro: Boolean, dados: ByteArray) {
        if (inteiro) perdeu = false
        if (!perdeu && !fila.offer(Quadro(inteiro, dados))) { fila.clear(); perdeu = !inteiro; if (inteiro) fila.offer(Quadro(true, dados)) }
    }

    fun parar() { vivo = false; interrupt() }

    override fun run() {
        var peca: MediaCodec? = null
        val sobre = MediaCodec.BufferInfo()
        try {
            while (vivo) {
                val quadro = fila.poll(8, java.util.concurrent.TimeUnit.MILLISECONDS)
                if (quadro != null) {
                    if (peca == null) { if (!quadro.inteiro) continue; peca = abrir(quadro.dados) }
                    while (vivo) {
                        val lugar = peca.dequeueInputBuffer(4000)
                        if (lugar >= 0) {
                            peca.getInputBuffer(lugar)!!.apply { clear(); put(quadro.dados) }
                            peca.queueInputBuffer(lugar, 0, quadro.dados.size, System.nanoTime() / 1000, if (quadro.inteiro) MediaCodec.BUFFER_FLAG_KEY_FRAME else 0)
                            break
                        }
                        soltar(peca, sobre)
                    }
                }
                peca?.let { soltar(it, sobre) }
            }
        } catch (_: InterruptedException) {
        } catch (_: IllegalStateException) {
        } finally {
            runCatching { peca?.stop() }
            runCatching { peca?.release() }
        }
    }

    private fun soltar(peca: MediaCodec, sobre: MediaCodec.BufferInfo) {
        while (true) {
            val pronto = peca.dequeueOutputBuffer(sobre, 0)
            if (pronto >= 0) { peca.releaseOutputBuffer(pronto, true); apareceu() }
            else if (pronto == MediaCodec.INFO_TRY_AGAIN_LATER) return
        }
    }

    private fun abrir(primeiro: ByteArray): MediaCodec {
        val formato = MediaFormat.createVideoFormat("video/avc", largura, altura)
        for ((indice, tipo) in listOf(7, 8).withIndex())
            pedacos(primeiro).firstOrNull { it[4].toInt() and 31 == tipo }?.let { formato.setByteBuffer("csd-$indice", ByteBuffer.wrap(it)) }
        formato.setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, 4 * 1024 * 1024)
        formato.setInteger(MediaFormat.KEY_PRIORITY, 0)
        if (Build.VERSION.SDK_INT >= 30) formato.setInteger(MediaFormat.KEY_LOW_LATENCY, 1)
        return MediaCodec.createDecoderByType("video/avc").apply { configure(formato, destino, null, 0); start() }
    }

    private fun pedacos(dados: ByteArray): List<ByteArray> {
        val marcas = (0..dados.size - 5).filter { dados[it].toInt() == 0 && dados[it + 1].toInt() == 0 && dados[it + 2].toInt() == 0 && dados[it + 3].toInt() == 1 }
        return marcas.mapIndexed { ordem, inicio -> dados.copyOfRange(inicio, marcas.getOrElse(ordem + 1) { dados.size }) }
    }
}
