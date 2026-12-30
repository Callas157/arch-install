package io.github.callas157.remoto

import android.app.Application
import android.content.Context
import android.net.ConnectivityManager
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import computer.iroh.BiStream
import computer.iroh.Connection
import computer.iroh.Endpoint
import computer.iroh.EndpointAddr
import computer.iroh.EndpointId
import computer.iroh.EndpointOptions
import computer.iroh.IrohAndroid
import computer.iroh.RecvStream
import computer.iroh.presetN0
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.HttpURLConnection
import java.net.Inet4Address
import java.net.InetAddress
import java.net.URL
import java.nio.ByteBuffer
import java.security.SecureRandom
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeout
import org.json.JSONObject

class Aplicativo : Application() {
    override fun onCreate() {
        super.onCreate()
        Ligacao.preparar(this)
        Vigia.combinar(this)
        Aviso.terminou(this)
    }
}

enum class Estado { SEM_PC, PROCURANDO, DESLIGADO, LIGADO }

class Monitor(val nome: String, val rotulo: String)

/** O que o computador contou de si na última conversa. Fica guardado para poder ligá-lo depois. */
class Computador(val dados: JSONObject) {
    val nome: String get() = dados.optString("nome").ifEmpty { "Computador" }
    val sessao get() = dados.optBoolean("sessao")
    val mac: String get() = dados.optString("mac")
    val rede: String get() = dados.optString("rede")
    /** Desde a 7, o computador sabe pegar a janela por qualquer ponto. */
    val pegaJanela get() = dados.optInt("app") >= 7
    /** Desde a 9, o computador conta as janelas abertas e traz a escolhida. */
    val puxaJanela get() = dados.optInt("app") >= 9
    val alexa: String get() = dados.optString("alexa")
    /** Onde ele estava na última conversa. Com isso a conexão não espera a internet dizer onde ele está. */
    val rele: String? get() = dados.optString("rele").ifEmpty { null }
    val enderecos: List<String> get() = dados.optJSONArray("enderecos")?.let { lista -> (0 until lista.length()).map { lista.getString(it) } } ?: emptyList()
    val monitores: List<Monitor>
        get() = dados.optJSONArray("telas")?.let { lista ->
            (0 until lista.length()).map { lista.getJSONObject(it) }.map { Monitor(it.getString("nome"), it.optString("rotulo")) }
        } ?: emptyList()
}

/** A conversa com o computador. Uma só para o aplicativo todo; as telas olham para ela. */
object Ligacao {
    interface Ouvinte {
        fun mudou() {}
        fun chegou(mensagem: JSONObject) {}
    }

    private val PROTOCOLO = "callas-os/remoto/1".toByteArray()
    private const val DEMORA = 6000L
    private const val MAIOR = 16 * 1024 * 1024
    private val principal = Handler(Looper.getMainLooper())
    private val trabalho = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private lateinit var app: Context
    private val guardado get() = app.getSharedPreferences("computador", Context.MODE_PRIVATE)

    val ouvintes = LinkedHashSet<Ouvinte>()
    var estado = Estado.SEM_PC
        private set
    var pc = Computador(JSONObject())
        private set
    /** Como ele estava da última vez. Enquanto a resposta não vem, o botão já oferece o mais provável. */
    val estavaLigado get() = guardado.getBoolean("ligado", true)
    /** Recebe as imagens da tela: (tipo, é inteira, dados). Chamado fora da linha principal. */
    @Volatile var imagens: ((Int, Boolean, ByteArray) -> Unit)? = null

    private var visiveis = 0
    private var laco: Job? = null
    private var ponto: Endpoint? = null
    @Volatile private var saida: Channel<JSONObject>? = null
    @Volatile private var conexao: Connection? = null

    fun preparar(contexto: Context) {
        app = contexto
        guardado.getString("dados", null)?.let { pc = Computador(JSONObject(it)) }
        if (guardado.contains("id")) estado = Estado.PROCURANDO
    }

    /** Uma tela do aplicativo apareceu ou saiu. Sem nenhuma, a conexão termina e não gasta bateria. */
    fun visivel(sim: Boolean) {
        visiveis += if (sim) 1 else -1
        principal.removeCallbacks(encerrar)
        if (visiveis > 0) comecar() else principal.postDelayed(encerrar, 20_000)
    }

    private val encerrar = Runnable {
        laco?.cancel(); laco = null
        conexao?.let { runCatching { it.close(0, ByteArray(0)) } }
        if (guardado.contains("id")) mudar(Estado.PROCURANDO)
    }

    /** Só com uma tela à vista: o aviso de versão nova abre o aplicativo a cada minuto e não precisa da conexão. */
    private val biblioteca by lazy { IrohAndroid.installAndroidContext(app) }

    private fun comecar() {
        if (laco?.isActive == true || !guardado.contains("id")) return
        saida = null; conexao = null
        laco = trabalho.launch {
            var falhas = 0
            var comecou = SystemClock.elapsedRealtime()
            while (true) {
                // Sem resposta logo, já dá para ligar. A procura continua por trás.
                val demora = launch { delay(DEMORA); principal.post { if (conexao == null && estado == Estado.PROCURANDO) { estado = Estado.DESLIGADO; ouvintes.toList().forEach { it.mudou() } } } }
                try {
                    biblioteca
                    conversar {
                        demora.cancel(); falhas = 0
                        if (comecou > 0) Opcoes(app).conexao = SystemClock.elapsedRealtime() - comecou
                        comecou = 0
                    }
                } catch (fim: CancellationException) {
                    if (laco?.isCancelled != false) throw fim
                } catch (erro: Recusado) {
                    avisar(JSONObject().put("t", "recusado").put("texto", erro.message))
                    esquecer(); return@launch
                } catch (_: Exception) {
                }
                demora.cancel()
                saida = null; conexao = null
                falhas++
                if (falhas > 1) lembrar(false)
                // Uma queda rápida da rede ainda não quer dizer que o computador desligou.
                mudar(if (falhas == 1 && estado == Estado.LIGADO) Estado.PROCURANDO else Estado.DESLIGADO)
                delay(if (falhas < 3) 800 else 3000)
            }
        }
    }

    private class Recusado(texto: String) : Exception(texto)

    private suspend fun conversar(entrou: () -> Unit) = coroutineScope {
        val meu = ponto ?: withTimeout(20_000) {
            Endpoint.bind(EndpointOptions(preset = presetN0(), secretKey = chave()))
        }.also { ponto = it }
        val id = EndpointId.fromString(guardado.getString("id", "")!!)
        val diretos = guardado.getString("endereco", "")!!.split(",").filter { it.isNotEmpty() }
        // Se ele mudou de lugar, a biblioteca descobre ao mesmo tempo: o lugar antigo nunca atrapalha.
        val endereco = runCatching { EndpointAddr(id, pc.rele, (diretos + pc.enderecos).distinct()) }.getOrElse { EndpointAddr(id, null, diretos) }
        val nova = withTimeout(12_000) { meu.connect(endereco, PROTOCOLO) }
        try {
            // Pouca coisa a caminho: melhor pular uma imagem do que mostrar o passado.
            nova.setReceiveWindow(1_500_000uL)
            val canal: BiStream = nova.openBi()
            val fila = Channel<JSONObject>(Channel.UNLIMITED)
            fila.trySend(JSONObject().put("t", "ola").put("nome", aparelho()).put("segredo", guardado.getString("segredo", "")))
            launch { for (mensagem in fila) canal.send().writeAll(embrulhar(mensagem)) }
            val ola = withTimeout(20_000) { ouvir(canal.recv()) }
            if (ola.optString("t") == "recusado") throw Recusado(ola.optString("texto"))
            conhecer(ola)
            guardado.edit().remove("segredo").apply()
            saida = fila; conexao = nova
            entrou()
            lembrar(true)
            mudar(Estado.LIGADO)
            launch { while (true) { val video = nova.acceptUni(); launch { runCatching { assistir(video, fila) } } } }
            launch { while (true) { delay(5000); fila.trySend(JSONObject().put("t", "ping")) } }
            while (true) {
                val mensagem = withTimeout(20_000) { ouvir(canal.recv()) }
                when (mensagem.optString("t")) {
                    "pong" -> continue
                    "ola" -> { conhecer(mensagem); mudar(Estado.LIGADO) }
                }
                avisar(mensagem)
            }
        } finally {
            runCatching { nova.close(0, ByteArray(0)) }
        }
    }

    private suspend fun ouvir(entrada: RecvStream): JSONObject {
        val tamanho = ByteBuffer.wrap(entrada.readExact(4u)).int
        if (tamanho !in 2..1_000_000) throw IllegalStateException("mensagem estranha")
        return JSONObject(String(entrada.readExact(tamanho.toUInt())))
    }

    private fun embrulhar(mensagem: JSONObject): ByteArray {
        val dados = mensagem.toString().toByteArray()
        return ByteBuffer.allocate(4 + dados.size).putInt(dados.size).put(dados).array()
    }

    private suspend fun assistir(video: RecvStream, fila: Channel<JSONObject>) {
        val numero = ByteBuffer.wrap(video.readExact(4u)).int
        while (true) {
            val cabeca = ByteBuffer.wrap(video.readExact(6u))
            val tamanho = cabeca.int
            if (tamanho !in 0..MAIOR) return
            val tipo = cabeca.get().toInt(); val inteira = cabeca.get().toInt() == 1
            val dados = video.readExact(tamanho.toUInt())
            if (numero != visto) { visto = numero; recebidos = 0 }
            recebidos += 6L + tamanho
            fila.trySend(JSONObject().put("t", "recebi").put("v", numero).put("n", recebidos))
            imagens?.invoke(tipo, inteira, dados)
        }
    }

    private var visto = -1
    private var recebidos = 0L

    fun dizer(mensagem: JSONObject) { saida?.trySend(mensagem) }

    fun dizer(tipo: String, vararg partes: Pair<String, Any>) =
        dizer(JSONObject().put("t", tipo).apply { partes.forEach { (nome, valor) -> put(nome, valor) } })

    /** O código que a Central mostra: a chave do computador e um segredo que vale uma vez. */
    fun parear(codigo: String): Boolean {
        val lido = runCatching { Uri.parse(codigo.trim()) }.getOrNull() ?: return false
        if (lido.scheme != "callasos" || lido.host != "parear") return false
        val id = lido.getQueryParameter("id") ?: return false
        val segredo = lido.getQueryParameter("s") ?: return false
        if (!Regex("[0-9a-f]{64}").matches(id) || segredo.length < 16) return false
        laco?.cancel(); laco = null
        conexao?.let { runCatching { it.close(0, ByteArray(0)) } }
        guardado.edit().putString("id", id).putString("segredo", segredo).remove("dados")
            .putString("endereco", lido.getQueryParameter("e") ?: "").apply()
        pc = Computador(JSONObject())
        mudar(Estado.PROCURANDO)
        comecar()
        return true
    }

    fun esquecer() {
        guardado.edit().clear().apply()
        laco?.cancel(); laco = null
        conexao?.let { runCatching { it.close(0, ByteArray(0)) } }
        pc = Computador(JSONObject())
        // Uma chave nova: o computador esquecido não reconhece mais este celular.
        ponto?.let { antigo -> trabalho.launch { runCatching { antigo.shutdown() } } }
        ponto = null
        mudar(Estado.SEM_PC)
    }

    /** O pedido de desligar ou suspender também conta: na próxima abertura o botão já é o de ligar. */
    fun lembrar(ligado: Boolean) = guardado.edit().putBoolean("ligado", ligado).apply()

    private fun conhecer(ola: JSONObject) {
        pc = Computador(ola)
        guardado.edit().putString("dados", ola.toString()).apply()
    }

    private fun chave(): ByteArray {
        guardado.getString("chave", null)?.let { return android.util.Base64.decode(it, 0) }
        val nova = ByteArray(32).also { SecureRandom().nextBytes(it) }
        guardado.edit().putString("chave", android.util.Base64.encodeToString(nova, 0)).commit()
        return nova
    }

    private fun aparelho(): String =
        android.provider.Settings.Global.getString(app.contentResolver, "device_name") ?: "${Build.MANUFACTURER} ${Build.MODEL}"

    private fun mudar(novo: Estado) = principal.post { estado = novo; ouvintes.toList().forEach { it.mudou() } }

    private fun avisar(mensagem: JSONObject) = principal.post { ouvintes.toList().forEach { it.chegou(mensagem) } }

    // --- Ligar o computador -------------------------------------------------

    enum class Caminho { CASA, ALEXA, NENHUM }

    /** Na rede de casa o sinal vai direto; de fora, quem o manda é a Alexa. */
    fun caminho(): Caminho = when {
        pc.mac.isNotEmpty() && emCasa() -> Caminho.CASA
        pc.alexa.isNotEmpty() -> Caminho.ALEXA
        else -> Caminho.NENHUM
    }

    private fun emCasa(): Boolean {
        val redes = app.getSystemService(ConnectivityManager::class.java)
        val enderecos = redes.getLinkProperties(redes.activeNetwork)?.linkAddresses ?: return false
        return enderecos.any { it.address is Inet4Address && difusao(it.address.address, it.prefixLength) == pc.rede }
    }

    fun difusao(endereco: ByteArray, prefixo: Int): String {
        val resto = if (prefixo >= 32) 0 else -1 ushr prefixo
        return InetAddress.getByAddress(ByteBuffer.allocate(4).putInt(ByteBuffer.wrap(endereco).int or resto).array()).hostAddress!!
    }

    fun sinal(mac: String): ByteArray {
        val placa = mac.split(":").map { it.toInt(16).toByte() }.toByteArray()
        return ByteArray(6) { -1 } + ByteArray(96) { placa[it % 6] }
    }

    private fun chamarAlexa() {
        val pedido = URL(pc.alexa).openConnection() as HttpURLConnection
        pedido.connectTimeout = 15_000; pedido.readTimeout = 15_000
        try {
            if (pedido.responseCode !in 200..299) throw IllegalStateException("código ${pedido.responseCode}")
        } finally { pedido.disconnect() }
    }

    /** Manda o sinal e responde, na linha principal, com o erro ou com vazio. */
    fun ligar(caminho: Caminho, pronto: (String) -> Unit) {
        trabalho.launch {
            val erro = runCatching {
                if (caminho == Caminho.CASA) {
                    val dados = sinal(pc.mac)
                    DatagramSocket().use { saida ->
                        saida.broadcast = true
                        repeat(4) {
                            for (destino in setOf(pc.rede, "255.255.255.255")) for (porta in intArrayOf(9, 7))
                                runCatching { saida.send(DatagramPacket(dados, dados.size, InetAddress.getByName(destino), porta)) }
                            delay(250)
                        }
                    }
                    // Outro Wi-Fi pode ter os mesmos números do de casa: a Alexa também é chamada. Ligar duas vezes não muda nada.
                    if (pc.alexa.isNotEmpty()) runCatching { chamarAlexa() }
                } else chamarAlexa()
            }.exceptionOrNull()
            principal.post { pronto(if (erro == null) "" else "O pedido não chegou à Alexa (${erro.message ?: "sem internet"}).") }
        }
    }
}
