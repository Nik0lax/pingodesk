<p align="center">
  <img src="docs/icone.png" width="96" alt="Ícone do Pingo Desk">
</p>

<h1 align="center">Pingo Desk</h1>

<p align="center">
  Um Dock na base e uma barra de tarefas minimalista no topo do Windows.
</p>

<p align="center">
  <a href="../../releases/latest"><b>Baixar o instalador</b></a> ·
  <a href="#consumo-de-ram">Consumo de RAM</a> ·
  <a href="#instalação">Instalação</a> ·
  <a href="#como-usar">Como usar</a> ·
  <a href="#desenvolvimento">Desenvolvimento</a>
</p>

![Pingo Desk 1.4 em execução, com a barra superior, o Dock e o guia de boas-vindas](docs/print-desktop-14.png)

O **Pingo Desk 1.5** substitui visualmente a barra de tarefas do Windows enquanto está em execução. O Dock reúne os aplicativos fixados e abertos na base da tela. A barra superior concentra a data, a hora e os controles do sistema.

## Novidades da versão 1.5.0

- **Pingo Dock agora é Pingo Desk**, com logo nova no instalador, no ícone e no Gerenciador de Tarefas.
- **Atualização sem perder nada:** configurações, agenda, notas, backups e "Iniciar com o Windows" do Pingo Dock são trazidos automaticamente.
- **Identidade própria no Windows:** nome, descrição e versão nos detalhes do arquivo, inclusive no auxiliar da barra de tarefas.
- **Menos memória** depois de usar a animação das janelas, o menu da área de trabalho e as Configurações.

## Novidades da versão 1.4.14

- **Agenda de compromissos.** Marque compromissos no calendário da barra superior, com horário ou dia todo, e repetição diária, em dias úteis, semanal ou mensal. Clique num compromisso para editar ou use ✎ e ×.
- **Pílula e aviso.** Perto do horário, a pílula ao lado do relógio mostra quanto falta (ponto amarelo nos últimos 5 minutos, vermelho na hora). Na hora, um aviso no vidro do calendário desce da barra com **Concluir** e **Adiar 10 min**. Clicar na pílula abre o dia do compromisso.
- **Perfis rápidos.** Em **Configurações → Aparência**, escolha Equilibrado, Foco ou Leve com um clique, com **Desfazer**.
- **Backup.** Em **Configurações → Geral**, exporte e importe as configurações, a agenda e as notas, ou restaure os padrões. Antes de importar ou restaurar, uma cópia fica na pasta `backups`.
- **Busca com ações.** A busca do Iniciar também encontra ações: Configurações, Papel de parede, Novo compromisso, Notas, Documentos, Downloads e mais. Esc limpa a busca antes de fechar.
- **Barra mais legível.** O vidro escuro ficou mais denso e o texto ganhou sombra para ler melhor sobre papéis de parede claros. Rodapé do Iniciar mais limpo.
- **Estabilidade.** Erros passam a ser registrados no log (com `crash.log` para falhas nativas), e os atalhos de teclado e mouse nunca ficam presos por um erro. O ChatGPT não confunde mais uma aba do Brave com o próprio app.

## Novidades da versão 1.4.13

- **Central de Controle.** O ícone de ajustes na barra superior reúne Wi-Fi, Bluetooth, Não incomodar, Luz noturna, brilho, volume, teclado e plano de energia num só painel. A **Luz noturna** liga e desliga com um clique, sem abrir as Configurações do Windows.
- **Menu Bluetooth.** Veja os aparelhos pareados, conecte, desconecte e ligue ou desligue o Bluetooth sem sair do Pingo.
- **Menu da área de trabalho.** O clique direito no desktop abre o menu do Pingo, com Nova pasta, Novo, Organizar e exibir (tamanho dos ícones, alinhar à grade, mostrar ícones), Atualizar, Colar, Abrir no Terminal e no VS Code, e o papel de parede. **Mais opções** abre o menu do Windows, e **Shift + clique direito** vai direto para ele.
- **Animação das janelas.** Ao abrir, minimizar, restaurar ou fechar pelo Dock, a janela sai do ícone e volta para ele com o efeito gênio. Desative em **Configurações → Dock → Animação das janelas**.
- **Painéis no mesmo vidro.** Calendário, notas, bandeja e Iniciar usam o visual da Central de Controle e acompanham o estilo da barra desde a abertura.
- **Correções.** O menu da área de trabalho mostra a marca só nas opções ativas e não pisca mais ao abrir, trocar de submenu ou fechar. **Atualizar** não recria mais o Dock. O calendário não troca de fundo depois de aberto.

<p align="center">
  <img src="docs/print-central-de-controle-1413.png" width="300" alt="Central de Controle com Wi-Fi, Bluetooth, Luz noturna, brilho, volume, teclado e energia">
  <img src="docs/print-menu-area-de-trabalho-1413.png" width="430" alt="Menu do clique direito na área de trabalho com o submenu Organizar e exibir">
</p>

<p align="center">
  <img src="docs/print-animacao-janelas-1413.png" width="430" alt="Janela de Configurações sendo minimizada para o Dock com o efeito gênio">
  <img src="docs/print-calendario-1413.png" width="260" alt="Calendário da barra superior no vidro da Central de Controle">
</p>

## Novidades da versão 1.4.12

- **Papéis de parede em 4K e 5K.** A galeria inclui nove imagens e permite ajustar zoom, posição e cor de fundo com prévia.
- **Barra superior igual ao Dock.** O novo estilo acompanha o tema e o desfoque do Dock. Os estilos independentes continuam disponíveis.
- **Configurações e menu.** O seletor de estilos cabe na janela sem rolagem horizontal. O clique direito na barra abre as ações do sistema e do Pingo.
- **Menos memória depois do uso.** A galeria usa miniaturas leves. O Iniciar descarta a lista visual ao fechar, e Volume e Notas liberam os painéis quando possível, preservando o trabalho do usuário.

## Novidades da versão 1.4.11

- **Papel de parede.** Em Configurações → Papel de parede, escolha um dos três fundos 4K do Pingo ou importe uma imagem.
- **Enquadramento com prévia.** Escolha Ajustar, Preencher, Centralizar ou Esticar. A prévia indica quando a imagem será cortada ou distorcida.
- **Reaplicação ao iniciar.** O Pingo salva a imagem e o enquadramento escolhidos e os reaplica ao abrir, quando as políticas do Windows permitem.

## Novidades da versão 1.4.10

- **Menu de Wi-Fi do Pingo no Windows 10.** O clique no ícone de rede abre o painel próprio, com as redes próximas, a rede conectada, o botão de ligar e desligar o Wi-Fi e a opção de esquecer redes. Antes ele só aparecia no Windows 11; no Windows 10 o clique abria o painel nativo.
- **Sem custo em repouso.** O painel nasce no primeiro clique e devolve a memória ao fechar. Enquanto está aberto, a rede conectada é atualizada a cada 8 segundos.

## Novidades da versão 1.4.9

- **Menos RAM depois de usar.** Ao fechar o Iniciar, o calendário, as notas, o Wi-Fi, o volume ou a bandeja, o Pingo devolve ao Windows a memória que só aquele painel usou. Antes, abrir o Iniciar uma vez deixava o Dock em ~23 MB até reiniciar; agora ele volta ao repouso em poucos segundos. Veja a [medição](#medição-da-149).
- **Busca do Iniciar mais leve.** A lista é filtrada 180 ms depois da última tecla, em vez de ser refeita a cada caractere.
- **Barra superior econômica.** O sinal de Wi-Fi é consultado a cada 30 segundos (a bateria continua a cada 8), e as consultas de rede não se acumulam mais.
- **Ícones de pastas e documentos no tamanho final**, sem extrair em 256 px para reduzir depois.

## Novidades da versão 1.4.8

- **Calendário na barra superior.** Clique na data e hora para abrir um calendário no estilo do macOS, com navegação entre meses e o dia de hoje em destaque.
- **Notas rápidas.** Um novo ícone na barra superior abre um bloco com pendências do dia e anotações livres, salvas automaticamente.
- **Configurações em janela.** As opções do Dock, da aparência, dos monitores e gerais ficam numa janela própria, no estilo dos Ajustes do macOS.
- **Visual macOS nos menus.** Wi-Fi e Iniciar foram redesenhados com o mesmo estilo; no Vidro fosco, os popups acompanham a tonalidade da barra e do Dock.
- **Ícones mais nítidos.** O Dock usa a resolução original dos ícones e busca a versão em alta resolução nos atalhos do Menu Iniciar. Na barra branca, os ícones ficam sem a sombra que os borrava.
- **Windows 11.** Popups e Dock sem a faixa retangular do desfoque atrás dos cantos arredondados.

## Novidades da versão 1.4.7

- **Bateria dos periféricos Bluetooth na barra superior.** Fone, mouse, teclado e controle de jogos aparecem com ícone e porcentagem quando o Windows informa a carga.
- **Executar como administrador.** Clique com o botão direito em um executável ou atalho compatível no Iniciar para abrir a confirmação do Windows.
- **Janelas maximizadas.** O Pingo ajusta janelas que avançam sobre a área reservada para a barra superior.
- **Menu da barra superior.** No Windows 11, o clique direito abre o menu do Pingo com o Gerenciador de Tarefas e as configurações da barra. No Windows 10, esse menu fica disponível quando o menu nativo falha.

## Novidades da versão 1.4.6

- **Bandeja própria com os menus originais dos apps.** O Pingo recebe os registros de ícones, separa **Sistema** e **Aplicativos** e encaminha o clique ao aplicativo dono do ícone. A lista se atualiza enquanto o painel está aberto e tenta se recuperar após reinício do Explorer ou retorno da suspensão.
- **Navegação por teclado.** Use **Ctrl+Alt+K**, percorra os ícones com **←/→** e abra o menu do ícone com **Shift+F10**.
- **Preferências por monitor.** Escolha onde o Dock aparece e em qual tela fica a barra superior. As preferências voltam quando a tela escolhida é reconectada.
- **Bordas do Dock.** O desfoque acompanha o contorno arredondado nos temas claro, escuro e automático.

## Novidades da versão 1.4.3

- **Menos RAM no auxiliar da barra.** A restauração da barra nativa agora usa um executável Win32 sem carregar Python. Veja a [medição de RAM](#consumo-de-ram).
- **Janelas organizadas pelo Dock.** Clique com o botão direito na miniatura para encaixar à esquerda ou à direita, ou mover a janela para outro monitor conectado. A miniatura indica o monitor e destaca a janela ativa.
- **Menu de clique direito mais curto.** Volte à janela, abra outra ou fixe um app aberto diretamente. Opções do atalho, configurações e ajuda ficam em submenus.
- **Ícones mais nítidos.** O Dock usa imagens em alta resolução dos próprios apps da Microsoft Store e dá preferência às versões com fundo transparente.
- **Iniciar com busca e teclado.** A busca prioriza nomes exatos e prefixos, ignora acentos e mantém o foco no campo enquanto você navega com **↑/↓**.

## Consumo de RAM

**A compilação 1.4.5 com a nova bandeja usou 8,03 MiB de RAM privada residente em repouso neste teste.** A comparação abaixo inclui o Dock e o auxiliar de restauração da barra.

| Cenário | RAM residente 1.4.3 | RAM residente 1.4.5 | Memória comprometida 1.4.3 | Memória comprometida 1.4.5 |
|---|---:|---:|---:|---:|
| Repouso | 9,67 MiB | **8,03 MiB** | 34,36 MiB | 34,40 MiB |
| Bandeja aberta | 12,79 MiB | **11,04 MiB** | 34,56 MiB | 34,51 MiB |
| Iniciar aberto | 23,24 MiB | **22,93 MiB** | 41,71 MiB | 41,54 MiB |
| Miniaturas abertas | 23,85 MiB | 24,02 MiB | 42,17 MiB | 42,22 MiB |

Medições no Windows 10 Home, build 19045, com Explorer ativo e o mesmo perfil do Dock. Em cada pacote, esperei 15 segundos após iniciar e medi os quatro cenários em sequência. Os valores são medianas de seis amostras por cenário. A memória do Explorer fica fora da tabela, inclusive a usada pela bandeja nativa na 1.4.3.

### Medição da 1.4.9

O pacote 1.4.9 mediu **9,73 MiB de WS privado em repouso** no Dock e **0,42 MiB** no auxiliar da barra. O ganho desta versão aparece na última linha da tabela: sem os cortes, fechar o Iniciar não devolvia a memória que ele tinha alocado.

| Cenário | 1.4.9 | 1.4.9 antes dos cortes |
|---|---:|---:|
| Repouso | 9,73 MiB | 8,92 MiB |
| Iniciar aberto | 24,22 MiB | 24,30 MiB |
| Depois de fechar o Iniciar | **9,49 MiB** | 23,45 MiB |

A diferença no repouso está dentro da variação entre execuções; o que muda de patamar é o depois de fechar. O desfoque responde por cerca de 1,6 MiB: com ele desligado, o repouso fica em 7,74 MiB. Os números vêm do `docs/medir-ram.ps1` (WS privado do contador de desempenho), no Windows 10 build 19045, com o mesmo perfil de 14 apps e ícone de 44 px. Não são diretamente comparáveis à tabela 1.4.3 × 1.4.5 acima, que usou a RAM física privada residente.

### Comparação anterior com a 1.4.2

**A versão 1.4.3 usou 9,84 MiB de RAM física privada em repouso, ante 28,57 MiB na 1.4.2.** A redução foi de **18,73 MiB (65,6%)** neste teste.

| Métrica | 1.4.2 | 1.4.3 |
|---|---:|---:|
| RAM física privada do Dock e do auxiliar | 28,57 MiB | **9,84 MiB** |
| Memória privada comprometida do Dock e do auxiliar | 61,32 MiB | **34,59 MiB** |
| RAM física privada só do auxiliar de restauração | 21,19 MiB | **0,53 MiB** |

Os números são medianas de 10 amostras coletadas a intervalos de aproximadamente um segundo, após 15 segundos de inicialização. Usei os executáveis extraídos dos dois instaladores, no mesmo Windows 10 Home (build 19045), com o mesmo perfil do Dock e o Explorer ativo. O resultado mede os processos do Pingo Desk. A economia varia com a máquina e o uso.

## O que mudou na versão 1.4

### Aplicativos e janelas no Dock

Aplicativos abertos aparecem automaticamente. Se o app estiver fixado, as janelas ficam agrupadas no próprio ícone. Passe o mouse sobre o ícone para ver as miniaturas e sobre uma miniatura para ampliá-la. **Só o clique traz a janela para frente.**

O **Iniciar** fica no começo do Dock. No fim, ficam **Explorador de Arquivos**, **Acessibilidade** e **Lixeira**. Esses ícones e os separadores que delimitam os grupos são fixos. O menu de Acessibilidade oferece Narrador, Lupa, Teclado Virtual e acesso às configurações do Windows.

Quando um instalador informa o progresso, o Dock mostra uma barra abaixo do ícone e a porcentagem ao passar o mouse.

![Miniaturas de duas janelas do Bloco de Notas e prévia ampliada de uma delas no Pingo Desk](docs/print-janelas-14.png)

### Menu Iniciar

Abra pelo primeiro ícone do Dock ou pressione a **tecla Windows sozinha**. Os aplicativos aparecem em ordem alfabética, com seus ícones e pastas expansíveis. A busca também encontra itens dentro das pastas.

No rodapé aparecem a conta do usuário e os atalhos para **Configurações**, **Energia** e **Menu do Windows**. Atalhos como **Win+D** e **Win+E** continuam funcionando.

<p align="center">
  <img src="docs/print-iniciar-14.png" width="410" alt="Iniciar do Pingo Desk com busca, lista alfabética, pastas e atalhos no rodapé">
</p>

### Barra superior

- **À esquerda**, bateria com porcentagem, Wi‑Fi, volume e Bluetooth. Clique no Wi‑Fi para ver as conexões disponíveis, no volume para ajustar o som por um controle vertical e no Bluetooth para abrir suas configurações.
- **No centro**, dia da semana, data e hora.
- **À direita**, a seta abre o painel de aplicativos em segundo plano do Pingo Desk. O botão ao lado mostra a área de trabalho e um segundo clique restaura as janelas.

A barra tem quatro estilos, **Transparente**, **Preto**, **Branco** e **Vidro fosco**. O controle de volume e a bandeja acompanham o estilo escolhido. O clique direito na barra superior abre o menu de contexto nativo do Windows.

<p align="center">
  <img src="docs/print-volume-14.png" width="227" alt="Controle vertical de volume ancorado abaixo do ícone na barra superior branca">
</p>

## Instalação

1. Baixe o arquivo `PingoDesk-Setup-<versão>.exe` em [Releases](../../releases/latest).
2. Execute o instalador e siga o assistente. A instalação é por usuário e oferece a opção de iniciar o Pingo Desk junto com o Windows.
3. Abra o Pingo Desk. Na primeira execução, o guia de boas-vindas explica como fixar aplicativos, trocar de janela e usar a barra superior.

O instalador é para Windows de 64 bits. Os recursos da 1.4 foram verificados no Windows 10. A integração com os painéis nativos, como a área de notificação, depende da versão do Windows.

Para voltar à barra de tarefas do Windows, clique com o botão direito no Dock e escolha **Sair do Dock**. Para desinstalar, abra **Configurações → Aplicativos → Pingo Desk**.

> Se você já usava o **MacDock**, pode instalar o Pingo Desk por cima. O instalador migra as preferências e remove a instalação antiga.

<details>
<summary>Instalação silenciosa</summary>

```powershell
PingoDesk-Setup-1.4.14.exe /VERYSILENT /MERGETASKS="startup"
```

Use `/MERGETASKS="!startup"` para desativar a inicialização com o Windows.

</details>

## Como usar

| Ação | Como fazer |
|---|---|
| Fixar um aplicativo, pasta ou arquivo | Arraste do Explorador para o Dock ou use **Adicionar aplicativo…** no menu do Dock. |
| Fixar um aplicativo que já está aberto | Clique com o botão direito no ícone temporário e escolha **Fixar no Dock**. |
| Abrir um arquivo em um aplicativo | Solte o arquivo em cima do ícone do app correspondente. |
| Reordenar itens ou adicionar um separador | Arraste os itens para os lados ou use **Adicionar separador** no menu do Dock. |
| Remover um item fixado por você | Arraste-o para cima e solte ou abra **Opções do atalho → Remover do Dock**. |
| Fechar uma janela ou listar as janelas de um app | Clique com o botão direito no ícone do aplicativo. Para fechar uma janela específica, use o **×** na miniatura. |
| Encaixar ou mover uma janela | Clique com o botão direito na miniatura e escolha o lado ou o monitor. |
| Usar a Lixeira | Arraste o arquivo até ela. Clique com o botão direito para esvaziá-la. |
| Mostrar ou ocultar o Dock | Pressione **Ctrl+Alt+D**. |
| Navegar pelo Dock com o teclado | Pressione **Ctrl+Alt+K**, percorra os ícones com **←/→**, abra com **Enter** ou use **Shift+F10** para o menu do ícone. **Esc** encerra a navegação. |
| Escolher os monitores do Dock | Abra **Configurações do Dock → Monitores → Dock** e marque as telas desejadas. |
| Mover a barra superior | Abra **Configurações do Dock → Monitores → Barra superior** e escolha uma tela. Se ela for desconectada, a barra usa a tela principal até a reconexão. |
| Ajustar o visual | Em **Configurações do Dock**, use **Aparência**, **Tamanho dos ícones** ou **Aparência da barra superior**. |
| Rever o guia | Abra **Ajuda e atualizações → Como usar o Pingo Desk** no menu do Dock. |
| Buscar e abrir um app pelo teclado | Pressione **Windows**, digite, escolha com **↑/↓** e abra com **Enter**. **Esc** fecha o menu. |
| Abrir a Central de Controle | Clique no ícone de ajustes na barra superior. Os blocos de Wi-Fi e Bluetooth abrem os menus de cada um. |
| Usar o menu da área de trabalho | Clique com o botão direito num espaço vazio do desktop. Para o menu do Windows, use **Mais opções** ou **Shift + clique direito**. |
| Desativar a animação das janelas | Abra **Configurações do Dock → Dock** e desligue **Animação das janelas**. |

<p align="center">
  <img src="docs/print-boas-vindas-14.png" width="490" alt="Primeiro passo do guia de boas-vindas do Pingo Desk">
</p>

O Dock amplia os ícones ao passar o mouse. Com uma janela maximizada, ele pode se recolher e reaparecer quando o cursor chega à borda inferior. O menu do Dock também permite ajustar a ampliação, o desfoque e a ocultação automática.

## Configuração e suporte

O Pingo Desk guarda as preferências em `%APPDATA%\PingoDesk\config.json`. O arquivo contém o atalho (`hotkey`), os itens fixados (`apps`) e o estilo da barra superior (`top_bar_style`).

Ao relatar um problema em [Issues](../../issues), informe a versão do Pingo Desk e do Windows, descreva os passos para reproduzir e, se for relevante, anexe o `dock.log` dessa mesma pasta após revisar seu conteúdo.

## Desenvolvimento

O projeto usa **Python**, **PySide6** e APIs do Windows. A fonte padrão é **Poppins**, distribuída com o instalador e sua licença OFL.

| Ação | Comando ou arquivo |
|---|---|
| Criar o ambiente e iniciar o Dock a partir do código | `iniciar_dock.bat` |
| Rodar a prévia do desktop com recarga automática | `.venv\Scripts\python.exe dev.py` |
| Gerar o instalador com PyInstaller, Inno Setup 6 e Zig no PATH | `.venv\Scripts\python.exe installer\build.py` |
| Executar o autoteste do pacote | `build\dist\PingoDesk\PingoDesk.exe --selftest` |
| Capturar as telas do README | `.venv\Scripts\python.exe docs\gerar_prints.py` |

Os prints foram capturados com o aplicativo em execução, usando um perfil temporário com dados de demonstração.

### Protótipo de shell e teste de memória

`\.venv\Scripts\python.exe dock.py --shell-prototype` inicia o protótipo em uma sessão de laboratório sem o shell do Explorer. Ele usa um perfil próprio em `%LOCALAPPDATA%\PingoDeskShellLab`. A opção adicional `--preview` permite conferir a interface no desktop atual e não substitui o shell.

O teste de substituição deve ser feito em uma sessão isolada e numa edição compatível, com o Explorer como shell para o primeiro cenário e o Pingo para os seguintes. A integração de notificações do Windows sem o Explorer e a reserva de espaço para janelas maximizadas ainda precisam de validação nesse modo. [Edições compatíveis com o Shell Launcher](https://learn.microsoft.com/en-us/windows/configuration/shell-launcher/)

Execute `.\docs\medir-shell.ps1 -Cenario Windows`, depois `-Cenario PingoComExplorer` e `-Cenario PingoShell` nos estados correspondentes. Se o Explorador de Arquivos puder ser aberto sem assumir o shell, repita com `-Cenario PingoShellComArquivos`. O medidor valida a sessão e retorna a mediana da RAM disponível, memória comprometida e memória residente privada dos processos. Mantenha os mesmos aplicativos, papel de parede e tempo de espera em cada rodada.

### Medição de RAM por cenário

`.\docs\medir-ram.ps1 -Cenario Repouso -Aquecer 300` mede o Dock e o auxiliar da barra e mostra a mediana, a faixa e o pico do WS privado, o commit e os contadores de handles, GDI e USER. A coluna **cresc.** compara a mediana da primeira metade das amostras com a da segunda, o que revela crescimento sem precisar de horas de observação.

Rode os cenários `Repouso`, `Iniciar`, `Bandeja`, `Miniaturas` e `Fechado` com o mesmo perfil. Guarde as amostras com `-Csv` e compare duas versões com `-CompararCom`:

```powershell
.\docs\medir-ram.ps1 -Cenario Repouso -Aquecer 300 -Csv .\docs\ram-1.4.9-repouso.csv
.\docs\medir-ram.ps1 -Cenario Repouso -Aquecer 300 -CompararCom .\docs\ram-1.4.8-repouso.csv
```

No repouso, espere os cinco minutos de `-Aquecer`. O Pingo devolve o working set logo após iniciar, então uma medição imediata mostra o piso, não o regime de uso.

## Licença

O Pingo Desk é gratuito para **uso não comercial**, sob a [PolyForm Noncommercial License 1.0.0](LICENSE). Cópias e versões modificadas devem preservar a licença e o aviso de autoria **Copyright (c) 2026 Gabriel Nicolas**. Para uso comercial, entre em contato com o autor.

As licenças de Poppins, Qt/PySide6 e Python estão listadas em [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

---

<p align="center">
  Feito por <a href="https://github.com/Nik0lax">Gabriel Nicolas</a> · parte da família <b>Pingo</b>
</p>
