(() => {
  const skillUrl = new URL(document.body.dataset.skillPath || "/skill.md", "https://santaclaude.quest").href;
  const dialog = document.createElement("dialog");
  dialog.className = "skill-copy-dialog";
  dialog.setAttribute("aria-labelledby", "skill-copy-heading");
  dialog.innerHTML = `
    <h2 id="skill-copy-heading">Copy skill link</h2>
    <label for="skill-copy-url">Copy this link and paste it into Claude or Codex.</label>
    <input id="skill-copy-url" type="url" readonly>
    <form method="dialog"><button type="submit">Done</button></form>
  `;
  const field = dialog.querySelector("input");
  field.value = skillUrl;
  const status = document.createElement("span");
  status.className = "skill-copy-status";
  status.setAttribute("role", "status");
  document.body.append(dialog, status);

  for (const button of document.querySelectorAll("[data-copy-skill]")) {
    const label = button.textContent;
    let resetTimer;
    button.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(skillUrl);
      } catch {
        if (!dialog.open) dialog.showModal();
        field.focus();
        field.select();
        return;
      }

      button.textContent = "Link copied!";
      status.textContent = "Skill link copied. Paste it into Claude or Codex.";
      clearTimeout(resetTimer);
      resetTimer = setTimeout(() => {
        button.textContent = label;
        status.textContent = "";
      }, 2400);
    });
  }
})();
