# Comandos e views extras. Para adicionar algo novo: importe aqui e inclua nas listas.
from formulario import FormularioView, RevisaoView, formulario, formulario_abrir, formulario_fechar
from regras import regras

COMANDOS_EXTRAS = [regras, formulario, formulario_abrir, formulario_fechar]

# views persistentes (precisam ser registradas quando o bot liga)
VIEWS_EXTRAS = [FormularioView, RevisaoView]
