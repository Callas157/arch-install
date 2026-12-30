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
import kotlinx.coroutines.ensureActive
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
    /** O programa do Linux não manda este campo; o do Windows precisa mandar "windows". */
    val sistema: String get() = if (dados.optString("sistema").equals("windows", true)) "Windows" else "Callas OS · Linux"
    /** Onde ele estava na última conversa. Com isso a conexão não espera a internet dizer onde ele está. */
    val rele: String? get() = dados.optString("rele").ifEmpty { null }
    val enderecos: List<String> get() = dados.optJSONArray("enderecos")?.let { lista -> (0 until lista.length()).map { lista.getString(it) } } ?: emptyList()
    val monitores: List<Monitor>
        get() = dados.optJSONArray("telas")?.let { lista ->
            (0 until lista.length()).map { lista.getJSONObject(it) }.map { Monitor(it.getString("nome"), it.optString("rotulo")) }
        } ?: emptyList()
}

/** Um computador pareado e a conversa com ele. Cada um tem a sua chave: remover um não mexe nos outros. */
class Pc internal constructor(val ref: String) {
    var estado = Estado.PROCURANDO
        internal set
    var dados = Computador(JSONObject())
        internal set
    /** O nome que a pessoa deu; vazio, vale o que o computador conta. */
    var apelido = ""
        internal set
    var id = ""
        internal set
    val nome: String get() = apelido.ifEmpty { dados.nome }
    /** Como ele estava da última vez. Enquanto a resposta não vem, o botão já oferece o mais provável. */
    var estavaLigado = true
        internal set
    internal var laco: Job? = null
    internal var ponto: Endpoint? = null
    @Volatile internal var saida: Channel<JSONObject>? = null
    @Volatile internal var conexao: Connection? = null
    @Volatile internal var removido = false
    internal var visto = -1
    internal var recebidos = 0L
}

enum class Pareado { SIM, CODIGO_ERRADO, CHEIO }

/** A conversa com os computadores. Uma só para o aplicativo todo; as telas olham para ela. */
object Ligacao {
    interface Ouvinte {
        fun mudou() {}
        /** `de` é o computador que mandou. */
        fun chegou(de: Pc, mensagem: JSONObject) {}
    }

    const val MAXIMO = 3
    private val PROTOCOLO = "callas-os/remoto/1".toByteArray()
    private const val DEMORA = 6000L
    private const val MAIOR = 16 * 1024 * 1024
    private val principal = Handler(Looper.getMainLooper())
    private val trabalho = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private lateinit var app: Context
    private val guardado get() = app.getSharedPreferences("computadores", Context.MODE_PRIVATE)

    val ouvintes = LinkedHashSet<Ouvinte>()
    var pcs: List<Pc> = emptyList()
        private set
    /** O computador que está sendo controlado: senha, tela e botões falam só com ele. */
    var atual: Pc? = null
        private set
    val estado get() = atual?.estado ?: Estado.SEM_PC
    val pc get() = atual?.dados ?: Computador(JSONObject())
    val estavaLigado get() = atual?.estavaLigado ?: true
    /** Recebe as imagens da tela: (tipo, é inteira, dados). Chamado fora da linha principal. */
    @Volatile var imagens: ((Int, Boolean, ByteArray) -> Unit)? = null

    private var visiveis = 0
    private var sozinho: Pc? = null  // com a tela de um aberta, os outros não ficam conectados
    private var telaAberta: Any? = null

    fun preparar(contexto: Context) {
        app = contexto
        migrar()
        pcs = guardado.getString("ordem", "")!!.split(",").filter { it.isNotEmpty() }.map { ref ->
            Pc(ref).apply {
                id = guardado.getString("$ref.id", "")!!
                apelido = guardado.getString("$ref.apelido", "")!!
                estavaLigado = guardado.getBoolean("$ref.ligado", true)
                guardado.getString("$ref.dados", null)?.let { texto -> runCatching { dados = Computador(JSONObject(texto)) } }
            }
        }
        atual = pcs.firstOrNull()
    }

    /** Até a 2.2 o aplicativo guardava um computador só: ele vira o primeiro da lista, sem parear de novo. */
    private fun migrar() {
        val antigo = app.getSharedPreferences("computador", Context.MODE_PRIVATE)
        val id = antigo.getString("id", null) ?: return
        if (!guardado.contains("ordem")) {
            val novo = guardado.edit().putString("ordem", "1").putString("1.id", id).putBoolean("1.ligado", antigo.getBoolean("ligado", true))
            for (campo in listOf("segredo", "endereco", "dados", "chave")) antigo.getString(campo, null)?.let { novo.putString("1.$campo", it) }
            if (!novo.commit()) return
        }
        antigo.edit().clear().apply()
    }

    fun escolher(novo: Pc) { if (atual !== novo && novo in pcs) { atual = novo; contar() } }

    /** Uma tela do aplicativo apareceu ou saiu. Sem nenhuma, a conexão termina e não gasta bateria. */
    fun visivel(sim: Boolean) {
        visiveis += if (sim) 1 else -1
        principal.removeCallbacks(encerrar)
        if (visiveis > 0) ajustar() else principal.postDelayed(encerrar, 20_000)
    }

    /** A tela de um computador abriu (ou fechou): enquanto ela está aberta, só ele fica conectado. */
    fun exclusivo(tela: Any, um: Pc) {
        telaAberta = tela; sozinho = um
        ajustar()
    }

    /** Só quem pediu solta: a tela antiga pode parar depois de a nova já ter começado. */
    fun soltar(tela: Any) {
        if (telaAberta !== tela) return
        telaAberta = null; sozinho = null
        ajustar()
    }

    private fun ajustar() {
        if (visiveis <= 0) return
        for (um in pcs) if (sozinho == null || sozinho === um) comecar(um) else parar(um)
    }

    private val encerrar = Runnable { pcs.forEach { parar(it) } }

    private fun parar(um: Pc) {
        um.laco?.cancel(); um.laco = null
        um.saida = null
        um.conexao?.let { runCatching { it.close(0, ByteArray(0)) } }
        um.conexao = null
        mudar(um, Estado.PROCURANDO)
    }

    /** Só com uma tela à vista: o aviso de versão nova abre o aplicativo a cada minuto e não precisa da conexão. */
    private val biblioteca by lazy { IrohAndroid.installAndroidContext(app) }

    private fun comecar(um: Pc) {
        if (um.laco?.isActive == true || um.removido) return
        um.saida = null; um.conexao = null
        um.laco = trabalho.launch {
            var falhas = 0
            var comecou = SystemClock.elapsedRealtime()
            val meu = coroutineContext[Job]
            while (true) {
                // Sem resposta logo, já dá para ligar. A procura continua por trás.
                val demora = launch { delay(DEMORA); principal.post { if (um.laco === meu && um.conexao == null && um.estado == Estado.PROCURANDO) { um.estado = Estado.DESLIGADO; contar() } } }
                try {
                    biblioteca
                    conversar(um, meu) {
                        demora.cancel(); falhas = 0
                        if (comecou > 0) Opcoes(app).conexao = SystemClock.elapsedRealtime() - comecou
                        comecou = 0
                    }
                } catch (fim: CancellationException) {
                    if (meu?.isCancelled != false) throw fim
                } catch (erro: Recusado) {
                    principal.post {
                        if (um.laco !== meu) return@post
                        val nome = um.nome
                        remover(um)
                        avisar(um, JSONObject().put("t", "recusado").put("nome", nome).put("texto", erro.message))
                    }
                    return@launch
                } catch (_: Exception) {
                }
                demora.cancel()
                if (meu?.isActive != true) return@launch
                um.saida = null; um.conexao = null
                falhas++
                if (falhas > 1) lembrar(um, false)
                // Uma queda rápida da rede ainda não quer dizer que o computador desligou.
                mudar(um, if (falhas == 1 && um.estado == Estado.LIGADO) Estado.PROCURANDO else Estado.DESLIGADO)
                delay(if (falhas < 3) 800 else 3000)
            }
        }
    }

    private class Recusado(texto: String) : Exception(texto)

    private suspend fun conversar(um: Pc, laco: Job?, entrou: () -> Unit) = coroutineScope {
        val meu = um.ponto ?: withTimeout(20_000) {
            Endpoint.bind(EndpointOptions(preset = presetN0(), secretKey = chave(um)))
        }.also { um.ponto = it }
        val id = EndpointId.fromString(um.id)
        val diretos = guardado.getString("${um.ref}.endereco", "")!!.split(",").filter { it.isNotEmpty() }
        // Se ele mudou de lugar, a biblioteca descobre ao mesmo tempo: o lugar antigo nunca atrapalha.
        val endereco = runCatching { EndpointAddr(id, um.dados.rele, (diretos + um.dados.enderecos).distinct()) }.getOrElse { EndpointAddr(id, null, diretos) }
        val nova = withTimeout(12_000) { meu.connect(endereco, PROTOCOLO) }
        try {
            // Pouca coisa a caminho: melhor pular uma imagem do que mostrar o passado.
            nova.setReceiveWindow(1_500_000uL)
            val canal: BiStream = nova.openBi()
            val fila = Channel<JSONObject>(Channel.UNLIMITED)
            fila.trySend(JSONObject().put("t", "ola").put("nome", aparelho()).put("segredo", guardado.getString("${um.ref}.segredo", "")))
            launch { for (mensagem in fila) canal.send().writeAll(embrulhar(mensagem)) }
            val ola = withTimeout(20_000) { ouvir(canal.recv()) }
            if (ola.optString("t") == "recusado") throw Recusado(ola.optString("texto"))
            ensureActive()
            conhecer(um, ola)
            guardado.edit().remove("${um.ref}.segredo").apply()
            um.saida = fila; um.conexao = nova
            entrou()
            lembrar(um, true)
            principal.post { if (um.laco === laco && um in pcs) { um.estado = Estado.LIGADO; contar() } }
            launch { while (true) { val video = nova.acceptUni(); launch { runCatching { assistir(um, video, fila) } } } }
            launch { while (true) { delay(5000); fila.trySend(JSONObject().put("t", "ping")) } }
            while (true) {
                val mensagem = withTimeout(20_000) { ouvir(canal.recv()) }
                when (mensagem.optString("t")) {
                    "pong" -> continue
                    "ola" -> { conhecer(um, mensagem); mudar(um, Estado.LIGADO) }
                }
                principal.post { if (um in pcs) avisar(um, mensagem) }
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

    private suspend fun assistir(um: Pc, video: RecvStream, fila: Channel<JSONObject>) {
        val numero = ByteBuffer.wrap(video.readExact(4u)).int
        while (true) {
            val cabeca = ByteBuffer.wrap(video.readExact(6u))
            val tamanho = cabeca.int
            if (tamanho !in 0..MAIOR) return
            val tipo = cabeca.get().toInt(); val inteira = cabeca.get().toInt() == 1
            val dados = video.readExact(tamanho.toUInt())
            if (numero != um.visto) { um.visto = numero; um.recebidos = 0 }
            um.recebidos += 6L + tamanho
            fila.trySend(JSONObject().put("t", "recebi").put("v", numero).put("n", um.recebidos))
            if (atual === um) imagens?.invoke(tipo, inteira, dados)
        }
    }

    fun dizer(mensagem: JSONObject) { atual?.saida?.trySend(mensagem) }

    /** Para um computador certo, seja qual for o escolhido agora. */
    fun dizerA(um: Pc, tipo: String, vararg partes: Pair<String, Any>) {
        um.saida?.trySend(JSONObject().put("t", tipo).apply { partes.forEach { (nome, valor) -> put(nome, valor) } })
    }

    fun dizer(tipo: String, vararg partes: Pair<String, Any>) =
        dizer(JSONObject().put("t", tipo).apply { partes.forEach { (nome, valor) -> put(nome, valor) } })

    /**
     * O código que a Central mostra: a chave do computador e um segredo que vale uma vez. Um computador novo entra na
     * lista; o código de um que já está nela só atualiza os dados dele.
     */
    fun parear(codigo: String): Pareado {
        val lido = runCatching { Uri.parse(codigo.trim()) }.getOrNull() ?: return Pareado.CODIGO_ERRADO
        if (lido.scheme != "callasos" || lido.host != "parear") return Pareado.CODIGO_ERRADO
        val id = runCatching { lido.getQueryParameter("id") }.getOrNull() ?: return Pareado.CODIGO_ERRADO
        val segredo = lido.getQueryParameter("s") ?: return Pareado.CODIGO_ERRADO
        if (!Regex("[0-9a-f]{64}").matches(id) || segredo.length < 16) return Pareado.CODIGO_ERRADO
        var um = pcs.find { it.id == id }
        if (um != null) parar(um) else {
            if (pcs.size >= MAXIMO) return Pareado.CHEIO
            val ref = guardado.getInt("proximo", 2).coerceAtLeast((pcs.maxOfOrNull { it.ref.toInt() } ?: 0) + 1)
            guardado.edit().putInt("proximo", ref + 1).apply()
            um = Pc(ref.toString()).also { it.id = id }
            pcs = pcs + um
        }
        guardado.edit().putString("ordem", pcs.joinToString(",") { it.ref }).putString("${um.ref}.id", id)
            .putString("${um.ref}.segredo", segredo).putString("${um.ref}.endereco", lido.getQueryParameter("e") ?: "").apply()
        atual = um
        ajustar()
        contar()
        return Pareado.SIM
    }

    fun renomear(um: Pc, nome: String) {
        um.apelido = nome.trim().take(40)
        guardado.edit().putString("${um.ref}.apelido", um.apelido).apply()
        contar()
    }

    /** Tira da lista e apaga a chave dele: o computador removido não reconhece mais este celular. */
    fun remover(um: Pc) {
        if (um !in pcs) return
        um.removido = true
        parar(um)
        pcs = pcs - um
        if (sozinho === um) sozinho = null
        if (atual === um) atual = pcs.firstOrNull()
        val apagar = guardado.edit().putString("ordem", pcs.joinToString(",") { it.ref })
        for (campo in listOf("id", "segredo", "endereco", "dados", "chave", "ligado", "apelido")) apagar.remove("${um.ref}.$campo")
        apagar.apply()
        um.ponto?.let { antigo -> trabalho.launch { runCatching { antigo.shutdown() } } }
        um.ponto = null
        contar()
    }

    /** O pedido de desligar também conta: na próxima abertura o botão já é o de ligar. */
    fun lembrar(um: Pc, ligado: Boolean) {
        if (um.removido) return
        um.estavaLigado = ligado
        guardado.edit().putBoolean("${um.ref}.ligado", ligado).apply()
    }

    private fun conhecer(um: Pc, ola: JSONObject) {
        if (um.removido) return
        um.dados = Computador(ola)
        guardado.edit().putString("${um.ref}.dados", ola.toString()).apply()
    }

    private fun chave(um: Pc): ByteArray {
        guardado.getString("${um.ref}.chave", null)?.let { return android.util.Base64.decode(it, 0) }
        val nova = ByteArray(32).also { SecureRandom().nextBytes(it) }
        guardado.edit().putString("${um.ref}.chave", android.util.Base64.encodeToString(nova, 0)).commit()
        return nova
    }

    private fun aparelho(): String =
        android.provider.Settings.Global.getString(app.contentResolver, "device_name") ?: "${Build.MANUFACTURER} ${Build.MODEL}"

    private fun contar() = ouvintes.toList().forEach { it.mudou() }

    private fun mudar(um: Pc, novo: Estado) = principal.post { if (um in pcs) { um.estado = novo; contar() } }

    private fun avisar(de: Pc, mensagem: JSONObject) = ouvintes.toList().forEach { it.chegou(de, mensagem) }

    // --- Ligar o computador -------------------------------------------------

    enum class Caminho { CASA, ALEXA, NENHUM }

    /** Na rede de casa o sinal vai direto; de fora, quem o manda é a Alexa. */
    fun caminho(pc: Computador): Caminho = when {
        pc.mac.isNotEmpty() && emCasa(pc) -> Caminho.CASA
        pc.alexa.isNotEmpty() -> Caminho.ALEXA
        else -> Caminho.NENHUM
    }

    private fun emCasa(pc: Computador): Boolean {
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

    private fun chamarAlexa(pc: Computador) {
        val pedido = URL(pc.alexa).openConnection() as HttpURLConnection
        pedido.connectTimeout = 15_000; pedido.readTimeout = 15_000
        try {
            if (pedido.responseCode !in 200..299) throw IllegalStateException("código ${pedido.responseCode}")
        } finally { pedido.disconnect() }
    }

    /** Manda o sinal e responde, na linha principal, com o erro ou com vazio. */
    fun ligar(pc: Computador, caminho: Caminho, pronto: (String) -> Unit) {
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
                    if (pc.alexa.isNotEmpty()) runCatching { chamarAlexa(pc) }
                } else chamarAlexa(pc)
            }.exceptionOrNull()
            principal.post { pronto(if (erro == null) "" else "O pedido não chegou à Alexa (${erro.message ?: "sem internet"}).") }
        }
    }
}
