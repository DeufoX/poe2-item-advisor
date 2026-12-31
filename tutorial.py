"""Texto do tutorial (aba "Como instalar" e arquivo LEIA-ME que vai junto do .exe)."""

TEXT = r"""PoE2 ITEM ADVISOR — COMO USAR
==============================

1) ABRIR O PROGRAMA
-------------------
• Extraia o .zip numa pasta sua (ex.: Documentos\PoE2 Item Advisor) e abra "PoE2 Item Advisor.exe".
• O Windows pode avisar "O Windows protegeu o computador" (o programa não tem assinatura digital):
  clique em "Mais informações" → "Executar assim mesmo".
• O programa guarda as configurações nessa mesma pasta. Cada pessoa usa a sua cópia.

2) A BUILD QUE VOCÊ SEGUE (Mobalytics, Maxroll, poe.ninja…)
-----------------------------------------------------------
O programa lê os arquivos .build do planejador de builds do próprio jogo, nesta pasta:

    Documentos\My Games\Path of Exile 2\BuildPlanner

  (Com o OneDrive ligado, Documentos fica em ...\OneDrive\Documentos — o programa acha sozinho.
   Pode organizar em subpastas dentro de BuildPlanner. Se os arquivos estiverem em outro lugar,
   abra Ajustes e clique em "Escolher pasta das builds…".)

• Jeito fácil: copie o link do guia, abra Ajustes, clique em "Pegar build por link…" e em "Baixar e atualizar".
  Se o site não deixar baixar direto (é comum no Mobalytics, que às vezes só aceita navegador), o programa abre o guia:
  clique em "Download Build File" que ele pega o arquivo da pasta Downloads e atualiza sozinho. Funciona também com
  outros sites que baixam o arquivo .build. Para atualizar depois, clique de novo: o link já vem preenchido.
• À mão, no Mobalytics: abra o guia da build, vá na parte "Build Planner Export" e clique em "Download Build File".
  Salve (ou mova) o arquivo .build para a pasta acima. Se o guia tiver várias etapas (Ato 1, Ato 4, endgame…),
  baixe todas: o programa junta as etapas da mesma build.
• Maxroll e outros sites: se o planner tiver a opção de baixar o arquivo .build (para o planejador do jogo),
  salve na mesma pasta.
• poe.ninja: na página de um personagem tem o botão "Build Planner" para exportar o arquivo.
• Path of Building: aba "Import/Export Build" → "Export to in-game build planner".
• No programa: escolha a build e a etapa no canto de cima (Ajustes → "Recarregar arquivos" se acabou de salvar o arquivo).
• Nomes: o programa mostra o NOME DO ARQUIVO. Para deixar mais fácil de ler, renomeie os arquivos no formato
  "Etapa - Nome da build" (ex.: "Endgame - Shield Wall") e clique em "Recarregar arquivos". Arquivos da mesma build
  (mesmo link do guia) ficam juntos, mesmo com nomes diferentes.
• Defesa: marque em Comprar (ou em Ajustes) o tipo de defesa que a build usa — Armadura, Evasão, Escudo de energia, ou mais de um.
  Com Armadura + Evasão vêm peças só de armadura, só de evasão e as mistas das duas. O programa só recomenda e procura bases com o que você
  marcou; base mista com só um tipo marcado conta pela metade. A escolha fica guardada para cada build.

3) PATH OF BUILDING (PoE2) — para o programa conhecer o SEU personagem
----------------------------------------------------------------------
Com ele o programa sabe seus itens, gemas, árvore e resistências, e calcula quanto cada item muda o seu
dano e a sua vida (o mesmo cálculo do PoB).

  a. Instale o "Path of Building Community (PoE2)": no site
     github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2 → "Releases" → baixe o instalador (Setup) e instale.
  b. Abra o PoB e clique em "New" (build nova).
  c. Clique em "Import/Export Build" → "Authorize with Path of Exile". O navegador abre o site oficial da GGG:
     faça login com a SUA conta e autorize. (A senha fica só no site da GGG; este programa nunca vê sua senha.)
  d. Escolha o realm "PoE2", clique "Start", escolha a liga e o personagem.
  e. Clique "Passive Tree and Jewels" (confirme com Import) e depois "Items and Skills".
  f. Salve com Ctrl+S e dê um nome (ex.: o nome do personagem).
  g. No programa, tela Personagem: ele escolhe sozinho a build do PoB da mesma CLASSE da build que você
     segue (se houver dois personagens da mesma classe, ele pergunta qual é o seu).
  h. Escolha em "Você está no:" o ato em que você está (muda a penalidade de resistência).

Para atualizar depois de trocar de equipamento: botão "🔄 Atualizar" (o programa abre o PoB, importa e salva
sozinho — não mexa no mouse uns segundos). A busca em Comprar faz isso antes de buscar.

4) NO JOGO
----------
• Passe o mouse em cima do item e aperte o botão do mouse escolhido (padrão: botão lateral da frente).
  O programa copia o item (Ctrl+Alt+C, que traz os tiers) e mostra a janelinha:
  serve pra build? quanto vale? usar, vender no trade, base de craft, desencantar ou vender no NPC?
• Arma ou anel: o quadro "⇄" diz se ele substitui o que você usa em cada mão/dedo (com o personagem no PoB). Se a
  arma só perde por falta de acabamento, mostra também a conta com 20% de qualidade e a runa da arma que sai.
  Mod "while Surrounded" (cercado de inimigos), no item ou no seu: a conta usa a média entre boss sozinho e cercado,
  e mostra os dois. Runa com limite de 1 que já está em outra peça sua aparece como aviso.
  "VOCÊ JÁ USA" = o item está equipado (pelo último personagem salvo no PoB); o programa não manda vender.
• Craft: o botão "⚒ Avaliar craft" da janelinha simula as currencies que têm preço no poe.ninja (Transmutation,
  Augmentation, Regal, Alchemy, Exalted, Chaos, Annulment, Essences, Alloys do Verisium, ossos do Well of Souls, Omens
  e as Iron/Hide/Gold que põem Forgemark) e mostra o
  melhor caminho passo a passo, o custo, a chance de o item ganhar do seu e por quais mods torcer. Precisa do seu
  personagem do PoB. Copie o item de novo depois de cada currency: ele refaz o caminho com
  o que veio, ou diz "Pare aqui" quando sai mais barato começar outra base. Fica ligado até clicar em "Ver avaliação".
  As chances são estimadas (o jogo não publica o peso dos mods). Ficam de fora: Vaal, Divine, Fracturing Orb, Mirror,
  Hinekora's Lock, Recombinator, catalisadores, Bloodvials e Sanctification.
• Essência e Alloy põem um mod "crafted", e o jogo só aceita um por item: usou uma, não dá para usar a segunda.
• Já usou o osso? Copie o item antes de abrir o Well of Souls: ele lista quais mods escolher, do melhor para o pior, e
  diz se vale comprar o Omen of Abyssal Echoes (um reroll das opções).
• Cinto: precisa ter 2 ou mais espaços de charm; com 1 o programa não recomenda, e o scan nem traz.
• Joia: o programa testa a joia em cada espaço que você tem (árvore e itens), diz em qual colocar e o que muda.
  Precisa do personagem no PoB; joia nova encaixada só conta depois de atualizar o PoB.
• Craft de joia: o mesmo botão "⚒ Avaliar craft" vale para Ruby, Emerald, Sapphire, Diamond e as Time-Lost. Joia rara
  leva 2 prefixos e 2 sufixos. Entram na conta as Liquid Emotions do Delirium (tiram um mod e garantem outro; só uma
  por joia), o Preserved Cranium e o Omen of Putrefaction. Ele compara com a joia que faz menos falta entre as suas
  (ou com o espaço vazio) e diz qual cor rende mais na sua build. Orb Greater ou Perfect não ajuda: mod de joia tem um
  tier só. Nas Time-Lost o raio conta: cada mod é medido no raio que a joia tem ou pode ganhar.
• Item no chão: o jogo não copia; o programa lê a tela (confira os números).
• Expedição (Runeshape Combinations): com a lista aberta, deixe o mouse no título dela e aperte o mesmo botão.
  O programa lê as opções, coloca o preço e diz qual pegar.
• Monstro de essência: mouse em cima do monstro preso, com a janelinha dele aparecendo, e o mesmo botão. Diz quanto
  valem as essências e se compensa jogar Exalted ou Vaal Orb. As chances da Vaal Orb são estimativa da comunidade.
• Baú (strongbox): mouse em cima do baú e o mesmo botão. Lê os modificadores e diz se é melhor abrir assim ou jogar
  Transmutation, Augmentation, Alchemy, Regal ou Exalted. Jogou uma currency? Aperte o botão de novo.
• Uma tecla por clique, só quando você aperta (nada automático dentro do jogo).

5) AS TELAS (menu da esquerda)
------------------------------
• Item: o último item que você leu, com nota, preço e todos os motivos (inclui tier de cada mod, potencial e custo de
  craft). Os itens lidos antes ficam embaixo; clique num deles para ver de novo.
• Comprar: o boneco mostra o que você usa, com a nota de cada peça (vermelho e laranja são as que mais vale trocar).
  Clique numa peça, ajuste defesa, preço e nível ao lado e clique em Procurar. Os anúncios aparecem no lugar das
  opções; clique num para ver os detalhes e em "Abrir no trade" para comprar. "Mudar busca" volta às opções.
  I, II e III trocam o conjunto de armas. Peça apagada = o guia pede e você ainda não tem.
  "Procurar para todas as peças" faz uma busca por peça. "Lista do guia" mostra o que a build pede em cada slot.
  Armas: busca na ordem Arma 1, Mão secundária 1, Arma 2, Mão secundária 2, Arma 3, Mão secundária 3 (o número é
  o conjunto de armas) e compara cada uma com o que você usa naquela mesma posição, com aquele conjunto na mão.
  Besta com granadas (Gemling): a arma da munição (Incendiary Shot) e a das granadas são medidas cada uma com a sua
  habilidade. Canhão "Cannot load or fire Ammunition" (Trarthan Cannon) só é sugerido para a arma das granadas.
  Prioridade "Sobrevivência" dá mais peso ao EHP (vida, armadura, evasão, resistências) e menos ao DPS.
  "Manter os únicos que uso" não busca troca para slots onde você usa um único.
  "Buscar joias (N espaços)": o PoB conta os espaços de joia que você tem (nós da árvore e itens com espaço de
  joia) e quanto cada mod de joia rende no seu personagem. A busca procura joias com os melhores mods, testa cada uma em
  todos os espaços e marca com ★ a sugerida para cada um. Para procurar só joias, clique numa joia do boneco.
  A conta de cada ★ é com uma joia por vez: depois de comprar a primeira, atualize o PoB e procure de novo.
  Pegou mais um espaço na árvore? Reimporte no PoB (botão Atualizar) para ele entrar na conta.
  Sem o PoB, a busca usa as joias do guia, quando o arquivo da build tem "advisor_jewels" (joias montadas pelo
  que os jogadores da liga usam; o Mobalytics não traz joia). Elas também aparecem na "Lista do guia".
  "Parar busca" interrompe na hora e deixa na lista o que já foi achado. Trocar de build ou de etapa também para
  a busca. Se a build e o personagem do PoB forem de classes diferentes, o programa pergunta antes de procurar.
  Anéis: Anel 1 e Anel 2 são buscados e comparados separados, cada um com o anel que você usa naquela posição.
  O duplo clique confere antes se o item ainda está à venda; se já saiu, o anúncio fica marcado como "já saiu".
  Duplo clique abre o anúncio no site (o botão verde "Travel to Hideout" leva ao hideout do vendedor).
• Dinheiro → Revenda: o que comprar na Casa de Câmbio do jogo para revender com lucro (barato em Exalted, mais caro em Divine):
  quanto pagar, por quanto vender e quantas unidades dão 1 Divine de lucro. Os preços são a média do dia no poe.ninja:
  clique na linha, digite o preço que aparece no jogo e o programa diz se ainda vale. Teste com 1 unidade antes.
  O outro modo procura únicos da sua lista anunciados abaixo do preço normal.
• Dinheiro → Economia: quanto vale cada moeda/item em Exalted e Chaos, e o que fazer (vender, juntar em lote, largar).
  O programa guarda as cotações e, depois de 12 h, diz em qual moeda vale guardar o saldo.
• Filtro → Filtro de loot: cria dois filtros a partir do que você usa (NeverSink etc.) + destaques do programa (itens caros, bases
  de craft de topo, bases e únicos da build):
  "PoE2 Advisor" (geral) e "PoE2 Advisor - Classe" (ex.: Duelist), que também esconde o equipamento fraco: armas que
  a classe não usa, defesas que a build não usa e bases antigas. Nenhum dos dois esconde currency
  (só o Scroll of Wisdom, do nível 65 em diante; dá para desligar na tela).
  O da classe nunca esconde únicos, joias, anéis, amuletos, cintos, itens com qualidade/soquetes extras nem raros de
  tier alto. Quer encher menos o inventário? Ligue o "Modo restrito": no arquivo da classe, arma e armadura só
  aparecem se forem da build, de tier 5, com qualidade/soquetes extras ou base branca que vende.
  Cores: VERDE = serve para você. O resto é para vender ou avaliar: ciano = base branca/mágica que vale no trade;
  laranja = único que pode valer (identifique); marrom = único barato (desencante); vermelho, rosa e roxo = currency.
  O programa consulta os preços sozinho e aos poucos (a primeira vez leva mais de 1 hora) e refaz o filtro.
  No jogo: Opções → Jogo → Filtro de itens → escolha um deles. Ao gerar de novo, clique em Recarregar.
  Trocou de personagem? Escolha a build dele no programa (gera o filtro da classe) e troque o filtro no jogo.
• Dinheiro → Sessão: lê o log do jogo (Client.txt) e mostra tempo por mapa, mapas feitos, mortes, tempo parado em
  hideout/cidade e quanto valeram os itens avaliados em cada mapa. Preencha o saldo do começo e o atual para
  ver o ganho por hora.
• Personagem → Equipamento: personagem do PoB, ato atual, habilidade usada para o DPS, resistências.
• Filtro → Regex de vendedor: texto para colar na busca dos vendedores NPC (destaca itens úteis para a build).
• Personagem → Gemas do guia: as gemas da etapa escolhida.

"Seguir o jogo" (em Ajustes): pelo log do jogo o programa ajusta sozinho o seu nível, o ato (penalidade de
resistência) e a etapa do guia enquanto você está na campanha. As etapas de endgame você escolhe.

Bônus da campanha: ao entrar num mapa com bônus permanente (Espírito, vida, resistência, pontos de passiva), um aviso
pequeno aparece ao lado do minimapa com o que matar ou pegar e o que você ganha. ★ = Espírito, pontos e espaço de charm.
Quando há escolha, ele indica a opção do guia ou, se o guia não diz, a mais usada no poe.ninja. Na cidade, lembra o que
ficou para trás. Os pontos de passiva somem sozinhos (o log do jogo avisa); nos outros, clique em "✔ Peguei". Arraste
pelo título para mudar de lugar. Personagem novo recomeça a lista.
No endgame (área 78+), um lembrete curto no começo do mapa mostra os bônus permanentes da Expedição que faltam
(Vorana's, Medved's, Olroth's e Uhtred's Boon). Eles saem de Remnant com 10 runas; na lista de recompensas, o programa
manda pegar o que falta. Já tem algum? Clique em "✔ Peguei". O ✕ esconde o lembrete até reabrir o programa.
Para desligar tudo: Ajustes → "Avisar bônus da campanha ao lado do minimapa".

Jogando pelo Steam Remote Play: ligue Ajustes → "Modo Remote Play (Steam)". O Steam só transmite a imagem do jogo; com
esse modo a janelinha assume a tela por 12 segundos e depois o jogo volta sozinho. Para voltar antes: Esc, o mesmo
botão, ou um clique no jogo. Os bônus da campanha aparecem assim uma vez por mapa; para rever, aperte o
botão sem nenhum item no mouse. Enquanto ela está na frente o teclado não controla o personagem: use com ele parado.

A janelinha: arraste pelo título; "📌 Fixar aqui" faz ela abrir sempre no mesmo lugar; Ctrl+Alt+H esconde ou
mostra de novo a última avaliação.

"Versão … · atualizar" (embaixo do menu): procura a versão nova no GitHub, baixa, confere e instala; o programa fecha e
reabre sozinho, com suas configurações e seu equipamento. Ao abrir, ele só avisa ali quando há versão nova.

6) PROBLEMAS
------------
• "Nenhuma build do PoB encontrada": salve a build no PoB (Ctrl+S) e clique ↻ na tela Personagem.
• "o login do PoB venceu": no PoB, clique "Authorize with Path of Exile" de novo.
• O trade às vezes pede para esperar (muitas buscas): o programa espera sozinho.
• Se o programa fechar sozinho, os arquivos cache\erros.txt e cache\queda.txt dizem o motivo.
"""
