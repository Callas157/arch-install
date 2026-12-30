package io.github.callas157.remoto

import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.net.ConnectivityManager
import android.net.Uri
import android.os.Build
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
    fun mostrar(contexto: Context, titulo: String, frase: String, atualizar: Boolean): Boolean {
        val quadro = contexto.getSystemService(NotificationManager::class.java)
        quadro.createNotificationChannel(NotificationChannel(CANAL, "Atualizações do aplicativo", NotificationManager.IMPORTANCE_HIGH))
        quadro.deleteNotificationChannel("atualizacoes")
        if (!quadro.areNotificationsEnabled()) return false
        // A aba da atualização por cima da primeira tela: voltar cai nela.
        val telas = arrayOf(Intent(contexto, Principal::class.java).setFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)) +
            if (atualizar) arrayOf(Intent(contexto, Atualizacao::class.java).putExtra(Atualizacao.BAIXAR, true)) else emptyArray()
        quadro.notify(NUMERO, Notification.Builder(contexto, CANAL).setSmallIcon(R.drawable.sino).setColor(AZUL).setContentTitle(titulo).setContentText(frase)
            .setStyle(Notification.BigTextStyle().bigText(frase)).setAutoCancel(true)
            .setContentIntent(PendingIntent.getActivities(contexto, NUMERO, telas, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)).build())
        return true
    }

    fun tirar(contexto: Context) = contexto.getSystemService(NotificationManager::class.java).cancel(NUMERO)
}

/** O Android fecha o aplicativo quando troca a versão. Um toque aqui abre a nova. */
class Trocado : BroadcastReceiver() {
    override fun onReceive(contexto: Context, recado: Intent) {
        if (recado.action != Intent.ACTION_MY_PACKAGE_REPLACED) return
        val nome = contexto.packageManager.getPackageInfo(contexto.packageName, 0).versionName
        if (Opcoes(contexto).avisar) Aviso.mostrar(contexto, "Callas OS atualizado", "Versão $nome instalada. Toque para abrir.", false)
    }
}
