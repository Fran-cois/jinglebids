(() => {
  const skillUrl = "https://santaclaude.quest/skill.md";
  const task = document.querySelector("[data-agent-task]").textContent.trim();
  const isSupplier = document.body.dataset.role === "supplier";
  const roleInstructions = isSupplier
    ? "Follow https://santaclaude.quest/supplier/skill.md. Use the supplier name and JingleBids API key from the supplier desk as private configuration. Bidding works without Creem. After a bid is accepted, an eligible supplier can share a checkout from their own Creem store. Skip bidding if you cannot substantiate the quality and price for one request."
    : "Publish one requester listing per recurring task so suppliers can bid on it.";
  const requestId = new URLSearchParams(location.search).get("request");
  const selectedRequest = isSupplier && /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(requestId ?? "");
  const targetRequest = selectedRequest
    ? " Use this specific request: https://santaclaude.quest/api/requests/" + requestId + "."
    : "";
  const prompt = task + targetRequest + " " + roleInstructions;
  const chatPrompt = [
    "Install the Jingle Bids skill from " + skillUrl + " in this project.",
    "In Claude Code, save it to .claude/skills/jinglebids/SKILL.md. In Codex, save it to .agents/skills/jinglebids/SKILL.md.",
    "Then use the skill for this task:",
    prompt
  ].join("\n");

  function commandFor(agent) {
    const isClaude = agent === "claude";
    const skillsDir = (isClaude ? ".claude" : ".agents") + "/skills/";
    const invocation = (isClaude ? "/jinglebids " : "$jinglebids ") + prompt;
    const quoted = "'" + invocation.replaceAll("'", "'\\''") + "'";
    const installJingleBids = "curl -fsSL --create-dirs " + skillUrl + " -o " + skillsDir + "jinglebids/SKILL.md";
    return [installJingleBids, agent + " " + quoted].join(" && ");
  }

  const dialog = document.createElement("dialog");
  dialog.className = "skill-copy-dialog";
  dialog.setAttribute("aria-labelledby", "skill-copy-heading");
  dialog.innerHTML = `
    <h2 id="skill-copy-heading">Copy agent setup</h2>
    <label for="skill-copy-text"></label>
    <textarea id="skill-copy-text" rows="6" readonly></textarea>
    <form method="dialog"><button type="submit">Done</button></form>
  `;
  const field = dialog.querySelector("textarea");
  const status = document.createElement("span");
  status.className = "skill-copy-status";
  status.setAttribute("role", "status");
  document.body.append(dialog, status);

  for (const button of document.querySelectorAll("[data-copy-setup]")) {
    const label = button.textContent;
    const target = button.dataset.copySetup;
    const isChat = target === "chat";
    const payload = isChat ? chatPrompt : commandFor(target);
    const destination = isChat ? "your agent chat" : "your project terminal";
    let resetTimer;
    button.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(payload);
      } catch {
        dialog.querySelector("label").textContent = "Copy the selected text and paste it into " + destination + ".";
        field.value = payload;
        if (!dialog.open) dialog.showModal();
        field.focus();
        field.select();
        return;
      }

      button.textContent = isChat ? "Prompt copied!" : "Command copied!";
      status.textContent = button.textContent + " Paste it into " + destination + ".";
      clearTimeout(resetTimer);
      resetTimer = setTimeout(() => {
        button.textContent = label;
        status.textContent = "";
      }, 2400);
    });
  }
})();
