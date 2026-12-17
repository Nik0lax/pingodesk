# Histórico de versões do Pingo Desk

As versões até a 1.4.14 foram publicadas com o nome **Pingo Dock**.

## Novidades da versão 1.6.6

- A barra superior se esconde durante a tela cheia da Conexão de Área de Trabalho Remota, inclusive quando o foco passa para a faixa da conexão ou para outro monitor. A barra também recupera a referência do monitor quando o Windows troca a tela após a reconexão.

## Novidades da versão 1.6.5

- O Pingo Desk ajusta janelas que abrem ou voltam para trás da barra superior, inclusive diálogos e janelas sem bordas. O ajuste também funciona em segundo plano e após sair da tela cheia.
- Durante o arraste, o Pingo aguarda a soltura do botão do mouse. Janelas redimensionáveis que ultrapassariam o limite inferior são ajustadas à área disponível.
- A correção se aplica ao monitor da barra. Jogos, vídeos e apresentações em tela cheia continuam usando a tela inteira.

## Novidades da versão 1.6.4

- **Wi-Fi:** o Windows salva a senha após a primeira conexão bem-sucedida pelo Pingo Desk. A opção **Conectar automaticamente** controla apenas a reconexão automática.

## Novidades da versão 1.6.3

- **Tela cheia sem a barra e o dock por cima.** O dock e a barra superior se escondem também em players, apresentações e jogos que abrem a tela cheia numa janela secundária, sem título ou "sempre por cima".
- **Fim da faixa da barra de tarefas nativa.** Com o Pingo Desk ativo, o espaço que o Windows reservava embaixo some em todos os monitores. Janelas maximizadas vão até o fim da tela e começam logo abaixo da barra superior. Ao fechar o Pingo, as áreas originais voltam.
- **Correção:** depois de sair de uma tela cheia, a barra superior às vezes parava de reservar seu espaço e as janelas maximizadas ficavam por baixo dela.
- **Correção:** o dock não fica mais preso na tela se um menu ou diálogo fechar com erro.

## Novidades da versão 1.6.2

- **Dock mais fluido.** A ampliação dos ícones reaproveita os cálculos de posição e a sombra do painel.
- **Central de Controle responsiva.** O painel usa um layout compacto em telas baixas e mantém o tamanho estável durante a abertura. As consultas ao Windows rodam depois da transição.
- **Menu do desktop no monitor certo.** O clique direito abre o menu no monitor em que foi feito, inclusive com escalas diferentes.
- **Barra superior sem fresta.** O fundo da barra cobre a área reservada pelo Windows até a borda dos aplicativos maximizados.

## Novidades da versão 1.6.1

- **Widgets na Central de Controle.**
  - **Desempenho:** uso do processador e da memória, atualizado enquanto o painel está aberto.
  - **Clima:** temperatura, condição e máxima/mínima do dia da cidade escolhida no próprio cartão (Open-Meteo, sem cadastro).
  - Cada cartão pode ser ocultado em **Personalizar Central de Controle…** (botão direito na barra), como os demais.
- **Central de Controle sem rolagem:** o painel cresce para mostrar tudo de uma vez.
- **Fundo sempre fosco.** Os painéis da barra reaplicam o desfoque ao terminar de abrir, ao mudar de tamanho e ao ganhar foco. A Central de Controle não fica mais transparente.
- **Correção:** "Personalizar Central de Controle…" não dá mais erro ao mostrar ou esconder cartões.
- **Testes automáticos** em `tests/` para agenda, calendário, Bluetooth, Wi-Fi, downloads e os novos widgets. Rode com `python -m unittest discover -s tests -t .`.

## Novidades da versão 1.6.0

- **Baixar vídeos** de Instagram, TikTok, Facebook, X, Threads e YouTube pelo novo ícone de download da barra superior, com fila e progresso. A pasta e a qualidade ficam em **Configurações → Downloads**.
- **Tudo embutido.** O ffmpeg vem no instalador e o componente de download se atualiza sozinho pela fonte oficial, com conferência SHA-256. Não é preciso instalar nada.
- **Bluetooth redesenhado.** Busca automática, botão **Parear** na linha, **Remover dispositivo** no botão direito, bateria com alerta e telas para Bluetooth desligado ou indisponível.
- **Wi-Fi redesenhado.** Rede atual em destaque com o sinal, conexão em um clique nas redes salvas e abertas, tela de senha, redes conhecidas e rede oculta em telas próprias.
- **Calendário.**
  - Concluir, editar e excluir na própria linha, com **Desfazer**.
  - Horários passados em cinza.
  - **Mostrar mais** abre a lista completa do dia.
  - Duplo clique num dia já começa um compromisso.
  - Repetição em lista clara.
- **Central de Controle.** O volume toca um som curto ao ser ajustado, e a Central fica antes do botão da área de trabalho.
- **Correções.**
  - Fim do "zoom" dos dias ao criar compromisso.
  - "Dia todo" funciona sem título.
  - Painéis de vidro já abrem foscos.
  - Bateria dos acessórios no padrão da bateria do computador.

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
