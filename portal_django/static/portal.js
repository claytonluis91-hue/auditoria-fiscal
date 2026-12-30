"use strict";

const toggle = document.querySelector(".mobile-toggle");
if (toggle) {
  const updateMenu = (open) => {
    toggle.setAttribute("aria-expanded", String(open));
    document.querySelector(".sidebar").classList.toggle("opened", open);
  };
  document.body.classList.add("js-menu");
  toggle.addEventListener("click", () => updateMenu(toggle.getAttribute("aria-expanded") !== "true"));
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && toggle.getAttribute("aria-expanded") === "true") {
      updateMenu(false);
      toggle.focus();
    }
  });
}

const upload = document.querySelector("#upload-form");
if (upload) {
  const drop = document.querySelector("#drop");
  const files = drop.querySelector("input");
  const info = document.querySelector("#file-info");
  const describe = () => {
    const selection = Array.from(files.files);
    const bytes = selection.reduce((sum, f) => sum + f.size, 0);
    const error = selection.length > 20 || bytes > 25 * 1024 * 1024
      ? "Escolha até 20 arquivos com no máximo 25 MB juntos."
      : selection.some(f => !/\.(xml|zip)$/i.test(f.name)) ? "Escolha somente XML ou ZIP." : "";
    const size = (bytes / 1024 / 1024).toLocaleString("pt-BR", {maximumFractionDigits: 2});
    info.textContent = error || (selection.length ? selection.length + " arquivo(s) · " + size + " MB" : "");
    files.setCustomValidity(error);
  };
  files.addEventListener("change", describe);
  drop.addEventListener("dragover", event => {
    event.preventDefault();
    drop.classList.add("dragging");
  });
  drop.addEventListener("dragleave", () => drop.classList.remove("dragging"));
  drop.addEventListener("drop", event => {
    event.preventDefault();
    drop.classList.remove("dragging");
    if (event.dataTransfer.files.length) {
      files.files = event.dataTransfer.files;
      describe();
    }
  });
  const submit = document.querySelector("#submit-audit");
  const initial = submit.textContent;
  upload.addEventListener("submit", () => {
    submit.disabled = true;
    submit.textContent = "Auditando…";
  });
  window.addEventListener("pageshow", () => {
    if (submit.disabled) submit.textContent = initial;
    submit.disabled = false;
    describe();
  });
}

const filter = document.querySelector("#year-filter");
if (filter) {
  const select = filter.querySelector("select");
  const events = Array.from(document.querySelectorAll(".timeline li[data-year]"));
  for (const year of new Set(events.map(item => item.dataset.year))) select.add(new Option(year, year));
  filter.hidden = events.length === 0;
  select.addEventListener("change", () => {
    for (const item of events) item.hidden = !!select.value && item.dataset.year !== select.value;
  });
}
