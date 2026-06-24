from collections import defaultdict
from typing import List, Dict


class DialogService:
    """
    Сервис управления историей диалогов пользователей.
    In-memory хранилище, изолированное от Telegram.
    """
    MAX_HISTORY = 10

    def __init__(self):
        self._histories: dict[int, list] = defaultdict(list)

    def get_history(self, user_id: int) -> List[Dict]:
        return list(self._histories[user_id])

    def update_history(self, user_id: int, user_text: str, bot_text: str) -> None:
        history = self._histories[user_id]
        history.append({"role": "user", "content": user_text})
        history.append({"role": "assistant", "content": bot_text})
        if len(history) > self.MAX_HISTORY:
            self._histories[user_id] = history[-self.MAX_HISTORY:]

    def clear_history(self, user_id: int) -> None:
        self._histories.pop(user_id, None)
