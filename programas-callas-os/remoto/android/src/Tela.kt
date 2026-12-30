package io.github.callas157.remoto

import android.app.Activity
import android.app.AlertDialog
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import android.graphics.SurfaceTexture
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.InputType
import android.view.Gravity
import android.view.HapticFeedbackConstants
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.Surface
import android.view.TextureView
import android.view.VelocityTracker
import android.view.View
import android.view.ViewConfiguration
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.view.WindowManager
import android.view.inputmethod.BaseInputConnection
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputConnection
import android.view.inputmethod.InputMethodManager
import android.widget.FrameLayout
import android.widget.HorizontalScrollView
import android.widget.LinearLayout
import android.widget.OverScroller
import android.widget.ScrollView
import android.widget.TextView
import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.abs
import kotlin.math.hypot

/** A tela do computador. O dedo é o mouse, como no touchpad de um notebook. */
class Tela : Activity(), Ligacao.Ouvinte, TextureView.SurfaceTextureListener {
    private lateinit var imagem: TextureView
    private lateinit var toque: Toque
    private lateinit var barra: LinearLayout
    private lateinit var teclas: HorizontalScrollView
    private lateinit var aviso: TextView
    private lateinit var voltar: View
    private lateinit var rolar: Icone
    private lateinit var mover: Icone
    private var levando = false                               // a janela segura espera o outro monitor aparecer
    private lateinit var dica: TextView
    private lateinit var monitores: LinearLayout             // um botão para cada monitor do computador
    private lateinit var ladoMonitores: View
    private val presas = LinkedHashMap<String, TextView>()   // Ctrl, Alt… esperando a próxima tecla
    private var video: Video? = null
    private var superficie: Surface? = null
    private var monitor = ""
    private var nivel = -1                                    // -1 é automática
    private var larguraPc = 1920
    private var alturaPc = 1080

    override fun onCreate(antes: Bundle?) {
        super.onCreate(antes)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        nivel = Opcoes(this).qualidade; monitor = Opcoes(this).monitor
        if (Build.VERSION.SDK_INT >= 28) window.attributes = window.attributes.apply { layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES }
        val raiz = FrameLayout(this).apply { setBackgroundColor(Color.BLACK) }
        val area = FrameLayout(this)
        imagem = TextureView(this).apply { surfaceTextureListener = this@Tela; pivotX = 0f; pivotY = 0f }
        toque = Toque(this, imagem)
        area.addView(imagem, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        area.addView(toque, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        aviso = texto("Abrindo a tela…", 16, CLARO).apply { gravity = Gravity.CENTER; setPadding(dp(40), 0, dp(40), 0) }
        area.addView(aviso, FrameLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT, Gravity.CENTER))

        teclas = HorizontalScrollView(this).apply { isHorizontalScrollBarEnabled = false; visibility = View.GONE; addView(fazerTeclas()) }
        // Ao lado, na sobra entre a tela do PC (16:9) e a do celular (20:9): não cobre a barra de tarefas.
        barra = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; background = fundo(0xE60E141B.toInt(), BORDA, 14); setPadding(dp(2), dp(3), dp(2), dp(3)) }
        fun opcao(traco: Traco, nome: String, acao: () -> Unit) = Icone(this, traco).apply {
            setPadding(dp(10), dp(10), dp(10), dp(10)); contentDescription = nome; background = fundo(0, 0, 10); isClickable = true
            if (Build.VERSION.SDK_INT >= 26) tooltipText = nome
            setOnClickListener { acao() }
        }.also { barra.addView(it, LinearLayout.LayoutParams(dp(46), dp(45))) }
        opcao(Traco.VOLTAR, "Sair da tela") { finish() }
        opcao(Traco.TECLADO, "Teclado") { toque.teclado() }
        opcao(Traco.TECLAS, "Teclas do computador") { teclas.visibility = if (teclas.visibility == View.VISIBLE) View.GONE else View.VISIBLE }
        rolar = opcao(Traco.ROLAR, "Rolar com um dedo") { usar(if (toque.uso == Uso.ROLAR) Uso.MOUSE else Uso.ROLAR) }
        mover = opcao(Traco.MOVER, "Mover janela com um dedo") { usar(if (toque.uso == Uso.MOVER) Uso.MOUSE else Uso.MOVER) }
        opcao(Traco.DIREITO, "Botão direito") { toque.clicar(2) }
        opcao(Traco.QUALIDADE, "Qualidade da imagem") { escolherQualidade() }
        opcao(Traco.MENOS, "Esconder a barra") { mostrarBarra(false) }
        voltar = Icone(this, Traco.MOSTRAR).apply {
            setPadding(dp(6), dp(12), dp(6), dp(12)); background = fundo(0xB30E141B.toInt(), BORDA, 12); contentDescription = "Mostrar a barra"
            visibility = View.GONE; setOnClickListener { mostrarBarra(true) }
        }
        val lado = ScrollView(this).apply { isVerticalScrollBarEnabled = false; addView(barra) }
        area.addView(lado, FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.END or Gravity.CENTER_VERTICAL).apply { rightMargin = dp(8) })
        monitores = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; background = fundo(0xE60E141B.toInt(), BORDA, 14); setPadding(dp(3), dp(3), dp(3), dp(3)) }
        ladoMonitores = ScrollView(this).apply { isVerticalScrollBarEnabled = false; addView(monitores); visibility = View.GONE }
        area.addView(ladoMonitores, FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.START or Gravity.CENTER_VERTICAL).apply { leftMargin = dp(8) })
        area.addView(voltar, FrameLayout.LayoutParams(dp(30), dp(56), Gravity.END or Gravity.CENTER_VERTICAL).apply { rightMargin = dp(4) })
        area.addView(teclas, FrameLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT, Gravity.BOTTOM).apply { bottomMargin = dp(6); rightMargin = dp(66); leftMargin = dp(8) })
        dica = texto("", 14, CLARO).apply {
            gravity = Gravity.CENTER; background = fundo(0xE60E141B.toInt(), BORDA, 12); setPadding(dp(14), dp(9), dp(14), dp(9)); visibility = View.GONE
            setOnClickListener { visibility = View.GONE }
        }
        area.addView(dica, FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.TOP or Gravity.CENTER_HORIZONTAL).apply { topMargin = dp(10); leftMargin = dp(66); rightMargin = dp(66) })
        raiz.addView(area, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        margens(raiz, true) { aberto -> toque.escrevendo = aberto; toque.arrumar() }
        setContentView(raiz)
    }

    private fun mostrarBarra(sim: Boolean) {
        barra.visibility = if (sim) View.VISIBLE else View.GONE
        voltar.visibility = if (sim) View.GONE else View.VISIBLE
        mostrarMonitores()
        if (!sim) teclas.visibility = View.GONE
    }

    /** O que um dedo faz. Sem nenhum botão ligado, ele é o mouse, como sempre. */
    private fun usar(uso: Uso) {
        toque.uso = uso
        for ((botao, dele, nome) in listOf(Triple(rolar, Uso.ROLAR, "Rolar com um dedo"), Triple(mover, Uso.MOVER, "Mover janela com um dedo"))) {
            val sim = uso == dele
            botao.background = fundo(if (sim) AZUL else 0, 0, 10); botao.cor = if (sim) 0xFF031419.toInt() else CLARO
            botao.contentDescription = if (sim) "Voltar ao mouse" else nome
            if (Build.VERSION.SDK_INT >= 26) botao.tooltipText = botao.contentDescription
        }
        dica.visibility = View.GONE
        if (uso == Uso.MOVER && !Opcoes(this).moveu) explicar(
            if (!Ligacao.pc.pegaJanela) "Ponha o ponteiro na barra do topo da janela e deslize. Com a Central atualizada no PC, vale em qualquer ponto."
            else "Com o ponteiro na janela, deslize para mover." + if (Ligacao.pc.monitores.size > 1) " Toque em outro monitor para levá-la." else "")
    }

    fun moveu() { dica.visibility = View.GONE; Opcoes(this).run { if (!moveu) moveu = true } }

    private val calar = Runnable { dica.visibility = View.GONE }
    private fun explicar(frase: String) {
        dica.text = frase; dica.visibility = View.VISIBLE
        dica.removeCallbacks(calar); dica.postDelayed(calar, 12_000)
    }

    fun rolou() { if (dica.visibility == View.VISIBLE) dica.visibility = View.GONE; Opcoes(this).run { if (!rolou) rolou = true } }

    private fun fazerTeclas() = LinearLayout(this).apply {
        val nomes = listOf("Esc" to "esc", "Tab" to "tab", "Ctrl" to "ctrl", "Alt" to "alt", "Shift" to "shift", "Super" to "super",
            "←" to "esquerda", "↑" to "cima", "↓" to "baixo", "→" to "direita", "Enter" to "enter", "Del" to "delete", "Home" to "home", "End" to "end",
            "PgUp" to "pgup", "PgDn" to "pgdn", "Print" to "print") + (1..12).map { "F$it" to "f$it" }
        for ((titulo, tecla) in nomes) {
            val chave = texto(titulo, 14, CLARO, true).apply {
                gravity = Gravity.CENTER; background = fundo(0xE60E141B.toInt(), BORDA, 9); setPadding(dp(13), dp(9), dp(13), dp(9)); minWidth = dp(44)
                setOnClickListener { if (tecla in setOf("ctrl", "alt", "shift", "super")) prender(tecla, this) else teclar(tecla) }
            }
            addView(chave, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { leftMargin = dp(3); rightMargin = dp(3) })
        }
    }

    /** Ctrl, Alt, Shift e Super valem para a próxima tecla. Tocada de novo, vai sozinha: Super abre o menu. */
    private fun prender(tecla: String, chave: TextView) {
        if (presas.remove(tecla) != null) { chave.background = fundo(0xE60E141B.toInt(), BORDA, 9); chave.setTextColor(CLARO); teclar(tecla) }
        else { presas[tecla] = chave; chave.background = fundo(AZUL, 0, 9); chave.setTextColor(0xFF031419.toInt()) }
    }

    fun teclar(tecla: String) {
        Ligacao.dizer("tecla", "k" to tecla, "com" to JSONArray(presas.keys.toList()))
        soltar()
    }

    private fun soltar() {
        presas.values.forEach { it.background = fundo(0xE60E141B.toInt(), BORDA, 9); it.setTextColor(CLARO) }
        presas.clear()
    }

    fun escrever(texto: String) {
        val letra = texto.lowercase()
        if (presas.isNotEmpty() && Regex("[a-z0-9]").matches(letra)) teclar(letra)
        else if (texto.isNotEmpty()) { soltar(); Ligacao.dizer("texto", "s" to texto) }
    }

    /** Com dois ou mais monitores, todos ficam à vista, o atual em azul. Embaixo deles, as janelas abertas. */
    private fun mostrarMonitores() {
        val lista = Ligacao.pc.monitores
        ladoMonitores.visibility = if ((lista.size > 1 || Ligacao.pc.puxaJanela) && barra.visibility == View.VISIBLE) View.VISIBLE else View.GONE
        val atual = lista.indexOfFirst { it.nome == monitor }.coerceAtLeast(0)
        monitores.removeAllViews()
        if (lista.size > 1) for ((lugar, um) in lista.withIndex()) {
            val este = lugar == atual
            monitores.addView(texto("${lugar + 1}", 17, if (este) 0xFF031419.toInt() else CLARO, true).apply {
                gravity = Gravity.CENTER; background = fundo(if (este) AZUL else 0, 0, 11); isClickable = true
                contentDescription = "Monitor ${lugar + 1}, ${um.rotulo}"
                if (Build.VERSION.SDK_INT >= 26) tooltipText = um.rotulo
                setOnClickListener { if (um.nome != monitor) { levar(); monitor = um.nome; Opcoes(context).monitor = monitor; mostrarMonitores(); ver() } }
            }, LinearLayout.LayoutParams(dp(42), dp(42)).apply { if (lugar > 0) topMargin = dp(3) })
        }
        if (Ligacao.pc.puxaJanela) monitores.addView(Icone(this, Traco.JANELAS).apply {
            setPadding(dp(9), dp(9), dp(9), dp(9)); background = fundo(0, 0, 11); isClickable = true; contentDescription = "Trazer uma janela para cá"
            if (Build.VERSION.SDK_INT >= 26) tooltipText = contentDescription
            setOnClickListener { pedirJanelas() }
        }, LinearLayout.LayoutParams(dp(42), dp(42)).apply { if (lista.size > 1) topMargin = dp(3) })
    }

    // --- Janelas abertas no computador ---

    private var pediuJanelas = false
    private var escolha: AlertDialog? = null
    private val semLista = Runnable { if (pediuJanelas) { pediuJanelas = false; explicar("O computador não respondeu com as janelas. Tente de novo.") } }

    /** A lista é lida na hora: ela muda o tempo todo. */
    private fun pedirJanelas() {
        if (pediuJanelas || escolha?.isShowing == true) return
        pediuJanelas = true; toque.removeCallbacks(semLista); toque.postDelayed(semLista, 4000)
        Ligacao.dizer("janelas")
    }

    private fun escolherJanela(lista: JSONArray?) {
        if (!pediuJanelas || isFinishing) return
        if (lista == null) { semLista.run(); return }
        pediuJanelas = false
        val todos = Ligacao.pc.monitores; val varios = todos.size > 1
        fun aqui(uma: JSONObject) = !varios || uma.optString("monitor") == monitor
        // Primeiro as que estão no outro monitor: são as que a pessoa veio buscar.
        val janelas = (0 until lista.length()).map { lista.getJSONObject(it) }.sortedBy { aqui(it) && !it.optBoolean("minimizada") }
        if (janelas.isEmpty()) { explicar("Nenhuma janela aberta no computador."); return }
        val coluna = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(10), dp(4), dp(10), dp(4)) }
        for (uma in janelas) {
            val nomes = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
            fun linha(frase: String, tamanho: Int, cor: Int, forte: Boolean) = nomes.addView(texto(frase, tamanho, cor, forte).apply { maxLines = 1; ellipsize = android.text.TextUtils.TruncateAt.END })
            linha(uma.optString("programa"), 16, CLARO, true)
            if (uma.optString("titulo").let { it.isNotEmpty() && it != uma.optString("programa") }) linha(uma.optString("titulo"), 13, CINZA, false)
            val onde = todos.indexOfFirst { it.nome == uma.optString("monitor") }
            val lugar = when { uma.optBoolean("minimizada") -> "Minimizada"; !varios || onde < 0 -> ""; aqui(uma) -> "Já está aqui"; else -> "Monitor ${onde + 1}" }
            coluna.addView(LinearLayout(this).apply {
                gravity = Gravity.CENTER_VERTICAL; background = fundo(0, 0, 10); isClickable = true; setPadding(dp(14), dp(9), dp(14), dp(9)); minimumHeight = dp(50)
                addView(nomes, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
                addView(texto(lugar, 13, if (lugar == "Já está aqui") CINZA else AZUL), LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { leftMargin = dp(14) })
                setOnClickListener { escolha?.dismiss(); Ligacao.dizer("puxar", "id" to uma.optString("id")) }
            })
        }
        val aberto = todos.indexOfFirst { it.nome == monitor }
        escolha = AlertDialog.Builder(this).setTitle(if (varios && aberto >= 0) "Trazer para o monitor ${aberto + 1}" else "Trazer para a frente")
            .setView(ScrollView(this).apply { addView(coluna) }).setNegativeButton("Fechar", null).show()
    }

    /** Com Mover ligado, a janela embaixo do ponteiro vai junto para o monitor escolhido. */
    private fun levar() {
        if (toque.uso != Uso.MOVER || !Ligacao.pc.pegaJanela || levando) return
        levando = true; toque.pegar(true)
        toque.postDelayed(desistir, 5000)
    }
    private val desistir = Runnable { if (levando) { levando = false; toque.pegar(false) } }

    private fun escolherQualidade() {
        AlertDialog.Builder(this).setTitle("Qualidade da imagem").setSingleChoiceItems(Opcoes.QUALIDADES, nivel + 1) { janela, qual ->
            nivel = qual - 1; Opcoes(this).qualidade = nivel; janela.dismiss(); ver()
        }.show()
    }

    private fun ver() {
        val lista = Ligacao.pc.monitores; val lugar = lista.indexOfFirst { it.nome == monitor }
        aviso.text = if (lista.size > 1 && lugar >= 0) "Abrindo o monitor ${lugar + 1}, ${lista[lugar].rotulo}…" else "Abrindo a tela…"
        aviso.visibility = View.VISIBLE
        Ligacao.dizer(JSONObject().put("t", "ver").put("tela", monitor).apply { if (nivel >= 0) put("nivel", nivel) })
    }

    override fun onStart() {
        super.onStart()
        Ligacao.ouvintes += this; Ligacao.visivel(true)
        Ligacao.imagens = ::chegouImagem
        if (superficie != null) mudou()
    }

    override fun onStop() {
        super.onStop()
        levando = false; toque.largar(); pediuJanelas = false; escolha?.dismiss()
        Ligacao.dizer("parar")
        Ligacao.imagens = null
        Ligacao.ouvintes -= this; Ligacao.visivel(false)
        ligado = false
        video?.parar(); video = null
    }

    override fun onWindowFocusChanged(foco: Boolean) {
        super.onWindowFocusChanged(foco)
        if (!foco) return
        if (Build.VERSION.SDK_INT >= 30) window.insetsController?.run {
            systemBarsBehavior = WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE; hide(WindowInsets.Type.systemBars())
        } else @Suppress("DEPRECATION") {
            window.decorView.systemUiVisibility = View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY or View.SYSTEM_UI_FLAG_FULLSCREEN or View.SYSTEM_UI_FLAG_HIDE_NAVIGATION or
                View.SYSTEM_UI_FLAG_LAYOUT_STABLE or View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN or View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
        }
    }

    private var ligado = false

    override fun mudou() {
        if (Ligacao.estado == Estado.LIGADO) {
            mostrarMonitores()
            // Depois de uma queda da rede, a imagem volta sozinha.
            if (!ligado) { ligado = true; Ligacao.dizer("atualizar"); ver() }
        } else {
            ligado = false
            aviso.text = "Sem conexão. Tentando de novo…"; aviso.visibility = View.VISIBLE
        }
    }

    override fun chegou(mensagem: JSONObject) {
        when (mensagem.optString("t")) {
            "tela" -> {
                monitor = mensagem.optString("nome")
                larguraPc = mensagem.optInt("largura", 1920); alturaPc = mensagem.optInt("altura", 1080)
                toque.medir(larguraPc, alturaPc); mostrarMonitores()
                if (levando) { levando = false; toque.removeCallbacks(desistir); toque.pousar() }
            }
            "janelas" -> escolherJanela(mensagem.optJSONArray("janelas"))
            "puxada" -> if (!mensagem.optBoolean("certa")) explicar("Não consegui trazer essa janela. Ela pode ter sido fechada.")
            "erro" -> { aviso.text = mensagem.optString("texto"); aviso.visibility = View.VISIBLE }
            "parou" -> { aviso.text = "A imagem parou. Tentando de novo…"; aviso.visibility = View.VISIBLE; toque.postDelayed({ if (ligado) ver() }, 2500) }
            "sem-sessao" -> { aviso.text = "O computador está na tela de login. Volte e digite a senha do Linux."; aviso.visibility = View.VISIBLE }
            "recusado" -> finish()
        }
    }

    /** Chamado pela conexão, fora da linha principal. */
    private fun chegouImagem(tipo: Int, inteira: Boolean, dados: ByteArray) {
        if (tipo == VIDEO) {
            val pronto = superficie ?: return
            val atual = video?.takeIf { it.isAlive } ?: if (inteira) Video(pronto, larguraPc, alturaPc) { apareceu() }.also { video = it; it.start(); toque.foto(null) } else return
            atual.receber(inteira, dados)
        } else {
            val figura = BitmapFactory.decodeByteArray(dados, 0, dados.size) ?: return
            toque.foto(figura); apareceu()
        }
    }

    private fun apareceu() { if (aviso.visibility == View.VISIBLE) aviso.post { aviso.visibility = View.GONE; ensinar() } }

    private var ensinou = false
    private fun ensinar() {
        if (ensinou || Opcoes(this).rolou) return
        ensinou = true; explicar("Para rolar a página, deslize com dois dedos. Com um dedo só, ligue o botão das duas setas, ao lado.")
    }

    override fun onSurfaceTextureAvailable(textura: SurfaceTexture, largura: Int, altura: Int) { superficie = Surface(textura); mudou() }
    override fun onSurfaceTextureSizeChanged(textura: SurfaceTexture, largura: Int, altura: Int) {}
    override fun onSurfaceTextureUpdated(textura: SurfaceTexture) {}
    override fun onSurfaceTextureDestroyed(textura: SurfaceTexture): Boolean { video?.parar(); video = null; superficie = null; return true }

    companion object { const val VIDEO = 1 }
}

/** O que um dedo faz ao deslizar. */
enum class Uso { MOUSE, ROLAR, MOVER }

/** Gestos, ponteiro e teclado, por cima da imagem. */
class Toque(private val dona: Tela, private val imagem: TextureView) : View(dona) {
    private val relogio = Handler(Looper.getMainLooper())
    private val pequeno = dona.dp(9).toFloat()
    private val vibrar = Opcoes(dona).vibrar
    private val velocidade = Opcoes(dona).passo
    private val giro = Opcoes(dona).giro
    private var larguraPc = 1920f
    private var alturaPc = 1080f
    private var escala = 1f
    private var zoom = 1f
    private var origemX = 0f
    private var origemY = 0f
    private var x = .5f                      // o ponteiro, de 0 a 1
    private var y = .5f
    private var figura: Bitmap? = null
    var escrevendo = false

    init { isFocusable = true; isFocusableInTouchMode = true }

    fun medir(largura: Int, altura: Int) {
        larguraPc = largura.toFloat(); alturaPc = altura.toFloat(); x = .5f; y = .5f; zoom = 1f
        arrumar(); mandar()
    }

    fun foto(nova: Bitmap?) { if (nova != null || figura != null) { figura = nova; postInvalidate() } }

    override fun onSizeChanged(l: Int, a: Int, la: Int, aa: Int) = arrumar()

    /** Encaixa a tela do PC no celular. Com zoom ou com o teclado aberto, a imagem segue o ponteiro. */
    fun arrumar() {
        if (width == 0 || height == 0) return
        val cabe = minOf(width / larguraPc, height / alturaPc)
        escala = (if (escrevendo) maxOf(cabe, width / larguraPc * .8f) else cabe) * zoom
        val l = larguraPc * escala; val a = alturaPc * escala
        origemX = if (l <= width) (width - l) / 2 else (width / 2f - x * l).coerceIn(width - l, 0f)
        origemY = if (a <= height) (height - a) / 2 else (height / 2f - y * a).coerceIn(height - a, 0f)
        // A imagem ocupa a área toda; a escala a leva ao tamanho certo.
        imagem.scaleX = l / imagem.width.coerceAtLeast(1); imagem.scaleY = a / imagem.height.coerceAtLeast(1)
        imagem.translationX = origemX; imagem.translationY = origemY
        invalidate()
    }

    private val seta = Path().apply { moveTo(0f, 0f); lineTo(0f, 17f); lineTo(4.4f, 13.2f); lineTo(7.3f, 19.6f); lineTo(10.2f, 18.3f); lineTo(7.4f, 12.1f); lineTo(13f, 11.8f); close() }
    private val dentro = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.WHITE }
    private val borda = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = 0xFF10151B.toInt(); style = Paint.Style.STROKE; strokeWidth = 1.6f; strokeJoin = Paint.Join.ROUND }
    private val filtro = Paint(Paint.FILTER_BITMAP_FLAG)

    override fun onDraw(tela: Canvas) {
        val l = larguraPc * escala; val a = alturaPc * escala
        figura?.let { tela.drawBitmap(it, null, RectF(origemX, origemY, origemX + l, origemY + a), filtro) }
        tela.save()
        tela.translate(origemX + x * l, origemY + y * a)
        val tamanho = resources.displayMetrics.density * .95f
        tela.scale(tamanho, tamanho)
        tela.drawPath(seta, dentro); tela.drawPath(seta, borda)
        tela.restore()
    }

    // --- O que vai para o computador ---

    private var marcado = false
    private val envio = Runnable { marcado = false; mandarJa() }

    private fun mandar() { if (!marcado) { marcado = true; relogio.postDelayed(envio, 12) } }

    private fun mandarJa() {
        relogio.removeCallbacks(envio); marcado = false
        Ligacao.dizer("mouse", "x" to x.toDouble(), "y" to y.toDouble())
    }

    private fun apertar(botao: Int, sim: Boolean) { mandarJa(); Ligacao.dizer("botao", "b" to botao, "d" to sim) }

    fun clicar(botao: Int) { apertar(botao, true); apertar(botao, false); if (vibrar) performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP) }

    // --- Dedos ---

    private var inicioX = 0f; private var inicioY = 0f; private var antesX = 0f; private var antesY = 0f
    private var abertura = 0f; private var instante = 0L; private var ultimoToque = 0L
    private var dedos = 0; private var andou = false; private var arrastando = false; private var segurou = false
    private var modo = 0                     // com dois dedos: 1 rola, 2 aproxima
    var uso = Uso.MOUSE
        set(novo) { field = novo; pararEmbalo() }
    private var pegou = 0                    // o que está seguro no computador: 1 pelo botão do mouse, 2 a janela inteira
    // Segurar e soltar é o botão direito; segurar e deslizar arrasta, como segurar o botão do mouse.
    private val segurar = Runnable { if (!andou && dedos == 1) { segurou = true; if (vibrar) performHapticFeedback(HapticFeedbackConstants.LONG_PRESS) } }

    /** Segura ou solta a janela embaixo do ponteiro. */
    fun pegar(sim: Boolean) {
        if (!sim) { largar(); return }
        largar(); pegou = if (Ligacao.pc.pegaJanela) 2 else 1
        if (pegou == 2) { mandarJa(); Ligacao.dizer("mover", "d" to true) } else apertar(1, true)
        dona.moveu()
    }

    fun largar() {
        val antes = pegou; pegou = 0
        if (antes == 2) { mandarJa(); Ligacao.dizer("mover", "d" to false) } else if (antes == 1) apertar(1, false)
    }

    /** O KDE só leva a janela quando o ponteiro anda no monitor novo. */
    fun pousar() {
        for (vez in 1..3) relogio.postDelayed({ if (pegou != 0) { y = if (vez % 2 == 1) .52f else .5f; mandarJa(); arrumar(); if (vez == 3) largar() } }, vez * 90L)
    }

    private fun meioX(e: MotionEvent) = (0 until e.pointerCount).sumOf { e.getX(it).toDouble() }.toFloat() / e.pointerCount
    private fun meioY(e: MotionEvent) = (0 until e.pointerCount).sumOf { e.getY(it).toDouble() }.toFloat() / e.pointerCount
    private fun distancia(e: MotionEvent) = if (e.pointerCount < 2) 0f else hypot(e.getX(0) - e.getX(1), e.getY(0) - e.getY(1))

    override fun onTouchEvent(e: MotionEvent): Boolean {
        rapidez.addMovement(e)
        when (e.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                freou = pararEmbalo()        // encostar o dedo segura a página; esse toque não clica
                rapidez.clear(); embaloX = 0f; embaloY = 0f; deitado = false
                dedos = 1; andou = false; segurou = false; arrastando = false; modo = 0; instante = e.eventTime
                inicioX = e.x; inicioY = e.y; antesX = e.x; antesY = e.y
                relogio.postDelayed(segurar, 480)
            }
            MotionEvent.ACTION_POINTER_DOWN -> {
                relogio.removeCallbacks(segurar)
                dedos = maxOf(dedos, e.pointerCount)
                inicioX = meioX(e); inicioY = meioY(e); antesX = inicioX; antesY = inicioY; abertura = distancia(e)
            }
            MotionEvent.ACTION_MOVE -> if (e.pointerCount >= 2) doisDedos(e) else if (dedos == 1) umDedo(e)
            MotionEvent.ACTION_POINTER_UP -> { antesX = meioX(e); antesY = meioY(e); if (modo == 1) medirEmbalo(e) }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                relogio.removeCallbacks(segurar)
                if (modo == 1 && e.actionMasked == MotionEvent.ACTION_UP) {
                    if (dedos == 1) medirEmbalo(e)
                    if (e.eventTime - soltou < 150) embalar()
                }
                val rapido = !freou && e.eventTime - instante < 300 && !andou && !segurou && e.actionMasked == MotionEvent.ACTION_UP
                if (arrastando) largar()
                else if (segurou && !andou && dedos == 1 && e.actionMasked == MotionEvent.ACTION_UP) clicar(2)
                else if (rapido && dedos == 1) { clicar(1); ultimoToque = e.eventTime }
                else if (rapido && dedos == 2 && modo == 0) clicar(2)
                arrastando = false; dedos = 0
            }
        }
        return true
    }

    private fun umDedo(e: MotionEvent) {
        if (!andou) {
            if (hypot(e.x - inicioX, e.y - inicioY) < pequeno) return
            andou = true
            relogio.removeCallbacks(segurar)
            if (uso == Uso.MOVER) { arrastando = true; pegar(true) }
            // Toque e, em seguida, deslize: arrasta, como no touchpad.
            else if (segurou || uso == Uso.MOUSE && instante - ultimoToque < 260) { arrastando = true; largar(); pegou = 1; apertar(1, true) }
            else if (uso == Uso.ROLAR) { comecarRolar(e.x, e.y); return }
            antesX = e.x; antesY = e.y
            return
        }
        if (modo == 1) { rolarAte(e.x, e.y); return }
        val dx = e.x - antesX; val dy = e.y - antesY
        antesX = e.x; antesY = e.y
        val passo = hypot(dx, dy) / resources.displayMetrics.density
        val pressa = velocidade * (1f + (passo / 14f).coerceAtMost(1.6f))   // devagar é preciso, rápido atravessa a tela
        x = (x + dx * pressa / (larguraPc * escala)).coerceIn(0f, 1f)
        y = (y + dy * pressa / (alturaPc * escala)).coerceIn(0f, 1f)
        mandar(); arrumar()
    }

    private fun doisDedos(e: MotionEvent) {
        val cx = meioX(e); val cy = meioY(e); val agora = distancia(e)
        if (modo == 0) {
            val abriu = abs(agora - abertura); val foi = hypot(cx - inicioX, cy - inicioY)
            // Quem desliza os dois dedos também os afasta um pouco: vale o movimento maior.
            if (abriu > pequeno * 2.4f && abriu > foi) modo = 2
            else if (foi > pequeno && foi > abriu * .6f) { comecarRolar(cx, cy); andou = true; return }
            else return
            andou = true; antesX = cx; antesY = cy; abertura = agora
        }
        if (modo == 1) { rolarAte(cx, cy); return }
        zoom = (zoom * agora / abertura.coerceAtLeast(1f)).coerceIn(1f, 6f); abertura = agora
        arrumar()
        antesX = cx; antesY = cy
    }

    // --- Rolar: a roda do mouse, onde o ponteiro está ---

    private val rapidez = VelocityTracker.obtain()
    private val embalo = OverScroller(dona)
    private var embaloX = 0f; private var embaloY = 0f; private var soltou = 0L; private var freou = false
    private var deitado = false              // rola de lado; senão, só para cima e para baixo
    private var faltaX = 0f; private var faltaY = 0f; private var rodaMarcada = false
    private val envioRoda = Runnable {
        rodaMarcada = false
        // Um passo da roda anda 12 pontos da página para cada unidade: assim ela acompanha o dedo, com ou sem zoom.
        val unidade = giro / escala / 12f
        Ligacao.dizer("roda", "x" to (faltaX * unidade).toDouble(), "y" to (faltaY * unidade).toDouble()); faltaX = 0f; faltaY = 0f
    }

    private fun rodar(dx: Float, dy: Float) {
        if (deitado) faltaX += dx else faltaY += dy
        if (!rodaMarcada) { rodaMarcada = true; relogio.postDelayed(envioRoda, 12) }
    }

    private fun comecarRolar(cx: Float, cy: Float) {
        modo = 1; deitado = abs(cx - inicioX) > abs(cy - inicioY) * 1.5f
        antesX = cx; antesY = cy
        dona.rolou()
    }

    private fun rolarAte(cx: Float, cy: Float) { rodar(antesX - cx, antesY - cy); antesX = cx; antesY = cy }

    private fun medirEmbalo(e: MotionEvent) {
        rapidez.computeCurrentVelocity(1000, ViewConfiguration.get(context).scaledMaximumFlingVelocity.toFloat())
        embaloX = 0f; embaloY = 0f; soltou = e.eventTime
        for (i in 0 until e.pointerCount) { embaloX += rapidez.getXVelocity(e.getPointerId(i)) / e.pointerCount; embaloY += rapidez.getYVelocity(e.getPointerId(i)) / e.pointerCount }
    }

    private var andouX = 0; private var andouY = 0
    private val continuar = object : Runnable {
        override fun run() {
            if (!embalo.computeScrollOffset()) return
            rodar((embalo.currX - andouX).toFloat(), (embalo.currY - andouY).toFloat()); andouX = embalo.currX; andouY = embalo.currY
            postOnAnimation(this)
        }
    }

    private fun embalar() {
        if (abs(if (deitado) embaloX else embaloY) < ViewConfiguration.get(context).scaledMinimumFlingVelocity * 2) return
        andouX = 0; andouY = 0
        embalo.fling(0, 0, -embaloX.toInt(), -embaloY.toInt(), -LONGE, LONGE, -LONGE, LONGE)
        postOnAnimation(continuar)
    }

    private fun pararEmbalo(): Boolean { val andava = !embalo.isFinished; embalo.forceFinished(true); removeCallbacks(continuar); return andava }

    override fun onDetachedFromWindow() { super.onDetachedFromWindow(); pararEmbalo() }

    // --- Mouse e teclado ligados no celular ---

    override fun onKeyDown(codigo: Int, e: KeyEvent): Boolean {
        val tecla = TECLAS[codigo]
        if (tecla != null) { dona.teclar(tecla); return true }
        val letra = e.unicodeChar
        if (letra > 0 && !e.isSystem) { dona.escrever(String(Character.toChars(letra))); return true }
        return super.onKeyDown(codigo, e)
    }

    // --- Teclado da tela ---

    fun teclado() {
        val janela = dona.getSystemService(Context.INPUT_METHOD_SERVICE) as InputMethodManager
        if (escrevendo) janela.hideSoftInputFromWindow(windowToken, 0)
        else { requestFocus(); janela.showSoftInput(this, 0) }
    }

    override fun onCheckIsTextEditor() = true

    override fun onCreateInputConnection(info: EditorInfo): InputConnection {
        info.inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
        info.imeOptions = EditorInfo.IME_FLAG_NO_EXTRACT_UI or EditorInfo.IME_FLAG_NO_FULLSCREEN or EditorInfo.IME_ACTION_NONE
        return object : BaseInputConnection(this, false) {
            private var compondo = ""

            /** O teclado troca a palavra enquanto a pessoa escreve: no PC vai só a diferença. */
            private fun trocar(novo: String) {
                val igual = compondo.commonPrefixWith(novo)
                repeat(compondo.codePointCount(igual.length, compondo.length)) { dona.teclar("apagar") }
                dona.escrever(novo.substring(igual.length))
                compondo = novo
            }

            override fun setComposingText(texto: CharSequence, lugar: Int): Boolean { trocar(texto.toString()); return true }
            override fun commitText(texto: CharSequence, lugar: Int): Boolean { trocar(texto.toString()); compondo = ""; return true }
            override fun finishComposingText(): Boolean { compondo = ""; return true }
            override fun deleteSurroundingText(antes: Int, depois: Int): Boolean {
                repeat(antes.coerceAtMost(200)) { dona.teclar("apagar") }; repeat(depois.coerceAtMost(200)) { dona.teclar("delete") }; return true
            }
            override fun performEditorAction(acao: Int): Boolean { dona.teclar("enter"); return true }
            override fun sendKeyEvent(e: KeyEvent): Boolean { if (e.action == KeyEvent.ACTION_DOWN) onKeyDown(e.keyCode, e); return true }
        }
    }

    companion object {
        private const val LONGE = 200_000
        val TECLAS = mapOf(KeyEvent.KEYCODE_DEL to "apagar", KeyEvent.KEYCODE_ENTER to "enter", KeyEvent.KEYCODE_NUMPAD_ENTER to "enter", KeyEvent.KEYCODE_TAB to "tab",
            KeyEvent.KEYCODE_FORWARD_DEL to "delete", KeyEvent.KEYCODE_ESCAPE to "esc", KeyEvent.KEYCODE_DPAD_LEFT to "esquerda", KeyEvent.KEYCODE_DPAD_RIGHT to "direita",
            KeyEvent.KEYCODE_DPAD_UP to "cima", KeyEvent.KEYCODE_DPAD_DOWN to "baixo", KeyEvent.KEYCODE_MOVE_HOME to "home", KeyEvent.KEYCODE_MOVE_END to "end",
            KeyEvent.KEYCODE_PAGE_UP to "pgup", KeyEvent.KEYCODE_PAGE_DOWN to "pgdn")
    }
}
