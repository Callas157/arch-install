# Callas OS no celular

- `callas-remoto.py`: a parte do computador. A Central a usa em Monitores e janelas, Celular. Serviço do usuário
  (`callas-remoto.service`), só depois que a pessoa ativa. Baixa a biblioteca iroh 2.0.0 do PyPI, conferida por SHA-256.
- `callas-os.apk`: o aplicativo Android pronto. A Central oferece este arquivo pelo endereço da `main`.
- `android/`: o código dele. `construir.sh` monta sem Gradle.

## Versão nova do aplicativo
1. Mudar `versionCode` e `versionName` em `android/AndroidManifest.xml` e `APP_VERSION` em `callas-remoto.py` (iguais; há teste).
2. Montar com a **mesma chave de assinatura**. Ela é particular, fica fora do repositório, e sem ela o Android só aceita
   desinstalar e instalar de novo.
3. Escrever em `android/novidades.txt` uma frase simples: ela aparece na pergunta do aplicativo.
4. `construir.sh` também escreve `versao.json` (número, novidades e SHA-256). Publicar os dois arquivos **no mesmo commit** (há teste).
5. A partir da 1.3, o aplicativo lê essa ficha ao abrir e a cada minuto (`Despertador`; 3 minutos nos dados móveis; tarefa de
   15 minutos como garantia). Antes pergunta a última entrega em `info/refs` e lê a ficha e o APK por ela: a `main` atrasa. Mostra um
   botão no canto e uma notificação por versão, nunca um aviso no meio da tela. O toque neles só abre a aba Atualização: **nada
   baixa sozinho**. Um toque em Atualizar, lá, baixa com a barra e já instala, sem segundo botão (pedido do usuário).
   O serviço `Andamento` segura o aplicativo acordado enquanto baixa e instala, mostra o andamento e avisa quando falta a
   confirmação do Android. `Aviso.terminou` avisa que acabou, seja qual for o primeiro despertar da versão nova.
   **Nada espera o Android para sempre** (na 2.0 a tela ficou presa no celular do usuário, sem resposta do sistema): entregue o
   arquivo, o serviço termina; em 45 segundos o botão volta, em 5 minutos a espera acaba, e a tentativa seguinte pede a janela do
   Android (`perguntar`), que fica valendo naquele celular. A resposta de uma sessão antiga é ignorada pelo número.
   `callas-os-64.apk` é o mesmo aplicativo só para celulares de 64 bits (campo `arm64` da ficha): quase metade do tamanho.
6. `README.md` é a página de download que o aplicativo abre: não mudar de lugar.

## Vários computadores
O aplicativo guarda até 3 (preferências `computadores`; a antiga `computador` é migrada na primeira abertura, com a mesma
chave). Cada um tem a própria chave de celular: remover um não mexe nos outros. Ler o código de um já salvo só atualiza os
dados dele. Na primeira tela todos ficam conectados; com a tela de um aberta, só ele. O protocolo não mudou. O `ola` de um
computador com Windows precisa mandar `sistema: "windows"` para o quadro dizer Windows; sem o campo, o aplicativo diz Linux.

## Instalar pelo cabo USB
`--instalar-pelo-cabo` baixa o APK da `main` e instala com o `adb` do sistema. Sem ele, baixa o do Google na pasta da pessoa,
conferido pelo SHA-1 que o próprio Google publica, sem senha. O acesso ao USB vem das regras do systemd (`ID_DEBUG_APPLIANCE`).
Fecha no fim só o servidor do adb que ele abriu.

## Conversa entre os dois
Ponto a ponto por QUIC (iroh), criptografado de ponta a ponta. Quando a rede não deixa ligar os dois direto, passa pelos
retransmissores públicos da n0, que não leem o conteúdo e têm limite de velocidade. Não abre porta no roteador.
Pareamento por código de uso único, 10 minutos. Mensagens: tamanho (4 bytes) e JSON. Imagem: um fluxo por exibição, com o
número dela (4 bytes) e, para cada quadro, tamanho, tipo (1 H.264, 2 JPEG) e se é inteiro.
Com o botão Rolar, o aplicativo leva o ponteiro para baixo do dedo e manda `dedo: true` no `mouse`: o Linux rola a janela que
está ali, mesmo sem clique antes. Sem ele, vale a janela em uso. O Windows ignora o campo: lá a roda já age sob o ponteiro.
Ao abrir, o aplicativo não trava esperando a procura: o botão vale na hora, pelo último estado conhecido (pedido do usuário), e a
conexão segue por trás. O `ola` leva `rele` e `enderecos` do computador, guardados para a conexão seguinte, e sai com os monitores
da última vez; se mudaram, vai um segundo. Configurações mostra quanto a última conexão demorou.
`&e=IP:porta` no código é só para testes sem internet.

Mouse e teclado passam pela interface `org_kde_kwin_fake_input` do KWin, liberada só para uma cópia própria do Python.
KWin 6.8 fecha a sessão quando alguém pede uma foto da tela sem placa de vídeo ativa: não tirar a checagem de `/dev/dri`.

A rolagem sai de uma roda de mouse virtual (`uinput`, classe `Wheel`): o Discord no Wayland ignora a do `fake_input`. O serviço
cria a regra `70-callas-remoto.rules` pelo `--root-remoto roda`, só no Callas OS; sem acesso ao `uinput`, vale o `fake_input`.
A regra é igual à da Steam: os programas da pessoa que está no computador podem criar aparelhos de entrada.

## Janelas
`janelas` devolve a lista na hora, lida por um script do KWin. Se o pedido traz `figuras`, seguem depois, uma a uma, os ícones
(`icone`, uma vez por programa em cada conexão) e as miniaturas (`miniatura`, JPEG de 360 px, pelo `CaptureWindow` do KWin).
As miniaturas mostram o que está aberto: não gravar em disco nem em registro. Sem placa de vídeo, só ícones. `puxar` traz a janela.

## Tela de login
O serviço sobe antes do login, como usuário comum. **Nada abre a sessão sem a senha do Linux**: nunca usar a entrada automática
do SDDM. O aplicativo pede a senha, `callas-extras.py --root-remoto senha` a recebe pela entrada padrão e entrega ao SDDM pelo
mesmo caminho da tela de login (`src/common/Messages.h`, conferido na 0.21.0). Quem confere é o SDDM. A senha não vai para
argumento, arquivo nem registro, e só é entregue depois de conferir que quem atende é o SDDM do sistema.

## Cartão no login e no bloqueio
O serviço escreve `/run/callas-remoto/estado.ini` a cada 5 segundos; a pasta vem de `callas-appearance.py` (tmpfiles.d). O mesmo
desenho está em `temas/sddm/Main.qml` e em `LOCK_HORIZON_QML` (há teste). Só o celular em uso aparece. Sem o arquivo, ou com
ele parado há 30 segundos, o cartão some. O bloqueio do KDE não deixa o QML usar a rede: por isso arquivo, lido com `Settings`.

## Ligar pela rede
O serviço confere a placa 20 segundos depois de iniciar e a cada 10 minutos (`keep_waking`) e refaz o que se perdeu, salvo se a
pessoa desligou a opção (`acordar` nas escolhas). `--ouvir-sinal` escuta a placa por um minuto e reconhece o sinal pelo formato.

## Licenças
iroh e iroh-ffi (MIT ou Apache 2.0), JNA (Apache 2.0 ou LGPL 2.1), Kotlin e kotlinx.coroutines (Apache 2.0), ZXing (Apache 2.0).
