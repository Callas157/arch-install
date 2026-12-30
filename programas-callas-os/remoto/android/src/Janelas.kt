package io.github.callas157.remoto

import android.app.Activity
import android.app.Dialog
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.drawable.ColorDrawable
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Bundle
import android.text.TextUtils
import android.util.Base64
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.Window
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import org.json.JSONObject

/**
 * As janelas abertas no computador, como quadros. Abre na hora, com o que já se sabe; os ícones e as miniaturas entram
 * conforme chegam. As miniaturas mostram o que está aberto: ficam só na memória, e só enquanto esta tela está à vista.
 */
class Janelas(private val dona: Activity, private val lista: List<JSONObject>, private val monitor: String, private val trazer: (String) -> Unit) : Dialog(dona) {
    private class Quadro(val programa: String, val foto: ImageView, val grande: ImageView, val letra: TextView, val pequeno: ImageView)
    private val quadros = LinkedHashMap<String, Quadro>()

    override fun onCreate(antes: Bundle?) {
        super.onCreate(antes)
        requestWindowFeature(Window.FEATURE_NO_TITLE)
        val todos = Ligacao.pc.monitores; val varios = todos.size > 1
        val aberto = todos.indexOfFirst { it.nome == monitor }
        val painel = LinearLayout(dona).apply { orientation = LinearLayout.VERTICAL; background = dona.fundo(0xF70A0F15.toInt(), BORDA, 20); setPadding(dona.dp(16), dona.dp(8), dona.dp(16), dona.dp(4)) }
        painel.addView(LinearLayout(dona).apply {
            gravity = Gravity.CENTER_VERTICAL
            addView(dona.texto(if (varios && aberto >= 0) "Trazer para o monitor ${aberto + 1}" else "Janelas abertas", 18, CLARO, true), LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { leftMargin = dona.dp(4) })
            addView(Icone(dona, Traco.FECHAR, CINZA).apply {
                setPadding(dona.dp(11), dona.dp(11), dona.dp(11), dona.dp(11)); contentDescription = "Fechar"; background = dona.fundo(0, 0, 22); isClickable = true; setOnClickListener { dismiss() }
            }, LinearLayout.LayoutParams(dona.dp(44), dona.dp(44)))
        })
        val coluna = LinearLayout(dona).apply { orientation = LinearLayout.VERTICAL; setPadding(0, 0, 0, dona.dp(10)) }
        val largura = dona.resources.displayMetrics.widthPixels - dona.dp(2 * MARGEM + 32)
        val colunas = (largura / dona.dp(172)).coerceIn(2, 5)
        // Primeiro o que está no outro monitor: foi isso que a pessoa veio buscar.
        for ((onde, grupo) in lista.groupBy { it.optString("monitor") }.toList().sortedBy { varios && it.first == monitor }) {
            val numero = todos.indexOfFirst { it.nome == onde }
            if (varios && numero >= 0) coluna.addView(LinearLayout(dona).apply {
                addView(dona.texto(if (onde == monitor) "Já neste monitor" else "No monitor ${numero + 1}", 14, if (onde == monitor) CINZA else AZUL, true))
                addView(dona.texto(todos[numero].rotulo, 14, CINZA).apply { maxLines = 1; ellipsize = TextUtils.TruncateAt.END }, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { leftMargin = dona.dp(8) })
            }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dona.dp(8); bottomMargin = dona.dp(4); leftMargin = dona.dp(4) })
            for (fila in grupo.chunked(colunas)) coluna.addView(LinearLayout(dona).apply {
                for (lugar in 0 until colunas) addView(fila.getOrNull(lugar)?.let { quadro(it, (largura / colunas - dona.dp(8)) * 9 / 16) } ?: View(dona),
                    LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { setMargins(dona.dp(4), dona.dp(4), dona.dp(4), dona.dp(4)) })
            })
        }
        painel.addView(ScrollView(dona).apply { isVerticalScrollBarEnabled = false; addView(coluna) }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT, 1f))
        setContentView(painel)
        window?.run {
            setBackgroundDrawable(ColorDrawable(Color.TRANSPARENT)); setLayout(dona.resources.displayMetrics.widthPixels - dona.dp(2 * MARGEM), WRAP_CONTENT); setDimAmount(.6f)
            if (Build.VERSION.SDK_INT >= 30) insetsController?.run { systemBarsBehavior = WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE; hide(WindowInsets.Type.systemBars()) }
            else @Suppress("DEPRECATION") { decorView.systemUiVisibility = dona.window.decorView.systemUiVisibility }
        }
        for ((programa, icone) in icones) mostrarIcone(programa, icone)
    }

    private fun quadro(uma: JSONObject, altura: Int): View {
        val nome = uma.optString("programa"); val titulo = uma.optString("titulo"); val id = uma.optString("id")
        fun figura() = ImageView(dona).apply { visibility = View.GONE }
        val foto = figura(); val grande = figura(); val pequeno = figura()
        // Sem ícone no computador, a inicial do programa: nunca um quadro vazio.
        val letra = dona.texto(nome.take(1).uppercase(), 24, CLARO, true).apply { gravity = Gravity.CENTER; background = GradientDrawable().apply { setColor(0xFF24465A.toInt()); cornerRadius = dona.dp(14).toFloat() } }
        val tela = FrameLayout(dona).apply {
            background = GradientDrawable().apply { setColor(0xFF05080D.toInt()); cornerRadius = dona.dp(9).toFloat() }; clipToOutline = true
            addView(letra, FrameLayout.LayoutParams(dona.dp(50), dona.dp(50), Gravity.CENTER)); addView(grande, FrameLayout.LayoutParams(dona.dp(54), dona.dp(54), Gravity.CENTER))
            addView(foto, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
            if (uma.optBoolean("minimizada")) addView(dona.texto("Minimizada", 11, CLARO, true).apply { background = dona.fundo(0xE624313D.toInt(), 0, 7); setPadding(dona.dp(7), dona.dp(2), dona.dp(7), dona.dp(3)) },
                FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.TOP or Gravity.END).apply { setMargins(0, dona.dp(6), dona.dp(6), 0) })
        }
        quadros[id] = Quadro(programa(uma), foto, grande, letra, pequeno)
        fun linha(frase: String, tamanho: Int, cor: Int, forte: Boolean) = dona.texto(frase, tamanho, cor, forte).apply { maxLines = 1; ellipsize = TextUtils.TruncateAt.END }
        return LinearLayout(dona).apply {
            orientation = LinearLayout.VERTICAL; background = dona.fundo(CARTAO, BORDA, 13); setPadding(dona.dp(6), dona.dp(6), dona.dp(6), dona.dp(7)); isClickable = true
            contentDescription = "$nome, $titulo"; setOnClickListener { dismiss(); trazer(id) }
            addView(tela, LinearLayout.LayoutParams(MATCH_PARENT, altura))
            addView(LinearLayout(dona).apply {
                gravity = Gravity.CENTER_VERTICAL; setPadding(dona.dp(3), dona.dp(6), dona.dp(3), 0)
                addView(pequeno, LinearLayout.LayoutParams(dona.dp(24), dona.dp(24)).apply { rightMargin = dona.dp(8) })
                addView(LinearLayout(dona).apply { orientation = LinearLayout.VERTICAL; addView(linha(nome, 14, CLARO, true)); addView(linha(if (titulo == nome) "" else titulo, 12, CINZA, false)) },
                    LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            })
        }
    }

    /** Um ícone ou uma miniatura que chegou. O ícone serve para as próximas vezes. */
    fun figura(mensagem: JSONObject) {
        val figura = runCatching { Base64.decode(mensagem.getString("dados"), Base64.DEFAULT).let { BitmapFactory.decodeByteArray(it, 0, it.size) } }.getOrNull() ?: return
        if (mensagem.optString("t") == "icone") { icones[programa(mensagem)] = figura; mostrarIcone(programa(mensagem), figura); return }
        quadros[mensagem.optString("id")]?.run {
            foto.setImageBitmap(figura); foto.visibility = View.VISIBLE; foto.alpha = 0f; foto.animate().alpha(1f).setDuration(160).start()
            grande.visibility = View.GONE; letra.visibility = View.GONE
        }
    }

    private fun mostrarIcone(programa: String, icone: Bitmap) = quadros.values.filter { it.programa == programa }.forEach {
        it.grande.setImageBitmap(icone); it.letra.visibility = View.GONE; if (it.foto.drawable == null) it.grande.visibility = View.VISIBLE
        it.pequeno.setImageBitmap(icone); it.pequeno.visibility = View.VISIBLE
    }

    companion object {
        private const val MARGEM = 28
        private val icones = object : LinkedHashMap<String, Bitmap>() { override fun removeEldestEntry(velho: MutableMap.MutableEntry<String, Bitmap>) = size > 80 }
        private fun programa(de: JSONObject) = de.optString("arquivo") + "\n" + de.optString("classe")
    }
}
