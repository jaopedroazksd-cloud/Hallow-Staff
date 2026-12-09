# Hallow Staff

Bot de Discord com a **Central da Staff** e módulos de administração, moderação, suporte e comunidade.

> **Escopo do produto:** consulte [docs/ROADMAP_HALLOW_V1.md](docs/ROADMAP_HALLOW_V1.md) para a especificação consolidada, incluindo tickets avançados com prévia ao vivo, logs opcionais por categoria/canal, administração, segurança, comunidade e critérios de aceite. O documento separa requisitos planejados das funcionalidades já existentes; ele não significa que todos os módulos estejam implementados.

## Como rodar

```bash
pip install -r requirements.txt
export DISCORD_TOKEN=seu_token_aqui
python bot_staff.py
```

Depois, use `/staff` no canal desejado (apenas administradores).

## Personalizar

Edite os dicionários `CENTRAL` e `TAGS` no topo de `bot_staff.py`.

## Estado do projeto

- O código atual continua sendo a referência para funcionalidades já disponíveis.
- O roadmap documenta o escopo acordado para as próximas versões.
- Antes de implementar cada módulo, verificar o código existente, preservar dados e comportamentos e executar testes.
