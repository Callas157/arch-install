package io.github.callas157.remoto

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.content.pm.PackageInstaller
import android.net.Uri
import android.provider.Settings
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowManager
import android.view.inputmethod.EditorInfo
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.Space
import android.widget.TextView
import org.json.JSONObject

/** A primeira tela: o computador está ligado? Então entrar nele, com a senha do Linux se ele parou no login. Está desligado? Então ligar. */
class Principal : Activity(), Ligacao.Ouvinte {
    private lateinit var nome: TextView
    private lateinit var situacao: TextView
    private lateinit var detalhe: TextView
    private lateinit var grande: TextView
    private lateinit var energia: LinearLayout
    private lateinit var novo: TextView
    private lateinit var rodape: TextView
    private val relogio = Handler(Looper.getMainLooper())
    private var espera = ""          // "Ligando…", "Desligando…" ou "Entrando…"
    private var limite = 0L
    private var senha: AlertDialog? = null
    private var perguntou = false    // uma vez por conexão; depois disso, só pelo botão
    private var aviso: AlertDialog? = null   // a atualização: a pergunta ou o andamento
    private var avisar = false               // há versão nova e a pessoa ainda não respondeu
    private var permitindo = false           // foi às configurações liberar a instalação
    private var procurou = 0L

    override fun onCreate(antes: Bundle?) {
        super.onCreate(antes)
        val raiz = Fundo(this)
        val coluna = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER_HORIZONTAL }
        fun por(vista: View, topo: Number = 0, largura: Int = MATCH_PARENT, altura: Int = WRAP_CONTENT, peso: Float = 0f) =
            coluna.addView(vista, LinearLayout.LayoutParams(largura, altura, peso).apply { topMargin = dp(topo) })

        por(Space(this), altura = 0, peso = 1f)
        por(ImageView(this).apply { setImageResource(R.drawable.escudo) }, largura = dp(124), altura = dp(124))
        nome = texto("Callas OS", 26, CLARO, true).apply { gravity = Gravity.CENTER; maxLines = 1; ellipsize = android.text.TextUtils.TruncateAt.END }
        por(nome, 18)
        situacao = texto("", 15, CINZA, true).apply { gravity = Gravity.CENTER }
        por(situacao, 6)
        detalhe = texto("", 14, CINZA).apply { gravity = Gravity.CENTER; setLineSpacing(0f, 1.15f) }
        por(detalhe, 14)
        por(Space(this), altura = 0, peso = 1f)
        grande = botao("", true) { tocar() }
        por(grande)
        energia = LinearLayout(this)
        for ((traco, titulo, acao) in listOf(Triple(Traco.LIGAR, "Desligar", "desligar"), Triple(Traco.REINICIAR, "Reiniciar", "reiniciar"),
                Triple(Traco.DORMIR, "Suspender", "suspender"))) {
            val opcao = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER; background = fundo(CARTAO, BORDA, 14)
                setPadding(0, dp(12), 0, dp(12)); isClickable = true; contentDescription = titulo
                addView(Icone(context, traco, AZUL), LinearLayout.LayoutParams(dp(24), dp(24)))
                addView(texto(titulo, 13, CLARO).apply { gravity = Gravity.CENTER }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(6) })
                setOnClickListener { pedirEnergia(titulo, acao) }
            }
            energia.addView(opcao, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { if (energia.childCount > 0) leftMargin = dp(10) })
        }
        por(energia, 12)
        novo = botao("Atualizar este aplicativo") { perguntarAtualizacao() }
        por(novo, 12)
        rodape = texto("", 14, CINZA).apply { gravity = Gravity.CENTER; setPadding(dp(12), dp(14), dp(12), dp(14)); isClickable = true }
        por(rodape, 8)
        coluna.setPadding(dp(26), dp(12), dp(26), dp(10))
        raiz.addView(coluna, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        margens(raiz)
        setContentView(raiz)
        if (antes == null) receber(intent)
        mudou()
    }

    override fun onNewIntent(novo: Intent) { super.onNewIntent(novo); receber(novo) }

    private fun receber(pedido: Intent?) {
        val codigo = pedido?.dataString ?: return
        // Um endereço pode vir de qualquer página: trocar de computador precisa de um sim.
        if (Ligacao.estado == Estado.SEM_PC) parear(codigo)
        else perguntar("Trocar de computador?", "Este celular deixa de controlar ${Ligacao.pc.nome} e passa a controlar o do código.", "Trocar") { parear(codigo) }
    }

    override fun onStart() {
        super.onStart(); Ligacao.ouvintes += this; Ligacao.visivel(true); mudou()
        Atualizador.ouvinte = ::respondeu
        if (permitindo) { permitindo = false; if (packageManager.canRequestPackageInstalls()) baixar() else recusou(SEM_PERMISSAO) }
        else if (aviso == null && System.currentTimeMillis() - procurou > 6 * 3600_000L) {
            procurou = System.currentTimeMillis()
            Atualizador.procurar(this) { avisar = Atualizador.nova != null; if (!isDestroyed) mudou() }
        }
    }
    override fun onStop() {
        super.onStop(); Ligacao.ouvintes -= this; Ligacao.visivel(false); Atualizador.ouvinte = null
        fecharSenha(); perguntou = false  // a senha pela metade não espera ninguém
    }

    override fun onDestroy() { Atualizador.cancelar(); fecharAviso(); super.onDestroy() }

    override fun mudou() {
        val estado = Ligacao.estado; val pc = Ligacao.pc
        val ligado = estado == Estado.LIGADO
        val entrou = espera == ENTRANDO && ligado && pc.sessao
        if (espera == LIGANDO && ligado || espera == DESLIGANDO && estado == Estado.DESLIGADO ||
            espera == ENTRANDO && ligado && pc.sessao || espera.isNotEmpty() && System.currentTimeMillis() > limite) {
            if (espera == LIGANDO && !ligado) detalhe.text = "O computador não respondeu em três minutos. Confira se ele está na tomada e no cabo de rede."
            else detalhe.text = ""
            espera = ""
        }
        if (!ligado || pc.sessao) { fecharSenha(); perguntou = false }
        nome.text = if (estado == Estado.SEM_PC) "Callas OS" else pc.nome
        val (frase, cor) = when {
            espera.isNotEmpty() -> espera to AZUL
            estado == Estado.SEM_PC -> "Seu computador, no celular" to CINZA
            estado == Estado.PROCURANDO -> "Procurando…" to CINZA
            estado == Estado.DESLIGADO -> "●  Desligado ou sem internet" to CINZA
            pc.sessao -> "●  Ligado" to VERDE
            else -> "●  Ligado, na tela de login" to VERDE
        }
        situacao.text = frase; situacao.setTextColor(cor)
        grande.text = when {
            estado == Estado.SEM_PC -> "Ler o código do computador"
            ligado && pc.sessao -> "Ver a tela"
            ligado -> "Digitar a senha do Linux"
            else -> "Ligar o computador"
        }
        val livre = espera.isEmpty() && estado != Estado.PROCURANDO
        grande.isEnabled = livre; grande.alpha = if (livre) 1f else .4f
        energia.visibility = if (estado == Estado.SEM_PC) View.GONE else View.VISIBLE
        for (posicao in 0 until energia.childCount) energia.getChildAt(posicao).let { it.isEnabled = ligado && livre; it.alpha = if (it.isEnabled) 1f else .35f }
        novo.visibility = if (Atualizador.nova != null) View.VISIBLE else View.GONE
        if (estado == Estado.SEM_PC) {
            detalhe.text = AJUDA
            rodape.text = "Digitar o código"; rodape.setOnClickListener { digitar() }
        } else {
            if (detalhe.text == AJUDA) detalhe.text = ""
            rodape.text = "Trocar de computador"
            rodape.setOnClickListener {
                perguntar("Trocar de computador?", "Este celular deixa de controlar ${pc.nome}. Para voltar, leia o código dele de novo.", "Trocar") { Ligacao.esquecer(); detalhe.text = "" }
            }
        }
        if (entrou) startActivity(Intent(this, Tela::class.java))
        else if (avisar && aviso == null && senha == null && espera.isEmpty()) perguntarAtualizacao()
        else if (ligado && !pc.sessao && espera.isEmpty() && !perguntou && aviso == null) pedirSenha()
    }

    override fun chegou(mensagem: JSONObject) {
        when (mensagem.optString("t")) {
            "senha" -> if (mensagem.optBoolean("certa")) { esperar(ENTRANDO, 60); perguntarSessao() }
                else { espera = ""; mudou(); pedirSenha(mensagem.optString("texto")) }
            "recusado", "erro" -> { espera = ""; mudou(); mostrar("Não deu certo", mensagem.optString("texto")) }
        }
    }

    private fun tocar() {
        when {
            Ligacao.estado == Estado.SEM_PC -> startActivityForResult(Intent(this, Leitor::class.java), LER)
            Ligacao.estado == Estado.LIGADO && Ligacao.pc.sessao -> startActivity(Intent(this, Tela::class.java))
            Ligacao.estado == Estado.LIGADO -> pedirSenha()
            else -> ligar()
        }
    }

    /** A senha vai direto para a tela de login do computador, que confere. O aplicativo não a guarda. */
    private fun pedirSenha(erro: String = "") {
        if (isFinishing || senha != null) return
        perguntou = true
        val campo = EditText(this).apply {
            hint = "Senha do Linux"; setTextColor(CLARO); setHintTextColor(CINZA); textSize = 17f; isSaveEnabled = false; maxLines = 1
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
            typeface = android.graphics.Typeface.DEFAULT  // o tipo senha troca a letra
            imeOptions = EditorInfo.IME_ACTION_GO or EditorInfo.IME_FLAG_NO_EXTRACT_UI or
                (if (android.os.Build.VERSION.SDK_INT >= 26) EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING else 0)
            if (android.os.Build.VERSION.SDK_INT >= 26) importantForAutofill = View.IMPORTANT_FOR_AUTOFILL_NO
        }
        val moldura = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; setPadding(dp(22), dp(8), dp(22), 0)
            if (erro.isNotEmpty()) addView(texto(erro, 14, VERMELHO, true).apply { setPadding(dp(4), 0, 0, dp(6)) })
            addView(campo)
        }
        fun enviar() {
            val digitada = campo.text.toString(); campo.text.clear(); fecharSenha()
            if (digitada.isEmpty()) return
            esperar(CONFERINDO, 25)
            Ligacao.dizer("entrar", "senha" to digitada)
        }
        senha = AlertDialog.Builder(this).setTitle(Ligacao.pc.nome).setMessage("O computador está na tela de login. Digite a senha do Linux para entrar.")
            .setView(moldura).setNegativeButton("Agora não", null).setPositiveButton("Entrar") { _, _ -> enviar() }
            .setOnDismissListener { if (senha === it) senha = null; if (avisar && !isFinishing) relogio.post { mudou() } }.create().apply {
                window?.addFlags(WindowManager.LayoutParams.FLAG_SECURE)  // fica fora de capturas e dos aplicativos recentes
                window?.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE)
            }
        campo.setOnEditorActionListener { _, acao, _ -> if (acao == EditorInfo.IME_ACTION_GO) enviar(); true }
        senha?.show(); campo.requestFocus()
    }

    private fun fecharSenha() { senha?.dismiss(); senha = null }

    private fun perguntarSessao() {
        relogio.postDelayed({ if (espera == ENTRANDO) { Ligacao.dizer("atualizar"); perguntarSessao() } }, 3000)
    }

    private fun ligar() {
        val caminho = Ligacao.caminho()
        if (caminho == Ligacao.Caminho.NENHUM) {
            val alexa = packageManager.getLaunchIntentForPackage("com.amazon.dee.app")
            AlertDialog.Builder(this).setTitle("Você está fora de casa")
                .setMessage("Daqui, quem liga o computador é a Alexa. " + (if (alexa != null) "Abra o aplicativo dela e ligue o PC em Dispositivos. " else "") +
                    "Para ligar com um toque só, coloque o endereço da Alexa na Central, em Celular.")
                .setNegativeButton("Fechar", null)
                .apply { if (alexa != null) setPositiveButton("Abrir a Alexa") { _, _ -> startActivity(alexa); esperar(LIGANDO, 180) } }.show()
            return
        }
        esperar(LIGANDO, 180)
        detalhe.text = if (caminho == Ligacao.Caminho.CASA) "Sinal enviado pela rede de casa." else "Pedido enviado para a Alexa."
        Ligacao.ligar(caminho) { erro -> if (erro.isNotEmpty()) { espera = ""; detalhe.text = ""; mudou(); mostrar("Não deu certo", erro) } }
    }

    private fun esperar(frase: String, segundos: Int) {
        espera = frase; limite = System.currentTimeMillis() + segundos * 1000L
        relogio.postDelayed({ mudou() }, segundos * 1000L + 200)
        mudou()
    }

    private fun pedirEnergia(titulo: String, acao: String) {
        val fecha = if (acao == "suspender") "Os programas continuam como estão." else "Os programas abertos serão fechados. Salve antes o que estiver fazendo."
        val volta = if (acao != "reiniciar" && Ligacao.pc.alexa.isEmpty()) "\n\nPara ligar de novo você precisa estar no Wi-Fi de casa ou usar a Alexa." else ""
        perguntar("$titulo o computador?", fecha + volta, titulo) {
            Ligacao.dizer("energia", "a" to acao)
            if (acao == "reiniciar") esperar(REINICIANDO, 75) else esperar(DESLIGANDO, 75)
        }
    }

    private fun digitar() {
        val campo = EditText(this).apply { hint = "callasos://parear?…"; setTextColor(CLARO); setHintTextColor(CINZA); textSize = 14f }
        val moldura = FrameLayout(this).apply { setPadding(dp(22), dp(8), dp(22), 0); addView(campo) }
        AlertDialog.Builder(this).setTitle("Código do computador").setMessage("Cole aqui o código que a Central copia.").setView(moldura)
            .setNegativeButton("Cancelar", null).setPositiveButton("Continuar") { _, _ -> parear(campo.text.toString()) }.show()
    }

    private fun parear(codigo: String) {
        detalhe.text = ""
        if (!Ligacao.parear(codigo)) mostrar("Código não reconhecido", "Use o código da Central, em Monitores e janelas, Celular.")
    }

    @Deprecated("A forma nova exige outra biblioteca")
    override fun onActivityResult(pedido: Int, resultado: Int, dados: Intent?) {
        if (pedido == LER && resultado == RESULT_OK) dados?.getStringExtra("codigo")?.let { parear(it) }
    }

    /** Como na Central: só avisa. Nada é baixado antes do sim. */
    private fun perguntarAtualizacao() {
        val nova = Atualizador.nova ?: return
        if (isFinishing || aviso != null) return
        avisar = false
        val novidades = if (nova.novidades.isEmpty()) "" else nova.novidades + "\n\n"
        mostrarAviso(AlertDialog.Builder(this).setTitle("Atualização disponível").setMessage("Callas OS ${nova.nome}\n\n${novidades}Deseja atualizar?")
            .setNegativeButton("Mais tarde", null).setPositiveButton("Sim") { _, _ -> relogio.post { atualizar() } }.create())
    }

    private fun atualizar() {
        if (isFinishing) return
        if (packageManager.canRequestPackageInstalls()) { baixar(); return }
        mostrarAviso(AlertDialog.Builder(this).setTitle("Uma permissão, uma vez só")
            .setMessage("O Android precisa que você permita que o Callas OS se atualize. Ligue a chave na próxima tela e volte para cá.")
            .setNegativeButton("Mais tarde", null).setPositiveButton("Continuar") { _, _ ->
                permitindo = runCatching { startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:$packageName"))) }.isSuccess
                if (!permitindo) recusou(SEM_PERMISSAO)
            }.create())
    }

    private fun baixar() {
        val nova = Atualizador.nova ?: return
        fecharAviso()
        val barra = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply { max = 100 }
        val frase = texto("Baixando… 0%", 15, CLARO)
        val moldura = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; setPadding(dp(24), dp(14), dp(24), dp(4)); addView(frase)
            addView(barra, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(10) })
        }
        val quadro = AlertDialog.Builder(this).setTitle("Atualizando para ${nova.nome}").setView(moldura).setCancelable(false)
            .setNegativeButton("Cancelar") { _, _ -> Atualizador.cancelar() }.create()
        mostrarAviso(quadro)
        Atualizador.baixar(this, nova, { parte -> barra.progress = parte; frase.text = "Baixando… $parte%" }) { arquivo, erro ->
            if (isDestroyed) return@baixar
            if (arquivo == null) { if (erro.isEmpty()) fecharAviso() else recusou(erro); return@baixar }
            quadro.getButton(AlertDialog.BUTTON_NEGATIVE)?.visibility = View.GONE
            barra.isIndeterminate = true
            frase.text = "Instalando… No fim o aplicativo fecha. É só abrir de novo."
            Atualizador.instalar(this, arquivo) { recusou(it) }
        }
    }

    /** O que o Android disse da instalação. Quando dá certo, ele fecha o aplicativo antes de chegar aqui. */
    private fun respondeu(codigo: Int, pedido: Intent?) {
        if (codigo == PackageInstaller.STATUS_PENDING_USER_ACTION && pedido != null) {
            if (runCatching { startActivity(pedido) }.isFailure) recusou(Atualizador.frase(PackageInstaller.STATUS_FAILURE))
        } else if (codigo == PackageInstaller.STATUS_SUCCESS) fecharAviso()
        else recusou(Atualizador.frase(codigo))
    }

    private fun recusou(frase: String) { fecharAviso(); if (frase.isNotEmpty() && !isDestroyed) mostrar("Não atualizou", frase) }

    private fun mostrarAviso(quadro: AlertDialog) {
        fecharAviso(); aviso = quadro
        quadro.setOnDismissListener { if (aviso === it) { aviso = null; if (!isFinishing) relogio.post { mudou() } } }
        quadro.show()
    }

    private fun fecharAviso() { val velho = aviso; aviso = null; velho?.dismiss() }

    private fun mostrar(titulo: String, frase: String) {
        if (!isFinishing) AlertDialog.Builder(this).setTitle(titulo).setMessage(frase).setPositiveButton("Entendi", null).show()
    }

    private fun perguntar(titulo: String, frase: String, sim: String, acao: () -> Unit) {
        AlertDialog.Builder(this).setTitle(titulo).setMessage(frase).setNegativeButton("Cancelar", null).setPositiveButton(sim) { _, _ -> acao() }.show()
    }

    companion object {
        const val LER = 1
        const val SEM_PERMISSAO = "Sem essa permissão o Android não deixa o aplicativo se atualizar. Você pode tentar de novo quando quiser."
        const val AJUDA = "Na Central Callas OS, abra Monitores e janelas, depois Celular, e toque em Parear celular."
        const val LIGANDO = "Ligando…"
        const val DESLIGANDO = "Desligando…"
        const val REINICIANDO = "Reiniciando…"
        const val CONFERINDO = "Conferindo a senha…"
        const val ENTRANDO = "Entrando…"
    }
}
