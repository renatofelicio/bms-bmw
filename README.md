# BMS BMW

Lê o estado da bateria de alta tensão de BMW elétricos pelo **cabo ENET**, num PC com Windows.
Identifica o carro pelo VIN, mostra um relatório detalhado (saúde, células, módulos, temperaturas), imprime em PDF
e guarda o histórico de cada carro. Funciona sem internet e sem contas.

*English: Windows tool that reads the high-voltage battery health of BMW EVs over an ENET cable. Read-only, offline.
Only confirmed on an iX3 (G08) so far; testers with other models are welcome. Issues in English are fine.*

> **Em testes.** Use por sua conta e risco. Projeto independente, sem ligação à BMW. O resultado é informativo:
> para efeitos de garantia só conta o teste oficial da BMW.

## Só leitura
O programa só envia pedidos de leitura (UDS `0x22`, `0x19`, `0x3E` e `0x10` nas sessões 01/03). Recusa tudo o que
escreva, apague avarias, faça reset, corra rotinas ou peça acesso de segurança. O filtro está em `bmsapp/hsfz.py`.
**Não são aceites alterações que retirem este limite.**

## O que está confirmado

| Modelo | Estado |
|---|---|
| iX3 (G08) | Confirmado num carro real de 2022 |
| i4, i5, i7, iX, iX1, iX2 e Gen6 | Usa os códigos do iX3; **por testar** |
| i3 (I01) | Perfil próprio, com códigos de outros projetos abertos; **por testar**. Não lê a tensão de cada célula |

A carga e a saúde da bateria de 12 V estão protegidas no carro e não são lidas (só a tensão).

## Usar
Precisa de Windows 10 ou 11, [Python 3.12](https://www.python.org/downloads/) e um cabo ENET. Não há bibliotecas para instalar.

1. Descarregue o código e abra `Iniciar BMS.bat` (ou `python -m bmsapp`).
2. Ligue o cabo à ficha OBD e ao PC. Carregue em **START sem pisar o travão**.
3. **Ligar** → confirme o VIN e o modelo → **iniciar teste**. Demora cerca de um minuto.

Se o carro não for encontrado, dê à placa de rede do PC o IP `169.254.1.10`, máscara `255.255.0.0`.

Para criar um `.exe` que não precisa de Python: `Gerar exe.bat` (fica em `build\exe\`).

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

## Licença
[GPL-3.0](LICENSE). Fotos e origem dos códigos em [CREDITOS.md](CREDITOS.md).
