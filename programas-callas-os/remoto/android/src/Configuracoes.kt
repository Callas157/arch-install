package io.github.callas157.remoto

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.app.NotificationManager
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Switch
import android.widget.TextView

/** Atualização, controle, computador e sobre o aplicativo. */
class Configuracoes : Activity(), Ligacao.Ouvinte {
    private lateinit var opcoes: Opcoes
    private lateinit var situacao: TextView
    private lateinit var procurar: TextView
    private lateinit var avisar: Switch
    private lateinit var livre: View
    private lateinit var computadores: LinearLayout
    private val olhar: () -> Unit = { mudou() }

    override fun onCreate(antes: Bundle?) {
        super.onCreate(antes)
        opcoes = Opcoes(this)
        val lista = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(20), dp(8), dp(20), dp(24)) }
        lista.addView(cabecalho("Configurações"))

        lista.cartao("Atualização") {
            linha("Versão instalada", versaoInstalada())
            if (opcoes.conexao > 0) linha("Última conexão com o PC", String.format(java.util.Locale.ROOT, "%.1f s", opcoes.conexao / 1000f).replace('.', ','))
            if (opcoes.tempos.isNotEmpty()) linha("Última atualização", opcoes.tempos)
            situacao = texto("", 14, CINZA); addView(situacao, margem(4))
            procurar = botao("Procurar atualização") { startActivity(Intent(this@Configuracoes, Atualizacao::class.java)); Atualizador.procurar(this@Configuracoes) }
            addView(procurar, margem(12))
            avisar = chave("Avisar nas notificações", "Quando sair versão nova, mesmo com o aplicativo fechado. Nada é instalado sem você pedir.", false) { ligar -> escolherAviso(ligar) }
            livre = LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                addView(texto("O Android está economizando a bateria deste aplicativo, e o aviso pode demorar.", 13, CINZA))
                addView(botao("Avisar sem demora") { Despertador.pedirLivre(this@Configuracoes) }, margem(8))
            }
            addView(livre, margem(12))
        }
        lista.cartao("Controle") {
            escolha("Qualidade da imagem", Opcoes.QUALIDADES, { opcoes.qualidade + 1 }) { opcoes.qualidade = it - 1 }
            escolha("Velocidade do ponteiro", Opcoes.VELOCIDADES, { opcoes.velocidade }) { opcoes.velocidade = it }
            escolha("Velocidade da rolagem", Opcoes.VELOCIDADES, { opcoes.rolagem }) { opcoes.rolagem = it }
            chave("Vibrar ao clicar", "", opcoes.vibrar) { opcoes.vibrar = it }
        }
        lista.cartao("Gestos na tela do computador") {
            for ((gesto, faz) in listOf("Deslizar um dedo" to "move o mouse", "Tocar" to "clica", "Segurar" to "botão direito",
                    "Segurar e deslizar" to "arrasta", "Deslizar dois dedos" to "rola a página", "Abrir dois dedos" to "aproxima a imagem")) linha(gesto, faz)
            addView(texto("Botões na barra ao lado da tela: as duas setas fazem um dedo rolar o que está embaixo dele, e as quatro setas fazem um dedo mover a janela que está embaixo do ponteiro. O botão das duas janelas, embaixo dos monitores, traz qualquer janela aberta para o monitor que você está vendo.", 13, CINZA), margem(10))
        }
        lista.cartao("Computadores") {
            computadores = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
            addView(computadores, margem(0))
            addView(texto("Toque em um para renomear ou remover. Cabem ${Ligacao.MAXIMO}.", 13, CINZA), margem(10))
        }
        lista.cartao("Sobre o aplicativo") {
            addView(texto("Callas OS para Android ${versaoInstalada()}", 16, CLARO, true))
            addView(texto("Número interno ${Atualizador.versao(context)}", 13, CINZA), margem(2))
            addView(texto("Veja e controle o seu computador pelo celular. A conexão é direta e criptografada entre os dois.", 14, CINZA), margem(4))
            addView(botao("Baixar o APK no GitHub") { abrirPagina(Atualizacao.DOWNLOAD) }, margem(12))
            addView(texto("Se a atualização por aqui falhar, baixe por essa página e instale por cima. O pareamento continua.", 13, CINZA), margem(6))
            addView(botao("Abrir o repositório no GitHub") { abrirPagina(Atualizacao.REPOSITORIO) }, margem(12))
        }
        val raiz = Fundo(this)
        raiz.addView(ScrollView(this).apply { isVerticalScrollBarEnabled = false; addView(lista) }, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        margens(raiz)
        setContentView(raiz)
    }

    override fun onStart() {
        super.onStart(); Ligacao.ouvintes += this; Ligacao.visivel(true)
        avisar.isChecked = opcoes.avisar && podeNotificar(); mostrarLivre(); Vigia.combinar(this)
        Atualizador.ouvintes += olhar; Atualizador.comecou(this); mudou()
    }
    override fun onStop() { super.onStop(); Ligacao.ouvintes -= this; Ligacao.visivel(false); Atualizador.ouvintes -= olhar; Atualizador.parou() }

    override fun mudou() {
        val nova = Atualizador.nova
        val mesma = nova?.nome == versaoInstalada()
        situacao.text = when { nova == null -> ""; mesma -> "Nova atualização. ${nova.novidades}"; else -> "Saiu a versão ${nova.nome}. ${nova.novidades}" }
        situacao.setTextColor(AZUL); situacao.visibility = if (nova != null) View.VISIBLE else View.GONE
        procurar.text = when { nova == null -> "Procurar atualização"; Atualizador.etapa == Etapa.BAIXANDO -> "Baixando ${Atualizador.parte}%"; else -> if (mesma) "Atualizar" else "Atualizar para ${nova.nome}" }
        listar()
    }

    private var listados = ""

    private fun listar() {
        val agora = Ligacao.pcs.joinToString("|") { "${it.ref}:${it.nome}:${it.dados.sistema}" }
        if (agora == listados && computadores.childCount > 0) return
        listados = agora
        computadores.removeAllViews()
        if (Ligacao.pcs.isEmpty()) computadores.addView(texto("Nenhum", 15, CINZA))
        for (um in Ligacao.pcs) {
            val valor = computadores.linha(um.nome, um.dados.sistema)
            (valor.parent as View).apply { minimumHeight = dp(40); isClickable = true; setOnClickListener { opcoesDoPc(um) } }
        }
    }

    private fun podeNotificar() = getSystemService(NotificationManager::class.java).areNotificationsEnabled()

    private fun mostrarLivre() { livre.visibility = if (avisar.isChecked && !Despertador.livre(this)) View.VISIBLE else View.GONE }

    override fun onResume() { super.onResume(); mostrarLivre() }

    private fun escolherAviso(ligar: Boolean) {
        opcoes.avisar = ligar; Vigia.combinar(this)
        mostrarLivre()
        if (!ligar) { Aviso.tirar(this); return }
        if (podeNotificar()) return
        if (Build.VERSION.SDK_INT >= 33 && (!opcoes.perguntou || shouldShowRequestPermissionRationale(Manifest.permission.POST_NOTIFICATIONS))) {
            opcoes.perguntou = true; requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
        } else runCatching { startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, packageName)) }
    }

    override fun onRequestPermissionsResult(pedido: Int, nomes: Array<out String>, respostas: IntArray) {
        avisar.isChecked = opcoes.avisar && respostas.firstOrNull() == PackageManager.PERMISSION_GRANTED; mostrarLivre()
    }

    // --- As peças da lista ---

    private fun margem(topo: Int) = LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(topo) }

    private fun LinearLayout.cartao(titulo: String, montar: LinearLayout.() -> Unit) {
        addView(texto(titulo, 14, AZUL, true), margem(20).apply { leftMargin = dp(4) })
        addView(LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL; background = fundo(CARTAO, BORDA, 16); setPadding(dp(16), dp(14), dp(16), dp(14)); montar()
        }, margem(8))
    }

    private fun LinearLayout.linha(nome: String, valor: String): TextView {
        val direita = texto(valor, 15, CINZA).apply { gravity = Gravity.END; maxLines = 1; ellipsize = android.text.TextUtils.TruncateAt.END }
        addView(LinearLayout(context).apply {
            gravity = Gravity.CENTER_VERTICAL
            addView(texto(nome, 15, CLARO)); addView(direita, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { leftMargin = dp(12) })
        }, margem(if (childCount > 0) 10 else 0))
        return direita
    }

    private fun LinearLayout.escolha(nome: String, nomes: Array<String>, qual: () -> Int, escolher: (Int) -> Unit) {
        val valor = linha(nome, nomes[qual()]); valor.setTextColor(AZUL)
        (valor.parent as View).apply {
            minimumHeight = dp(40); isClickable = true
            setOnClickListener {
                AlertDialog.Builder(context).setTitle(nome).setSingleChoiceItems(nomes, qual()) { janela, novo -> escolher(novo); valor.text = nomes[novo]; janela.dismiss() }.show()
            }
        }
    }

    private fun LinearLayout.chave(nome: String, frase: String, ligada: Boolean, mudar: (Boolean) -> Unit): Switch {
        val botao = Switch(context).apply { isChecked = ligada; contentDescription = nome; setOnClickListener { mudar(isChecked) } }
        addView(LinearLayout(context).apply {
            gravity = Gravity.CENTER_VERTICAL; minimumHeight = dp(40)
            addView(LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL; addView(texto(nome, 15, CLARO)); if (frase.isNotEmpty()) addView(texto(frase, 13, CINZA), margem(2))
            }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { rightMargin = dp(12) })
            addView(botao); isClickable = true; setOnClickListener { botao.performClick() }
        }, margem(if (childCount > 0) 12 else 0))
        return botao
    }
}
