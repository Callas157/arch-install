@file:Suppress("DEPRECATION")

package io.github.callas157.remoto

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.hardware.Camera
import android.os.Bundle
import android.view.Gravity
import android.view.SurfaceHolder
import android.view.SurfaceView
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.FrameLayout
import android.widget.Toast
import com.google.zxing.BinaryBitmap
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.ReaderException
import com.google.zxing.common.HybridBinarizer
import com.google.zxing.qrcode.QRCodeReader
import java.util.concurrent.Executors

/** Lê o código da Central com a câmera. Nada é gravado nem sai do celular. */
class Leitor : Activity(), SurfaceHolder.Callback, Camera.PreviewCallback {
    private lateinit var imagem: SurfaceView
    private var camera: Camera? = null
    private val conta = Executors.newSingleThreadExecutor()
    @Volatile private var achado = false

    override fun onCreate(antes: Bundle?) {
        super.onCreate(antes)
        val raiz = FrameLayout(this).apply { setBackgroundColor(Color.BLACK) }
        imagem = SurfaceView(this)
        raiz.addView(imagem, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT, Gravity.CENTER))
        raiz.addView(object : View(this) {
            private val tinta = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; color = AZUL; strokeWidth = dp(3).toFloat() }
            override fun onDraw(tela: Canvas) {
                val lado = minOf(width, height) * .68f; val x = (width - lado) / 2; val y = (height - lado) / 2
                tela.drawRoundRect(x, y, x + lado, y + lado, dp(18).toFloat(), dp(18).toFloat(), tinta)
            }
        }, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        val frase = texto("Aponte para o código na tela da Central", 16, CLARO, true).apply { gravity = Gravity.CENTER; setPadding(dp(20), dp(28), dp(20), dp(28)) }
        val moldura = FrameLayout(this).apply { addView(frase, FrameLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT, Gravity.TOP)) }
        raiz.addView(moldura, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        margens(moldura)
        setContentView(raiz)
        if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) imagem.holder.addCallback(this)
        else requestPermissions(arrayOf(Manifest.permission.CAMERA), 1)
    }

    override fun onRequestPermissionsResult(pedido: Int, nomes: Array<out String>, respostas: IntArray) {
        if (respostas.firstOrNull() == PackageManager.PERMISSION_GRANTED) {
            imagem.holder.addCallback(this)
            if (imagem.holder.surface?.isValid == true) surfaceCreated(imagem.holder)
        } else {
            Toast.makeText(this, "Sem a câmera, use Digitar o código.", Toast.LENGTH_LONG).show(); finish()
        }
    }

    override fun surfaceCreated(dono: SurfaceHolder) {
        if (camera != null) return
        try {
            camera = Camera.open().also { aberta ->
                val opcoes = aberta.parameters
                val tamanho = opcoes.supportedPreviewSizes.filter { it.width <= 1920 }.maxByOrNull { it.width * it.height }!!
                opcoes.setPreviewSize(tamanho.width, tamanho.height)
                if (Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE in opcoes.supportedFocusModes) opcoes.focusMode = Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE
                aberta.parameters = opcoes
                aberta.setDisplayOrientation(90)
                aberta.setPreviewDisplay(dono)
                // Preenche a tela sem esticar.
                val escala = maxOf(imagem.rootView.width / tamanho.height.toFloat(), imagem.rootView.height / tamanho.width.toFloat())
                imagem.layoutParams = FrameLayout.LayoutParams((tamanho.height * escala).toInt(), (tamanho.width * escala).toInt(), Gravity.CENTER)
                aberta.setPreviewCallbackWithBuffer(this)
                aberta.addCallbackBuffer(ByteArray(tamanho.width * tamanho.height * 3 / 2))
                aberta.startPreview()
            }
        } catch (_: Exception) {
            Toast.makeText(this, "A câmera não abriu. Use Digitar o código.", Toast.LENGTH_LONG).show(); finish()
        }
    }

    override fun onPreviewFrame(dados: ByteArray, dona: Camera) {
        val tamanho = dona.parameters.previewSize
        conta.execute {
            try {
                val fonte = PlanarYUVLuminanceSource(dados, tamanho.width, tamanho.height, 0, 0, tamanho.width, tamanho.height, false)
                val lido = QRCodeReader().decode(BinaryBitmap(HybridBinarizer(fonte))).text
                if (lido.startsWith("callasos://") && !achado) {
                    achado = true
                    runOnUiThread { setResult(RESULT_OK, Intent().putExtra("codigo", lido)); finish() }
                }
            } catch (_: ReaderException) {
            }
            runOnUiThread { camera?.addCallbackBuffer(dados) }
        }
    }

    override fun surfaceChanged(dono: SurfaceHolder, formato: Int, largura: Int, altura: Int) {}
    override fun surfaceDestroyed(dono: SurfaceHolder) { camera?.run { setPreviewCallbackWithBuffer(null); stopPreview(); release() }; camera = null }
    override fun onDestroy() { super.onDestroy(); conta.shutdown() }
}
