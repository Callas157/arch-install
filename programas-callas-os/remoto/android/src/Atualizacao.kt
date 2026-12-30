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

/** A aba da atualização: mostra o que muda e espera. Um toque em Atualizar baixa, com a barra, e já instala. */
class Atualizacao : Activity() {
    private lateinit var titulo: TextView
    private lateinit var detalhe: TextView
    private lateinit var andamento: TextView
    private lateinit var barra: ProgressBar
    private lateinit var grande: TextView
    private val olhar: () -> Unit = { mudou() }
    private var permitindo = false   // foi às configurações liberar a instalação
    private var perguntado = false   // a pergunta do Android já apareceu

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
    }

    override fun onStart() {
        super.onStart(); Ligacao.visivel(true)
        Atualizador.ouvintes += olhar
        Atualizador.comecou(this); Atualizador.dona = this
        if (permitindo) { permitindo = false; if (packageManager.canRequestPackageInstalls()) seguir() else mostrar(SEM_PERMISSAO) }
        Aviso.tirar(this)
        mudou()
    }

    /** A janela do Android não cobre a tela toda: ao fechar, só isto é chamado, e não onStart. */
    override fun onResume() {
        super.onResume()
        if (perguntado) { perguntado = false; Atualizador.voltou() }
    }

    override fun onStop() {
        super.onStop(); Ligacao.visivel(false)
        Atualizador.ouvintes -= olhar; Atualizador.parou()
        if (Atualizador.dona === this) Atualizador.dona = null
    }

    private fun mudou() {
        val nova = Atualizador.nova; val etapa = Atualizador.etapa
        titulo.text = when {
            nova != null -> if (nova.nome == versaoInstalada()) "Nova atualização" else "Callas OS ${nova.nome}"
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
            Etapa.PRONTO -> "Já está baixado. Falta instalar."
            Etapa.INSTALANDO -> if (Atualizador.demorou) "Está demorando mais do que devia. Veja se há uma pergunta do Android ou do Play Protect esperando, ou toque em Tentar de outro jeito. O aplicativo continua funcionando."
                else "O Android está conferindo e instalando. Pode sair desta tela: aviso quando terminar."
            Etapa.PARADO -> if (nova == null) "" else "${mega(nova, 100)} MB. Baixa e instala de uma vez. No fim, o Android fecha o aplicativo: é só abrir de novo."
        }
        grande.text = when {
            etapa == Etapa.BAIXANDO -> "Cancelar"
            etapa == Etapa.INSTALANDO && Atualizador.demorou -> "Tentar de outro jeito"
            nova != null -> if (Atualizador.erro.isEmpty()) "Atualizar" else "Tentar de novo"
            else -> "Procurar atualização"
        }
        val livre = (etapa != Etapa.INSTALANDO || Atualizador.demorou) && !(nova == null && Atualizador.procurando)
        grande.isEnabled = livre; grande.alpha = if (livre) 1f else .4f
    }

    private fun mega(nova: Nova?, parte: Int) = "%.1f".format(java.util.Locale.forLanguageTag("pt-BR"), (nova?.tamanho ?: 0) * parte / 100 / 1048576.0)

    private fun tocar() {
        when {
            Atualizador.etapa == Etapa.BAIXANDO -> Atualizador.cancelar()
            Atualizador.nova != null -> atualizar()
            else -> Atualizador.procurar(this)
        }
    }

    /** O que falta: baixar e instalar, ou só instalar o que já está aqui. */
    private fun seguir() { if (Atualizador.etapa == Etapa.PRONTO || Atualizador.etapa == Etapa.INSTALANDO) Atualizador.instalar(this) else Atualizador.baixar(this) }

    /** A permissão vem antes de baixar: depois do toque nada mais fica esperando, a não ser a pergunta do Android. */
    private fun atualizar() {
        if (packageManager.canRequestPackageInstalls()) { seguir(); return }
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
        if (!perguntado) Atualizador.respondeu(applicationContext, PackageInstaller.STATUS_FAILURE, null)
    }

    private fun mostrar(frase: String) { AlertDialog.Builder(this).setTitle("Não atualizou").setMessage(frase).setPositiveButton("Entendi", null).show() }

    companion object {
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
