package io.github.callas157.remoto

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.graphics.drawable.GradientDrawable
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
import android.widget.ScrollView
import android.widget.Space
import android.widget.TextView
import org.json.JSONObject

/**
 * A primeira tela: um quadro para cada computador (até três), sempre à vista, com o botão de energia verde quando ele
 * está ligado e vermelho quando está desligado. Tocar no quadro abre só aquele; tocar no botão liga ou desliga.
 */
class Principal : Activity(), Ligacao.Ouvinte {
    private class Quadro(val moldura: View, val nome: TextView, val sistema: TextView, val situacao: TextView, val detalhe: TextView,
                         val energia: FrameLayout, val icone: Icone, val rotulo: TextView)
    /** O que se espera de um computador ("Ligando…") e o último recado sobre ele. */
    private class Espera(var frase: String = "", var limite: Long = 0L, var recado: String = "", var quando: Estado? = null)

    private lateinit var novo: TextView
    private lateinit var marca: ImageView         // o escudo ao fundo
    private lateinit var vazio: LinearLayout     // antes do primeiro pareamento
    private lateinit var cheio: LinearLayout     // com computadores
    private lateinit var lista: LinearLayout
    private lateinit var adicionar: View
    private lateinit var digitarCodigo: TextView
    private val quadros = LinkedHashMap<String, Quadro>()
    private val esperas = HashMap<String, Espera>()
    private val perguntados = HashSet<String>()  // a senha é perguntada uma vez por conexão; depois, só pelo toque
    private val queroSenha = HashSet<String>()   // acabou de ligar pelo botão: pede a senha quando ele chegar ao login
    private val relogio = Handler(Looper.getMainLooper())
    private var senha: AlertDialog? = null
    private var senhaDe: Pc? = null
    private val olhar: () -> Unit = { mudou() }

    override fun onCreate(antes: Bundle?) {
        super.onCreate(antes)
        val raiz = Fundo(this)
        // O escudo fica ao fundo, e os quadros por cima dele.
        marca = ImageView(this).apply { setImageResource(R.drawable.escudo); alpha = .12f }
        raiz.addView(marca, FrameLayout.LayoutParams(dp(300), dp(300), Gravity.CENTER))
        val tudo = FrameLayout(this)
        val coluna = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(22), dp(12), dp(22), dp(10)) }

        // No canto, como na Central: só aparece quando saiu versão nova.
        novo = texto("Nova atualização", 13, AZUL, true).apply {
            background = fundo(0xFF0B2230.toInt(), AZUL, 18); setPadding(dp(16), dp(9), dp(16), dp(9)); isClickable = true
            setOnClickListener { startActivity(Intent(context, Atualizacao::class.java)) }
        }
        val topo = FrameLayout(this)
        topo.addView(novo, FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.START or Gravity.CENTER_VERTICAL))
        topo.addView(Icone(this, Traco.AJUSTES).apply {
            setPadding(dp(11), dp(11), dp(11), dp(11)); contentDescription = "Configurações"; background = fundo(0, 0, 23); isClickable = true
            setOnClickListener { startActivity(Intent(context, Configuracoes::class.java)) }
        }, FrameLayout.LayoutParams(dp(46), dp(46), Gravity.END or Gravity.CENTER_VERTICAL))
        coluna.addView(topo, LinearLayout.LayoutParams(MATCH_PARENT, dp(48)))

        vazio = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER_HORIZONTAL
            addView(Space(context), LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
            addView(ImageView(context).apply { setImageResource(R.drawable.escudo) }, LinearLayout.LayoutParams(dp(124), dp(124)))
            addView(texto("Callas OS", 26, CLARO, true).apply { gravity = Gravity.CENTER }, linha(18))
            addView(texto("Seu computador, no celular", 15, CINZA, true).apply { gravity = Gravity.CENTER }, linha(6))
            addView(texto(AJUDA, 14, CINZA).apply { gravity = Gravity.CENTER; setLineSpacing(0f, 1.15f) }, linha(14))
            addView(Space(context), LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
            addView(botao("Ler o código do computador", true) { ler() }, linha(0))
        }
        coluna.addView(vazio, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))

        lista = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER_VERTICAL }
        adicionar = botao("Adicionar PC") { ler() }
        cheio = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            addView(ScrollView(context).apply { isVerticalScrollBarEnabled = false; isFillViewport = true; addView(lista) },
                LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
            addView(adicionar, linha(10))
        }
        coluna.addView(cheio, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))

        digitarCodigo = texto("Digitar o código", 14, CINZA).apply { gravity = Gravity.CENTER; setPadding(dp(12), dp(14), dp(12), dp(14)); isClickable = true; setOnClickListener { digitar() } }
        coluna.addView(digitarCodigo, linha(4))
        tudo.addView(coluna, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        raiz.addView(tudo, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        margens(raiz)
        setContentView(raiz)
        if (antes == null) receber(intent)
        mudou()
    }

    private fun linha(topo: Int) = LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(topo) }

    private fun criarQuadro(um: Pc): Quadro {
        fun centro(tamanho: Int, cor: Int, forte: Boolean = false) = texto("", tamanho, cor, forte).apply { gravity = Gravity.CENTER }
        val nome = centro(21, CLARO, true).apply { maxLines = 1; ellipsize = android.text.TextUtils.TruncateAt.END; setPadding(dp(34), 0, dp(34), 0) }
        val sistema = centro(13, CINZA)
        val situacao = centro(14, CINZA, true)
        val recado = centro(13, CINZA)
        val icone = Icone(this, Traco.LIGAR)
        val energia = FrameLayout(this).apply {
            isClickable = true; isFocusable = true
            addView(icone, FrameLayout.LayoutParams(dp(30), dp(30), Gravity.CENTER))
            setOnClickListener { energia(um) }
        }
        val rotulo = centro(12, CINZA)
        val corpo = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER_HORIZONTAL; setPadding(dp(14), dp(14), dp(14), dp(10))
            addView(nome, linha(0)); addView(sistema, linha(2)); addView(situacao, linha(6)); addView(recado, linha(4))
            addView(energia, LinearLayout.LayoutParams(dp(62), dp(62)).apply { topMargin = dp(8) })
            addView(rotulo, linha(3))
        }
        val moldura = FrameLayout(this).apply {
            background = fundo(0xD90E141B.toInt(), BORDA, 22); isClickable = true
            setOnClickListener { abrir(um) }
            addView(corpo, FrameLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
            addView(Icone(context, Traco.MAIS, CINZA).apply {
                setPadding(dp(11), dp(11), dp(11), dp(11)); background = fundo(0, 0, 22); isClickable = true
                setOnClickListener { opcoesDoPc(um) }
                tag = "mais"
            }, FrameLayout.LayoutParams(dp(44), dp(44), Gravity.END or Gravity.TOP).apply { setMargins(0, dp(6), dp(6), 0) })
        }
        return Quadro(moldura, nome, sistema, situacao, recado, energia, icone, rotulo)
    }

    override fun onNewIntent(novo: Intent) { super.onNewIntent(novo); receber(novo) }

    private fun receber(pedido: Intent?) {
        val codigo = pedido?.dataString ?: return
        // Um endereço pode vir de qualquer página: com um computador já na lista, entrar outro precisa de um sim.
        if (Ligacao.pcs.isEmpty()) parear(codigo)
        else perguntar("Adicionar computador?", "O computador deste código entra na sua lista. Se ele já está nela, só os dados dele são atualizados.", "Adicionar") { parear(codigo) }
    }

    override fun onStart() {
        super.onStart(); Ligacao.ouvintes += this; Ligacao.visivel(true); mudou()
        Atualizador.ouvintes += olhar; Atualizador.comecou(this); Aviso.abriu(this); pedirNotificacao()
    }
    override fun onStop() {
        super.onStop(); Ligacao.ouvintes -= this; Ligacao.visivel(false); Atualizador.ouvintes -= olhar; Atualizador.parou()
        fecharSenha(); perguntados.clear()  // a senha pela metade não espera ninguém
    }

    override fun mudou() {
        val pcs = Ligacao.pcs
        marca.visibility = if (pcs.isEmpty()) View.GONE else View.VISIBLE
        vazio.visibility = if (pcs.isEmpty()) View.VISIBLE else View.GONE
        cheio.visibility = if (pcs.isEmpty()) View.GONE else View.VISIBLE
        adicionar.visibility = if (pcs.size < Ligacao.MAXIMO) View.VISIBLE else View.GONE
        digitarCodigo.visibility = if (pcs.size < Ligacao.MAXIMO) View.VISIBLE else View.GONE
        if (quadros.keys.toList() != pcs.map { it.ref }) {
            quadros.keys.retainAll(pcs.map { it.ref }.toSet())
            val novos = pcs.associate { it.ref to (quadros[it.ref] ?: criarQuadro(it)) }
            quadros.clear(); quadros.putAll(novos); lista.removeAllViews()
            for ((lugar, quadro) in quadros.values.withIndex()) lista.addView(quadro.moldura, linha(if (lugar > 0) 12 else 8))
        }
        if (senhaDe?.let { it !in pcs } == true) fecharSenha()
        novo.visibility = if (Atualizador.nova != null) View.VISIBLE else View.GONE
        novo.text = when (Atualizador.etapa) { Etapa.PARADO -> "Nova atualização"; Etapa.BAIXANDO -> "Baixando ${Atualizador.parte}%"; else -> "Atualizar" }
        var entrar: Pc? = null
        for (um in pcs) if (mostrar(um)) entrar = um
        entrar?.let { verTela(it) }
    }

    /** Ligado, ou conectando a um que estava ligado da última vez. Nulo enquanto ainda não se sabe nada dele. */
    private fun ligado(um: Pc): Boolean? = when (um.estado) {
        Estado.LIGADO -> true
        Estado.PROCURANDO -> if (um.dados.dados.length() > 0) um.estavaLigado else null
        else -> false
    }

    /** Atualiza o quadro dele. Verdadeiro quando acabou de entrar com a senha: a tela dele pode abrir. */
    private fun mostrar(um: Pc): Boolean {
        val quadro = quadros[um.ref] ?: return false
        val espera = esperas.getOrPut(um.ref) { Espera() }
        val estado = um.estado; val dados = um.dados
        val conectado = estado == Estado.LIGADO
        val entrou = espera.frase == ENTRANDO && conectado && dados.sessao
        if (espera.frase == LIGANDO && conectado || espera.frase == DESLIGANDO && estado == Estado.DESLIGADO || entrou ||
            espera.frase.isNotEmpty() && System.currentTimeMillis() > espera.limite) {
            espera.recado = if (espera.frase == LIGANDO && !conectado) "Não respondeu em três minutos. Confira a tomada e o cabo de rede." else ""
            espera.frase = ""; espera.quando = estado
        }
        // O recado era sobre como ele estava: mudou, some.
        if (espera.frase.isEmpty() && espera.quando != estado) espera.recado = ""
        if (!conectado || dados.sessao) { if (senhaDe === um) fecharSenha(); perguntados -= um.ref }
        if (conectado && dados.sessao) queroSenha -= um.ref
        val aceso = ligado(um)
        quadro.nome.text = um.nome
        quadro.sistema.text = dados.sistema
        val (frase, cor) = when {
            espera.frase.isNotEmpty() -> espera.frase to AZUL
            estado == Estado.PROCURANDO -> "Conectando…" to CINZA
            estado == Estado.DESLIGADO -> "●  Desligado ou sem internet" to VERMELHO
            dados.sessao -> "●  Ligado" to VERDE
            else -> "●  Ligado, na tela de login" to VERDE
        }
        quadro.situacao.text = frase; quadro.situacao.setTextColor(cor)
        quadro.detalhe.text = espera.recado; quadro.detalhe.visibility = if (espera.recado.isEmpty()) View.GONE else View.VISIBLE
        val tom = when (aceso) { true -> VERDE; false -> VERMELHO; null -> CINZA }
        quadro.icone.cor = tom
        quadro.energia.background = GradientDrawable().apply {
            shape = GradientDrawable.OVAL; setColor(tom and 0x00FFFFFF or (0x26 shl 24)); setStroke(dp(2), tom)
        }
        val acao = if (aceso == true) "Desligar" else "Ligar"
        quadro.rotulo.text = acao
        quadro.energia.contentDescription = "$acao ${um.nome}"
        val livre = espera.frase.isEmpty() && aceso != null
        quadro.energia.isEnabled = livre; quadro.energia.alpha = if (livre) 1f else .5f
        // Só um computador, ou um que acabou de ser ligado daqui: a senha é pedida sem precisar tocar.
        if (conectado && !dados.sessao && espera.frase.isEmpty() && um.ref !in perguntados && senha == null &&
            (Ligacao.pcs.size == 1 || um.ref in queroSenha)) pedirSenha(um)
        return entrou
    }

    override fun chegou(de: Pc, mensagem: JSONObject) {
        when (mensagem.optString("t")) {
            "senha" -> if (mensagem.optBoolean("certa")) { esperar(de, ENTRANDO, 60); perguntarSessao(de) }
                else { esperas[de.ref]?.frase = ""; mudou(); pedirSenha(de, mensagem.optString("texto")) }
            "recusado" -> mostrar(mensagem.optString("nome").ifEmpty { "Não deu certo" }, mensagem.optString("texto"))
            "erro" -> { esperas[de.ref]?.frase = ""; mudou(); mostrar(de.nome, mensagem.optString("texto")) }
        }
    }

    /** Toque no quadro: controlar só este. */
    private fun abrir(um: Pc) {
        Ligacao.escolher(um)
        val conectado = um.estado == Estado.LIGADO
        // Ainda conectando, mas estava ligado da última vez: a tela já pode abrir, e a conexão termina lá.
        val direto = um.estado == Estado.PROCURANDO && um.estavaLigado && um.dados.sessao
        when {
            conectado && um.dados.sessao -> verTela(um)
            // Se a conexão mostrar que ele está no login, a tela fecha e a senha é pedida aqui.
            direto -> { queroSenha += um.ref; verTela(um) }
            conectado -> pedirSenha(um)
            else -> {
                avisarNoQuadro(um, if (um.estado == Estado.PROCURANDO) "Ainda conectando…" else "Está desligado. Toque no botão para ligar.")
            }
        }
    }

    private fun verTela(um: Pc) {
        Ligacao.escolher(um)
        startActivity(Intent(this, Tela::class.java).putExtra(Tela.PC, um.ref))
    }

    private fun avisarNoQuadro(um: Pc, frase: String) {
        esperas.getOrPut(um.ref) { Espera() }.let { it.recado = frase; it.quando = um.estado }
        mudou()
    }

    private fun energia(um: Pc) {
        Ligacao.escolher(um)
        when {
            ligado(um) != true -> ligar(um)
            um.estado == Estado.LIGADO -> desligar(um)
            else -> avisarNoQuadro(um, "Ainda conectando…")
        }
    }

    /** A senha vai direto para a tela de login do computador, que confere. O aplicativo não a guarda. */
    private fun pedirSenha(um: Pc, erro: String = "") {
        if (isFinishing || senha != null) return
        perguntados += um.ref; queroSenha -= um.ref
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
            esperar(um, CONFERINDO, 25)
            Ligacao.dizerA(um, "entrar", "senha" to digitada)
        }
        senha = AlertDialog.Builder(this).setTitle(um.nome).setMessage("O computador está na tela de login. Digite a senha do Linux para entrar.")
            .setView(moldura).setNegativeButton("Agora não", null).setPositiveButton("Entrar") { _, _ -> enviar() }
            .setOnDismissListener { if (senha === it) { senha = null; senhaDe = null } }.create().apply {
                window?.addFlags(WindowManager.LayoutParams.FLAG_SECURE)  // fica fora de capturas e dos aplicativos recentes
                window?.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE)
            }
        campo.setOnEditorActionListener { _, acao, _ -> if (acao == EditorInfo.IME_ACTION_GO) enviar(); true }
        senhaDe = um
        Ligacao.escolher(um)  // depois de guardada a janela, para não abrir duas
        senha?.show(); campo.requestFocus()
    }

    private fun fecharSenha() { senha?.dismiss(); senha = null; senhaDe = null }

    private fun perguntarSessao(um: Pc) {
        relogio.postDelayed({ if (esperas[um.ref]?.frase == ENTRANDO && um in Ligacao.pcs) { Ligacao.dizerA(um, "atualizar"); perguntarSessao(um) } }, 3000)
    }

    private fun ligar(um: Pc) {
        val dados = um.dados
        val caminho = Ligacao.caminho(dados)
        if (caminho == Ligacao.Caminho.NENHUM) {
            if (dados.mac.isEmpty() && dados.alexa.isEmpty()) { mostrar(um.nome, "Este computador é ligado no botão dele. O aplicativo ainda não tem como ligá-lo."); return }
            val alexa = packageManager.getLaunchIntentForPackage("com.amazon.dee.app")
            AlertDialog.Builder(this).setTitle("Você está fora de casa")
                .setMessage("Daqui, quem liga o computador é a Alexa. " + (if (alexa != null) "Abra o aplicativo dela e ligue o PC em Dispositivos. " else "") +
                    "Para ligar com um toque só, coloque o endereço da Alexa na Central, em Celular.")
                .setNegativeButton("Fechar", null)
                .apply { if (alexa != null) setPositiveButton("Abrir a Alexa") { _, _ -> startActivity(alexa); queroSenha += um.ref; esperar(um, LIGANDO, 180) } }.show()
            return
        }
        queroSenha += um.ref
        esperas.getOrPut(um.ref) { Espera() }.recado = when {
            caminho == Ligacao.Caminho.ALEXA -> "Pedido enviado para a Alexa."
            dados.alexa.isNotEmpty() -> "Sinal enviado pela rede e pela Alexa."
            else -> "Sinal enviado pela rede de casa."
        }
        esperar(um, LIGANDO, 180)
        Ligacao.ligar(dados, caminho) { erro ->
            if (erro.isNotEmpty()) { esperas[um.ref]?.run { frase = ""; recado = "" }; mudou(); mostrar("Não deu certo", erro) }
        }
    }

    private fun esperar(um: Pc, frase: String, segundos: Int) {
        esperas.getOrPut(um.ref) { Espera() }.let { it.frase = frase; it.limite = System.currentTimeMillis() + segundos * 1000L }
        relogio.postDelayed({ mudou() }, segundos * 1000L + 200)
        mudou()
    }

    private fun desligar(um: Pc) {
        val volta = if (um.dados.alexa.isEmpty()) "\n\nPara ligar de novo você precisa estar no Wi-Fi de casa ou usar a Alexa." else ""
        perguntar("Desligar ${um.nome}?", "Os programas abertos serão fechados. Salve antes o que estiver fazendo." + volta, "Desligar") {
            Ligacao.dizerA(um, "energia", "a" to "desligar")
            Ligacao.lembrar(um, false)
            esperar(um, DESLIGANDO, 75)
        }
    }

    private fun ler() = startActivityForResult(Intent(this, Leitor::class.java), LER)

    private fun digitar() {
        val campo = EditText(this).apply { hint = "callasos://parear?…"; setTextColor(CLARO); setHintTextColor(CINZA); textSize = 14f }
        val moldura = FrameLayout(this).apply { setPadding(dp(22), dp(8), dp(22), 0); addView(campo) }
        AlertDialog.Builder(this).setTitle("Código do computador").setMessage("Cole aqui o código que a Central copia.").setView(moldura)
            .setNegativeButton("Cancelar", null).setPositiveButton("Continuar") { _, _ -> parear(campo.text.toString()) }.show()
    }

    private fun parear(codigo: String) {
        when (Ligacao.parear(codigo)) {
            Pareado.SIM -> {}
            Pareado.CHEIO -> mostrar("A lista está cheia", "Cabem ${Ligacao.MAXIMO} computadores. Remova um, nos três pontinhos do quadro dele, e leia o código de novo.")
            Pareado.CODIGO_ERRADO -> mostrar("Código não reconhecido", "Use o código da Central, em Monitores e janelas, Celular.")
        }
    }

    @Deprecated("A forma nova exige outra biblioteca")
    override fun onActivityResult(pedido: Int, resultado: Int, dados: Intent?) {
        if (pedido == LER && resultado == RESULT_OK) dados?.getStringExtra("codigo")?.let { parear(it) }
    }

    /** Uma vez só, na primeira abertura; depois, em Configurações. */
    private fun pedirNotificacao() {
        val opcoes = Opcoes(this)
        if (!opcoes.avisar || senha != null || Ligacao.pcs.isEmpty()) return
        if (android.os.Build.VERSION.SDK_INT < 33 || opcoes.perguntou) { pedirLivre(); return }
        opcoes.perguntou = true
        requestPermissions(arrayOf(android.Manifest.permission.POST_NOTIFICATIONS), NOTIFICAR)
    }

    override fun onRequestPermissionsResult(pedido: Int, nomes: Array<out String>, respostas: IntArray) { if (pedido == NOTIFICAR) pedirLivre() }

    /** Também uma vez só: sem isso, o aviso com o aplicativo fechado pode demorar. */
    private fun pedirLivre() {
        val opcoes = Opcoes(this)
        if (opcoes.pediuLivre || Despertador.livre(this) || !getSystemService(android.app.NotificationManager::class.java).areNotificationsEnabled()) return
        opcoes.pediuLivre = true
        Despertador.pedirLivre(this)
    }

    private fun mostrar(titulo: String, frase: String) {
        if (!isFinishing) AlertDialog.Builder(this).setTitle(titulo).setMessage(frase).setPositiveButton("Entendi", null).show()
    }

    private fun perguntar(titulo: String, frase: String, sim: String, acao: () -> Unit) {
        AlertDialog.Builder(this).setTitle(titulo).setMessage(frase).setNegativeButton("Cancelar", null).setPositiveButton(sim) { _, _ -> acao() }.show()
    }

    companion object {
        const val LER = 1
        const val NOTIFICAR = 2
        const val AJUDA = "Na Central Callas OS, abra Monitores e janelas, depois Celular, e toque em Parear celular."
        const val LIGANDO = "Ligando…"
        const val DESLIGANDO = "Desligando…"
        const val CONFERINDO = "Conferindo a senha…"
        const val ENTRANDO = "Entrando…"
    }
}

/** Renomear ou remover um computador; o mesmo na primeira tela e em Configurações. */
fun Activity.opcoesDoPc(um: Pc) {
    AlertDialog.Builder(this).setTitle(um.nome).setItems(arrayOf("Renomear", "Remover")) { _, qual ->
        if (qual == 0) {
            val campo = EditText(this).apply {
                setText(um.nome); setTextColor(CLARO); setHintTextColor(CINZA); hint = um.dados.nome; maxLines = 1
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_WORDS; selectAll()
            }
            val moldura = FrameLayout(this).apply { setPadding(dp(22), dp(8), dp(22), 0); addView(campo) }
            AlertDialog.Builder(this).setTitle("Nome do computador").setView(moldura).setNegativeButton("Cancelar", null)
                .setPositiveButton("Salvar") { _, _ -> Ligacao.renomear(um, campo.text.toString().takeIf { it.trim() != um.dados.nome } ?: "") }.show()
        } else AlertDialog.Builder(this).setTitle("Remover ${um.nome}?").setMessage("Este celular deixa de controlar esse computador. Para voltar, leia o código dele de novo.")
            .setNegativeButton("Cancelar", null).setPositiveButton("Remover") { _, _ -> Ligacao.remover(um) }.show()
    }.show()
}
