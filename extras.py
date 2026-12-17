# Comandos e views extras. Para adicionar algo novo: importe aqui e inclua nas listas.
from formulario import FormularioView, RevisaoView, formulario, formulario_cargos, formulario_abrir, formulario_fechar
from regras import regras
from boas_vindas import boas_vindas
import ticket_visual  # noqa: F401  (visual novo da mensagem de ticket assumido)

COMANDOS_EXTRAS = [regras, formulario, formulario_cargos, formulario_abrir, formulario_fechar, boas_vindas]

# views persistentes (precisam ser registradas quando o bot liga)
VIEWS_EXTRAS = [FormularioView, RevisaoView]
