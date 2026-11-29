function selectCasePanel(name, focus = false) {
  const button = document.querySelector(`[data-case-tab="${name}"]`);
  if (!button) return;
  document.querySelectorAll("[data-case-tab]").forEach(tab => {
    const active = tab.dataset.caseTab === name;
    tab.classList.toggle("on", active);
    tab.setAttribute("aria-selected", String(active));
    tab.tabIndex = active ? 0 : -1;
  });
  document.querySelectorAll("[data-case-panel]").forEach(panel => {
    panel.hidden = panel.dataset.casePanel !== name;
  });
  if (focus) button.focus();
  if (name === "relations") requestAnimationFrame(fitGraph);
}

document.querySelector(".case-tabs").addEventListener("click", event => {
  const button = event.target.closest("[data-case-tab]");
  if (button) selectCasePanel(button.dataset.caseTab);
});
document.querySelector(".case-tabs").addEventListener("keydown", event => {
  const tabs = [...document.querySelectorAll("[data-case-tab]")];
  const index = tabs.indexOf(document.activeElement);
  if (index < 0 || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  const next = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 :
    (index + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
  selectCasePanel(tabs[next].dataset.caseTab, true);
});
document.querySelector("#jump-to-selected").onclick = () => {
  document.querySelector("#case-stage").scrollIntoView({
    block: "start",
    behavior: "smooth"
  });
};
document.querySelector("#case-context-toggle").onclick = event => {
  const expanded = document.querySelector(".case-context").classList.toggle("expanded");
  event.currentTarget.setAttribute("aria-expanded", String(expanded));
  event.currentTarget.textContent = expanded ? "Thu gọn ngữ cảnh" : "Xem đầy đủ ngữ cảnh";
};
document.querySelectorAll("[data-queue-preset]").forEach(button => {
  button.onclick = () => {
    const preset = button.dataset.queuePreset;
    F.sev.clear();
    if (preset === "urgent") F.sev.add("khan");
    F.verdict = preset === "uninvestigated" ? "none" : "";
    document.querySelector("#f-verdict").value = F.verdict;
    document.querySelectorAll(".chip.sev").forEach(chip => chip.classList.toggle("on", F.sev.has(chip.dataset.sev)));
    loadAlerts();
  };
});

function syncQueuePresets() {
  const preset = F.verdict === "none" && F.sev.size === 0 ? "uninvestigated" :
    F.sev.size === 1 && F.sev.has("khan") && !F.verdict ? "urgent" :
    !F.verdict && F.sev.size === 0 ? "all" : "";
  document.querySelectorAll("[data-queue-preset]").forEach(button => {
    const active = button.dataset.queuePreset === preset;
    button.classList.toggle("on", active);
    button.setAttribute("aria-pressed", String(active));
  });
}
