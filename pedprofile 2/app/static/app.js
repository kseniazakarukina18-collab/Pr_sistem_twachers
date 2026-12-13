"use strict";

const studentSelect = document.querySelector("#demo-student");
const studentButton = document.querySelector("#demo-login-student");
if (studentSelect && studentButton) {
  studentSelect.addEventListener("change", () => { studentButton.value = studentSelect.value; });
}

document.querySelectorAll("[data-copy]").forEach((button) => {
  button.addEventListener("click", async () => {
    const url = new URL(button.dataset.copy, window.location.origin).href;
    try {
      await navigator.clipboard.writeText(url);
      button.textContent = "Скопировано";
    } catch {
      const field = document.createElement("input");
      field.value = url;
      field.readOnly = true;
      field.setAttribute("aria-label", "Персональная ссылка");
      button.after(field);
      field.select();
      button.disabled = true;
    }
  });
});

document.querySelectorAll("[data-fullscreen]").forEach((button) => {
  const panel = document.getElementById(button.dataset.fullscreen);
  const restore = () => {
    panel.classList.remove("expanded");
    button.textContent = "На весь экран";
  };
  button.addEventListener("click", async () => {
    if (panel.classList.contains("expanded")) {
      restore();
      return;
    }
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await panel.requestFullscreen();
    } catch {
      panel.classList.add("expanded");
      button.textContent = "Свернуть";
    }
  });
  document.addEventListener("fullscreenchange", () => {
    button.textContent = document.fullscreenElement ? "Свернуть" : "На весь экран";
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && panel.classList.contains("expanded")) restore();
  });
});

const list = document.querySelector("#question-list");
if (list) {
  let total = 0;
  const message = document.querySelector("#question-message");
  const addButton = document.querySelector("#add-question");
  const template = document.querySelector("#question-template");

  function updateButtons() {
    addButton.disabled = list.children.length >= 9;
    [...list.children].forEach((question, index) => {
      question.querySelector("legend").textContent = "Вопрос " + (index + 1);
      question.querySelector("[data-move=up]").disabled = index === 0;
      question.querySelector("[data-move=down]").disabled = index === list.children.length - 1;
      question.querySelector("[data-remove]").disabled = list.children.length <= 3;
    });
  }

  updateButtons();
  addButton.addEventListener("click", () => {
    if (list.children.length >= 9) return;
    const item = template.content.cloneNode(true);
    const id = "n" + (++total);
    item.querySelector("input[name=item_id]").value = id;
    item.querySelectorAll("[name$=_newitem], [name*=newitem_]").forEach((element) => {
      element.name = element.name.replace("newitem", id);
    });
    list.append(item);
    updateButtons();
    list.lastElementChild.querySelector("textarea").focus();
  });

  list.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    const question = button && button.closest("[data-question]");
    if (!question) return;
    if (button.hasAttribute("data-remove")) {
      question.remove();
      addButton.focus();
      message.textContent = "Вопрос удалён.";
    } else if (button.dataset.move === "up" && question.previousElementSibling) {
      list.insertBefore(question, question.previousElementSibling);
    } else if (button.dataset.move === "down" && question.nextElementSibling) {
      list.insertBefore(question.nextElementSibling, question);
    }
    updateButtons();
  });
}

const timer = document.querySelector("#timer");
if (timer) {
  const end = Date.now() + Number(timer.dataset.remaining) * 1000;
  const tick = () => {
    const left = Math.max(0, Math.ceil((end - Date.now()) / 1000));
    timer.textContent = "Осталось " + Math.floor(left / 60) + ":" + String(left % 60).padStart(2, "0");
    if (left === 0) {
      timer.textContent = "Время истекло";
      document.querySelector("#finish-test").disabled = true;
      clearInterval(interval);
    }
  };
  const interval = setInterval(tick, 1000);
  tick();
}
