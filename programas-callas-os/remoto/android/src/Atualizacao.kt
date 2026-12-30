package io.github.callas157.remoto

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.content.pm.PackageInstaller
import android.net.Uri
import android.os.Bundle
import android.provider.Settings
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.Space
import android.widget.TextView

/** A aba da atualização: baixa mostrando a barra e, no fim, espera a pessoa tocar em Atualizar. */
class Atualizacao : Activity() {
    private lateinit var titulo: TextView
    private lateinit var detalhe: TextView
    private lateinit var andamento: TextView
    private lateinit var barra: ProgressBar
    private lateinit var grande: TextView
    private val olhar: () -> Unit = { mudou() }
    private var permitindo = false   // foi às configurações liberar a instalação
    private var perguntado = false   // a pergunta do Android já apareceu
    private var pediu = false        // chegou aqui pelo aviso: tocar nele já é pedir para baixar

    override fun onCreate(antes: Bundle?) {
        super.onCreate(antes)
        val coluna = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER_HORIZONTAL; setPadding(dp(20), dp(8), dp(20), dp(16)) }
        fun por(vista: View, topo: Int = 0, largura: Int = MATCH_PARENT, altura: Int = WRAP_CONTENT, peso: Float = 0f) =
            coluna.addView(vista, LinearLayout.LayoutParams(largura, altura, peso).apply { topMargin = dp(topo) })
        por(cabecalho("Atualização"))
        por(Space(this), altura = 0, peso = 1f)
        por(ImageView(this).apply { setImageResource(R.drawable.escudo) }, largura = dp(92), altura = dp(92))
        titulo = texto("", 22, CLARO, true).apply { gravity = Gravity.CENTER }
        por(titulo, 18)
        detalhe = texto("", 15, CINZA).apply { gravity = Gravity.CENTER; setLineSpacing(0f, 1.15f) }
        por(detalhe, 8)
        barra = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply { max = 100 }
        por(barra, 26)
        andamento = texto("", 14, CLARO).apply { gravity = Gravity.CENTER }
        por(andamento, 6)
        por(Space(this), altura = 0, peso = 1f)
        grande = botao("", true) { tocar() }
        por(grande)
        por(botao("Baixar o APK no GitHub") { abrirPagina(DOWNLOAD) }, 12)
        por(texto("Se por aqui não der certo, baixe por essa página e instale por cima. O pareamento continua.", 13, CINZA).apply { gravity = Gravity.CENTER }, 8)
        val raiz = Fundo(this)
        raiz.addView(coluna, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        margens(raiz)
        setContentView(raiz)
        if (antes == null) pediu = intent.getBooleanExtra(BAIXAR, false)
    }

    override fun onNewIntent(novo: Intent) { super.onNewIntent(novo); if (novo.getBooleanExtra(BAIXAR, false)) { pediu = true; mudou() } }

    override fun onStart() {
        super.onStart(); Ligacao.visivel(true)
        Atualizador.ouvintes += olhar
        Atualizador.comecou(this); Atualizador.dona = this
        if (permitindo) { permitindo = false; if (packageManager.canRequestPackageInstalls()) Atualizador.instalar(this) else mostrar(SEM_PERMISSAO) }
        // Voltou sem responder à pergunta do Android: depois de um tempo, o botão volta a valer.
        if (perguntado) { perguntado = false; grande.postDelayed({ if (Atualizador.etapa == Etapa.INSTALANDO) Atualizador.respondeu(PackageInstaller.STATUS_FAILURE_ABORTED, null) }, 20_000) }
        Aviso.tirar(this)
        mudou()
    }

    override fun onStop() {
        super.onStop(); Ligacao.visivel(false)
        Atualizador.ouvintes -= olhar; Atualizador.parou()
        if (Atualizador.dona === this) Atualizador.dona = null
    }

    private fun mudou() {
        val nova = Atualizador.nova; val etapa = Atualizador.etapa
        if (pediu && nova != null) { pediu = false; if (etapa == Etapa.PARADO) { Atualizador.baixar(this); return } }
        titulo.text = when {
            nova != null -> "Callas OS ${nova.nome}"
            Atualizador.procurando -> "Procurando…"
            Atualizador.semResposta -> "Não consegui conferir"
            else -> "Tudo em dia"
        }
        detalhe.text = when {
            Atualizador.erro.isNotEmpty() -> Atualizador.erro
            nova != null -> nova.novidades
            Atualizador.procurando -> ""
            Atualizador.semResposta -> "Veja se o celular está com internet e tente de novo."
            else -> "A versão ${versaoInstalada()} é a mais nova."
        }
        detalhe.setTextColor(if (Atualizador.erro.isNotEmpty()) VERMELHO else CINZA)
        val andando = etapa == Etapa.BAIXANDO || etapa == Etapa.PRONTO || etapa == Etapa.INSTALANDO
        barra.visibility = if (andando) View.VISIBLE else View.INVISIBLE
        barra.isIndeterminate = etapa == Etapa.INSTALANDO
        barra.progress = if (etapa == Etapa.BAIXANDO) Atualizador.parte else 100
        andamento.text = when (etapa) {
            Etapa.BAIXANDO -> "Baixando… ${Atualizador.parte}%  ·  ${mega(nova, Atualizador.parte)} de ${mega(nova, 100)} MB"
            Etapa.PRONTO -> "Baixado. Ao atualizar, o Android fecha o aplicativo. Depois é só abrir de novo."
            Etapa.INSTALANDO -> "Instalando…"
            Etapa.PARADO -> ""
        }
        grande.text = when {
            etapa == Etapa.BAIXANDO -> "Cancelar"
            etapa == Etapa.PRONTO || etapa == Etapa.INSTALANDO -> "Atualizar"
            nova != null -> if (Atualizador.erro.isEmpty()) "Baixar" else "Tentar de novo"
            else -> "Procurar atualização"
        }
        val livre = etapa != Etapa.INSTALANDO && !(nova == null && Atualizador.procurando)
        grande.isEnabled = livre; grande.alpha = if (livre) 1f else .4f
    }

    private fun mega(nova: Nova?, parte: Int) = "%.1f".format(java.util.Locale.forLanguageTag("pt-BR"), (nova?.tamanho ?: 0) * parte / 100 / 1048576.0)

    private fun tocar() {
        when {
            Atualizador.etapa == Etapa.BAIXANDO -> Atualizador.cancelar()
            Atualizador.etapa == Etapa.PRONTO -> instalar()
            Atualizador.nova != null -> Atualizador.baixar(this)
            else -> Atualizador.procurar(this)
        }
    }

    private fun instalar() {
        if (packageManager.canRequestPackageInstalls()) { Atualizador.instalar(this); return }
        AlertDialog.Builder(this).setTitle("Uma permissão, uma vez só")
            .setMessage("O Android precisa que você permita que o Callas OS se atualize. Ligue a chave na próxima tela e volte para cá.")
            .setNegativeButton("Agora não", null).setPositiveButton("Continuar") { _, _ ->
                permitindo = runCatching { startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:$packageName"))) }.isSuccess
                if (!permitindo) mostrar(SEM_PERMISSAO)
            }.show()
    }

    /** A pergunta que é do próprio Android. */
    fun confirmar(pedido: Intent) {
        perguntado = runCatching { startActivity(pedido) }.isSuccess
        if (!perguntado) Atualizador.respondeu(PackageInstaller.STATUS_FAILURE, null)
    }

    private fun mostrar(frase: String) { AlertDialog.Builder(this).setTitle("Não atualizou").setMessage(frase).setPositiveButton("Entendi", null).show() }

    companion object {
        const val BAIXAR = "baixar"
        const val SEM_PERMISSAO = "Sem essa permissão o Android não deixa o aplicativo se atualizar. Você pode tentar de novo quando quiser."
        const val REPOSITORIO = "https://github.com/Callas157/arch-install"
        const val DOWNLOAD = "$REPOSITORIO/tree/main/programas-callas-os/remoto#readme"
    }
}

fun Activity.versaoInstalada(): String = packageManager.getPackageInfo(packageName, 0).versionName ?: ""

fun Activity.abrirPagina(endereco: String) {
    if (runCatching { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(endereco))) }.isFailure)
        AlertDialog.Builder(this).setTitle("Abra no navegador").setMessage(endereco).setPositiveButton("Entendi", null).show()
}

/** Voltar e o nome da tela. */
fun Activity.cabecalho(nome: String) = LinearLayout(this).apply {
    gravity = Gravity.CENTER_VERTICAL
    addView(Icone(context, Traco.MOSTRAR).apply {
        setPadding(dp(11), dp(11), dp(11), dp(11)); contentDescription = "Voltar"; background = fundo(0, 0, 23); isClickable = true; setOnClickListener { finish() }
    }, LinearLayout.LayoutParams(dp(46), dp(46)))
    addView(texto(nome, 21, CLARO, true), LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { leftMargin = dp(6) })
}
