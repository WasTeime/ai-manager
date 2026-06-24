from presentation.telegram.handlers.user.router import router, setup_services

# Импортируем модули чтобы хендлеры зарегистрировались на router
from presentation.telegram.handlers.user import start, menu, lead, questions

__all__ = ["router", "setup_services"]
