import os
from typing import Optional

import discord
from discord import app_commands

COR_REGRAS = 0x9B59B6
RODAPE = 'By Number And Sz'
LIMITE_EMBED = 3800  # caracteres por embed (o máximo do Discord é 4096)

INTRO = '-# É DE EXTREMA IMPORTÂNCIA A LEITURA DAS REGRAS. O DESCUMPRIMENTO IRÁ RESULTAR EM PUNIÇÕES.'

# Cada item da lista é uma seção. O bot divide em mais de um embed se o texto ficar grande.
SECOES = [
    '''## ***1. FLOOD/MENÇÕES.***
`1.` _NÃO É PERMITIDO QUALQUER TIPO DE SPAM DE MENSAGENS, IMAGENS OU FIGURINHAS._
`2.` _MENCIONAR USUÁRIOS OU CARGOS MÚLTIPLAS VEZES, POR BRINCADEIRA OU SEM NECESSIDADE, RESULTARÁ EM MUTE._
`3.` _SE O SEU CARGO (COMO SELLER OU FIEL) LIBERA UMA QUANTIDADE DE EVERYONES, NÃO ULTRAPASSE O LIMITE PERMITIDO. ISSO PODE RESULTAR NA PERDA DO CARGO._
`4.` _USAR CALL PARA FLOODAR SONS OU BARULHOS TAMBÉM NÃO É PERMITIDO. COM PROVAS, VOCÊ TOMARÁ MUTE._''',
    '''## ***2. CONTEÚDOS +18 OU GORE.***
`1.` _FOTOS, LINKS, CONTEÚDOS ADULTOS, IMPORTUNAÇÃO SEXUAL OU BRINCADEIRAS DE MAL GOSTO SOBRE O ASSUNTO RESULTAM EM BAN AUTOMÁTICO._
`2.` _ENVIAR CONTEÚDO +18 NO PRIVADO DE MEMBROS E RECEBER UMA DENÚNCIA RESULTARÁ EM BAN AUTOMÁTICO._
`3.` _CONTEÚDOS GORE, IMAGENS PESADAS, TORTURA, SANGUE, CORTES E COISAS DO TIPO RESULTAM EM BAN. MUITAS PESSOAS SÃO SENSÍVEIS E NÃO QUEREMOS QUE VEJAM ESSAS IMAGENS._
`4.` _INCENTIVAR, INFLUENCIAR OU PEDIR PARA OUTROS MEMBROS CONTEÚDO +18 OU GORE RESULTA EM BAN._''',
    '''## ***3. RESPEITO E BOA CONVIVÊNCIA.***
`1.` _É DE EXTREMA IMPORTÂNCIA RESPEITAR OS OUTROS MEMBROS, INDEPENDENTE DE COR, GÊNERO, SEXUALIDADE, ORIGEM OU RELIÇÃO. DESRESPEITAR QUALQUER PESSOA POR ESSES MOTIVOS, OU POR MOTIVOS SEMELHANTES, RESULTA EM BAN._
`2.` _NÃO PROCURE BRIGAS. SE UM MEMBRO FALOU ALGO QUE VOCÊ NÃO GOSTA, OU ESTÁ CONVERSANDO SOBRE UM ASSUNTO QUE NÃO TE AGRADA, SIMPLESMENTE NÃO ENTRE NA CONVERSA._
`3.` _NÃO PEÇA PARA UM MEMBRO DE QUEM VOCÊ NÃO GOSTA “NÃO ENTROSAR” OU SAIR DO CHAT. ISSO AFASTA PESSOAS E BAIXA A REPUTAÇÃO DO SERVIDOR. SE ALGUÉM ENTRAR NA CONVERSA SEM SER CHAMADO, NÃO SE IMPORTE._
`4.` _BRINCADEIRAS DE MAL GOSTO NÃO SERÃO ACEITAS._
`5.` _SE PASSAR POR OUTRA PESSOA RESULTA EM BAN._
`6.` _FORJAR BAN RESULTA EM BAN._''',
    '''## ***4. DIVULGAÇÃO.***
`1.` _DIVULGAR OUTROS SERVIDORES SEM AUTORIZAÇÃO DA STAFF É COMPLETAMENTE PROIBIDO. SOMENTE PARCEIROS E MEMBROS QUE PAGAM PELA DIVULGAÇÃO PODEM SER DIVULGADOS._''',
    '''## ***5. ROUBOS/MID.***
`1.` _RECUSAR MID É BAN._
`2.` _CHAMAR MID EM SERVER SCAM OU RECUSAR MID NESTE SERVIDOR É BAN._
`3.` _DAR SCAM É BAN._
`4.` _TENTAR RECUPERAR OU RECUPERAR UMA CONTA APÓS A VENDA/TROCA É BAN._''',
    '''## ***6. OFF TOPIC.***
`1.` _MANDAR MENSAGEM FORA DOS CANAIS CERTOS RESULTA EM MUTE. SE FOR POR DESCONHECIMENTO, VOCÊ SERÁ ALERTADO SOBRE O CANAL CORRETO. NA REINCIDÊNCIA, RECEBERÁ UM AVISO, E NA TERCEIRA VEZ, MUTE._''',
    '''## ***7. ATENDIMENTO/TICKET.***
`1.` _ABRIR TICKET POR BRINCADEIRA OU PARA ATRAPALHAR A STAFF É MUTE._
`2.` _MENCIONAR A EQUIPE OU UM STAFF VÁRIAS VEZES É MUTE._
`3.` _SUMIR DE UM TICKET POR MAIS DE 30 MINUTOS APÓS ELE SER ASSUMIDO POR UM STAFF, SEM AVISAR, É MUTE._''',
    '''## ***8. VAZAMENTO.***
`1.` _VAZAR DADOS PESSOAIS DE QUALQUER PESSOA, EM QUALQUER LUGAR, RESULTA EM BAN PERMANENTE. (ISSO NÃO É BRINCADEIRA)_''',
    '''## ***9. PEDIR.***
`1.` _MENDIGAR/PEDIR ITENS, CONTAS, DINHEIRO OU QUALQUER COISA É MUTE._''',
    '''## ***10. 171.***
`1.` _171, LARANJAS OU QUALQUER OUTRO MÉTODO DE ROUBO É BAN._''',
    '''## ***11. PROBLEMAS DE OUTROS SERVERS.***
`1.` _É PROIBIDO TRAZER PROBLEMAS DE OUTROS SERVIDORES PARA CÁ. TODOS QUE FALAREM SOBRE O PROBLEMA SERÃO MUTADOS._''',
    '''## ***12. CONTAS ARRISCADAS.***
`1.` _A NEGOCIAÇÃO DE CONTAS ARRISCADAS É POR SUA CONTA. SE HOUVER RECUPERAÇÃO, NÃO CULPE O MID NEM NINGUÉM: A RESPONSABILIDADE É SUA, SE QUISER A CONTA._''',
]


def montar_embeds():
    blocos = []
    atual = INTRO
    for secao in SECOES:
        if len(atual) + len(secao) + 1 > LIMITE_EMBED:
            blocos.append(atual)
            atual = secao
        else:
            atual += '\n' + secao
    blocos.append(atual)
    embeds = [discord.Embed(description=b, color=COR_REGRAS) for b in blocos]
    embeds[-1].set_footer(text=RODAPE)  # rodapé só no último embed (embaixo de tudo)
    return embeds


@app_commands.command(name='regras', description='Envia as regras do servidor no canal')
@app_commands.default_permissions(administrator=True)
@app_commands.describe(
    canal='Canal onde enviar as regras (padrão: o canal atual)',
    imagem='Imagem opcional para a mensagem de regras',
    posicao='Onde colocar a imagem (padrão: embaixo)',
)
@app_commands.choices(
    posicao=[
        app_commands.Choice(name='Embaixo das regras', value='embaixo'),
        app_commands.Choice(name='No topo (banner)', value='topo'),
    ]
)
async def regras(
    interaction: discord.Interaction,
    canal: Optional[discord.TextChannel] = None,
    imagem: Optional[discord.Attachment] = None,
    posicao: Optional[app_commands.Choice[str]] = None,
):
    destino = canal or interaction.channel
    await interaction.response.defer(ephemeral=True)
    embeds = montar_embeds()
    arquivo = None
    if imagem is not None:
        if not (imagem.content_type or '').startswith('image'):
            await interaction.followup.send('❌ O arquivo anexado precisa ser uma imagem.', ephemeral=True)
            return
        extensao = os.path.splitext(imagem.filename)[1] or '.png'
        nome = f'regras{extensao}'
        arquivo = await imagem.to_file(filename=nome)
        url = f'attachment://{nome}'
        if posicao is not None and posicao.value == 'topo':
            banner = discord.Embed(color=COR_REGRAS)
            banner.set_image(url=url)
            embeds.insert(0, banner)
        else:
            embeds[-1].set_image(url=url)
    try:
        if arquivo is not None:
            await destino.send(embeds=embeds, file=arquivo)
        else:
            await destino.send(embeds=embeds)
    except discord.HTTPException:
        await interaction.followup.send(
            '❌ Não consegui enviar. Confira se tenho permissão de ver o canal, enviar mensagens, anexar arquivos e inserir links/embeds nele.',
            ephemeral=True,
        )
        return
    await interaction.followup.send(f'✅ Regras enviadas em {destino.mention}.', ephemeral=True)
