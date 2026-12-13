from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

SKILLS = {"subject": "Понимание темы", "logic": "Логика рассуждений", "transfer": "Применение знаний"}
CHECK_INS = {"comfort": "Самочувствие на уроке", "confidence": "Уверенность в ответах"}
SOURCE_LABELS = {
    "intro": "Пояснительная записка", "content": "Содержание",
    "results": "Планируемые результаты", "plan": "Тематическое планирование",
}

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]
Medium = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Medium
    options: list[Short] = Field(min_length=3, max_length=3)
    correct: int = Field(ge=0, le=2)
    skill: Literal["subject", "logic", "transfer"]
    difficulty: Literal["basic", "practice", "challenge"]
    misconception: Medium

    @model_validator(mode="after")
    def distinct(self):
        if len({option.casefold() for option in self.options}) != 3:
            raise ValueError("Варианты ответа должны различаться")
        return self


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Short
    plan: Long
    cards: list[Medium] = Field(min_length=1, max_length=8)
    questions: list[Question] = Field(min_length=3, max_length=9)

    @model_validator(mode="after")
    def coverage(self):
        if {q.skill for q in self.questions} != set(SKILLS):
            raise ValueError("Добавьте хотя бы по одному вопросу для каждого учебного показателя")
        return self


class LessonContent(Draft):
    minutes: int = Field(ge=1, le=45)
    attempts: int = Field(ge=1, le=3)
    level: Literal["basic", "mixed", "advanced"]
    shuffle: bool
    check_in: bool
    generated_by: Literal["mock", "live", "manual"]
    requires_revision: bool = False


def demo_draft(topic: str, fraction_demo: bool) -> Draft:
    if fraction_demo:
        return Draft.model_validate({
            "title": topic,
            "plan": "5 мин – повторите, зачем нужен общий знаменатель.\n"
                    "10 мин – разберите сравнение дробей и обсудите ошибку при сложении знаменателей.\n"
                    "10 мин – ученики сравнивают способы в парах.\n"
                    "5 мин – проведите тест и выберите примеры для разбора по результатам.",
            "cards": ["При сложении дробей с одинаковыми знаменателями складывают числители.",
                      "При разных знаменателях сначала приводят дроби к общему знаменателю.",
                      "Для нахождения дроби от числа число умножают на эту дробь."],
            "questions": [
                {"text": "Какова сумма 2/7 и 3/7?", "options": ["5/14", "5/7", "6/7"], "correct": 1,
                 "skill": "subject", "difficulty": "basic", "misconception": "Сложение знаменателей вместо сложения числителей."},
                {"text": "Почему 3/4 больше 2/3?", "options": ["На общий знаменатель это 9/12 и 8/12",
                 "У 3/4 больше знаменатель", "У 2/3 меньше числитель"], "correct": 0, "skill": "logic",
                 "difficulty": "practice", "misconception": "Сравнение дробей по одному числителю или знаменателю."},
                {"text": "В классе 24 ученика. Треть участвует в проекте. Сколько учеников участвуют?",
                 "options": ["6", "12", "8"], "correct": 2, "skill": "transfer", "difficulty": "challenge",
                 "misconception": "Неверный выбор действия при нахождении части от целого."},
            ],
        })
    labels = [("subject", "Проверьте знание понятия или правила", "basic"),
              ("logic", "Попросите выбрать верное обоснование", "practice"),
              ("transfer", "Предложите применить правило в новой ситуации", "challenge")]
    return Draft.model_validate({
        "title": topic,
        "plan": "Выберите учебную цель по источникам. Составьте пример, тренировочное задание и задачу на применение.",
        "cards": ["Сформулируйте правило и добавьте пример по выбранной теме."],
        "questions": [{"text": text, "options": ["Вариант А", "Вариант Б", "Вариант В"], "correct": 0,
                       "skill": skill, "difficulty": level, "misconception": "Укажите типичную ошибку."}
                      for skill, text, level in labels],
    })
