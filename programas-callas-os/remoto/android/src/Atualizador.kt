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
class Nova(val numero: Int, val nome: String, val novidades: String, val resumo: String, val tamanho: Long)

/**
 * Procura versão nova no repositório e, só depois do sim da pessoa, baixa e instala por cima.
 * O Android recusa por conta própria um arquivo que não tenha a mesma assinatura do aplicativo instalado.
 */
object Atualizador {
    internal var pasta = "https://github.com/Callas157/arch-install/raw/main/programas-callas-os/remoto/"
    private val principal = Handler(Looper.getMainLooper())
    private const val MAIOR = 100L * 1024 * 1024
    var nova: Nova? = null; private set
    var ouvinte: ((codigo: Int, pedido: Intent?) -> Unit)? = null
        set(novo) { field = novo; if (novo != null) espera?.let { espera = null; novo(it.first, it.second) } }
    private var espera: Pair<Int, Intent?>? = null  // a resposta que chegou com o aplicativo fora da tela
    @Volatile private var parou = false

    /** Sem internet ou sem versão nova, fica calado. */
    fun procurar(contexto: Context, pronto: () -> Unit) {
        val atual = versao(contexto)
        thread {
            val achada = runCatching {
                val ficha = abrir("versao.json").use { it.inputStream.readNBytesAte(16 * 1024) }.let { JSONObject(String(it)) }
                Nova(ficha.getInt("versao"), ficha.getString("nome"), ficha.optString("novidades"), ficha.getString("sha256"), ficha.getLong("tamanho"))
            }.getOrNull()
            principal.post { if (achada != null) { nova = achada.takeIf { it.numero > atual }; pronto() } }
        }
    }

    fun cancelar() { parou = true }

    fun baixar(contexto: Context, alvo: Nova, andou: (Int) -> Unit, pronto: (File?, String) -> Unit) {
        parou = false
        val arquivo = File(contexto.cacheDir, "callas-os.apk")
        thread {
            val erro = runCatching {
                val conta = MessageDigest.getInstance("SHA-256")
                abrir("callas-os.apk").use { conexao ->
                    arquivo.outputStream().use { saida ->
                        val pedaco = ByteArray(1 shl 16); var visto = 0L; var antes = -1
                        while (true) {
                            val lido = conexao.inputStream.read(pedaco); if (lido < 0) break
                            if (parou) error(""); visto += lido; if (visto > MAIOR) error(DIFERENTE)
                            conta.update(pedaco, 0, lido); saida.write(pedaco, 0, lido)
                            val parte = (visto * 100 / alvo.tamanho.coerceAtLeast(1)).toInt().coerceIn(0, 100)
                            if (parte != antes) { antes = parte; principal.post { if (!parou) andou(parte) } }
                        }
                    }
                }
                if (conta.digest().joinToString("") { "%02x".format(it) } != alvo.resumo) error(DIFERENTE)
            }.exceptionOrNull()
            if (erro != null) arquivo.delete()
            principal.post {
                when {
                    parou -> pronto(null, "")
                    erro == null -> pronto(arquivo, "")
                    erro is IllegalStateException && erro.message == DIFERENTE -> pronto(null, DIFERENTE)
                    else -> pronto(null, "Não consegui baixar. Confira a internet e tente de novo.")
                }
            }
        }
    }

    /** O sistema mostra a pergunta dele quando precisa; a resposta chega em Recibo. */
    fun instalar(contexto: Context, arquivo: File, falhou: (String) -> Unit) {
        thread {
            val erro = runCatching {
                val oficina = contexto.packageManager.packageInstaller
                for (velha in oficina.mySessions) runCatching { oficina.abandonSession(velha.sessionId) }
                val pedido = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
                    setAppPackageName(contexto.packageName); setSize(arquivo.length())
                    if (Build.VERSION.SDK_INT >= 31) setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
                }
                val numero = oficina.createSession(pedido)
                oficina.openSession(numero).use { sessao ->
                    sessao.openWrite("callas-os.apk", 0, arquivo.length()).use { saida ->
                        arquivo.inputStream().use { it.copyTo(saida) }; sessao.fsync(saida)
                    }
                    // O sistema preenche a resposta: por isso mutável, e com destino certo.
                    val marcas = PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0)
                    sessao.commit(PendingIntent.getBroadcast(contexto, numero, Intent(contexto, Recibo::class.java), marcas).intentSender)
                }
            }.exceptionOrNull()
            arquivo.delete()
            if (erro != null) principal.post { falhou("O celular não aceitou a instalação. Tente de novo.") }
        }
    }

    internal fun respondeu(codigo: Int, pedido: Intent?) { ouvinte?.invoke(codigo, pedido) ?: run { espera = codigo to pedido } }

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

    private fun abrir(nome: String) = (URL(pasta + nome).openConnection() as HttpURLConnection).apply {
        connectTimeout = 10_000; readTimeout = 20_000; useCaches = false
        if (responseCode != 200) { disconnect(); error("resposta $responseCode") }
    }

    private inline fun <T> HttpURLConnection.use(faz: (HttpURLConnection) -> T): T = try { faz(this) } finally { disconnect() }

    private fun java.io.InputStream.readNBytesAte(limite: Int): ByteArray {
        val saida = java.io.ByteArrayOutputStream(); val pedaco = ByteArray(4096)
        while (saida.size() <= limite) { val lido = read(pedaco); if (lido < 0) return saida.toByteArray(); saida.write(pedaco, 0, lido) }
        error("ficha grande demais")
    }

    private const val DIFERENTE = "O arquivo veio diferente do publicado. Se a versão acabou de sair, tente de novo em alguns minutos."
}

/** Só o sistema chega aqui: não é exportado. */
class Recibo : BroadcastReceiver() {
    override fun onReceive(contexto: Context, resposta: Intent) {
        if (!resposta.hasExtra(PackageInstaller.EXTRA_STATUS)) return
        val pedido = if (Build.VERSION.SDK_INT >= 33) resposta.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java)
            else @Suppress("DEPRECATION") resposta.getParcelableExtra(Intent.EXTRA_INTENT)
        Atualizador.respondeu(resposta.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE), pedido)
    }
}
