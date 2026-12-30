package io.github.callas157.remoto

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.os.Build
import android.os.Handler
import android.os.Looper
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import kotlin.concurrent.thread
import org.json.JSONObject

/** Versão que está no repositório e ainda não está neste celular. */
class Nova(val numero: Int, val nome: String, val novidades: String, val resumo: String, val tamanho: Long, val entrega: String, val arquivo: String = "callas-os.apk")

enum class Etapa { PARADO, BAIXANDO, PRONTO, INSTALANDO }

/**
 * Procura versão nova no repositório. Só baixa e instala quando a pessoa pede; o andamento fica aqui, e as telas olham.
 * O Android recusa por conta própria um arquivo que não tenha a mesma assinatura do aplicativo instalado.
 */
object Atualizador {
    // O endereço da main fica guardado cinco minutos no GitHub. O da última entrega ({}) não atrasa nem mistura versões.
    internal var pasta = "https://github.com/Callas157/arch-install/raw/{}/programas-callas-os/remoto/"
    internal var entregas = "https://github.com/Callas157/arch-install/info/refs?service=git-upload-pack"
    private val principal = Handler(Looper.getMainLooper())
    private const val MAIOR = 100L * 1024 * 1024
    private const val DE_NOVO = 60_000L
    val ouvintes = LinkedHashSet<() -> Unit>()
    var nova: Nova? = null; private set
    var etapa = Etapa.PARADO; private set
    var parte = 0; private set
    var erro = ""; private set
    var procurando = false; private set
    var semResposta = false; private set
    var naTela = 0; private set  // telas à vista: com alguma, a notificação não precisa aparecer
    var dona: Atualizacao? = null
        set(tela) { field = tela; val pedido = espera; if (tela != null && pedido != null) { espera = null; tela.confirmar(pedido) } }
    /** O arquivo já está com o Android. */
    var entregue = false; private set
    private var espera: Intent? = null  // a pergunta do Android que chegou com a aba fora da tela
    private var baixado: Nova? = null
    private var conferido = 0L
    @Volatile private var volta = 0     // cada download tem o seu número: o cancelado não fala mais

    private fun contar() = ouvintes.toList().forEach { it() }

    private var ronda: Runnable? = null

    /** Ao abrir e, com uma tela à vista, a cada poucos minutos. */
    fun comecou(contexto: Context) {
        naTela++
        ronda?.let { principal.removeCallbacks(it) }
        val app = contexto.applicationContext
        val vez = object : Runnable { override fun run() { procurar(app); principal.postDelayed(this, DE_NOVO) } }
        ronda = vez
        principal.postDelayed(vez, if (System.currentTimeMillis() - conferido > 20_000) 0 else DE_NOVO)
    }

    fun parou() { naTela--; if (naTela == 0) ronda?.let { principal.removeCallbacks(it) } }

    fun procurar(contexto: Context, pronto: () -> Unit = {}) {
        val atual = versao(contexto); val opcoes = Opcoes(contexto)
        conferido = System.currentTimeMillis(); procurando = true; contar()
        thread {
            val achada = runCatching {
                val entrega = ultima()
                // Nada entrou no repositório desde a última olhada: é só isto, uns 2 KB.
                if (entrega != "main" && opcoes.entrega == "$entrega $atual") return@runCatching Nova(atual, "", "", "", 0, entrega)
                val ficha = abrir("versao.json", entrega).use { it.inputStream.readNBytesAte(16 * 1024) }.let { JSONObject(String(it)) }
                // Quase metade do arquivo é para celulares de 32 bits: um de 64 baixa só a parte dele.
                val so64 = ficha.optJSONObject("arm64").takeIf { Build.SUPPORTED_ABIS.firstOrNull() == "arm64-v8a" }; val pacote = so64 ?: ficha
                Nova(ficha.getInt("versao"), ficha.getString("nome"), ficha.optString("novidades"), pacote.getString("sha256"), pacote.getLong("tamanho"), entrega,
                    if (so64 != null) "callas-os-64.apk" else "callas-os.apk")
                    .also { if (it.numero <= atual) opcoes.entrega = "$entrega $atual" }
            }.getOrNull()
            principal.post {
                procurando = false; semResposta = achada == null
                // No meio do download ou da instalação, a versão escolhida não troca.
                if (achada != null && (etapa == Etapa.PARADO || etapa == Etapa.PRONTO)) {
                    if (achada.numero > atual) {
                        if (etapa == Etapa.PRONTO && baixado?.resumo != achada.resumo) { etapa = Etapa.PARADO; erro = "" }
                        nova = achada
                    } else { nova = null; etapa = Etapa.PARADO; erro = ""; lugar(contexto).delete() }
                }
                contar(); pronto()
            }
        }
    }

    /** O Android não respondeu logo: a pessoa pode tentar de outro jeito, e nada fica preso esperando por ele. */
    var demorou = false; private set
    private var sessao = -1  // a resposta de uma instalação antiga não vale para a de agora
    private val demora = Runnable { if (etapa == Etapa.INSTALANDO && !demorou) { demorou = true; contar() } }
    private val chega = Runnable { if (etapa == Etapa.INSTALANDO) { sessao = -1; espera = null; etapa = Etapa.PRONTO; erro = SEM_FIM; contar() } }

    /** A pergunta do Android fechou: se nada acontecer logo, o botão volta. */
    fun voltou() { principal.removeCallbacks(demora); principal.postDelayed(demora, 10_000) }

    private fun lugar(contexto: Context) = File(contexto.cacheDir, "callas-os.apk")

    fun cancelar() { if (etapa == Etapa.BAIXANDO) { volta++; etapa = Etapa.PARADO; contar() } }

    /** Baixa e, conferido o arquivo, já instala: foi isso que a pessoa pediu ao tocar em Atualizar. */
    fun baixar(contexto: Context) {
        val alvo = nova ?: return
        if (etapa != Etapa.PARADO) return
        val minha = ++volta; val arquivo = lugar(contexto); val meio = File(contexto.cacheDir, "callas-os-$minha.parte")
        etapa = Etapa.BAIXANDO; parte = 0; erro = ""; Andamento.comecar(contexto); contar()
        val comecou = System.currentTimeMillis()
        thread {
            val falha = runCatching {
                val conta = MessageDigest.getInstance("SHA-256")
                abrir(alvo.arquivo, alvo.entrega).use { conexao ->
                    meio.outputStream().use { saida ->
                        val pedaco = ByteArray(1 shl 16); var visto = 0L; var antes = -1
                        while (true) {
                            val lido = conexao.inputStream.read(pedaco); if (lido < 0) break
                            if (volta != minha) error(""); visto += lido; if (visto > MAIOR) error(DIFERENTE)
                            conta.update(pedaco, 0, lido); saida.write(pedaco, 0, lido)
                            val agora = (visto * 100 / alvo.tamanho.coerceAtLeast(1)).toInt().coerceIn(0, 100)
                            if (agora != antes) { antes = agora; principal.post { if (volta == minha && etapa == Etapa.BAIXANDO) { parte = agora; contar() } } }
                        }
                    }
                }
                if (conta.digest().joinToString("") { "%02x".format(it) } != alvo.resumo) error(DIFERENTE)
            }.exceptionOrNull()
            principal.post {
                if (volta != minha) { meio.delete(); return@post }
                if (falha == null && meio.renameTo(arquivo)) { baixado = alvo; etapa = Etapa.PRONTO; Opcoes(contexto).baixou = System.currentTimeMillis() - comecou; instalar(contexto); return@post }
                else {
                    meio.delete(); etapa = Etapa.PARADO
                    erro = if (falha is IllegalStateException && falha.message == DIFERENTE) DIFERENTE else "Não consegui baixar. Confira a internet e tente de novo."
                }
                contar()
            }
        }
    }

    /**
     * O sistema mostra a pergunta dele quando precisa; a resposta chega em Recibo. Se uma instalação sem pergunta já ficou
     * parada neste celular, ele passa a perguntar sempre: com a janela do Android à vista, dá para ver o que falta.
     */
    fun instalar(contexto: Context) {
        if (etapa != Etapa.PRONTO && !(etapa == Etapa.INSTALANDO && demorou)) return
        val app = contexto.applicationContext; val arquivo = lugar(app); val opcoes = Opcoes(app)
        if (opcoes.entregou > 0) opcoes.perguntar = true  // a anterior foi entregue e nunca teve resposta
        val perguntar = opcoes.perguntar
        sessao = -2; espera = null; demorou = false; entregue = false  // -2: nenhuma resposta de antes vale
        etapa = Etapa.INSTALANDO; erro = ""; Andamento.comecar(app); contar()
        principal.removeCallbacks(demora); principal.removeCallbacks(chega)
        principal.postDelayed(demora, 45_000); principal.postDelayed(chega, LIMITE)
        thread {
            val falha = runCatching {
                val oficina = app.packageManager.packageInstaller
                for (velha in oficina.mySessions) runCatching { oficina.abandonSession(velha.sessionId) }
                val pedido = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
                    setAppPackageName(app.packageName); setSize(arquivo.length())
                    if (Build.VERSION.SDK_INT >= 31) setRequireUserAction(if (perguntar) PackageInstaller.SessionParams.USER_ACTION_REQUIRED else PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
                }
                val numero = oficina.createSession(pedido); sessao = numero
                oficina.openSession(numero).use { sessao ->
                    sessao.openWrite("callas-os.apk", 0, arquivo.length()).use { saida ->
                        arquivo.inputStream().use { it.copyTo(saida) }; sessao.fsync(saida)
                    }
                    // O sistema preenche a resposta: por isso mutável, e com destino certo.
                    opcoes.entregou = System.currentTimeMillis()
                    val marcas = PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0)
                    sessao.commit(PendingIntent.getBroadcast(app, numero, Intent(app, Recibo::class.java), marcas).intentSender)
                }
            }.exceptionOrNull()
            // Entregue, o resto é do Android: o serviço não precisa mais segurar o aplicativo acordado.
            principal.post { if (falha != null) respondeu(app, PackageInstaller.STATUS_FAILURE, null) else if (etapa == Etapa.INSTALANDO && sessao >= 0) { entregue = true; Andamento.entregue(app); contar() } }
        }
    }

    /** O que o Android disse. Quando dá certo, ele fecha o aplicativo antes de chegar aqui. */
    internal fun respondeu(contexto: Context, codigo: Int, pedido: Intent?, numero: Int = -1) {
        // Se o Android fechou o aplicativo enquanto isso, não há sessão guardada, e a resposta vale.
        if (numero >= 0 && sessao != -1 && numero != sessao) return
        if (codigo == PackageInstaller.STATUS_PENDING_USER_ACTION && pedido != null) {
            // Com o aplicativo fora da tela, a pergunta do Android não aparece sozinha: sem aviso, ficaria parada até a pessoa voltar.
            dona?.confirmar(pedido) ?: run {
                espera = pedido; contar()
                Aviso.mostrar(contexto, "Falta confirmar a atualização", "O Android quer a sua confirmação para instalar. Toque aqui.", true, Aviso.FALTA)
            }
            return
        }
        // O arquivo continua aqui: tentar de novo não baixa outra vez.
        principal.removeCallbacks(demora); principal.removeCallbacks(chega)
        Opcoes(contexto).entregou = 0; Andamento.tirar(contexto)
        espera = null; sessao = -1; demorou = false
        val falhou = codigo != PackageInstaller.STATUS_SUCCESS && codigo != PackageInstaller.STATUS_FAILURE_ABORTED
        if (falhou && naTela == 0) Aviso.mostrar(contexto, "A atualização não terminou", frase(codigo), true)
        if (etapa == Etapa.PARADO) return  // o aplicativo acabou de acordar só para ouvir isto
        erro = if (codigo == PackageInstaller.STATUS_SUCCESS) "" else frase(codigo)
        etapa = if (codigo == PackageInstaller.STATUS_SUCCESS) Etapa.PARADO else Etapa.PRONTO
        contar()
    }

    fun frase(codigo: Int) = when (codigo) {
        PackageInstaller.STATUS_FAILURE_ABORTED -> ""  // a própria pessoa desistiu
        PackageInstaller.STATUS_FAILURE_BLOCKED -> "O celular bloqueou a instalação. Num Samsung, desligue o Bloqueador automático em Segurança e privacidade e tente de novo."
        PackageInstaller.STATUS_FAILURE_STORAGE -> "Falta espaço no celular."
        PackageInstaller.STATUS_FAILURE_CONFLICT, PackageInstaller.STATUS_FAILURE_INCOMPATIBLE -> "Esta versão não combina com o aplicativo instalado."
        else -> "O celular não aceitou a instalação. Tente de novo, ou instale pelo cabo na Central."
    }

    fun versao(contexto: Context): Int = contexto.packageManager.getPackageInfo(contexto.packageName, 0).let {
        if (Build.VERSION.SDK_INT >= 28) it.longVersionCode.toInt() else @Suppress("DEPRECATION") it.versionCode
    }

    /** O número da última entrega da main; se o GitHub não disser, a própria main serve. */
    private fun ultima() = runCatching {
        val lista = conectar(entregas).use { String(it.inputStream.readNBytesAte(512 * 1024)) }
        Regex("([0-9a-f]{40}) refs/heads/main\\b").find(lista)!!.groupValues[1]
    }.getOrDefault("main")

    private fun abrir(nome: String, entrega: String) = conectar(pasta.replace("{}", entrega) + nome)

    private fun conectar(endereco: String) = (URL(endereco).openConnection() as HttpURLConnection).apply {
        connectTimeout = 10_000; readTimeout = 20_000; useCaches = false
        if (responseCode != 200) { disconnect(); error("resposta $responseCode") }
    }

    private inline fun <T> HttpURLConnection.use(faz: (HttpURLConnection) -> T): T = try { faz(this) } finally { disconnect() }

    private fun java.io.InputStream.readNBytesAte(limite: Int): ByteArray {
        val saida = java.io.ByteArrayOutputStream(); val pedaco = ByteArray(4096)
        while (saida.size() <= limite) { val lido = read(pedaco); if (lido < 0) return saida.toByteArray(); saida.write(pedaco, 0, lido) }
        error("ficha grande demais")
    }

    private const val LIMITE = 5 * 60_000L
    private const val SEM_FIM = "O Android não respondeu. Toque em Tentar de novo: desta vez ele vai mostrar a janela dele. O aplicativo continua funcionando."
    private const val DIFERENTE = "O arquivo veio diferente do publicado. Tente de novo."
}

/** Só o sistema chega aqui: não é exportado. */
class Recibo : BroadcastReceiver() {
    override fun onReceive(contexto: Context, resposta: Intent) {
        if (!resposta.hasExtra(PackageInstaller.EXTRA_STATUS)) return
        val pedido = if (Build.VERSION.SDK_INT >= 33) resposta.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java)
            else @Suppress("DEPRECATION") resposta.getParcelableExtra(Intent.EXTRA_INTENT)
        Atualizador.respondeu(contexto.applicationContext, resposta.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE), pedido,
            resposta.getIntExtra(PackageInstaller.EXTRA_SESSION_ID, -1))
    }
}
