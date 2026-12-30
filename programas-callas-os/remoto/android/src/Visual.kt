package io.github.callas157.remoto

import android.app.Activity
import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RadialGradient
import android.graphics.Shader
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.content.res.ColorStateList
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.WindowInsets
import android.widget.FrameLayout
import android.widget.TextView
import android.os.Build

const val AZUL = 0xFF57CFF4.toInt()
const val CLARO = 0xFFF1F6FA.toInt()
const val CINZA = 0xFF9AA7B4.toInt()
const val CARTAO = 0xFF0E141B.toInt()
const val BORDA = 0xFF24313D.toInt()
const val VERDE = 0xFF5FE3A1.toInt()
const val VERMELHO = 0xFFFF7B7B.toInt()

fun Context.dp(valor: Number): Int = (valor.toFloat() * resources.displayMetrics.density + .5f).toInt()

fun Context.fundo(cor: Int, borda: Int = 0, raio: Number = 12): RippleDrawable {
    val forma = GradientDrawable().apply { setColor(cor); cornerRadius = dp(raio).toFloat(); if (borda != 0) setStroke(dp(1), borda) }
    val mascara = GradientDrawable().apply { setColor(Color.WHITE); cornerRadius = dp(raio).toFloat() }
    return RippleDrawable(ColorStateList.valueOf(0x33FFFFFF), forma, mascara)
}

fun Context.texto(conteudo: String, tamanho: Number = 15, cor: Int = CLARO, forte: Boolean = false) = TextView(this).apply {
    text = conteudo
    setTextSize(TypedValue.COMPLEX_UNIT_SP, tamanho.toFloat())
    setTextColor(cor)
    if (forte) typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
}

fun Context.botao(conteudo: String, principal: Boolean = false, acao: () -> Unit) =
    texto(conteudo, if (principal) 17 else 14, if (principal) 0xFF031419.toInt() else CLARO, true).apply {
        gravity = Gravity.CENTER
        background = if (principal) fundo(AZUL, 0, 14) else fundo(CARTAO, BORDA, 14)
        isClickable = true; isFocusable = true
        setPadding(dp(14), dp(if (principal) 16 else 13), dp(14), dp(if (principal) 16 else 13))
        setOnClickListener { acao() }
    }

/** Preto com as duas luzes da tela inicial da Central. */
class Fundo(contexto: Context) : FrameLayout(contexto) {
    private val tinta = Paint()
    init { setWillNotDraw(false) }

    override fun onDraw(tela: Canvas) {
        tela.drawColor(0xFF05080D.toInt())
        val meio = height * .28f
        for ((lado, cor) in listOf(.18f to 0x1487D8, .82f to 0x6A3FE0)) {
            val raio = width * .75f
            tinta.shader = RadialGradient(width * lado, meio, raio, intArrayOf(cor or (0x4A shl 24), cor or (0x18 shl 24), cor),
                floatArrayOf(0f, .45f, 1f), Shader.TileMode.CLAMP)
            tela.drawRect(0f, 0f, width.toFloat(), height.toFloat(), tinta)
        }
    }
}

enum class Traco { TECLADO, TECLAS, MONITOR, QUALIDADE, VOLTAR, MENOS, DIREITO, LIGAR, REINICIAR, DORMIR, MOSTRAR, AJUSTES, ROLAR, MOVER, JANELAS, FECHAR, MAIS }

/** Ícones de linha, no mesmo traço dos da Central. */
class Icone(contexto: Context, private val traco: Traco, cor: Int = CLARO) : View(contexto) {
    var cor = cor; set(nova) { field = nova; invalidate() }
    private val tinta = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE; strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND
    }

    override fun onDraw(tela: Canvas) {
        val lado = minOf(width - paddingLeft - paddingRight, height - paddingTop - paddingBottom).toFloat()
        tela.translate((width - lado) / 2, (height - lado) / 2)
        tela.scale(lado / 24, lado / 24)
        tinta.strokeWidth = 1.7f; tinta.color = cor
        fun linha(vararg p: Float) = tela.drawPath(Path().apply { moveTo(p[0], p[1]); for (i in 2 until p.size step 2) lineTo(p[i], p[i + 1]) }, tinta)
        fun caixa(a: Float, b: Float, c: Float, d: Float, r: Float) = tela.drawRoundRect(a, b, c, d, r, r, tinta)
        when (traco) {
            Traco.TECLADO -> { caixa(2.5f, 6f, 21.5f, 18f, 2f); linha(8f, 15f, 16f, 15f); for (x in 0..4) linha(6f + x * 3, 10.5f, 6.01f + x * 3, 10.5f) }
            Traco.TECLAS -> { caixa(3.5f, 3.5f, 20.5f, 20.5f, 4f); linha(8f, 16f, 12f, 8f, 16f, 16f); linha(9.5f, 13.4f, 14.5f, 13.4f) }
            Traco.MONITOR -> { caixa(2.5f, 4f, 21.5f, 17f, 2f); linha(8.5f, 20.5f, 15.5f, 20.5f); linha(12f, 17f, 12f, 20.5f) }
            Traco.QUALIDADE -> { linha(5f, 19f, 5f, 15f); linha(10f, 19f, 10f, 11.5f); linha(15f, 19f, 15f, 8f); linha(20f, 19f, 20f, 4.5f) }
            Traco.VOLTAR -> { linha(14f, 3.5f, 19.5f, 3.5f, 19.5f, 20.5f, 14f, 20.5f); linha(14.5f, 12f, 4f, 12f); linha(8.5f, 7.5f, 4f, 12f, 8.5f, 16.5f) }
            Traco.MENOS -> { linha(9f, 6f, 15f, 12f, 9f, 18f) }
            Traco.AJUSTES -> { linha(4f, 7f, 12f, 7f); linha(18f, 7f, 20f, 7f); tela.drawCircle(15f, 7f, 2.6f, tinta)
                linha(4f, 17f, 6f, 17f); linha(12f, 17f, 20f, 17f); tela.drawCircle(9f, 17f, 2.6f, tinta) }
            Traco.JANELAS -> { linha(7f, 8f, 7f, 4.5f, 21f, 4.5f, 21f, 15f, 17f, 15f); caixa(3f, 8f, 17f, 19.5f, 1.8f); linha(3f, 11.5f, 17f, 11.5f) }
            Traco.MAIS -> { tinta.style = Paint.Style.FILL; for (y in 0..2) tela.drawCircle(12f, 5.5f + y * 6.5f, 1.7f, tinta); tinta.style = Paint.Style.STROKE }
            Traco.FECHAR -> { linha(6f, 6f, 18f, 18f); linha(18f, 6f, 6f, 18f) }
            Traco.MOVER -> { linha(12f, 3f, 12f, 21f); linha(3f, 12f, 21f, 12f); linha(9f, 6f, 12f, 3f, 15f, 6f); linha(9f, 18f, 12f, 21f, 15f, 18f)
                linha(6f, 9f, 3f, 12f, 6f, 15f); linha(18f, 9f, 21f, 12f, 18f, 15f) }
            Traco.ROLAR -> { linha(12f, 3.5f, 12f, 20.5f); linha(7.5f, 8f, 12f, 3.5f, 16.5f, 8f); linha(7.5f, 16f, 12f, 20.5f, 16.5f, 16f) }
            Traco.MOSTRAR -> { linha(15f, 6f, 9f, 12f, 15f, 18f) }
            Traco.DIREITO -> { caixa(6f, 3f, 18f, 21f, 6f); linha(12f, 3f, 12f, 10f); linha(6f, 10f, 18f, 10f); tinta.style = Paint.Style.FILL
                tela.drawCircle(15f, 6.8f, 1.5f, tinta); tinta.style = Paint.Style.STROKE }
            Traco.LIGAR -> { linha(12f, 3.5f, 12f, 11.5f); tela.drawArc(4.5f, 5f, 19.5f, 20f, -50f, 280f, false, tinta) }
            Traco.REINICIAR -> { tela.drawArc(4.5f, 4.5f, 19.5f, 19.5f, -20f, 300f, false, tinta); linha(19.8f, 4.5f, 19.3f, 9.6f, 14.4f, 9f) }
            Traco.DORMIR -> tela.drawPath(Path().apply { moveTo(19.5f, 14.5f); cubicTo(12f, 17f, 7f, 11f, 9.8f, 4.3f); cubicTo(3.5f, 6.5f, 2.6f, 15f, 8f, 18.8f)
                cubicTo(12.5f, 21.8f, 18f, 19.5f, 19.5f, 14.5f); close() }, tinta)
        }
    }
}

/** Respeita a câmera, a barra de status e a de navegação; o teclado também, onde ele aparece. */
fun Activity.margens(alvo: View, comTeclado: Boolean = false, mudou: (Boolean) -> Unit = {}) {
    alvo.setOnApplyWindowInsetsListener { visto, sobras ->
        if (Build.VERSION.SDK_INT >= 30) {
            val barras = sobras.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout())
            val teclado = sobras.getInsets(WindowInsets.Type.ime())
            visto.setPadding(barras.left, barras.top, barras.right, if (comTeclado) maxOf(barras.bottom, teclado.bottom) else barras.bottom)
            mudou(sobras.isVisible(WindowInsets.Type.ime()))
        } else {
            @Suppress("DEPRECATION")
            visto.setPadding(sobras.systemWindowInsetLeft, sobras.systemWindowInsetTop, sobras.systemWindowInsetRight, sobras.systemWindowInsetBottom)
            @Suppress("DEPRECATION")
            mudou(sobras.systemWindowInsetBottom > dp(120))
        }
        sobras
    }
}
