const form = document.querySelector("#create-ticket");
const list = document.querySelector("#tickets");
const queueMessage = document.querySelector("#queue-message");
const formMessage = document.querySelector("#form-message");
const refreshButton = document.querySelector("#refresh");
const submitButton = document.querySelector("#submit-ticket");
const template = document.querySelector("#ticket-template");
let queueRequest = 0;

function showMessage(element, text, error = false) {
  element.textContent = text;
  element.classList.toggle("error", error);
}

async function request(url, method = "GET", body) {
  const options = { method };
  if (body !== undefined) {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch(url, options);
  } catch {
    throw new Error("无法连接到工单服务，请检查服务是否正在运行。");
  }
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || `请求失败（${response.status}）`);
  }
  return data;
}

function attachRecommendation(item, ticketId) {
  const details = item.querySelector(".ticket-recommendation");
  const attempted = details.querySelector(".recommendation-attempted");
  const message = details.querySelector(".recommendation-message");
  const step = details.querySelector(".recommendation-step");
  let loading = false;

  details.addEventListener("toggle", async () => {
    if (!details.open || loading) return;
    loading = true;
    attempted.hidden = true;
    step.hidden = true;
    showMessage(message, "正在查找适用的排障步骤…");
    try {
      const advice = await request(`/api/tickets/${ticketId}/recommendation`);
      const titles = advice.attempted.map(check => check.title);
      if (titles.length) {
        attempted.textContent = `已识别到你尝试过${titles.join("、")}。`;
        attempted.hidden = false;
      }
      const next = advice.next_step;
      if (next) {
        step.querySelector("h4").textContent = next.title;
        step.querySelector(".recommendation-reason").textContent = next.reason;
        step.querySelector(".recommendation-instruction").textContent = next.instruction;
        step.querySelector("a").href = next.source_url;
        step.hidden = false;
      }
      showMessage(message, advice.message);
    } catch (error) {
      showMessage(message, error.message, true);
    } finally {
      loading = false;
    }
  });
}

function analysisSource(record) {
  return record.provider === "deepseek"
    ? `DeepSeek ${record.model} · 提示词 ${record.prompt_version}`
    : "本地离线演示";
}

function attachAnalysis(item, ticketId) {
  const details = item.querySelector(".ticket-analysis");
  const generate = details.querySelector(".analysis-generate");
  const message = details.querySelector(".analysis-message");
  const review = details.querySelector(".analysis-review");
  const fieldset = review.querySelector("fieldset");
  const { category, summary, missing_info: missingInfo } = review.elements;
  const confirmed = details.querySelector(".analysis-confirmed");
  const route = `/api/tickets/${ticketId}`;
  let categories = null;
  let draft = null;
  let busy = false;

  function setBusy(value) {
    busy = value;
    generate.disabled = busy || !categories;
    fieldset.disabled = busy;
  }

  function showDraft(record) {
    draft = record;
    review.hidden = !record;
    if (!record) return;
    category.value = record.analysis.category;
    summary.value = record.analysis.summary;
    missingInfo.value = record.analysis.missing_info.join("\n");
    review.querySelector(".analysis-source").textContent = analysisSource(record);
  }

  function showConfirmed(record) {
    confirmed.hidden = !record;
    if (!record) return;
    const analysis = record.analysis;
    confirmed.querySelector(".analysis-source").textContent = analysisSource(record);
    confirmed.querySelector(".confirmed-category").textContent = categories[analysis.category];
    confirmed.querySelector(".confirmed-summary").textContent = analysis.summary;
    const questions = analysis.missing_info.length ? analysis.missing_info : ["暂无待补信息"];
    confirmed.querySelector(".confirmed-questions").replaceChildren(...questions.map(question => {
      const li = document.createElement("li");
      li.textContent = question;
      return li;
    }));
  }

  details.addEventListener("toggle", async () => {
    if (!details.open || busy || categories) return;
    setBusy(true);
    showMessage(message, "正在读取分析记录…");
    try {
      const state = await request(`${route}/analysis`);
      categories = state.categories;
      category.replaceChildren(...Object.entries(categories).map(([key, label]) => new Option(label, key)));
      details.querySelector(".analysis-mode").textContent = state.mode === "deepseek"
        ? "点击生成将把这张工单的标题、故障现象和已尝试的操作发送给 DeepSeek。"
        : "离线演示 · 使用本地示例分析";
      showDraft(state.draft);
      showConfirmed(state.confirmed);
      showMessage(message, "");
    } catch (error) {
      showMessage(message, error.message, true);
    } finally {
      setBusy(false);
    }
  });

  generate.addEventListener("click", async () => {
    if (busy || !categories) return;
    setBusy(true);
    showMessage(message, "正在整理工单…");
    try {
      const result = await request(`${route}/analyze`, "POST", {});
      showDraft(result.draft);
      showMessage(message, "草稿已生成，请核对后保存。");
    } catch (error) {
      showMessage(message, error.message, true);
    } finally {
      setBusy(false);
    }
  });

  review.addEventListener("submit", async event => {
    event.preventDefault();
    if (busy || !draft) return;
    const analysis = {
      category: category.value,
      summary: summary.value,
      missing_info: missingInfo.value.split("\n").map(line => line.trim()).filter(Boolean),
    };
    setBusy(true);
    showMessage(message, "正在保存已确认的分析…");
    try {
      const result = await request(`${route}/analysis`, "PUT", { draft_id: draft.draft_id, analysis });
      showDraft(null);
      showConfirmed(result.confirmed);
      showMessage(message, "已保存到工单。");
    } catch (error) {
      showMessage(message, error.message, true);
    } finally {
      setBusy(false);
    }
  });
}

function renderTicket(ticket) {
  const item = template.content.firstElementChild.cloneNode(true);
  item.querySelector(".ticket-id").textContent = `#${ticket.id}`;
  item.querySelector(".ticket-title").textContent = ticket.title;
  item.querySelector(".description").textContent = ticket.description;
  const attempts = item.querySelector(".attempts");
  if (ticket.attempts) {
    attempts.hidden = false;
    attempts.querySelector("p").textContent = ticket.attempts;
  }
  const select = item.querySelector(".ticket-status");
  const message = item.querySelector(".ticket-message");
  select.value = ticket.status;
  select.dataset.status = ticket.status;
  select.setAttribute("aria-label", `工单 #${ticket.id} 的状态`);
  select.addEventListener("change", async () => {
    select.disabled = true;
    showMessage(message, "正在更新…");
    try {
      const saved = await request(`/api/tickets/${ticket.id}`, "PATCH", { status: select.value });
      ticket.status = saved.status;
      select.dataset.status = saved.status;
      showMessage(message, "状态已保存。");
    } catch (error) {
      select.value = ticket.status;
      showMessage(message, error.message, true);
    } finally {
      select.disabled = false;
    }
  });
  attachRecommendation(item, ticket.id);
  attachAnalysis(item, ticket.id);
  return item;
}

async function loadTickets() {
  const current = ++queueRequest;
  refreshButton.disabled = true;
  try {
    const { tickets } = await request("/api/tickets");
    if (current !== queueRequest) return;
    list.replaceChildren(...tickets.map(renderTicket));
    showMessage(queueMessage, tickets.length ? `共 ${tickets.length} 张工单` : "还没有工单。可以先试着创建一张示例工单。");
  } catch (error) {
    if (current === queueRequest) showMessage(queueMessage, error.message, true);
  } finally {
    if (current === queueRequest) refreshButton.disabled = false;
  }
}

refreshButton.addEventListener("click", loadTickets);
document.querySelector("#fill-example").addEventListener("click", () => {
  const { title, description, attempts } = form.elements;
  if ([title, description, attempts].some(field => field.value.trim()) && !confirm("用示例替换当前表单内容？")) return;
  title.value = "VS Code 1.120 更新后终端无法启动";
  description.value = "Windows 上的 VS Code 更新到 1.120 后，PowerShell、CMD 和 Git Bash 都在启动时退出。编辑器提示无法启动 ConPTY，Windows 同时报告找不到 pcwutl.dll。";
  attempts.value = "切换 PowerShell 和 CMD、分别启用和关闭 VS Code 自带的 ConPTY 库、以管理员运行 VS Code，均未恢复。系统文件检查未报告完整性问题，尝试注册 DLL 时提示无法加载该模块。";
  title.focus();
});

form.addEventListener("submit", async event => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(form));
  submitButton.disabled = true;
  showMessage(formMessage, "正在保存…");
  try {
    const { id } = await request("/api/tickets", "POST", data);
    form.reset();
    showMessage(formMessage, `已创建工单 #${id}。`);
    await loadTickets();
  } catch (error) {
    showMessage(formMessage, error.message, true);
  } finally {
    submitButton.disabled = false;
  }
});

loadTickets();
