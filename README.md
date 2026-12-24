# BMS BMW

Lê o estado da bateria de alta tensão de BMW elétricos pelo **cabo ENET**, num PC com Windows.
Identifica o carro pelo VIN, mostra um relatório detalhado (saúde, células, módulos, temperaturas), imprime em PDF
e guarda o histórico de cada carro. Funciona sem internet e sem contas.

**Testado em BMW Gen5** (5.ª geração eDrive), num iX3 (G08) de 2022. Os outros modelos ainda estão por testar.

**Faça *fork*, use e melhore à vontade.** Toda a ajuda é bem-vinda, e desde já obrigado a quem contribuir.

*English: [download the installer](https://github.com/renatofelicio/bms-bmw/releases/latest). Windows tool that reads the high-voltage battery health of BMW EVs over an ENET cable. Read-only, offline.
Tested on BMW Gen5 (a 2022 iX3 G08); other models are still untested. Feel free to fork and improve it: contributions,
testers and issues in English are all welcome. Thank you!*

## Descarregar
**[⬇ Descarregar o instalador](https://github.com/renatofelicio/bms-bmw/releases/latest)** (ficheiro `BMS-BMW-Instalar-….exe`)

Para Windows 10 ou 11 de 64 bits. Traz tudo dentro: não precisa de Python, de administrador nem de internet para funcionar.
A janela usa o Microsoft Edge, que já vem com o Windows (ou o Chrome; se não houver nenhum, abre no navegador do PC).
Na mesma página há uma versão *Portátil*, que não se instala.

O Windows pode avisar "editor desconhecido", porque o programa não está assinado: *Mais informações → Executar mesmo assim*.
O instalador é construído e testado pelo GitHub a partir deste código.

> **Em testes.** Use por sua conta e risco. Projeto independente, sem ligação à BMW. O resultado é informativo:
> para efeitos de garantia só conta o teste oficial da BMW.

## Só leitura
O programa só envia pedidos de leitura (UDS `0x22`, `0x19`, `0x3E` e `0x10` nas sessões 01/03). Recusa tudo o que
escreva, apague avarias, faça reset, corra rotinas ou peça acesso de segurança. O filtro está em `bmsapp/hsfz.py`.
**Não são aceites alterações que retirem este limite.**

## O que está confirmado

| Modelo | Estado |
|---|---|
| iX3 (G08), Gen5 | **Testado** num carro real de 2022 |
| i4, i5, i7, iX, iX1, iX2 (também Gen5) | Usa os códigos do iX3; **por testar** |
| Neue Klasse (Gen6) | Usa os códigos do iX3; **por testar**, pode não funcionar |
| i3 (I01) | Perfil próprio, com códigos de outros projetos abertos; **por testar**. Não lê a tensão de cada célula |

A carga e a saúde da bateria de 12 V estão protegidas no carro e não são lidas (só a tensão).

## Usar
Precisa do programa instalado (acima) e de um cabo ENET.

1. Abra o **BMS BMW** no ambiente de trabalho ou no menu Iniciar. Se a firewall perguntar, permita em redes **privadas**.
2. Ligue o cabo à ficha OBD e ao PC. Carregue em **START sem pisar o travão**.
3. **Ligar** → confirme o VIN e o modelo → **iniciar teste**. Demora cerca de um minuto.

Se o carro não for encontrado, dê à placa de rede do PC o IP `169.254.1.10`, máscara `255.255.0.0`.

O histórico fica em `%LocalAppData%\Programs\BMS BMW\dados`. Mantém-se nas atualizações; ao desinstalar, o programa pergunta se o quer apagar.

**A partir do código:** com [Python 3.12](https://www.python.org/downloads/), abra `Iniciar BMS.bat` (não há bibliotecas para instalar).
`Gerar exe.bat` cria um `.exe` em `build\exe\`.

**Sem carro:** a app tem um carro simulado. Para simular um i3, defina antes `BMS_SIMULA=i3`.

## Ajudar
O mais útil é **testar noutros modelos** e dizer o que aconteceu num *issue*: modelo, ano, valores lidos e, se possível,
o que o painel mostrava (carga e km).

- **Códigos de leitura:** estão em `bmsapp/perfis/*.json`. Dá para corrigir ou acrescentar sem mexer no Python.
  Cada item tem `confianca`: diga onde foi confirmado.
- **Encontrar códigos novos:** página **Descoberta** da app (mapa de centralinas e varredura, só leitura).
- **Código:** faça um *fork*, corra os testes e abra um *pull request*.

> **Privacidade:** nunca publique a pasta `dados\`, nem capturas de ecrã ou ficheiros com VIN ou matrícula.
> O CSV exportado e os dados em bruto podem identificar o carro (VIN, números de série). Apague-os antes de partilhar.

### Testes
```
python testes/testar.py
```
Usa o carro simulado e cópias temporárias. Não precisa de carro.

### Onde está o quê

| Ficheiro | Função |
|---|---|
| `bmsapp/hsfz.py` | Ligação ao carro (HSFZ e DoIP) e filtro de só leitura |
| `bmsapp/leitor.py` | Sequência do teste |
| `bmsapp/perfil.py` | Descodificação e avaliação |
| `bmsapp/perfis/` | Códigos por família de carro |
| `bmsapp/modelos/` | Ficha técnica e fotos dos modelos |
| `bmsapp/web.py`, `bmsapp/estatico/index.html` | Interface (local, em `127.0.0.1`) |
| `bmsapp/db.py` | Histórico em SQLite |
| `bmsapp/fotos_bmw.py` | Imagens do configurador da BMW, opcional: envia só o código do modelo e a cor, nunca o VIN completo |
| `bmsapp/ha.py` | Envio opcional para o Home Assistant |
| `bmsapp/simulador.py` | Carro simulado |

## Agradecimentos
Este projeto não lia o i3 sem o trabalho aberto de outras pessoas:

- **Ulrich Holeschak** e colaboradores: [ediabaslib / Deep OBD](https://github.com/uholeschak/ediabaslib), a origem das definições das centralinas do i3.
- **Steve Davies**, **Michael Balzer**, **Michael Geddes**, **Ludovic Lange** e a comunidade [Open Vehicles (OVMS)](https://github.com/openvehicles/Open-Vehicle-Monitoring-System-3): módulo do BMW i3.
- **dalathegreat** e colaboradores: [Battery-Emulator](https://github.com/dalathegreat/Battery-Emulator).
- Os **fotógrafos do Wikimedia Commons**, nomeados um a um em [CREDITOS.md](CREDITOS.md).

Falta alguém ou há algum erro? Abra um *issue* e corrige-se.

## Licença
Criado por [renatofelicio](https://github.com/renatofelicio), com a ajuda do Claude (Anthropic).
[GPL-3.0](LICENSE). Fotos e origem dos códigos em [CREDITOS.md](CREDITOS.md).
