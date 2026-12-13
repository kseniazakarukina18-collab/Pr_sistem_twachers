"""One real provider request using public, synthetic material."""

from .ai import AIUnavailable, generate_draft
from .config import AI_MODE


def main():
    if AI_MODE != "live":
        raise SystemExit("Для проверки поставщика задайте AI_MODE=live.")
    try:
        draft = generate_draft({
            "subject": "Математика", "grade": 7, "level": "Базовый", "test_minutes": 5,
            "topic": "Сложение и сравнение дробей",
            "teacher_notes": "Типичная ошибка: сложение знаменателей. Добавь практическую задачу.",
            "material": "При одинаковых знаменателях складывают числители. При разных дроби приводят к общему знаменателю.",
        })
    except AIUnavailable as exc:
        raise SystemExit(str(exc)) from exc
    print(f"OrcaRouter вернул валидный черновик: вопросов {len(draft.questions)}, карточек {len(draft.cards)}.")


if __name__ == "__main__":
    main()
