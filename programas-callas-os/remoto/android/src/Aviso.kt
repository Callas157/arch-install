package io.github.callas157.remoto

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

/** De tempos em tempos, com o aplicativo fechado, olha se saiu versão nova. Só avisa: não baixa nada. */
class Vigia : JobService() {
    override fun onStartJob(tarefa: JobParameters): Boolean {
        Atualizador.procurar(this) { Aviso.versaoNova(this); jobFinished(tarefa, false) }
        return true
    }
    override fun onStopJob(tarefa: JobParameters) = false

    companion object {
        private const val NUMERO = 1
        fun combinar(contexto: Context) {
            val agenda = contexto.getSystemService(JobScheduler::class.java)
            if (!Opcoes(contexto).avisar) { agenda.cancel(NUMERO); return }
            if (agenda.getPendingJob(NUMERO) != null) return
            agenda.schedule(JobInfo.Builder(NUMERO, ComponentName(contexto, Vigia::class.java)).setPeriodic(30 * 60_000L)
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setPersisted(true).build())
        }
    }
}

object Aviso {
    private const val CANAL = "atualizacoes"
    private const val NUMERO = 1

    fun versaoNova(contexto: Context) {
        val nova = Atualizador.nova; val opcoes = Opcoes(contexto)
        if (nova == null || !opcoes.avisar || Atualizador.naTela > 0 || opcoes.avisada >= nova.numero) return
        if (mostrar(contexto, "Nova atualização do Callas OS", "Versão ${nova.nome}. " + nova.novidades, true)) opcoes.avisada = nova.numero
    }

    /** Falso quando a pessoa não deixou: assim a mesma versão ainda avisa depois que ela permitir. */
    fun mostrar(contexto: Context, titulo: String, frase: String, atualizar: Boolean): Boolean {
        val quadro = contexto.getSystemService(NotificationManager::class.java)
        quadro.createNotificationChannel(NotificationChannel(CANAL, "Atualizações do aplicativo", NotificationManager.IMPORTANCE_DEFAULT))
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
