"""AI gateway. Mock mode is safe for local demos; live mode uses OpenAI-compatible chat completions."""
import httpx
from .config import AI_MODE, AI_BASE_URL, AI_API_KEY, AI_MODEL

async def generate_methodical_answer(prompt: str, context: str = "") -> str:
    system = ("Ты ИИ-помощник педагога. Предлагай практические варианты урока и заданий. "
              "Опирайся на переданный контекст; если данных недостаточно, прямо укажи это. "
              "Не ставь психологических или медицинских диагнозов, не присваивай детям ярлыки. "
              "Не оценивай личность ребёнка. Учитель принимает окончательное решение.")
    if AI_MODE != "live" or not (AI_BASE_URL and AI_API_KEY and AI_MODEL):
        return ("Демонстрационный ответ ИИ (mock).\n\n" 
                "Возможный ход: сформулируйте цель урока, дайте короткое объяснение, "
                "предложите тренировочное задание и задание на перенос знаний. "
                "Проверьте понимание через короткий выходной билет.\n\n"
                "Это пример, а не анализ реальных данных учеников. Учитель проверяет и утверждает рекомендации.")
    payload = {"model": AI_MODEL, "messages": [
        {"role": "system", "content": system + ("\nМатериалы школы:\n" + context if context else "")},
        {"role": "user", "content": prompt}], "temperature": 0.3}
    headers = {"Authorization": f"Bearer {AI_API_KEY}"}
    async with httpx.AsyncClient(timeout=45) as client:
        response = await client.post(f"{AI_BASE_URL}/chat/completions", json=payload, headers=headers)
        response.raise_for_status()
        data = response.json()
        return data["choices"][0]["message"]["content"]
