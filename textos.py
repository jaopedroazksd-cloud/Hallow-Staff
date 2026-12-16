# Configuração e textos da Central da Staff (edite aqui)

# Cargos que podem aplicar avisos e ver ausências (ADM + segunda hierarquia).
# Administradores do servidor também podem.
SUPERIORES = [
    1545412592875470888,  # ADM
    1545214382114340976,
    1568804029079887982,  # COORD
    1568710416719417436,  # DIR
    1568710471102758993,  # PRES
]

# TAGS: (tag, ID do cargo). Só quem tem o cargo pode usar a tag.
TAGS = [
    ('𝑬𝑺𝑻', 1545411917726617710),
    ('𝑺𝑻𝑨𝑭𝑭', 1545214377781624962),
    ('𝑯𝑬𝑳𝑷', 1568710320887824475),
    ('𝑨𝑼𝑿', 1568803035000479847),
    ('𝑨𝑫𝑴', 1545412592875470888),
    ('𝑪𝑶𝑶𝑹𝑫', 1568804029079887982),
    ('𝑫𝑰𝑹', 1568710416719417436),
    ('𝑷𝑹𝑬𝑺', 1568710471102758993),
]

# Hierarquia: [primeira, segunda] (IDs dos cargos, na ordem exibida)
HIERARQUIA = [
    [
        1545214389844582491,
        1545411917726617710,
        1545214377781624962,
        1568710320887824475,
        1545412465633001524,
        1568803035000479847,
        1545412592875470888,
    ],
    [
        1545214382114340976,
        1568804029079887982,
        1568710416719417436,
        1568710471102758993,
    ],
]

TEXTO_TAGS = '\n\n'.join(f'`{tag} ` <@&{rid}>' for tag, rid in TAGS)

TITULO_CENTRAL = '<:suporte:1543822871229370378> Central da Staff'

TEXTO_CENTRAL = '''Bem-vindo(a) à **Central da Staff**!
Aqui você encontra tudo o que precisa para atuar na equipe, organizado em um só lugar.

> 👑 **Hierarquia** — conheça os cargos da equipe
> 📖 **Termos** — regras e termos da staff
> 📌 **Funções** — requisitos e responsabilidades da equipe
> 🎁 **Benefícios** — vantagens disponíveis para a equipe Staff
> 🏷️ **Tags** — escolha a tag do seu cargo e seu apelido é atualizado na hora

-# Selecione uma opção no menu abaixo. Um tópico privado será criado só para você e você pode excluí-lo quando quiser.'''

TEXTO_TERMOS = '''# <a:B_livro:1504305500911567031>  : | REGRAS STAFF |<a:B_livro:1504305500911567031>  : 
**regras gerais;**

Regra N1° - **Respeito Mútuo.**
__O respeito entre todos os membros da equipe staff é uma coisa muito importante para todos da equipe, A quebra desse termo pode causar punição ao usuário.__

Regra N2° - **Abuso de Poder.**
__O abuso de poder em nossa equipe staff não é nunca será tolerado em nossa equipe, pois com isso pode destruir a reputação de nossa staff em nossa comunidade, é acabar gerando muitas discussões na parte dos membros.__

Regra N3° - **Auto Promoção.**
__O sujeito que fica querendo se auto promover em nosso servidor será devidamente punido, pois isso nunca será tolerado por nossos superiores.__

Regra N4° - **Favoritismo.**
__Superiores que praticam Favoritismo para alguns staffs ou ficam praticando a este meio, será devidamente punido por ser errado é por sem bem injusto com outros staffs da mesma equipe.__

Regra N5° - **Quebra de Regras do Servidor em Geral.**
__Mesmo sendo staff em nosso servidor deve tomar cuidado com oque faz, pois se quebrar alguma regra em geral de nosso servidor mesmo sendo staff será punido, Não terá 2° chance só por que e staff.__

Regra N6° - **Retiramento da Equipe Staff.**
__O staff que ficar se retirando de nossa equipe staff toda hora será punido, pois do mesmo jeito que quer entrar tem que terminar oque prometeu após entrar, ninguém ficará entrando é saindo na hora e voltando toda hora em nossa equipe como se fosse um loop.__

Regra N7° - **Desrespeito com Superiores & Descumprimento de Ordens.**
__O staff que não respeita superiores em nossa staff, é só fica Desrespeitando eles poderá ser retirado automaticamente de nossa equipe staff, tenha cuidado.__

Regra N8° - **Punições.**
__É proíbido aplicar punições sem justificativa como mutar ou banir sem motivos claros.__

Rgras N9° - **Advertências.**
__Punições mediante a quebra de regra, será dado um aviso, em caso de 3/3 será rebaixado de cargo, mas dependendo da situação será expulso da equipe.__

# REGRAS ADICIONAIS :b_excs: 

**Meta Semanal** - __A meta semanal para se manter na equipe é, ser ativo, tanto em chats de conversa como em chats de denuncia e trocas, 20 parcerias semanais.__

**OFF Topic** - __Qualquer off Topic que um staff ver ele deve aplicar mute de 8 horas como punição, Portanto fiquem ativos e prestem atenção.__

**Punições** - __As punições devem ser feitas todas pela saphire, contendo motivo provas e após a punição registro__

**Punições Staff** - __Os staffs devem seguir as regras e esses termos, caso não siga haverá punição, Exemplo, invadir ticket resultará em 1 aviso, punição sem registro resultará em 1 aviso, punição errada resultará em 1 ou mais avisos dependendo do que foi feito, e assim por diante, qualquer dúvida fale com um superior.__

**Inatividade** - __O membro da equipe staff que ficar 3 dias off sem um aviso em ausência ou para um superior será removido da equipe sem um aviso prévio!__

-# essas são nossas regras, leiam com bastante atenção!'''

TEXTO_FUNCOES = '''# FUNÇÕES DA HORIZON <a:Estrela_roxo:1550059937005174825>

*Cumpra os requisitos de cada cargo para receber up!*

-# Observações: os ups acontecem apenas nos sabados as 18:30!
> <@&1545411917726617710>
> <@&1545214377781624962>
> <@&1568803035000479847>
> <@&1545412465633001524>
> <@&1568710320887824475>

**Requisitos**
> - Necessario fazer 20 parcerias semana is
> - Atender tickets (Semper pedir a avaliação) 
> - Movimentar o chat
> - olhar canal de trades e denuncias
> <@&1545412592875470888>
> <@&1545214382114340976>
> <@&1568804029079887982>
> <@&1568710416719417436>
> <@&1568710471102758993>

**Requisitos**
> - Necessário fazer 10 parcerias semanais
> - Atender tickets
> - Movimentar chat
> - olhar canal de denuncias e trades
> <@&1568803216106463312>
> <@&1545214373029613608>

**Requisitos**
> - Movimentar chat 
> - Olhar canal de trades e denuncias
> - Observar os staffs
> - Responsaveis por Formulario staff e adm!'''

# A Hierarquia é montada pelo bot (veja HIERARQUIA acima), por isso não tem texto fixo.
CENTRAL = {
    'hierarquia': {
        'label': 'Staff Hierarquia',
        'emoji': '👑',
        'desc': 'Hierarquia completa da Staff',
        'titulo': None,
        'texto': None,
    },
    'termos': {
        'label': 'Staff Termos',
        'emoji': '📖',
        'desc': 'Regras e termos da equipe',
        'titulo': None,
        'texto': TEXTO_TERMOS,
    },
    'funcoes': {
        'label': 'Staff Funções',
        'emoji': '📌',
        'desc': 'Funções e responsabilidades',
        'titulo': None,
        'texto': TEXTO_FUNCOES,
    },
    'tags': {
        'label': 'Staff Tags',
        'emoji': '🏷️',
        'desc': 'Escolha a tag do seu cargo',
        'titulo': '🏷️ Staff Tags',
        'texto': 'Selecione abaixo a tag vinculada ao seu cargo. Seu apelido será atualizado automaticamente para `ABREV | nome`. Só aparecem as tags dos cargos que você possui.',
    },
    'beneficios': {
        'label': 'Staff Benefícios',
        'emoji': '🎁',
        'desc': 'Benefícios da equipe Staff',
        'titulo': '🎁 Benefícios da Staff',
        'texto': None,
    },
}
