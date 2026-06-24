from presentation.telegram.handlers.manager.router import router, setup_services

# Регистрируем хендлеры на router в правильном порядке:
# команды и callback → FSM-ответ → fallback help
from presentation.telegram.handlers.manager import commands, escalation, help

__all__ = ["router", "setup_services"]