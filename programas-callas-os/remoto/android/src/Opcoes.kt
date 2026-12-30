package io.github.callas157.remoto

import android.content.Context
import android.content.SharedPreferences

/** O que a pessoa escolheu em Configurações. Fica separado do pareamento: trocar de computador não apaga. */
class Opcoes(contexto: Context) {
    private val guardado: SharedPreferences = contexto.getSharedPreferences("opcoes", Context.MODE_PRIVATE)
    /** -1 é automática; depois, na ordem da lista da tela. */
    var qualidade: Int get() = guardado.getInt("qualidade", -1).coerceIn(-1, 3); set(v) = guardado.edit().putInt("qualidade", v).apply()
    var velocidade: Int get() = guardado.getInt("velocidade", 1).coerceIn(0, 2); set(v) = guardado.edit().putInt("velocidade", v).apply()
    var vibrar: Boolean get() = guardado.getBoolean("vibrar", true); set(v) = guardado.edit().putBoolean("vibrar", v).apply()
    var avisar: Boolean get() = guardado.getBoolean("avisar", true); set(v) = guardado.edit().putBoolean("avisar", v).apply()
    /** O Android só deixa perguntar da notificação uma ou duas vezes. */
    var perguntou: Boolean get() = guardado.getBoolean("perguntou", false); set(v) = guardado.edit().putBoolean("perguntou", v).apply()
    /** Cada versão nova vira uma notificação só. */
    var avisada: Int get() = guardado.getInt("avisada", 0); set(v) = guardado.edit().putInt("avisada", v).apply()

    var rolagem: Int get() = guardado.getInt("rolagem", 1).coerceIn(0, 2); set(v) = guardado.edit().putInt("rolagem", v).apply()
    /** A dica de como rolar aparece até a pessoa rolar a primeira vez. */
    var rolou: Boolean get() = guardado.getBoolean("rolou", false); set(v) = guardado.edit().putBoolean("rolou", v).apply()

    var moveu: Boolean get() = guardado.getBoolean("moveu", false); set(v) = guardado.edit().putBoolean("moveu", v).apply()

    /** A entrega do repositório que já foi olhada e não trazia aplicativo novo. */
    var entrega: String get() = guardado.getString("entrega", "")!!; set(v) = guardado.edit().putString("entrega", v).apply()
    var olhou: Long get() = guardado.getLong("olhou", 0); set(v) = guardado.edit().putLong("olhou", v).apply()
    var pediuLivre: Boolean get() = guardado.getBoolean("pediuLivre", false); set(v) = guardado.edit().putBoolean("pediuLivre", v).apply()

    /** O último monitor visto. */
    var monitor: String get() = guardado.getString("monitor", "")!!; set(v) = guardado.edit().putString("monitor", v).apply()

    /** A versão que já abriu neste celular: se mudou, a atualização terminou. */
    var vista: Int get() = guardado.getInt("vista", 0); set(v) = guardado.edit().putInt("vista", v).apply()
    /** Quanto a última atualização demorou para baixar, e quando o arquivo foi entregue ao Android. Gravado na hora: ele fecha o aplicativo. */
    var baixou: Long get() = guardado.getLong("baixou", 0); set(v) { guardado.edit().putLong("baixou", v).commit() }
    var entregou: Long get() = guardado.getLong("entregou", 0); set(v) { guardado.edit().putLong("entregou", v).commit() }
    /** Uma instalação sem pergunta já ficou parada neste celular: as próximas mostram a janela do Android. */
    var perguntar: Boolean get() = guardado.getBoolean("perguntar", false); set(v) = guardado.edit().putBoolean("perguntar", v).apply()
    var tempos: String get() = guardado.getString("tempos", "")!!; set(v) = guardado.edit().putString("tempos", v).apply()

    /** Quanto a última conexão demorou, desde abrir o aplicativo, em milésimos de segundo. */
    var conexao: Long get() = guardado.getLong("conexao", 0); set(v) = guardado.edit().putLong("conexao", v).apply()

    val passo get() = floatArrayOf(.65f, 1f, 1.5f)[velocidade]

    /** 1 é a página grudada no dedo. */
    val giro get() = floatArrayOf(1f, 1.7f, 3f)[rolagem]

    companion object {
        val QUALIDADES = arrayOf("Automática", "Alta (1080p)", "Média (720p)", "Econômica (540p)", "Mínima, para sinal fraco")
        val VELOCIDADES = arrayOf("Lenta", "Normal", "Rápida")
    }
}
