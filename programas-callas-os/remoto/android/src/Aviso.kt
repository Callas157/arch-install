package io.github.callas157.remoto

import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.ConnectivityManager
import android.net.Uri
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.os.SystemClock
import android.provider.Settings

/**
 * Com o aplicativo fechado, olha se saiu versão nova. Só avisa: não baixa nada.
 * Quem é rápido é o Despertador; esta tarefa é a garantia para o celular que segura os despertadores.
 */
class Vigia : JobService() {
    override fun onStartJob(tarefa: JobParameters): Boolean {
        Atualizador.procurar(this) { Aviso.versaoNova(this); jobFinished(tarefa, false) }
        return true
    }
    override fun onStopJob(tarefa: JobParameters) = false

    companion object {
        private const val NUMERO = 1
        private const val PERIODO = 15 * 60_000L  // o menor que o Android aceita
        fun combinar(contexto: Context) {
            val agenda = contexto.getSystemService(JobScheduler::class.java)
            if (!Opcoes(contexto).avisar) { agenda.cancel(NUMERO); Despertador.desmarcar(contexto); return }
            Despertador.marcar(contexto)
            if (agenda.getPendingJob(NUMERO)?.intervalMillis == PERIODO) return
            agenda.schedule(JobInfo.Builder(NUMERO, ComponentName(contexto, Vigia::class.java)).setPeriodic(PERIODO)
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setPersisted(true).build())
        }
    }
}

/**
 * Uma vez por minuto com o celular em uso. O despertador não acorda o celular: com a tela apagada ele espera, e toca assim
 * que alguém a acende. Cada olhada sem novidade gasta uns 2 KB.
 */
class Despertador : BroadcastReceiver() {
    override fun onReceive(contexto: Context, recado: Intent) {
        // Ligar o celular também chega aqui; o Aplicativo já combinou tudo ao abrir.
        val opcoes = Opcoes(contexto)
        if (!opcoes.avisar) return
        marcar(contexto)
        val passou = System.currentTimeMillis() - opcoes.olhou
        if (passou in 0 until espera(contexto)) return
        opcoes.olhou = System.currentTimeMillis()
        val fim = goAsync()
        Atualizador.procurar(contexto.applicationContext) { Aviso.versaoNova(contexto.applicationContext); fim?.finish() }
    }

    companion object {
        private const val MINUTO = 60_000L

        private fun espera(contexto: Context) = when {
            !contexto.getSystemService(PowerManager::class.java).isInteractive -> 15 * MINUTO
            contexto.getSystemService(ConnectivityManager::class.java).isActiveNetworkMetered -> 3 * MINUTO
            else -> MINUTO
        } - 5_000

        private fun toque(contexto: Context) = PendingIntent.getBroadcast(contexto, 7, Intent(contexto, Despertador::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)

        fun marcar(contexto: Context) {
            val agenda = contexto.getSystemService(AlarmManager::class.java)
            val hora = SystemClock.elapsedRealtime() + MINUTO
            // Na hora certa só com o aplicativo fora da economia de bateria; senão, o Android escolhe o momento.
            val certa = Build.VERSION.SDK_INT < 31 || agenda.canScheduleExactAlarms()
            if (!certa || runCatching { agenda.setExactAndAllowWhileIdle(AlarmManager.ELAPSED_REALTIME, hora, toque(contexto)) }.isFailure)
                agenda.setAndAllowWhileIdle(AlarmManager.ELAPSED_REALTIME, hora, toque(contexto))
        }

        fun desmarcar(contexto: Context) = contexto.getSystemService(AlarmManager::class.java).cancel(toque(contexto))

        /** Fora da economia de bateria: sem isso o Android adormece o aplicativo fechado e o aviso atrasa. */
        fun livre(contexto: Context) = contexto.getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(contexto.packageName)

        /** A pergunta é do próprio Android. */
        fun pedirLivre(contexto: Context) {
            runCatching { contexto.startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:" + contexto.packageName))) }
                .onFailure { runCatching { contexto.startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)) } }
        }
    }
}

object Aviso {
    private const val CANAL = "versoes"  // o primeiro canal, "atualizacoes", não aparecia por cima da tela
    private const val NUMERO = 1

    fun versaoNova(contexto: Context) {
        val nova = Atualizador.nova; val opcoes = Opcoes(contexto)
        if (nova == null || !opcoes.avisar || Atualizador.naTela > 0 || opcoes.avisada >= nova.numero) return
        if (mostrar(contexto, "Nova atualização do Callas OS", "Versão ${nova.nome}. " + nova.novidades, true)) opcoes.avisada = nova.numero
    }

    /** Falso quando a pessoa não deixou: assim a mesma versão ainda avisa depois que ela permitir. */
    fun mostrar(contexto: Context, titulo: String, frase: String, atualizar: Boolean, numero: Int = NUMERO): Boolean {
        val quadro = contexto.getSystemService(NotificationManager::class.java)
        quadro.createNotificationChannel(NotificationChannel(CANAL, "Atualizações do aplicativo", NotificationManager.IMPORTANCE_HIGH))
        quadro.deleteNotificationChannel("atualizacoes")
        if (!quadro.areNotificationsEnabled()) return false
        quadro.notify(numero, Notification.Builder(contexto, CANAL).setSmallIcon(R.drawable.sino).setColor(AZUL).setContentTitle(titulo).setContentText(frase)
            .setStyle(Notification.BigTextStyle().bigText(frase)).setAutoCancel(true).setContentIntent(abrir(contexto, atualizar)).build())
        return true
    }

    /** A aba da atualização por cima da primeira tela: voltar cai nela. */
    fun abrir(contexto: Context, atualizar: Boolean): PendingIntent {
        val telas = arrayOf(Intent(contexto, Principal::class.java).setFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)) +
            if (atualizar) arrayOf(Intent(contexto, Atualizacao::class.java)) else emptyArray()
        return PendingIntent.getActivities(contexto, if (atualizar) 1 else 2, telas, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
    }

    fun tirar(contexto: Context) = contexto.getSystemService(NotificationManager::class.java).run { cancel(NUMERO); cancel(FALTA) }

    /**
     * O Android fecha o aplicativo quando troca a versão, e às vezes segura o recado de que trocou. Por isso qualquer
     * despertar da versão nova confere o número: quem chegar primeiro avisa, uma vez só.
     */
    fun terminou(contexto: Context, trocou: Boolean = false) {
        val opcoes = Opcoes(contexto); val atual = Atualizador.versao(contexto); val antes = opcoes.vista
        if (antes == atual || antes == 0 && !trocou) return
        opcoes.vista = atual
        val levou = System.currentTimeMillis() - opcoes.entregou
        if (opcoes.entregou > 0 && levou > 2 * 60_000) opcoes.perguntar = true
        Andamento.tirar(contexto)
        opcoes.tempos = if (opcoes.entregou > 0 && levou in 0..600_000) "Baixou em ${tempo(opcoes.baixou)}, instalou em ${tempo(levou)}" else ""
        opcoes.entregou = 0
        val nome = contexto.packageManager.getPackageInfo(contexto.packageName, 0).versionName
        if (opcoes.avisar) mostrar(contexto, "Callas OS atualizado", "Versão $nome instalada. Toque para abrir." + opcoes.tempos.let { if (it.isEmpty()) "" else "\n$it." }, false, PRONTO)
    }

    private fun tempo(ms: Long) = (ms / 1000).coerceAtLeast(1).let { if (it < 60) "$it s" else "${it / 60} min ${it % 60} s" }

    /** A pessoa já está na versão nova: o aviso não serve mais. */
    fun abriu(contexto: Context) {
        val opcoes = Opcoes(contexto)
        if (opcoes.vista == 0) opcoes.vista = Atualizador.versao(contexto)
        contexto.getSystemService(NotificationManager::class.java).cancel(PRONTO)
    }

    const val FALTA = 3
    private const val PRONTO = 4
}

/**
 * Enquanto baixa e instala, com o andamento nas notificações. Sem isto, o Android adormece o aplicativo poucos segundos depois
 * de a pessoa sair dele, e a atualização para no meio.
 */
class Andamento : Service() {
    private val olhar: () -> Unit = { mudou() }

    override fun onBind(pedido: Intent?): IBinder? = null

    override fun onStartCommand(pedido: Intent?, marcas: Int, vez: Int): Int {
        getSystemService(NotificationManager::class.java).createNotificationChannel(NotificationChannel(CANAL, "Andamento da atualização", NotificationManager.IMPORTANCE_LOW))
        val preso = runCatching {
            if (Build.VERSION.SDK_INT >= 29) startForeground(NUMERO, quadro(), ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC) else startForeground(NUMERO, quadro())
        }.isSuccess
        ultima = vez
        if (preso) { Atualizador.ouvintes += olhar; mudou() } else stopSelf(vez)
        return START_NOT_STICKY
    }

    override fun onTimeout(vez: Int, tipo: Int) = stopSelf()

    override fun onDestroy() { Atualizador.ouvintes -= olhar; super.onDestroy() }

    private var ultima = 0  // parar com um pedido de início a caminho derruba o aplicativo: só o último pedido para
    private fun quadro(): Notification = desenho(this, true)

    private var antes = ""
    private fun mudou() {
        val etapa = Atualizador.etapa
        if (etapa == Etapa.BAIXANDO || etapa == Etapa.INSTALANDO && !Atualizador.entregue) {
            // De dez em dez por cento: o Android descarta avisos que mudam depressa demais.
            val agora = "$etapa${Atualizador.parte / 10}"
            if (agora != antes) { antes = agora; getSystemService(NotificationManager::class.java).notify(NUMERO, quadro()) }
            return
        }
        if (etapa == Etapa.PARADO && Atualizador.erro.isNotEmpty() && Atualizador.naTela == 0) Aviso.mostrar(this, "A atualização não terminou", Atualizador.erro, true)
        stopForeground(STOP_FOREGROUND_REMOVE); stopSelf(ultima)
    }

    companion object {
        private const val CANAL = "andamento"
        private const val NUMERO = 2
        private const val ENTREGUE = 5
        private fun desenho(contexto: Context, preso: Boolean): Notification {
            val baixando = Atualizador.etapa == Etapa.BAIXANDO
            return Notification.Builder(contexto, CANAL).setSmallIcon(R.drawable.sino).setColor(AZUL).setOnlyAlertOnce(true).setOngoing(preso)
                .setContentTitle(if (baixando) "Baixando o Callas OS ${Atualizador.nova?.nome ?: ""}" else "Instalando o Callas OS ${Atualizador.nova?.nome ?: ""}")
                .setContentText(if (baixando) "${Atualizador.parte}%" else "O Android está conferindo e instalando.")
                .setProgress(100, Atualizador.parte, !baixando).setContentIntent(Aviso.abrir(contexto, true)).apply { if (!preso) setTimeoutAfter(5 * 60_000L) }.build()
        }

        /** Com o arquivo já entregue ao Android, fica um aviso comum, que some sozinho mesmo se ninguém responder. */
        fun entregue(contexto: Context) {
            contexto.getSystemService(NotificationManager::class.java).notify(ENTREGUE, desenho(contexto, false))
        }
        fun tirar(contexto: Context) = contexto.getSystemService(NotificationManager::class.java).cancel(ENTREGUE)

        /** Se o Android não deixar, a atualização segue como antes, com o aplicativo aberto. */
        fun comecar(contexto: Context) { runCatching { contexto.startForegroundService(Intent(contexto, Andamento::class.java)) } }
    }
}

/** O Android fecha o aplicativo quando troca a versão. Um toque no aviso abre a nova. */
class Trocado : BroadcastReceiver() {
    override fun onReceive(contexto: Context, recado: Intent) {
        if (recado.action == Intent.ACTION_MY_PACKAGE_REPLACED) Aviso.terminou(contexto, true)
    }
}
